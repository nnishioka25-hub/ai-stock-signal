#!/usr/bin/env python3
"""Download the private trade journal using a narrowly scoped GitHub token."""
from __future__ import annotations
import base64, json, os
from pathlib import Path
from urllib.request import Request, urlopen

TOKEN = os.environ.get("TRADE_FEEDBACK_TOKEN", "")
if not TOKEN:
    raise SystemExit("TRADE_FEEDBACK_TOKEN is not configured")
url = "https://api.github.com/repos/nnishioka25-hub/ai-stock-signal-private/contents/trade-journal.json?ref=main"
request = Request(url, headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
with urlopen(request, timeout=30) as response:
    payload = json.loads(response.read().decode("utf-8"))
content = base64.b64decode(payload["content"]).decode("utf-8")
data = json.loads(content)
if not isinstance(data, dict) or not isinstance(data.get("records"), list):
    raise SystemExit("Private trade journal format is invalid")
path = Path("data/private/trade-journal.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(content, encoding="utf-8")
print(f"Loaded private trade journal: {len(data['records'])} records (details suppressed)")
