"""FTC refund programs. Only programs that state a future claim deadline are kept."""
import re
from urllib.parse import urljoin

from .. import facts
from ..dom import blocks, parse
from ..fetch import Blocked, FetchError
from . import Result

NAME = "ftc"
LIST = "https://www.ftc.gov/enforcement/refunds"
PAGES_PER_RUN = 15
WEEK = 7 * 86400
CLOSED = r"no longer accepting|not accepting any new claims|deadline (?:has|to file a claim has) passed|deadline [^.]{0,60}\bwas\b"


def scan(fetcher, memory, today):
    pages = memory.setdefault("pages", {})  # url -> {name, read}
    result = Result()
    text = fetcher.get(LIST)
    if text is not None:
        rows = parse_list(text)
        result.seen = len(rows)
        for url, name in rows:
            pages.setdefault(url, {"read": 0})["name"] = name
    due = sorted((p["read"], u) for u, p in pages.items() if fetcher.clock() - p["read"] >= WEEK and fetcher.due(u))
    for _, url in due[:PAGES_PER_RUN]:
        try:
            text = fetcher.get(url)
        except Blocked:
            raise
        except FetchError as error:
            result.problems.append(str(error))
            text = None
        pages[url]["read"] = fetcher.clock()
        if text is None:
            continue
        record = parse_program(text, url, pages[url]["name"], today)
        if record:
            result.records.append(record)
        else:
            result.closed.append(url)
    return result


def parse_list(html):
    rows = {}
    for row in parse(html).find_all("tr"):
        for a in row.find_all("a"):
            url = facts.clean_url(urljoin(LIST, a.attrs.get("href", "")))
            if url and facts.site(url) == "ftc.gov" and a.text():
                rows.setdefault(url, a.text())
                break
    return list(rows.items())


def parse_program(html, url, name, today):
    root = parse(html)
    main = (root.find_all("main") or [root])[0]
    lines = blocks(main)
    text = " ".join(t for t, _ in lines)
    deadline = _deadline(text)
    if not deadline or deadline < today or re.search(CLOSED, text, re.I):
        return None
    form = None
    for _, links in lines:
        for label, href in links:
            link = facts.clean_url(urljoin(url, href))
            if link and not form and re.search(r"\b(?:file|submit|start)\b.*\bclaim|claim form|apply online", label, re.I):
                form = link
    kind, sentence = facts.who(text, name)
    return {
        "source": NAME, "source_url": url, "name": name, "company": facts.company(name), "kind": kind,
        "who_qualifies": sentence, "class_period": facts.class_period(text), "states": facts.UNKNOWN,
        "payout": facts.UNKNOWN, "payout_max": None, "deadline": deadline, "proof_required": facts.UNKNOWN,
        "notice_id_required": facts.notice_id(text), "claim_url": form or url, "official_site": url,
    }


def _deadline(text):
    patterns = (rf"deadline (?:to|for) (?:file|filing|submit|submitting|apply|applying)[^.]{{0,60}}\bis\s+(?:\w+day,\s+)?({facts.DATE})",
                rf"\b(?:file|submit|apply)\b[^.]{{0,80}}\b(?:by|before)\s+(?:\w+day,\s+)?({facts.DATE})")
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return facts.parse_date(match.group(1))
    return None
