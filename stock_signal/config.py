"""Central configuration for AI Stock Signal."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    model_a: str = os.getenv("GEMINI_MODEL_A", "gemini-4-hydrogen")
    model_b: str = os.getenv("GEMINI_MODEL_B", "gemini-helium")
    target_count: int = _int("TARGET_COUNT", 30)
    top_n: int = _int("TOP_N", 5)
    max_budget_yen: int = _int("MAX_BUDGET_YEN", 150_000)
    board_lot: int = _int("BOARD_LOT", 100)
    min_price_yen: float = _float("MIN_PRICE_YEN", 100.0)
    min_daily_turnover_yen: float = _float("MIN_DAILY_TURNOVER_YEN", 100_000_000.0)
    min_volume_ratio: float = _float("MIN_VOLUME_RATIO", 1.5)
    max_volume_ratio: float = _float("MAX_VOLUME_RATIO", 10.0)
    max_daily_change_pct: float = _float("MAX_DAILY_CHANGE_PCT", 10.0)
    lookback_period: str = os.getenv("YF_LOOKBACK_PERIOD", "6mo")
    history_days_for_chart: int = _int("CHART_HISTORY_DAYS", 60)
    download_batch_size: int = _int("DOWNLOAD_BATCH_SIZE", 100)
    ai_max_attempts: int = _int("AI_MAX_ATTEMPTS", 4)
    ai_request_delay_seconds: float = _float("AI_REQUEST_DELAY_SECONDS", 12.0)
    news_limit: int = _int("NEWS_LIMIT", 4)
    news_days: int = _int("NEWS_DAYS", 7)
    keep_history_days: int = _int("KEEP_HISTORY_DAYS", 180)
    estimated_round_trip_cost_pct: float = _float("ESTIMATED_ROUND_TRIP_COST_PCT", 0.002)
    jpx_excel_url: str = os.getenv(
        "JPX_STOCK_LIST_URL",
        "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx",
    )
    output_html: Path = ROOT / "index.html"
    latest_json: Path = ROOT / "data" / "latest.json"
    runs_dir: Path = ROOT / "data" / "runs"
    stock_cache: Path = ROOT / "tse_stocks.csv"


settings = Settings()
