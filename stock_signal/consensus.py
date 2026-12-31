"""Deterministic ensemble scoring and risk-aware eligibility."""
from __future__ import annotations

from typing import Any

from .config import settings


def calculate_price_levels(stock: dict[str, Any]) -> dict[str, Any]:
    price = float(stock["price"])
    atr = stock.get("atr14")
    support = stock.get("support_20d")
    resistance = stock.get("resistance_20d")
    if atr is None or float(atr) <= 0:
        return {"entry_reference": price, "take_profit": None, "stop_loss": None, "risk_reward": None, "status": "算出不能（ATR不足）"}

    atr = float(atr)
    target = price + 2.0 * atr
    if resistance is not None and float(resistance) > price:
        target = min(target, float(resistance) * 0.995)

    stop = price - 1.5 * atr
    if support is not None and float(support) < price:
        stop = max(stop, float(support) - 0.2 * atr)

    # Avoid publishing nonsensical levels when nearby resistance/support is too close.
    if target <= price or stop <= 0 or stop >= price:
        return {"entry_reference": price, "take_profit": None, "stop_loss": None, "risk_reward": None, "status": "算出不能（価格条件不成立）"}
    reward = target - price
    risk = price - stop
    ratio = reward / risk if risk > 0 else None
    return {
        "entry_reference": round(price, 2),
        "take_profit": round(target, 2),
        "stop_loss": round(stop, 2),
        "risk_reward": round(ratio, 2) if ratio is not None else None,
        "status": "参考値・前日終値基準",
    }


def merge_consensus(
    candidates: list[dict[str, Any]],
    model_a: dict[str, dict[str, Any]],
    model_b: dict[str, dict[str, Any]],
    errors: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    merged: list[dict[str, Any]] = []
    for stock in candidates:
        ticker = stock["ticker"]
        a = model_a.get(ticker)
        b = model_b.get(ticker)
        item = {**stock, "ai_a": a, "ai_b": b}
        if not a or not b:
            item.update({
                "agreement_score": 0,
                "final_score": None,
                "consensus": "未完了",
                "eligible_for_top5": False,
                "price_levels": calculate_price_levels(stock),
            })
            merged.append(item)
            continue

        if a["decision"] == "AVOID" or b["decision"] == "AVOID":
            agreement = 0
            consensus = "見送り"
            eligible = False
        elif a["decision"] == "BUY_CANDIDATE" and b["decision"] == "BUY_CANDIDATE":
            agreement = 10
            consensus = "両AI一致・候補"
            eligible = True
        elif {a["decision"], b["decision"]} == {"BUY_CANDIDATE", "WATCH"}:
            agreement = 5
            consensus = "意見不一致・監視"
            eligible = False
        else:
            agreement = 0
            consensus = "監視"
            eligible = False

        score = (
            float(stock["quant_score"]) * 0.40
            + int(a["rating"]) * 0.25
            + int(b["rating"]) * 0.25
            + agreement
        )
        item.update({
            "agreement_score": agreement,
            "final_score": round(score, 2),
            "consensus": consensus,
            "eligible_for_top5": eligible,
            "price_levels": calculate_price_levels(stock),
        })
        merged.append(item)

    merged.sort(key=lambda x: (x["final_score"] is not None, x["final_score"] or -1), reverse=True)
    for rank, item in enumerate(merged, start=1):
        item["consensus_rank"] = rank

    # No recommendations are published unless the full daily 50 x 2 analysis is complete.
    complete = (
        len(candidates) == settings.target_count == 50
        and len(model_a) == 50
        and len(model_b) == 50
        and not errors
    )
    top_picks = []
    if complete:
        top_picks = [x for x in merged if x["eligible_for_top5"]][:settings.top_n]
    return merged, top_picks
