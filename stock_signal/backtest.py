"""Walk-forward evaluation of previously published signals (no look-ahead at signal time)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .config import settings

logger = logging.getLogger(__name__)
METHODS = ("quant_only", "model_a_only", "model_b_only", "ensemble")
HORIZONS = (1, 3, 5)


def _top_by_method(candidates: list[dict[str, Any]], method: str) -> list[dict[str, Any]]:
    if method == "quant_only":
        ranked = sorted(candidates, key=lambda x: float(x.get("quant_score") or 0), reverse=True)
    elif method == "model_a_only":
        ranked = [x for x in candidates if x.get("ai_a") and x["ai_a"].get("decision") == "BUY_CANDIDATE"]
        ranked.sort(key=lambda x: float(x["ai_a"].get("rating") or 0), reverse=True)
    elif method == "model_b_only":
        ranked = [x for x in candidates if x.get("ai_b") and x["ai_b"].get("decision") == "BUY_CANDIDATE"]
        ranked.sort(key=lambda x: float(x["ai_b"].get("rating") or 0), reverse=True)
    else:
        ranked = [x for x in candidates if x.get("eligible_for_top5")]
        ranked.sort(key=lambda x: float(x.get("final_score") or 0), reverse=True)
    return ranked[:5]


def _future_returns(frame: pd.DataFrame, signal_date: str) -> dict[str, dict[str, float]]:
    if frame is None or frame.empty or "Open" not in frame or "Close" not in frame:
        return {}
    dates = [pd.Timestamp(x).strftime("%Y-%m-%d") for x in frame.index]
    matching = [i for i, value in enumerate(dates) if value <= signal_date]
    if not matching:
        return {}
    signal_pos = matching[-1]
    entry_pos = signal_pos + 1
    if entry_pos >= len(frame):
        return {}
    entry = float(frame["Open"].iloc[entry_pos])
    if entry <= 0:
        return {}
    out: dict[str, dict[str, float]] = {}
    for horizon in HORIZONS:
        exit_pos = entry_pos + horizon - 1
        if exit_pos >= len(frame):
            continue
        close = float(frame["Close"].iloc[exit_pos])
        gross = close / entry - 1.0
        net = gross - settings.estimated_round_trip_cost_pct
        out[str(horizon)] = {
            "entry_open": round(entry, 4),
            "exit_close": round(close, 4),
            "gross_return_pct": round(gross * 100, 4),
            "estimated_net_return_pct": round(net * 100, 4),
        }
    return out


def update_past_runs(history_dir: Path, market_histories: dict[str, pd.DataFrame]) -> None:
    """Update matured forward returns in archived JSON run files."""
    if not history_dir.exists():
        return
    cutoff = datetime.now().date() - timedelta(days=settings.keep_history_days)
    for path in sorted(history_dir.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            signal_date = str(record.get("signal_date", ""))
            if not signal_date:
                continue
            try:
                if datetime.strptime(signal_date, "%Y-%m-%d").date() < cutoff:
                    continue
            except ValueError:
                continue
            candidates = record.get("candidates", [])
            for method in METHODS:
                selections = _top_by_method(candidates, method)
                method_outcomes = record.setdefault("backtest", {}).setdefault(method, {})
                for stock in selections:
                    ticker = stock.get("ticker")
                    frame = market_histories.get(ticker)
                    if frame is None:
                        continue
                    stock_signal_date = str(stock.get("signal_date") or signal_date)
                    returns = _future_returns(frame, stock_signal_date)
                    if not returns:
                        continue
                    target = method_outcomes.setdefault(ticker, {})
                    for horizon, value in returns.items():
                        target.setdefault(horizon, value)
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("バックテスト履歴の更新に失敗 %s: %s", path.name, exc)


def summarize_backtest(history_dir: Path) -> dict[str, Any]:
    """Summarize matured outcomes and a clearly-labelled signal-series drawdown."""
    outcomes: dict[str, dict[str, list[tuple[str, str, float]]]] = {
        method: {str(horizon): [] for horizon in HORIZONS} for method in METHODS
    }
    if history_dir.exists():
        for path in history_dir.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                signal_date = str(record.get("signal_date", ""))
                for method in METHODS:
                    method_data = record.get("backtest", {}).get(method, {})
                    for ticker, ticker_data in method_data.items():
                        for horizon, outcome in ticker_data.items():
                            if horizon not in outcomes[method]:
                                continue
                            if "estimated_net_return_pct" not in outcome:
                                continue
                            outcomes[method][horizon].append(
                                (signal_date, str(ticker), float(outcome["estimated_net_return_pct"]))
                            )
            except Exception:
                continue

    summary: dict[str, Any] = {}
    for method, horizons in outcomes.items():
        summary[method] = {}
        for horizon, samples in horizons.items():
            returns = [item[2] for item in samples]
            if not returns:
                summary[method][horizon] = {
                    "observations": 0,
                    "win_rate_pct": None,
                    "average_net_return_pct": None,
                    "average_profit_pct": None,
                    "average_loss_pct": None,
                    "profit_factor": None,
                    "payoff_ratio": None,
                    "signal_series_max_drawdown_pct": None,
                }
                continue

            positive = [value for value in returns if value > 0]
            negative = [value for value in returns if value < 0]
            gross_profit = sum(positive)
            gross_loss = abs(sum(negative))
            average_profit = sum(positive) / len(positive) if positive else None
            average_loss = sum(negative) / len(negative) if negative else None

            # Build a daily cohort series: equal-weight average of matured signals
            # generated on each signal date. This is a diagnostic drawdown series,
            # not a capital-constrained portfolio simulation (holding periods overlap).
            cohorts: dict[str, list[float]] = {}
            for signal_date, _ticker, value in samples:
                cohorts.setdefault(signal_date or "unknown", []).append(value)
            equity = 1.0
            peak = 1.0
            max_drawdown = 0.0
            for signal_date in sorted(cohorts):
                daily_cohort_return = sum(cohorts[signal_date]) / len(cohorts[signal_date])
                equity *= max(0.0, 1.0 + daily_cohort_return / 100.0)
                peak = max(peak, equity)
                drawdown = (equity / peak - 1.0) * 100.0 if peak else 0.0
                max_drawdown = min(max_drawdown, drawdown)

            summary[method][horizon] = {
                "observations": len(returns),
                "win_rate_pct": round(len(positive) / len(returns) * 100.0, 1),
                "average_net_return_pct": round(sum(returns) / len(returns), 2),
                "average_profit_pct": round(average_profit, 2) if average_profit is not None else None,
                "average_loss_pct": round(average_loss, 2) if average_loss is not None else None,
                "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
                "payoff_ratio": round(average_profit / abs(average_loss), 2)
                    if average_profit is not None and average_loss is not None and average_loss != 0 else None,
                "signal_series_max_drawdown_pct": round(max_drawdown, 2),
            }
    return summary
