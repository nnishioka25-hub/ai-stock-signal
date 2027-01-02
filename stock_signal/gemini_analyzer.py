"""One-stock-per-request Gemini analysis; 50 candidates x 2 models = 100 calls."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from .config import settings

_CLIENT = None
_TRADE_FEEDBACK_CONTEXT = "実売買フィードバックなし。"


def set_trade_feedback_context(value: str) -> None:
    global _TRADE_FEEDBACK_CONTEXT
    _TRADE_FEEDBACK_CONTEXT = str(value or "実売買フィードバックなし。")


def _get_client():
    global _CLIENT
    if _CLIENT is None:
        from google import genai
        _CLIENT = genai.Client(api_key=settings.gemini_api_key)
    return _CLIENT

logger = logging.getLogger(__name__)


class StockEvaluation(BaseModel):
    ticker: str = Field(description="Yahoo Finance ticker, for example 7203.T")
    decision: Literal["BUY_CANDIDATE", "WATCH", "AVOID"]
    rating: int = Field(ge=0, le=100, description="0 to 100 score")
    confidence: int = Field(ge=0, le=100, description="0 to 100 confidence")
    positives: list[str]
    risks: list[str]
    news_assessment: str
    bull_case: str
    bear_case: str
    entry_conditions: list[str]
    avoid_conditions: list[str]
    reasoning: str


ROLE_PROMPTS = {
    "A": """あなたは短期モメンタムの評価担当です。1～5営業日の値動きを想定し、上昇の初動、トレンド、出来高、相対的な強さ、ニュース材料を中心に評価してください。過大評価せず、条件が揃わなければWATCHまたはAVOIDを選んでください。""",
    "B": """あなたは短期取引のリスク審査担当です。1～5営業日の値動きを想定し、高値掴み、急騰後の反落、出来高と価格の乖離、流動性、悪材料、相場全体のリスクを中心に審査してください。危険な場合はAVOIDを明確に選び、条件が不十分ならWATCHにしてください。""",
}


def make_shared_payload(stock: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The exact same market/news payload is sent to both models."""
    chart = stock.get("chart", {})
    payload = {
        "ticker": stock.get("ticker"),
        "code": stock.get("code"),
        "name": stock.get("name"),
        "market": stock.get("market"),
        "signal_date": stock.get("signal_date"),
        "price_data_basis": "last available daily close; not a live quote",
        "metrics": {
            key: stock.get(key)
            for key in [
                "price", "prev_close", "change_1d_pct", "change_3d_pct", "change_5d_pct",
                "change_20d_pct", "volume", "volume_ratio", "turnover_yen",
                "average_turnover_20d_yen", "board_lot_cost_yen", "ma5", "ma20", "ma60",
                "atr14", "support_20d", "resistance_20d", "relative_strength_20d_pct", "quant_score",
            ]
        },
        "recent_daily_bars": [
            {"date": d, "close": c, "volume": v}
            for d, c, v in zip(chart.get("dates", [])[-10:], chart.get("close", [])[-10:], chart.get("volume", [])[-10:])
        ],
        "news": stock.get("news", []),
        "news_status": stock.get("news_status", "不明"),
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return payload, digest


def _call_one(client: Any, model_id: str, role: str, stock: dict[str, Any]) -> dict[str, Any]:
    from google.genai import types

    payload, digest = make_shared_payload(stock)
    prompt = (
        f"{ROLE_PROMPTS[role]}\n\n"
        f"過去の実売買フィードバック（集計値のみ）: {settings.trade_feedback_context}\n"
        "この実績は補助情報です。サンプル数が少ない場合は選定基準を変更せず、個別銘柄の評価は現在の市場データを優先してください。\n\n"
        "対象銘柄のデータを評価してください。データにない事実・ニュース・価格を作らないでください。"
        "ニュースがない場合は、ニュースを根拠にした評価を行わないでください。"
        "予測を保証表現にせず、最終判断は利用者が行う前提で、判定と根拠をJSONで返してください。"
        "decisionはBUY_CANDIDATE / WATCH / AVOIDのいずれかです。"
        "ratingは投資魅力度の点数、confidenceはデータに基づく判断の確信度です。"
        "BUY_CANDIDATEは買い注文の指示ではなく、追加検討に値する候補という意味です。\n\n"
        f"銘柄データ(JSON):\n{json.dumps(payload, ensure_ascii=False)}"
    )

    response = client.models.generate_content(
        model=model_id,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=StockEvaluation,
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        ),
    )
    if not response or not response.text:
        raise ValueError("Geminiから空の応答が返されました。")
    evaluation = StockEvaluation.model_validate_json(response.text)
    if evaluation.ticker != stock["ticker"]:
        raise ValueError(f"銘柄コード不一致: expected={stock['ticker']} got={evaluation.ticker}")
    return {
        **evaluation.model_dump(),
        "model_id": model_id,
        "role": role,
        "input_sha256": digest,
        "status": "completed",
    }


def analyze_one_stock(stock: dict[str, Any], model_id: str, role: str) -> dict[str, Any]:
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEYが設定されていません。")
    client = _get_client()
    last_error: Exception | None = None
    for attempt in range(1, settings.ai_max_attempts + 1):
        try:
            result = _call_one(client, model_id, role, stock)
            result["attempts"] = attempt
            return result
        except Exception as exc:  # retry malformed/temporary responses too
            last_error = exc
            if attempt >= settings.ai_max_attempts:
                break
            wait_seconds = min(30.0, 2.0 ** (attempt - 1) * 2.0)
            logger.warning(
                "Gemini評価再試行 role=%s ticker=%s attempt=%s/%s error=%s",
                role, stock.get("ticker"), attempt, settings.ai_max_attempts, exc,
            )
            time.sleep(wait_seconds)
    raise RuntimeError(f"{model_id} {stock.get('ticker')} の分析に失敗: {last_error}")


def analyze_universe(candidates: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Perform exactly one individual model evaluation per stock and role."""
    model_a_results: dict[str, dict[str, Any]] = {}
    model_b_results: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    total = len(candidates)

    for role, model_id, destination in [
        ("A", settings.model_a, model_a_results),
        ("B", settings.model_b, model_b_results),
    ]:
        logger.info("Gemini %s: %s銘柄の個別評価開始 (%s)", role, total, model_id)
        for index, stock in enumerate(candidates, start=1):
            ticker = stock["ticker"]
            try:
                result = analyze_one_stock(stock, model_id, role)
                destination[ticker] = result
                logger.info("Gemini %s 評価完了 %s/%s: %s", role, index, total, ticker)
            except Exception as exc:
                errors.append({"role": role, "ticker": ticker, "error": str(exc), "attempts": str(settings.ai_max_attempts)})
                logger.exception("Gemini %s 評価失敗: %s", role, ticker)
            if settings.ai_request_delay_seconds > 0:
                time.sleep(settings.ai_request_delay_seconds)
    return model_a_results, model_b_results, errors
