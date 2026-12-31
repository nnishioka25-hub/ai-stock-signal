"""Japanese market calendar helpers."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def now_jst() -> datetime:
    return datetime.now(JST)


def is_jpx_business_day(moment: datetime | None = None) -> tuple[bool, str]:
    moment = moment.astimezone(JST) if moment else now_jst()
    if moment.weekday() >= 5:
        return False, "土曜日・日曜日のため休場日としてスキップしました。"
    if (moment.month, moment.day) in {(1, 1), (1, 2), (1, 3), (12, 31)}:
        return False, "年末年始の東証休場日のためスキップしました。"
    try:
        import jpholiday  # type: ignore
        if jpholiday.is_holiday(moment.date()):
            return False, f"日本の祝日（{moment:%Y-%m-%d}）のためスキップしました。"
    except ImportError:
        # The GitHub Actions requirements install jpholiday. This fallback is
        # intentionally conservative: it only checks weekends.
        pass
    return True, "営業日チェック通過"
