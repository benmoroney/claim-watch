"""ntfy.sh pushes. Only public settlement facts are ever sent.

State lives in data/alerts.json. Settlements are remembered by source page,
because a settlement's id can change when two sources merge.
"""
import json
import urllib.request
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .facts import UNKNOWN

SERVER = "https://ntfy.sh/"
REMIND_HOUR = 9  # Central time; deadline reminders go out once a day
SHOWN = 8


def post(message):
    request = urllib.request.Request(SERVER, data=json.dumps(message).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def _day(iso):
    return "deadline unknown" if iso == UNKNOWN else date.fromisoformat(iso).strftime("%b %d").replace(" 0", " ")


def _lines(items, dated=True):
    lines = [f"{s['name']}: {s['payout']}" + (f" ({_day(s['deadline'])})" if dated else "") for s in items[:SHOWN]]
    return "\n".join(lines + ([f"and {len(items) - SHOWN} more"] if len(items) > SHOWN else []))


def _message(topic, title, items, site, dated=True):
    click = items[0]["claim_url"] if len(items) == 1 and items[0]["claim_url"] != UNKNOWN and not items[0]["url_disagreement"] else site
    return {"topic": topic, "title": title, "message": _lines(items, dated), **({"click": click} if click else {})}


def settlement_alerts(settlements, state, today, now, topic, site, caught_up, send=post):
    """New settlements every run, reminders once a day. Nothing is marked sent unless it was sent."""
    seen, reminded = state.setdefault("seen", []), state.setdefault("reminded", {"7": [], "1": []})
    fresh = [s for s in settlements if not set(s["source_urls"]) & set(seen)]
    if not state.get("started"):
        # The first full read of the sources is not news. Remember it quietly.
        state["started"] = caught_up
    elif fresh:
        send(_message(topic, "New settlement" if len(fresh) == 1 else f"{len(fresh)} new settlements", fresh, site))
    seen.extend(u for s in fresh for u in s["source_urls"] if u not in seen)
    for s in settlements:  # learn pages that joined a known settlement later
        seen.extend(u for u in s["source_urls"] if u not in seen)

    local = datetime.fromtimestamp(now, ZoneInfo("America/Chicago"))
    if state["started"] and local.hour >= REMIND_HOUR and state.get("last_reminder") != today:
        for key, low, high in (("1", 0, 1), ("7", 2, 7)):
            due = [s for s in settlements if s["deadline"] != UNKNOWN
                   and low <= (date.fromisoformat(s["deadline"]) - date.fromisoformat(today)).days <= high
                   and not set(s["source_urls"]) & set(reminded[key])]
            if due:
                title = "Closing by tomorrow" if key == "1" else "Closing within 7 days"
                send(_message(topic, f"{title}: {len(due)}", due, site))
                reminded[key].extend(u for s in due for u in s["source_urls"])
        state["last_reminder"] = today
    live = {u for s in settlements for u in s["source_urls"]}
    for key in reminded:
        reminded[key] = sorted(u for u in set(reminded[key]) if u in live)
    seen.sort()


def source_alerts(health, needed, topic, send=post):
    """Tell the owner once when a source breaks and once when it recovers."""
    for name, state in health.items():
        if name in needed and not state.get("alerted"):
            send({"topic": topic, "title": f"Claim Watch: {name} is failing", "message": needed[name], "priority": 4})
            state["alerted"] = True
        elif name not in needed and state.get("alerted") and not state["failures"]:
            send({"topic": topic, "title": f"Claim Watch: {name} is working again", "message": "The last scan succeeded."})
            state["alerted"] = False
