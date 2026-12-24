"""Top Class Actions: the open-settlements RSS feed, which carries each facts box."""
import xml.etree.ElementTree as ET

from .. import facts
from ..dom import blocks, joined, labelled, parse, with_headings
from . import Result

NAME = "topclassactions"
FEED = "https://topclassactions.com/category/lawsuit-settlements/open-lawsuit-settlements/feed/"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
LABELS = {
    "who's eligible": "who", "potential award": "award", "proof of purchase": "proof", "claim form": "form",
    "claim form deadline": "deadline", "case name": "case", "final hearing": None, "settlement website": "website",
    "claims administrator": None, "class counsel": None, "defense counsel": None, "exclusion deadline": None,
}


def scan(fetcher, memory, today):
    text = fetcher.get(FEED)
    if text is None:
        return Result()
    try:
        records, seen = parse_feed(text)
    except ET.ParseError:
        fetcher.forget(FEED)
        raise
    return Result(records=records, seen=seen)


def parse_feed(xml):
    items = ET.fromstring(xml.encode("utf-8")).findall("./channel/item")
    records = [r for r in map(parse_item, items) if r]
    return records, len(items)


def parse_item(item):
    title = (item.findtext("title") or "").strip()
    page = facts.clean_url(item.findtext("link"))
    box = facts_box(item)
    form = _link(box.get("form"))
    website = _link(box.get("website"))
    deadline = facts.parse_date(joined(box.get("deadline")))
    if not page or not (form or website) or not (form or deadline):
        return None  # a lawsuit, investigation or news post: nothing to claim yet
    who, award, case = (joined(box.get(k)) for k in ("who", "award", "case"))
    kind, sentence = facts.who(who, title)
    return {
        "source": NAME, "source_url": page, "name": facts.short_name(title), "company": facts.company(title, case),
        "kind": kind, "who_qualifies": sentence, "class_period": facts.class_period(who),
        "states": facts.states(who), "payout": facts.payout(award), "payout_max": facts.money(award),
        "deadline": deadline or facts.UNKNOWN, "proof_required": facts.proof(joined(box.get("proof")), award),
        "notice_id_required": facts.notice_id(f"{who} {joined(box.get('form'))} {joined(box.get('proof'))}"),
        "claim_url": form or website, "official_site": website,
    }


def facts_box(item):
    root = parse(item.findtext(CONTENT) or "")
    return labelled(blocks(root), with_headings(root, "h6", LABELS))


def _link(value):
    for _, links in value or []:
        for _, href in links:
            url = facts.clean_url(href)
            if url and facts.site(url) != "topclassactions.com":
                return url
    return None
