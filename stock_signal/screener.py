"""Deterministic technical screening and ranking."""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from .config import settings


def _pct_change(series: pd.Series, periods: int) -> float | None:
    if len(series) <= periods:
        return None
    base = float(series.iloc[-periods - 1])
    last = float(series.iloc[-1])
    if base <= 0:
        return None
    return (last / base - 1.0) * 100.0


def _clip(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _atr(frame: pd.DataFrame, period: int = 14) -> float | None:
    if len(frame) < period + 1:
        return None
    prev_close = frame["Close"].shift(1)
    tr = pd.concat(
        [
            frame["High"] - frame["Low"],
            (frame["High"] - prev_close).abs(),
            (frame["Low"] - prev_close).abs(),
        ], axis=1,
    ).max(axis=1)
    value = tr.rolling(period).mean().iloc[-1]
    return float(value) if pd.notna(value) else None


def _benchmark_return(benchmark: pd.Series | None, periods: int = 20) -> float | None:
    if benchmark is None or len(benchmark) <= periods:
        return None
    return _pct_change(benchmark, periods)


def score_history(
    ticker: str,
    info: dict[str, str],
    frame: pd.DataFrame,
    benchmark_return_20d: float | None,
) -> dict[str, Any] | None:
    if frame is None or len(frame) < 60:
        return None
    close = frame["Close"].astype(float)
    volume = frame["Volume"].astype(float)
    latest_price = float(close.iloc[-1])
    prev_close = float(close.iloc[-2])
    latest_volume = float(volume.iloc[-1])
    if latest_price < settings.min_price_yen or prev_close <= 0 or latest_volume <= 0:
        return None

    funds = latest_price * settings.board_lot
    if funds > settings.max_budget_yen:
        return None

    turnover_series = close * volume
    latest_turnover = float(turnover_series.iloc[-1])
    average_turnover_20d = float(turnover_series.iloc[-20:].mean())
    if latest_turnover < settings.min_daily_turnover_yen:
        return None

    ma5 = float(close.rolling(5).mean().iloc[-1])
    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma60 = float(close.rolling(60).mean().iloc[-1])
    average_previous_volume = float(volume.iloc[-21:-1].mean())
    volume_ratio = latest_volume / average_previous_volume if average_previous_volume > 0 else 0.0
    change_1d = (latest_price / prev_close - 1.0) * 100.0
    change_3d = _pct_change(close, 3)
    change_5d = _pct_change(close, 5)
    change_20d = _pct_change(close, 20)

    # Hard eligibility gates are limited to data quality, budget and liquidity.
    # Trend / daily move / volume expansion are ranking features, not hard filters,
    # so the system can normally produce a broad 50-stock review universe.
    # Weak momentum or extreme volume is not hidden; it lowers the quantitative score
    # and remains visible to both risk-focused AI models.
    rs20 = None
    if benchmark_return_20d is not None and change_20d is not None:
        rs20 = change_20d - benchmark_return_20d

    momentum_component = _clip(50 + (change_5d or 0.0) * 5.0 + change_1d * 2.0)
    # Use the former volume threshold as a score reference, not an exclusion gate.
    volume_component = _clip(50 + (volume_ratio - settings.min_volume_ratio) * 20.0)
    # Penalize exceptionally large volume spikes / one-day price spikes.
    if volume_ratio > settings.max_volume_ratio:
        volume_component = max(0.0, volume_component - min(35.0, (volume_ratio - settings.max_volume_ratio) * 3.0))
    if change_1d > settings.max_daily_change_pct:
        momentum_component = max(0.0, momentum_component - min(30.0, (change_1d - settings.max_daily_change_pct) * 5.0))
    trend_component = (
        (40 if latest_price > ma5 else 0)
        + (35 if latest_price > ma20 else 0)
        + (25 if ma5 > ma20 else 0)
    )
    liquidity_component = _clip(50 + 25 * math.log10(max(average_turnover_20d, 1) / 100_000_000))
    relative_component = _clip(50 + (rs20 or 0.0) * 4.0)
    quant_score = (
        momentum_component * 0.25
        + volume_component * 0.20
        + trend_component * 0.20
        + liquidity_component * 0.20
        + relative_component * 0.15
    )

    atr14 = _atr(frame, 14)
    support_20d = float(frame["Low"].tail(20).min())
    resistance_20d = float(frame["High"].tail(20).max())
    recent = frame.tail(settings.history_days_for_chart)
    chart = {
        "dates": [idx.strftime("%Y-%m-%d") for idx in recent.index],
        "close": [round(float(x), 2) for x in recent["Close"]],
        "ma5": [round(float(x), 2) if pd.notna(x) else None for x in recent["Close"].rolling(5).mean()],
        "ma20": [round(float(x), 2) if pd.notna(x) else None for x in recent["Close"].rolling(20).mean()],
        "volume": [int(x) for x in recent["Volume"]],
    }
    last_date = frame.index[-1]
    if hasattr(last_date, "to_pydatetime"):
        last_date = last_date.to_pydatetime()

    return {
        "ticker": ticker,
        "code": info["code"],
        "name": info["name"],
        "market": info.get("market", ""),
        "price": round(latest_price, 2),
        "prev_close": round(prev_close, 2),
        "change_1d_pct": round(change_1d, 2),
        "change_3d_pct": round(change_3d, 2) if change_3d is not None else None,
        "change_5d_pct": round(change_5d, 2) if change_5d is not None else None,
        "change_20d_pct": round(change_20d, 2) if change_20d is not None else None,
        "volume": int(latest_volume),
        "volume_ratio": round(volume_ratio, 2),
        "turnover_yen": int(latest_turnover),
        "average_turnover_20d_yen": int(average_turnover_20d),
        "board_lot_cost_yen": int(round(funds)),
        "board_lot_shares": settings.board_lot,
        "ma5": round(ma5, 2),
        "ma20": round(ma20, 2),
        "ma60": round(ma60, 2),
        "atr14": round(atr14, 2) if atr14 is not None else None,
        "support_20d": round(support_20d, 2),
        "resistance_20d": round(resistance_20d, 2),
        "relative_strength_20d_pct": round(rs20, 2) if rs20 is not None else None,
        "quant_score": round(quant_score, 2),
        "signal_date": last_date.strftime("%Y-%m-%d"),
        "chart": chart,
        "news": [],
        "news_status": "未取得",
    }


def screen_stocks(
    universe: dict[str, dict[str, str]],
    histories: dict[str, pd.DataFrame],
    benchmark: pd.Series | None,
) -> tuple[list[dict[str, Any]], int]:
    benchmark_ret = _benchmark_return(benchmark, 20)
    candidates: list[dict[str, Any]] = []
    valid_history_count = 0
    for ticker, frame in histories.items():
        if ticker not in universe:
            continue
        valid_history_count += 1
        item = score_history(ticker, universe[ticker], frame, benchmark_ret)
        if item:
            candidates.append(item)
    candidates.sort(key=lambda item: (item["quant_score"], item["volume_ratio"], item["change_5d_pct"] or 0), reverse=True)
    selected = candidates[: settings.target_count]
    for index, item in enumerate(selected, start=1):
        item["screen_rank"] = index
    return selected, valid_history_count
