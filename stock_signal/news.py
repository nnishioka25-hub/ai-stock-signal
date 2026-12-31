"""Best-effort news collection from Yahoo Finance's public ticker feed."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import yfinance as yf

from .config import settings

logger = logging.getLogger(__name__)
UTC = timezone.utc


def _parse_news_item(item: dict[str, Any]) -> dict[str, Any] | None:
    content = item.get("content") if isinstance(item.get("content"), dict) else item
    title = str(content.get("title") or item.get("title") or "").strip()
    if not title:
        return None
    published = content.get("pubDate") or content.get("displayTime") or item.get("providerPublishTime")
    published_iso = ""
    try:
        if isinstance(published, (int, float)):
            published_iso = datetime.fromtimestamp(published, UTC).isoformat()
        elif published:
            parsed = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
            published_iso = parsed.astimezone(UTC).isoformat()
    except (ValueError, TypeError, OSError):
        published_iso = ""

    canonical = content.get("canonicalUrl")
    if isinstance(canonical, dict):
        url = canonical.get("url", "")
    else:
        url = item.get("link") or item.get("url") or ""
    publisher_obj = content.get("provider") or item.get("publisher") or {}
    publisher = publisher_obj.get("displayName") if isinstance(publisher_obj, dict) else str(publisher_obj)
    return {"title": title, "published_at": published_iso, "publisher": str(publisher or ""), "url": str(url or "")}


def fetch_news(ticker: str) -> tuple[list[dict[str, Any]], str]:
    try:
        raw = yf.Ticker(ticker).news or []
        cutoff = datetime.now(UTC) - timedelta(days=settings.news_days)
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            parsed = _parse_news_item(entry)
            if not parsed or parsed["title"] in seen:
                continue
            if parsed["published_at"]:
                try:
                    published = datetime.fromisoformat(parsed["published_at"].replace("Z", "+00:00"))
                    if published < cutoff:
                        continue
                except ValueError:
                    pass
            seen.add(parsed["title"])
            items.append(parsed)
            if len(items) >= settings.news_limit:
                break
        return items, "取得済み" if items else "直近ニュースなし"
    except Exception as exc:
        logger.warning("ニュース取得失敗 %s: %s", ticker, exc)
        return [], f"取得失敗: {type(exc).__name__}"
