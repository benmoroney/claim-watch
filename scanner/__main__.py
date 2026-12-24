"""Run every source, then write settlements.json, status.json and the stored records."""
import argparse
import hashlib
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import alerts, merge
from .facts import UNKNOWN
from .fetch import Fetcher, load, save
from .sources import all_sources

FORGET_AFTER_DAYS = 60  # settlements with no known deadline that no source repeats


def run(sources, fetcher, records, cache, now):
    """Update `records` (source url -> record) and `cache` in place. Returns per-source health."""
    # Claims usually close at midnight Pacific, so a deadline day stays open until then.
    today = datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles")).date().isoformat()
    health = cache.setdefault("health", {})
    for name in set(health) - {s.NAME for s in sources}:
        del health[name]  # a source that was switched off
    for source in sources:
        state = health.setdefault(source.NAME, {"failures": 0, "zero": 0, "last_success": None})
        memory = cache.setdefault("memory", {}).setdefault(source.NAME, {})
        try:
            result = source.scan(fetcher, memory, today)
        except Exception as error:  # one source must never stop the others
            state["failures"] += 1
            state["error"] = f"{type(error).__name__}: {error}"[:300]
            continue
        state.update(failures=0, error=None, problems=len(result.problems),
                     last_success=datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"))
        if result.seen is not None:
            state["seen"] = result.seen
            state["zero"] = state["zero"] + 1 if result.seen == 0 else 0
        for url in result.closed:
            records.pop(url, None)
        for record in result.records:
            old = records.get(record["source_url"], {})
            records[record["source_url"]] = {**record, "first_seen": old.get("first_seen", today), "last_verified": today}
    cutoff = (date.fromisoformat(today) - timedelta(days=FORGET_AFTER_DAYS)).isoformat()
    for url, record in list(records.items()):
        if (record["deadline"] != UNKNOWN and record["deadline"] < today) or (
                record["deadline"] == UNKNOWN and record["last_verified"] < cutoff):
            del records[url]
    return today, health


def reread_after_parser_change(cache):
    """New parsing code must see full pages again, not "304 unchanged". Hourly limits still apply."""
    here = Path(__file__).parent
    files = [here / "facts.py", here / "dom.py", *sorted((here / "sources").glob("*.py"))]
    version = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:12]
    if cache.get("parser") == version:
        return
    for entry in cache.setdefault("http", {}).values():
        entry.pop("etag", None)
        entry.pop("modified", None)
    for memory in cache.setdefault("memory", {}).values():
        for page in memory.get("pages", {}).values():
            page["read"] = 0
    cache["parser"] = version


def alerts_needed(health):
    """Three failures in a row, or a source that lists nothing."""
    return {name: h.get("error") or "returned zero results" for name, h in health.items()
            if h["failures"] >= 3 or h["zero"] >= 1}


def notify(data, cache, settlements, health, needed, today, now):
    """A failed push must not fail the scan; it is retried on the next run."""
    if os.environ.get("NTFY_TOPIC"):
        state = load(f"{data}/alerts.json", {})
        caught_up = all(m.get("caught_up", True) for m in cache.get("memory", {}).values())
        try:
            alerts.settlement_alerts(settlements, state, today, now, os.environ["NTFY_TOPIC"], os.environ.get("SITE_URL", ""), caught_up)
        except OSError as error:
            print(f"Alert not sent: {error}")
        save(f"{data}/alerts.json", state)
    if os.environ.get("NTFY_OPS_TOPIC"):
        try:
            alerts.source_alerts(health, needed, os.environ["NTFY_OPS_TOPIC"])
        except OSError as error:
            print(f"Source alert not sent: {type(error).__name__}")


def main():
    options = argparse.ArgumentParser(prog="python -m scanner")
    options.add_argument("--data", default="data")
    options.add_argument("--cache", default=".cache/scanner.json")
    options.add_argument("--save-pages", help="also write raw pages here, for making fixtures")
    options.add_argument("--only", action="append", help="run one source by name")
    args = options.parse_args()
    now = time.time()
    cache = load(args.cache, {})
    records = load(f"{args.data}/records.json", {})
    reread_after_parser_change(cache)
    sources = [s for s in all_sources() if not args.only or s.NAME in args.only]
    fetcher = Fetcher(cache.setdefault("http", {}), save_pages=args.save_pages)
    today, health = run(sources, fetcher, records, cache, now)
    settlements = merge.build(list(records.values()), today)
    save(args.cache, cache)
    save(f"{args.data}/records.json", records)
    save(f"{args.data}/settlements.json", settlements)
    good = [h["last_success"] for h in health.values() if h["last_success"]]
    save(".cache/status.json", {"last_success": max(good) if good else None, "count": len(settlements),
                                 "ntfy_topic": os.environ.get("NTFY_TOPIC", ""), "sources": health})
    for name, h in health.items():
        print(f"{name:16} seen={h.get('seen')} failures={h['failures']} page_problems={h.get('problems', 0)} {h.get('error') or 'ok'}")
    print(f"{len(settlements)} open settlements")
    needed = alerts_needed(health)
    for name, reason in needed.items():
        print(f"ALERT {name}: {reason}")
    notify(args.data, cache, settlements, health, needed, today, now)
    save(args.cache, cache)
    # Always exit 0: the Actions cache, which holds the failure counts, is saved only when the job succeeds.


if __name__ == "__main__":
    main()
