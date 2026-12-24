"""Combine records from every source into one list of settlements."""
import hashlib
import re
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from .facts import UNKNOWN, host, site

ORDER = {"ftc": 0, "topclassactions": 1, "claimdepot": 2}  # who wins when both state a value
FIELDS = ("name", "company", "kind", "who_qualifies", "class_period", "states", "payout", "payout_max",
          "deadline", "proof_required", "notice_id_required")
VAGUE = ("varies", "varies.", "tbd", "see official notice")
NOISE = r"\b(?:class action|settlement|lawsuit|refunds?|data|breach|incident|litigation|the|and|inc|llc|corp|co)\b|\$[\d.,]+\s*(?:million|billion|[mbk]\b)?|[^a-z0-9 ]"


def _keys(record):
    keys = set()
    for url in (record["claim_url"], record.get("official_site")):
        if not url or url == UNKNOWN:
            continue
        path = re.sub(r"^\w+://(?:www\.)?", "", url.lower()).split("?")[0].rstrip("/")
        if "/" in path:
            keys.add(path)
    official = record.get("official_site")
    if official and urlsplit(official).path in ("", "/"):
        keys.add(host(official))  # a bare domain belongs to one settlement; admin.com/case-name does not
    return keys


def _tokens(record):
    return " ".join(sorted(set(re.sub(NOISE, " ", record["name"].lower()).split())))


def _similar(a, b):
    left, right = _tokens(a), _tokens(b)
    return bool(left and right) and SequenceMatcher(None, left, right).ratio() >= 0.88


def _same_case(a, b):
    """The same defendant and a shared word in the title, for sources that name one case differently."""
    if UNKNOWN in (a["company"], b["company"]) or a["company"].lower() != b["company"].lower():
        return False
    return bool(set(_tokens(a).split()) & set(_tokens(b).split()))


def _same_deadline(a, b):
    return a["deadline"] == b["deadline"] and a["deadline"] != UNKNOWN


def group(records):
    groups = []
    for record in sorted(records, key=lambda r: (ORDER.get(r["source"], 9), r["source_url"])):
        keys = _keys(record)
        hits = [g for g in groups if g["keys"] & keys]
        if not hits:
            hits = [g for g in groups if any(r["source"] != record["source"] and _same_deadline(r, record)
                                             and (_similar(r, record) or _same_case(r, record)) for r in g["records"])][:1]
        target = hits[0] if hits else {"keys": set(), "records": []}
        if not hits:
            groups.append(target)
        for extra in hits[1:]:
            target["keys"] |= extra["keys"]
            target["records"] += extra["records"]
            groups.remove(extra)
        target["keys"] |= keys
        target["records"].append(record)
    return [g["records"] for g in groups]


def combine(records):
    records = sorted(records, key=lambda r: ORDER.get(r["source"], 9))
    out = {}
    for name in FIELDS:
        known = [r[name] for r in records if r.get(name) not in (UNKNOWN, None, "")]
        if name == "payout":
            known.sort(key=lambda v: v.lower() in VAGUE)  # stable: a figure beats "Varies"
        out[name] = known[0] if known else (None if name == "payout_max" else UNKNOWN)
        if name == "deadline" and len(set(known)) > 1:
            out[name] = min(known)  # the earlier date is the safe one
            out["deadline_disagreement"] = sorted(set(known))
        if name in ("proof_required", "notice_id_required") and len(set(known)) > 1:
            out[name] = "varies"
    with_url = [r for r in records if r["claim_url"] != UNKNOWN]
    out["claim_url"] = with_url[0]["claim_url"] if with_url else UNKNOWN
    out["official_site"] = next((r["official_site"] for r in records if r.get("official_site")), None) or UNKNOWN
    out["claim_urls"] = {r["source"]: r["claim_url"] for r in with_url}
    domains = [{site(u) for u in (r["claim_url"], r.get("official_site")) if u} for r in with_url]
    out["url_disagreement"] = any(not (a & b) for i, a in enumerate(domains) for b in domains[i + 1:])
    out["claim_on_other_domain"] = (out["official_site"] != UNKNOWN and out["claim_url"] != UNKNOWN
                                    and site(out["official_site"]) != site(out["claim_url"]))
    out["source_urls"] = sorted({r["source_url"] for r in records})
    out["first_seen"] = min(r["first_seen"] for r in records)
    out["last_verified"] = max(r["last_verified"] for r in records)
    # The oldest source page names the settlement, so its id survives later merges.
    anchor = min(records, key=lambda r: (r["first_seen"], r["source_url"]))["source_url"]
    out["id"] = hashlib.sha256(anchor.encode()).hexdigest()[:12]
    return out


def build(stored, today):
    """Open settlements only, soonest deadline first, unknown deadlines last."""
    live = [combine(g) for g in group([r for r in stored if r["deadline"] == UNKNOWN or r["deadline"] >= today])]
    return sorted(live, key=lambda s: (s["deadline"] == UNKNOWN, s["deadline"], s["name"].lower()))
