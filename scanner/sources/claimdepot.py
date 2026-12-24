"""ClaimDepot: page 1 of the list each hour, later pages and details a few at a time."""
import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from .. import facts
from ..dom import blocks, joined, labelled, parse, with_headings
from ..fetch import Blocked, FetchError
from . import Result

NAME = "claimdepot"
LIST = "https://www.claimdepot.com/settlements"
LIST_PAGES_PER_RUN = 3
LIST_PAGES_FIRST_PASS = 8  # until the whole list has been read once
DETAILS_PER_RUN = 60
DAY = 86400
OPEN = "open for claims"
LABELS = {
    "status": "status", "deadline": "deadline", "claim deadline": "deadline", "payout": "award", "award": "award",
    "estimated payout per person": "award", "is proof required?": "proof", "proof required": "proof",
    "settlement website": "website", "class period": "period", "case title": "case", "case name": "case",
    "settlement administrator": None, "settlement amount": None, "category": None, "case number": None,
    "court": None, "jurisdiction": None, "fairness hearing": None, "final approval hearing": None,
    "class counsel": None, "case status": None, "days remaining to file claim": None, "exclusion deadline": None,
    "who can file a claim?": "who", "how much are settlement payments?": None, "payout options": None,
    "how to claim a settlement payout": "how", "settlement fund breakdown": None, "important dates": None,
    "is proof or documentation required to submit a claim?": "proof_text", "sources": None, "settlement summary": None,
}


def scan(fetcher, memory, today):
    queue = memory.setdefault("pages", {})  # detail url -> {status, deadline, read}
    result = Result()
    first = fetcher.get(LIST)
    if first is not None:
        cards, following = parse_list(first, LIST)
        result.seen = len(cards)
        _note(queue, cards)
        memory.setdefault("next", following)
        memory["second"] = following
    for _ in range(LIST_PAGES_PER_RUN if memory.get("walked") else LIST_PAGES_FIRST_PASS):
        url = memory.get("next") or memory.get("second")
        if not url or not fetcher.due(url):
            break
        text = fetcher.get(url)
        if text is None:
            break
        cards, memory["next"] = parse_list(text, url)
        _note(queue, cards)
        if not memory["next"]:
            memory["walked"] = True  # reached the last page of the list

    waiting = _due(queue, fetcher, today)
    memory["caught_up"] = bool(memory.get("walked")) and len(waiting) <= DETAILS_PER_RUN
    for url in waiting[:DETAILS_PER_RUN]:
        try:
            text = fetcher.get(url)
        except Blocked:
            raise
        except FetchError as error:
            result.problems.append(str(error))
            queue[url]["read"] = fetcher.clock()
            continue
        queue[url]["read"] = fetcher.clock()
        if text is None:
            continue
        status, record = parse_detail(text, url)
        queue[url]["status"] = status
        if record:
            queue[url]["deadline"] = record["deadline"]
            result.records.append(record)
        else:
            result.closed.append(url)
    return result


def _note(queue, cards):
    for card in cards:
        entry = queue.setdefault(card["url"], {"read": 0})
        if entry.get("status") != card["status"]:
            entry["read"] = 0
        entry["status"] = card["status"]
        entry["deadline"] = card["deadline"] or entry.get("deadline")


def _due(queue, fetcher, today):
    """Unread pages first, nearest deadline first. Re-read weekly, or daily near the deadline."""
    due = []
    for url, entry in queue.items():
        deadline = entry.get("deadline") or facts.UNKNOWN
        if entry.get("status") != OPEN or (deadline != facts.UNKNOWN and deadline < today):
            continue
        near = deadline != facts.UNKNOWN and (date.fromisoformat(deadline) - date.fromisoformat(today)).days <= 8
        if fetcher.clock() - entry["read"] >= (DAY if near else 7 * DAY) and fetcher.due(url):
            due.append((entry["read"] > 0, deadline, url))
    return [url for _, _, url in sorted(due)]


def _slug(href, base):
    parts = urlsplit(urljoin(base, href or ""))
    if facts.site(parts.geturl()) == "claimdepot.com" and re.fullmatch(r"/settlements/[\w-]+/?", parts.path):
        return f"https://www.claimdepot.com{parts.path.rstrip('/')}"
    return None


def parse_list(html, base):
    """(cards, next page url). A card is the largest element holding one settlement's links."""
    root = parse(html)
    links = [(a, _slug(a.attrs.get("href"), base)) for a in root.find_all("a")]
    inside = {}
    for a, slug in links:
        node = a
        while slug and node is not None:
            inside.setdefault(id(node), set()).add(slug)
            node = node.parent
    cards = {}
    for a, slug in links:
        if not slug or slug in cards:
            continue
        node = a
        while node.parent is not None and len(inside[id(node.parent)]) == 1:
            node = node.parent
        text = node.text()
        status = OPEN if OPEN in text.lower() else "closed" if re.search(r"\bclosed\b", text, re.I) else "other"
        cards[slug] = {"url": slug, "status": status, "deadline": facts.parse_date(text)}
    following = None
    for a in root.find_all("a"):
        href = a.attrs.get("href", "")
        if re.search(r"[?&]\w+_page=\d+", href) and (a.text().strip().lower().startswith("next")
                                                     or "next" in a.attrs.get("class", "").lower()):
            following = urljoin(base, href)
    return list(cards.values()), following


def parse_detail(html, url):
    """(status, record or None). Only pages marked open for claims give a record."""
    root = parse(html)
    titles = [n.text() for n in root.find_all("h1")]
    title = titles[0] if titles else ""
    lines, box = facts_box(root)
    status = joined((box.get("status") or [])[:1]).lower()
    if not status:
        raise FetchError(f"No status label on {url}; the page layout may have changed")
    if OPEN not in status:
        return status, None
    first = lambda key: joined((box.get(key) or [])[:1])
    who, award = joined(box.get("who")), first("award")
    website = _external(box.get("website"))
    form = _claim_link(lines) or website
    kind, sentence = facts.who(who, title)
    period = facts.class_period(joined(box.get("period")))
    if period == facts.UNKNOWN:
        period = facts.class_period(who)
    return OPEN, {
        "source": NAME, "source_url": url, "name": facts.short_name(title),
        "company": facts.company(title, first("case")), "kind": kind, "who_qualifies": sentence,
        "class_period": period, "states": facts.states(who), "payout": facts.payout(award),
        "payout_max": facts.money(award), "deadline": facts.parse_date(first("deadline")) or facts.UNKNOWN,
        "proof_required": _proof(first("proof"), joined(box.get("proof_text")), award),
        "notice_id_required": facts.notice_id(f"{who} {joined(box.get('proof_text'))} {joined(box.get('how'))}"),
        "claim_url": form or facts.UNKNOWN, "official_site": website,
    }


def facts_box(root):
    lines = [line for line in blocks(root) if "AudioNative" not in line[0]]
    labels = with_headings(root, "h2", LABELS)
    for text in with_headings(root, "h3", {}):
        if re.search(r"\b(?:proof|documentation|claim information)\b", text):
            labels[text] = "proof_text"
    for text in labels:
        if labels[text] is None and re.search(r"\b(?:proof|documentation|claim information)\b", text):
            labels[text] = "proof_text"
        elif labels[text] is None and re.match(r"who (?:can|is|are|qualif|may)", text):
            labels[text] = "who"
        elif labels[text] is None and re.match(r"how (?:to|do|can)\b.*\b(?:claim|file)", text):
            labels[text] = "how"
    return lines, labelled(lines, labels)


def _proof(tag, text, award):
    """The short tag can say "No Proof" while a payment tier needs receipts, so both are read."""
    answers = {a for a in (facts.proof(tag, award), facts.proof(text, award)) if a != facts.UNKNOWN}
    return facts.UNKNOWN if not answers else answers.pop() if len(answers) == 1 else "varies"


def _external(value):
    for text, links in value or []:
        for candidate in [href for _, href in links] + [text]:
            url = facts.clean_url(candidate)
            if url and facts.site(url) != "claimdepot.com":
                return url
    return None


def _claim_link(lines):
    for wanted in (r"^file on the official settlement site$", r"^file a claim\b|^file (?:your )?claim online|^submit a claim\b", r"^claim form$"):
        for _, links in lines:
            for text, href in links:
                url = facts.clean_url(href)
                if url and re.search(wanted, text, re.I) and facts.site(url) != "claimdepot.com" and not url.lower().endswith(".pdf"):
                    return url
    return None
