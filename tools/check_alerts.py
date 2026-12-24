"""Send real alerts to a random throwaway ntfy topic, then read them back.

    python3 -m tools.check_alerts
"""
import json
import secrets
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from scanner import alerts
from scanner.fetch import load

topic = "cw-check-" + secrets.token_hex(12)
settlements = load("data/settlements.json", [])
today = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
noon = datetime.fromisoformat(today + "T12:00:00-06:00").timestamp()
known = [u for s in settlements[2:] for u in s["source_urls"]]
state = {"started": True, "seen": known}
alerts.settlement_alerts(settlements, state, today, noon, topic, "https://example.org/", True)
time.sleep(3)
with urllib.request.urlopen(f"{alerts.SERVER}{topic}/json?poll=1", timeout=30) as response:
    got = [json.loads(line) for line in response.read().decode().splitlines()]
for message in got:
    print("GOT", json.dumps({k: message.get(k) for k in ("title", "message", "click")}, ensure_ascii=False))
assert {m["title"] for m in got} >= {"2 new settlements"}, "the new-settlement push did not arrive"
