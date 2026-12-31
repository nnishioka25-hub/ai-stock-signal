"""JPX stock universe and Yahoo Finance daily data retrieval."""
from __future__ import annotations

import io
import logging
import time
from typing import Any

import pandas as pd
import requests
import yfinance as yf

from .config import settings

logger = logging.getLogger(__name__)
JPX_MARKETS = {"プライム（内国株式）", "スタンダード（内国株式）", "グロース（内国株式）"}


def _clean_code(value: Any) -> str | None:
    raw = str(value).strip()
    if raw.endswith(".0"):
        raw = raw[:-2]
    if len(raw) == 4 and raw.isalnum() and any(ch.isdigit() for ch in raw):
        return raw.upper()
    return None


def load_stock_universe() -> dict[str, dict[str, str]]:
    """Load the current JPX listed-stock workbook, then cached CSV on failure."""
    try:
        response = requests.get(
            settings.jpx_excel_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; AIStockSignal/2.0)"},
            timeout=30,
        )
        response.raise_for_status()
        frame = pd.read_excel(io.BytesIO(response.content), dtype={"コード": str})
        required = {"コード", "銘柄名", "市場・商品区分"}
        if not required.issubset(set(frame.columns)):
            raise ValueError(f"JPXファイルの列が想定と異なります: {list(frame.columns)}")

        universe: dict[str, dict[str, str]] = {}
        filtered = frame[frame["市場・商品区分"].astype(str).str.strip().isin(JPX_MARKETS)]
        for _, row in filtered.iterrows():
            code = _clean_code(row.get("コード"))
            name = str(row.get("銘柄名", "")).strip()
            if code and name and name.lower() != "nan":
                market = str(row.get("市場・商品区分", "")).strip()
                universe[f"{code}.T"] = {"code": code, "name": name, "market": market}

        if not universe:
            raise ValueError("JPXファイルから対象銘柄を抽出できませんでした。")
        pd.DataFrame(
            [{"ticker": ticker, **info} for ticker, info in universe.items()]
        ).to_csv(settings.stock_cache, index=False, encoding="utf-8-sig")
        logger.info("JPXから銘柄一覧を取得: %s銘柄", len(universe))
        return universe
    except Exception as exc:
        logger.warning("JPX一覧の最新取得に失敗: %s", exc)

    if settings.stock_cache.exists():
        cached = pd.read_csv(settings.stock_cache, dtype=str).fillna("")
        universe = {}
        for _, row in cached.iterrows():
            ticker = str(row.get("ticker", "")).strip()
            code = _clean_code(row.get("code", ticker.replace(".T", "")))
            name = str(row.get("name", "")).strip()
            if ticker and code and name:
                universe[ticker] = {
                    "code": code,
                    "name": name,
                    "market": str(row.get("market", "キャッシュ")),
                }
        if universe:
            logger.warning("キャッシュされた銘柄一覧を使用: %s銘柄", len(universe))
            return universe
    raise RuntimeError("JPX銘柄一覧を取得できず、有効なキャッシュもありません。")


def _extract_ticker_frame(downloaded: pd.DataFrame, ticker: str, batch_size: int) -> pd.DataFrame | None:
    if downloaded is None or downloaded.empty:
        return None
    if not isinstance(downloaded.columns, pd.MultiIndex):
        # yfinance returns flat columns for a one-symbol request.
        return downloaded.copy() if batch_size == 1 else None
    for level in range(downloaded.columns.nlevels):
        values = downloaded.columns.get_level_values(level)
        if ticker in values:
            try:
                out = downloaded.xs(ticker, axis=1, level=level, drop_level=True)
                if isinstance(out.columns, pd.MultiIndex):
                    out.columns = out.columns.get_level_values(-1)
                return out.copy()
            except (KeyError, ValueError):
                continue
    return None


def download_all_history(universe: dict[str, dict[str, str]]) -> tuple[dict[str, pd.DataFrame], pd.Series | None]:
    """Download OHLCV in batches; history values are adjusted daily bars."""
    tickers = list(universe.keys())
    histories: dict[str, pd.DataFrame] = {}
    size = max(1, settings.download_batch_size)

    for start in range(0, len(tickers), size):
        batch = tickers[start : start + size]
        logger.info("株価取得中: %s/%s銘柄", min(start + len(batch), len(tickers)), len(tickers))
        try:
            downloaded = yf.download(
                tickers=batch,
                period=settings.lookback_period,
                interval="1d",
                group_by="ticker",
                auto_adjust=True,
                actions=False,
                progress=False,
                threads=True,
                timeout=30,
            )
        except Exception as exc:
            logger.warning("株価一括取得に失敗（%s）: %s", batch[0], exc)
            downloaded = pd.DataFrame()

        for ticker in batch:
            frame = _extract_ticker_frame(downloaded, ticker, len(batch))
            if frame is None or frame.empty:
                continue
            frame.columns = [str(col).title() for col in frame.columns]
            required = {"Open", "High", "Low", "Close", "Volume"}
            if not required.issubset(set(frame.columns)):
                continue
            frame = frame[list(required)].copy()
            for col in required:
                frame[col] = pd.to_numeric(frame[col], errors="coerce")
            frame = frame.dropna(subset=["Open", "High", "Low", "Close", "Volume"])
            frame = frame[~frame.index.duplicated(keep="last")].sort_index()
            if not frame.empty:
                histories[ticker] = frame
        time.sleep(0.25)

    benchmark = None
    try:
        benchmark_frame = yf.download(
            tickers="^TOPX", period=settings.lookback_period, interval="1d",
            auto_adjust=True, progress=False, threads=False, timeout=30,
        )
        if not benchmark_frame.empty:
            if isinstance(benchmark_frame.columns, pd.MultiIndex):
                benchmark_frame.columns = benchmark_frame.columns.get_level_values(-1)
            if "Close" in benchmark_frame:
                benchmark = pd.to_numeric(benchmark_frame["Close"], errors="coerce").dropna()
    except Exception as exc:
        logger.warning("TOPIXベンチマーク取得に失敗: %s", exc)
    return histories, benchmark
