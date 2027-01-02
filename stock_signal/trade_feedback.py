"""Privacy-safe aggregation of the private trade journal for weekly AI feedback."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def load_trade_feedback(path: Path) -> dict[str, Any]:
    """Read private JSON and return aggregate-only context; never return trade rows."""
    empty = {
        "available": False, "record_count": 0, "closed_count": 0,
        "win_rate_pct": None, "realized_pl_yen": None,
        "invested_amount_yen": None, "realized_pl_pct": None,
        "source": "未接続", "prompt_context": "実売買フィードバックは未接続です。過去の取引実績を推測せず、通常の市場データだけで評価してください。",
    }
    if not path.is_file():
        return empty
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("records") if isinstance(payload, dict) else payload
        if not isinstance(records, list):
            raise ValueError("records must be a list")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        logger.warning("Private trade journal unavailable (%s)", type(exc).__name__)
        return {**empty, "source": "読込エラー"}

    csv_rows = [x for x in records if isinstance(x, dict) and x.get("source") == "rakuten_csv"]
    manual_rows = [x for x in records if isinstance(x, dict) and x.get("source") != "rakuten_csv"]
    # Avoid double-counting when a user has both CSV imports and manual notes.
    closed_returns: list[tuple[float, float]] = []
    invested = 0.0
    if csv_rows:
        for row in csv_rows:
            try:
                shares = float(row.get("shares") or 0)
                price = float(row.get("price") or 0)
                if row.get("side") == "買付" and shares > 0 and price > 0:
                    invested += shares * price
                if row.get("side") == "売付" and row.get("realizedPL") is not None:
                    pl = float(row["realizedPL"])
                    if shares > 0 and price > 0:
                        # Denominator uses the sale value only as a conservative proxy when
                        # the CSV importer did not export per-lot acquisition cost.
                        closed_returns.append((pl, shares * price))
            except (TypeError, ValueError):
                continue
        source = "楽天証券CSV"
        record_count = len(csv_rows)
    else:
        for row in manual_rows:
            if row.get("status") != "決済済み":
                continue
            try:
                entry = float(row.get("entryPrice") or 0)
                exit_price = float(row.get("exitPrice") or 0)
                shares = float(row.get("shares") or 0)
                fees = float(row.get("fees") or 0)
                if entry > 0 and exit_price > 0 and shares > 0:
                    closed_returns.append(((exit_price - entry) * shares - fees, entry * shares))
                    invested += entry * shares
            except (TypeError, ValueError):
                continue
        source = "手動記録"
        record_count = len(manual_rows)

    closed = len(closed_returns)
    total_pl = sum(x[0] for x in closed_returns) if closed else None
    denominator = sum(x[1] for x in closed_returns) if closed else 0.0
    win_rate = (sum(1 for pl, _ in closed_returns if pl > 0) / closed * 100) if closed else None
    pl_pct = (total_pl / denominator * 100) if closed and denominator > 0 else None
    context = (
        f"過去の実売買集計（{source}、決済済み{closed}件）: "
        f"勝率={win_rate:.1f}%、決済損益合計={total_pl:.0f}円、"
        f"損益率={pl_pct:.2f}%。"
        if closed and win_rate is not None and pl_pct is not None
        else f"過去の実売買記録は{record_count}件ありますが、評価可能な決済済み取引が不足しています。"
    )
    if closed < 10:
        context += " サンプル数が10件未満のため、選定基準を変更する根拠として扱わず、参考情報に限定してください。"
    else:
        context += " この実績は参考情報として使い、単一の指標だけで候補を機械的に除外しないでください。"
    return {
        "available": True, "record_count": record_count, "closed_count": closed,
        "win_rate_pct": round(win_rate, 2) if win_rate is not None else None,
        "realized_pl_yen": round(total_pl, 2) if total_pl is not None else None,
        "invested_amount_yen": round(invested, 2) if invested > 0 else None,
        "realized_pl_pct": round(pl_pct, 2) if pl_pct is not None else None,
        "source": source, "prompt_context": context,
    }
