"""Turn page text into short facts. Anything not stated stays "unknown"."""
import re
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

UNKNOWN = "unknown"
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
DATE = rf"(?:{_MON}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}/\d{{1,2}}/\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"

STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Washington, D.C.": "DC",
    "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN",
    "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO",
    "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ",
    "New Mexico": "NM", "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH",
    "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA",
    "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}
_STATE = "(?:" + "|".join(re.escape(s) for s in sorted(STATES, key=len, reverse=True)) + r")(?!\s+(?:City|County|University))"
_STATE_LIST = rf"(?:the\s+)?(?:states?\s+of\s+)?{_STATE}(?:(?:,\s*(?:and|or)?|\s+(?:and|or|and/or))\s*(?:the\s+)?{_STATE})*"


def parse_date(text):
    """First full date in text as YYYY-MM-DD, else None."""
    match = re.search(DATE, text or "", re.I)
    if not match:
        return None
    raw = match.group(0)
    try:
        if "/" in raw:
            m, d, y = map(int, raw.split("/"))
        elif raw[0].isdigit():
            y, m, d = map(int, raw.split("-"))
        else:
            mon, d, y = re.match(r"([A-Za-z]+)\.?\s+(\d+),?\s+(\d+)", raw).groups()
            m, d, y = MONTHS[mon[:3].lower()], int(d), int(y)
        return date(y, m, d).isoformat()
    except (ValueError, KeyError):
        return None


def class_period(text):
    match = re.search(rf"({DATE})\s*(?:,\s*)?(?:to|and|through|until|-|\u2013|\u2014)\s*(?:and including\s+)?({DATE})", text or "", re.I)
    if match:
        start, end = parse_date(match.group(1)), parse_date(match.group(2))
        if start and end and start <= end <= date.today().isoformat():  # a future end is a filing window, not a class period
            return {"start": start, "end": end}
    return UNKNOWN


def states(text):
    """["US"] when stated as nationwide, a list of codes, or "unknown"."""
    text = text or ""
    if re.search(r"\b(nationwide|(?:in|of|within|throughout) the (?:United States|U\.?S\.?)|U\.?S\.? (?:residents|consumers|citizens)|United States residents)", text, re.I):
        return ["US"]
    found = set()
    patterns = (rf"\b(?:in|from|within|residents? of|citizens? of|residing in)\s+({_STATE_LIST})",
                rf"\b({_STATE_LIST})\s+(?:residents|citizens|consumers|employees|customers|purchasers)\b")
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            found.update(STATES[s] for s in re.findall(_STATE, match.group(1)))
    return sorted(found) or UNKNOWN


def money(text):
    """Largest dollar amount as a number, or None."""
    best = None
    for num, unit in re.findall(r"\$\s?([\d,]+(?:\.\d+)?)\s*(million|billion|[MBK]\b)?", text or "", re.I):
        try:
            value = float(num.replace(",", ""))
        except ValueError:
            continue
        value *= {"m": 1e6, "b": 1e9, "k": 1e3}.get(unit[:1].lower(), 1)
        best = value if best is None else max(best, value)
    return best


def payout(text):
    """A short phrase. Long prose is reduced to the figures it states."""
    text = (text or "").strip()
    if not text:
        return UNKNOWN
    if len(text) <= 110:
        return text
    top = money(text)
    parts = []
    if top is not None:
        parts.append(("Up to " if re.search(r"up to", text, re.I) else "Varies, figures up to ") + f"${top:,.2f}".replace(".00", ""))
    if re.search(r"pro[- ]rata", text, re.I):
        parts.append("pro rata cash")
    if re.search(r"reimburse", text, re.I):
        parts.append("reimbursement of eligible costs" if parts else "Reimbursement of eligible costs")
    if re.search(r"credit monitoring|identity (?:theft )?protection", text, re.I):
        parts.append("credit monitoring")
    return ", ".join(parts) or "See official notice"


_NEEDS = r"receipt|invoice|statement|documentation|documents?\b|documented|records?\b|proof of (?:purchase|loss|ownership)|provide proof|proof (?:is )?required|with proof|\byes\b"
_NONE = (r"no proof|not required|not necessary|without (?:proof|documentation|(?:a )?receipts?)|no (?:receipts?|documentation)|\bnone\b|^no\b|"
         r"\b(?:do|does|did|will) not (?:need|have|be required)|\b(?:don't|doesn't|won't) (?:need|have)|\bneed not\b")
_NOT_PAPERWORK = r"\bid\b|(?<!vehicle )identification number|\bverify\b|\bpin\b|postcard|\bemail\b|serves? as"


_SCOPED = (r"^(?:for|to (?:claim|submit|receive)|those|individuals|class members who (?:wish|want|submit|claim))\b.*?"
           r"\b(?:documented|out-of-pocket|ordinary|extraordinary|reimbursement)\b.*\b(?:must|need|should|required)\b")


def proof(value, award=""):
    """yes / no / varies / unknown, judged clause by clause.

    "N/A" is ambiguous, so it stays unknown. A clause that only asks for a
    notice number is not a request for paperwork.
    """
    value, award = value or "", award or ""
    if re.search(r"\bvaries depending\b", value, re.I):
        return "varies"
    none = needs = scoped = False
    for clause in re.split(r"[.;:]\s+|,?\s+\b(?:but|however|unless|although|while)\b", value, flags=re.I):
        clause = re.sub(r"\b(?:if|who|unless)\b.*", " ", clause, flags=re.I) or clause  # "if you do not have a receipt" waives nothing
        if re.search(_NONE, clause, re.I):
            none = True
        elif re.search(_NEEDS, clause, re.I) and not re.search(_NOT_PAPERWORK, clause, re.I):
            needs = True
            scoped |= bool(re.search(_SCOPED, clause.strip(), re.I))
    if (none and needs) or scoped:
        return "varies"
    if none:
        return "varies" if re.search(r"documented|with (?:proof|receipts?)", award, re.I) else "no"
    if needs:
        other = re.search(r"pro[- ]rata|alternative|without (?:proof|documentation|receipts?)|undocumented|cash payment|or an? (?:estimated )?\$\d", award, re.I)
        documented = re.search(r"documented|out-of-pocket|reimburse", award, re.I)
        return "varies" if other and documented else "yes"
    return UNKNOWN


_ID = r"(?:notice|unique|claimant?|class member|settlement|log ?in|confirmation)\s*(?:id|identification|number|code|pin)\b|\bPIN\b"


def notice_id(text):
    """yes, varies (online only, or some claimants), or unknown."""
    text = text or ""
    online = always = without = False
    by_mail = re.search(r"\b(?:mail|print|paper)\b", text, re.I)
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not re.search(_ID, sentence, re.I):
            continue
        if re.search(r"without|do(?:es)? not (?:have|need)|don't (?:have|need)|no (?:notice|unique)|if you (?:have|received)", sentence, re.I):
            without = True
        elif len(sentence) < 25 or re.search(r"\b(?:need|must|require[ds]?|enter|using|provide)\b", sentence, re.I):
            if by_mail and re.search(r"\bonline\b", sentence, re.I):
                online = True
            else:
                always = True
    if always and not without:
        return "yes"
    return "varies" if online or always else UNKNOWN


GROUPS = [
    ("breach", r"data (?:breach|incident|security incident)|cyber ?attack|personal information (?:was|may have been)", "People whose information was involved in the data incident"),
    ("texts_calls", r"text messages?|robocalls?|telemarketing|prerecorded", "People who received the calls or texts"),
    ("employees", r"\b(?:employees?|worked|employed|job applicants?|applied for)\b", "Current or former workers or applicants"),
    ("investors", r"\b(?:common stock|securities|shareholders?|stockholders?|shares)\b", "People who held or traded the securities"),
    ("vehicle", r"\b(?:lease[ds]?|owned|owners?)\b.*\b(?:vehicles?|cars?|trucks?)\b", "Owners or lessees of the vehicles"),
    ("buyers", r"\b(?:purchas\w+|bought|buyers?|ordered)\b", "People who bought the product or service"),
    ("account", r"\b(?:account ?holders?|subscrib\w+|members?|charged|paid|customers?)\b", "Customers, account holders or people who were charged"),
    ("visitors", r"\b(?:visited|website|app users?|used)\b", "People who used the site, app or service"),
]


def who(text, title=""):
    """(kind, sentence) in our own words. Source prose is never stored."""
    for kind, pattern, sentence in GROUPS:
        if re.search(pattern, f"{title}. {text or ''}", re.I | re.S):
            return kind, sentence
    return UNKNOWN, UNKNOWN


_TAIL = r"\b(?:inc|llc|l\.l\.c|ltd|corp|corporation|co|company|lp|l\.p|llp|plc|n\.a|et al)\b\.?"


_TOPIC = (r"\b(?:FCRA|TCPA|antitrust|securities|violations?|return policy|false advertising|robocalls?|privacy|tracking|"
          r"defective|automatic renewal|trust|website|personal data|discounts?)\b")


def _trim(name):
    name = re.split(r"\bd/b/a\b", re.split(r"\b[af]/k/a\b", name, flags=re.I)[0], flags=re.I)[-1].strip()
    while True:
        shorter = re.sub(rf"(?:,?\s*{_TAIL}|,?\s*\bP\.?A\b\.?|\s+and)$", "", name.strip(" ,."), flags=re.I).strip(" ,.")
        if shorter == name:
            return re.sub(r"^The (?=[A-Z])", "", name)
        name = shorter


def company(title, case=""):
    match = re.search(r"\bv(?:s)?\.\s+(.+)", case or "")
    if match:
        name = re.split(r",\s*(?:case|no\.)|\bCase No|\(|;", match.group(1), flags=re.I)[0]
        name = _trim(name)
        if name:
            return name
    name = re.sub(r"^\$[\d.,]+\s*(?:million|billion|[MBK])?\s*", "", title or "", flags=re.I)
    name = re.split(r"\s*\$[\d.,]+|\b(?:data (?:breach|incident)|class action|settlement|refunds?)\b", name, flags=re.I)[0].strip(" ,-\u2013")
    name = _trim(re.split(_TOPIC, name, flags=re.I)[0].strip(" ,-\u2013")) or name
    return name or UNKNOWN


def short_name(title):
    title = re.sub(r"\s+class action (?:lawsuit )?settlement\b", " settlement", title or "", flags=re.I)
    return re.sub(r"^No Proof:\s*", "", title, flags=re.I).strip()[:140]


def clean_url(url):
    """Absolute http(s) URL without tracking parameters, else None."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or "." not in (parts.hostname or ""):
        return None
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not re.match(r"utm_|gclid$|fbclid$|mc_", k, re.I)]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(query), ""))


def host(url):
    name = (urlsplit(url or "").hostname or "").lower()
    return name[4:] if name.startswith("www.") else name


def site(url):
    """Rough registrable domain; good enough for US settlement sites."""
    name = host(url)
    if name.endswith((".azurewebsites.net", ".github.io", ".webflow.io")):
        return name
    return ".".join(name.split(".")[-2:])
