"""Daily end-to-end AI Stock Signal pipeline."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from .backtest import summarize_backtest, update_past_runs
from .calendar_utils import JST, is_jpx_business_day, now_jst
from .config import settings
from .consensus import merge_consensus
from .gemini_analyzer import analyze_universe, set_trade_feedback_context
from .html_report import build_html
from .market_data import download_all_history, load_stock_universe
from .news import fetch_news
from .screener import screen_stocks
from .trade_feedback import load_trade_feedback

logger = logging.getLogger(__name__)


def _attach_news(candidates: list[dict[str, Any]]) -> None:
    if not candidates:
        return
    workers = min(5, len(candidates))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_news, item["ticker"]): item for item in candidates}
        for future in as_completed(futures):
            item = futures[future]
            try:
                news, status = future.result()
                item["news"] = news
                item["news_status"] = status
            except Exception as exc:
                item["news"] = []
                item["news_status"] = f"取得失敗: {type(exc).__name__}"


def _json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def _cleanup_runs() -> None:
    cutoff = now_jst().date().toordinal() - settings.keep_history_days
    for path in settings.runs_dir.glob("*.json"):
        try:
            created = datetime.strptime(path.name[:8], "%Y%m%d").date().toordinal()
            if created < cutoff:
                path.unlink(missing_ok=True)
        except (ValueError, OSError):
            continue


def run_daily(force: bool = False) -> dict[str, Any] | None:
    current = now_jst()
    is_business_day, reason = is_jpx_business_day(current)
    if not force and not is_business_day:
        logger.info("分析をスキップ: %s", reason)
        return None

    logger.info("AI Stock Signal 2.0 開始: %s", current.isoformat())
    feedback_path = Path(__import__("os").getenv("TRADE_FEEDBACK_FILE", "data/private/trade-journal.json"))
    trade_feedback = load_trade_feedback(feedback_path)
    set_trade_feedback_context(trade_feedback.get("prompt_context", "実売買フィードバックなし"))
    try:
        universe = load_stock_universe()
        histories, benchmark = download_all_history(universe)
        candidates, valid_history_count = screen_stocks(universe, histories, benchmark)
    except Exception as exc:
        logger.exception("銘柄一覧または株価データの取得に失敗しました: %s", exc)
        failure_report = {
            "system": "AI Stock Signal 2.0",
            "generated_at_jst": current.strftime("%Y-%m-%d %H:%M:%S"),
            "signal_date": "取得失敗",
            "complete": False,
            "models": {"A": settings.model_a, "B": settings.model_b},
            "summary": {
                "candidate_count": 0, "target_count": settings.target_count, "model_a_count": 0, "model_b_count": 0,
                "evaluation_count": 0, "consensus_count": 0,
                "downloaded_history_count": 0, "price_basis_date": "取得失敗",
            },
            "errors": [{"role": "データ取得", "ticker": "—", "error": str(exc)}],
            "candidates": [], "top_picks": [],
            "backtest_summary": summarize_backtest(settings.runs_dir),
            "trade_feedback": trade_feedback,
        }
        timestamp = current.strftime("%Y%m%dT%H%M%S")
        _json_write(settings.runs_dir / f"{timestamp}.json", failure_report)
        _json_write(settings.latest_json, failure_report)
        settings.output_html.write_text(build_html(failure_report), encoding="utf-8")
        return failure_report
    logger.info("抽出結果: %s/%s銘柄", len(candidates), settings.target_count)

    _attach_news(candidates)

    model_a: dict[str, dict[str, Any]] = {}
    model_b: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    if settings.gemini_api_key:
        model_a, model_b, errors = analyze_universe(candidates)
    else:
        errors.append({"role": "A/B", "ticker": "—", "error": "GEMINI_API_KEYが未設定のためAI評価を実行できません。", "attempts": "0"})

    merged, top_picks = merge_consensus(candidates, model_a, model_b, errors)
    consensus_count = sum(1 for item in merged if item.get("ai_a") and item.get("ai_b"))
    input_hash_mismatches = []
    for item in merged:
        ai_a, ai_b = item.get("ai_a"), item.get("ai_b")
        if ai_a and ai_b and ai_a.get("input_sha256") != ai_b.get("input_sha256"):
            input_hash_mismatches.append(item.get("ticker", "unknown"))
    if input_hash_mismatches:
        errors.extend({"role": "入力整合性", "ticker": ticker, "error": "2モデルに渡した入力データのハッシュが一致しません。"} for ticker in input_hash_mismatches)
    complete = (
        len(candidates) == settings.target_count
        and len(model_a) == settings.target_count
        and len(model_b) == settings.target_count
        and consensus_count == settings.target_count
        and not errors
    )
    if not complete:
        top_picks = []

    # Update matured outcomes from past signal dates before saving today's run.
    update_past_runs(settings.runs_dir, histories)
    backtest_summary = summarize_backtest(settings.runs_dir)

    all_dates = [item.get("signal_date") for item in candidates if item.get("signal_date")]
    price_basis_date = max(all_dates) if all_dates else "取得なし"
    now_text = current.strftime("%Y-%m-%d %H:%M:%S")
    evaluation_count = len(model_a) + len(model_b)
    report = {
        "system": "AI Stock Signal 2.0",
        "generated_at_jst": now_text,
        "signal_date": price_basis_date,
        "complete": complete,
        "models": {"A": settings.model_a, "B": settings.model_b},
        "summary": {
            "candidate_count": len(candidates),
            "target_count": settings.target_count,
            "model_a_count": len(model_a),
            "model_b_count": len(model_b),
            "evaluation_count": evaluation_count,
            "requested_evaluation_count": len(candidates) * 2,
            "evaluation_error_count": len(errors),
            "api_attempt_count": (
                sum(int(x.get("attempts", 1)) for x in list(model_a.values()) + list(model_b.values()))
                + sum(int(x.get("attempts", 0)) for x in errors)
            ),
            "consensus_count": consensus_count,
            "downloaded_history_count": valid_history_count,
            "price_basis_date": price_basis_date,
            "news_fetch_failed_count": sum(1 for x in candidates if str(x.get("news_status", "")).startswith("取得失敗")),
        },
        "errors": errors,
        "candidates": merged,
        "top_picks": top_picks,
        "backtest_summary": backtest_summary,
        "trade_feedback": trade_feedback,
    }

    timestamp = current.strftime("%Y%m%dT%H%M%S")
    run_path = settings.runs_dir / f"{timestamp}.json"
    _json_write(run_path, report)
    _json_write(settings.latest_json, report)
    settings.output_html.write_text(build_html(report), encoding="utf-8")
    _cleanup_runs()

    logger.info(
        "日次処理結果: candidates=%s A=%s B=%s evaluations=%s consensus=%s complete=%s",
        len(candidates), len(model_a), len(model_b), evaluation_count, consensus_count, complete,
    )
    return report
