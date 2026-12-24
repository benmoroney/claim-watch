import email.message
import json
import unittest
from datetime import datetime
from pathlib import Path

from scanner import alerts, facts, merge
from scanner.__main__ import alerts_needed, reread_after_parser_change, run
from scanner.fetch import Blocked, Fetcher, FetchError
from scanner.sources import Result, claimdepot, ftc, topclassactions

FIX = Path(__file__).parent / "fixtures"
NOW = 1798092000  # 2026-12-24 06:00 UTC, still Dec 23 in Los Angeles


def page(name):
    return (FIX / name).read_text(encoding="utf-8")


class Facts(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(facts.parse_date("due Feb. 16, 2020."), "2020-02-16")
        self.assertEqual(facts.parse_date("02/11/2027"), "2027-02-11")
        self.assertIsNone(facts.parse_date("Spring 2027"))
        self.assertIsNone(facts.parse_date("02/31/2027"))

    def test_filing_window_is_not_a_class_period(self):
        self.assertEqual(facts.class_period("from Sept. 16, 2025 to Feb. 16, 2099"), "unknown")

    def test_states(self):
        self.assertEqual(facts.states("residents of the United States"), ["US"])
        self.assertEqual(facts.states("purchased in California, New York, or Washington"), ["CA", "NY", "WA"])
        self.assertEqual(facts.states("while in the states of California, Oregon or Washington"), ["CA", "OR", "WA"])
        self.assertEqual(facts.states("Illinois residents who"), ["IL"])
        self.assertEqual(facts.states("customers of Washington Trust Bank"), "unknown")
        self.assertEqual(facts.states("shops in Kansas City"), "unknown")

    def test_proof(self):
        self.assertEqual(facts.proof("No proof of purchase required"), "no")
        self.assertEqual(facts.proof("Receipts"), "yes")
        self.assertEqual(facts.proof("Yes"), "yes")
        self.assertEqual(facts.proof("N/A"), "unknown")
        self.assertEqual(facts.proof("No proof for $5; receipts for more"), "varies")
        self.assertEqual(facts.proof("No Proof", "up to $1,000 for documented purchases"), "varies")

    def test_proof_seen_live(self):
        self.assertEqual(facts.proof("Documentation of losses, such as bank statements", "Up to $5,000 for documented losses or a cash payment of $100"), "varies")
        self.assertEqual(facts.proof("The unique identifying number in each notice will serve as your proof of purchase."), "unknown")
        self.assertEqual(facts.proof("Proof of ownership, such as a VIN"), "yes")

    def test_proof_negation(self):
        self.assertEqual(facts.proof("Claimants must attest they made a purchase. They do not need to provide receipts, order confirmations or other documentation."), "no")
        self.assertEqual(facts.proof("All claimants must provide the unique ID from their settlement notice."), "unknown")
        self.assertEqual(facts.proof("Receipts are not required, but larger claims need documentation."), "varies")

    def test_proof_conditions(self):
        self.assertEqual(facts.proof("A receipt or invoice, or a signed affidavit if the claimant does not have a receipt."), "yes")
        self.assertEqual(facts.proof("Proof of ownership, such as vehicle identification number (VIN)"), "yes")
        self.assertEqual(facts.proof("All claimants must provide the unique ID. The administrator will verify all claims against its records."), "unknown")

    def test_proof_for_one_kind_of_claim(self):
        self.assertEqual(facts.proof("To submit a documented losses claim, class members must provide receipts."), "varies")
        self.assertEqual(facts.proof("Claimants must provide documentation of losses, such as receipts."), "yes")

    def test_notice_id(self):
        self.assertEqual(facts.notice_id("Notice ID"), "yes")
        self.assertEqual(facts.notice_id("Class members need the claimant ID from their postcard"), "yes")
        self.assertEqual(facts.notice_id("Mail the paper form or file online. Online claims must include the LoginID and PIN."), "varies")
        self.assertEqual(facts.notice_id("File online or by mail. All class members must provide the class member ID."), "yes")
        self.assertEqual(facts.notice_id("Provide your name and address"), "unknown")

    def test_urls(self):
        self.assertIsNone(facts.clean_url("javascript:alert(1)"))
        self.assertIsNone(facts.clean_url("/relative"))
        self.assertEqual(facts.clean_url("https://A.com/x?utm_source=q&id=1#f"), "https://a.com/x?id=1")

    def test_company(self):
        self.assertEqual(facts.company("x", "Doe, et al. v. Acme Clinic, Inc., Case No. 1"), "Acme Clinic")
        self.assertEqual(facts.company("$5M DISA Global Solutions data breach class action settlement"), "DISA Global Solutions")
        self.assertEqual(facts.company("$100M Equifax FCRA violations class action settlement"), "Equifax")
        self.assertEqual(facts.company("x", "Doe v. Howard and Co., P.A."), "Howard")
        self.assertEqual(facts.company("x", "Stoneham v. Interactive Memories Inc. d/b/a Mixbook, Case No. 1"), "Mixbook")

    def test_money(self):
        self.assertEqual(facts.money("$1.5 million or up to $2,000"), 1500000)
        self.assertEqual(facts.money("$50 by May"), 50)


class Parsers(unittest.TestCase):
    def test_topclassactions(self):
        records, seen = topclassactions.parse_feed(page("tca_feed.xml"))
        self.assertEqual((len(records), seen), (2, 3))
        a, b = records
        self.assertEqual(a["company"], "Acme Clinic")
        self.assertEqual(a["deadline"], "2027-02-11")
        self.assertEqual(a["claim_url"], "https://forms.acmesettlement.com/new?form-version=1&page=1")
        self.assertEqual((a["proof_required"], a["notice_id_required"], a["states"]), ("varies", "yes", ["US"]))
        self.assertNotIn("Prose", json.dumps(records))
        self.assertEqual(b["class_period"], {"start": "2020-01-01", "end": "2024-03-31"})
        self.assertEqual((b["states"], b["proof_required"], b["kind"]), (["CA", "NY", "WA"], "no", "buyers"))

    def test_claimdepot(self):
        cards, following = claimdepot.parse_list(page("claimdepot_list.html"), claimdepot.LIST)
        self.assertEqual([c["status"] for c in cards], ["open for claims", "other", "closed"])
        self.assertEqual(cards[0]["deadline"], "2027-02-11")
        self.assertEqual(following, claimdepot.LIST + "?cc2af744_page=2")
        status, r = claimdepot.parse_detail(page("claimdepot_detail.html"), cards[0]["url"])
        self.assertEqual((r["deadline"], r["proof_required"], r["notice_id_required"]), ("2027-02-11", "varies", "yes"))
        self.assertEqual(r["claim_url"], "https://acmesettlement.com/form/claim")
        self.assertEqual(r["class_period"], {"start": "2023-06-01", "end": "2023-06-09"})
        with self.assertRaises(FetchError):
            claimdepot.parse_detail("<h1>redesigned</h1>", "u")

    def test_ftc(self):
        self.assertEqual(len(ftc.parse_list(page("ftc_list.html"))), 2)
        r = ftc.parse_program(page("ftc_open.html"), "https://www.ftc.gov/enforcement/refunds/gizmo", "Gizmo Settlement", "2026-12-23")
        self.assertEqual((r["deadline"], r["claim_url"]), ("2027-03-17", "https://www.gizmorefund.com/claim"))
        self.assertIsNone(ftc.parse_program(page("ftc_closed.html"), "u", "OldCo", "2025-01-01"))


def record(**extra):
    base = {"source": "topclassactions", "source_url": "https://t/1", "name": "Acme settlement", "company": "Acme",
            "kind": "buyers", "who_qualifies": "x", "class_period": "unknown", "states": "unknown", "payout": "$5",
            "payout_max": 5.0, "deadline": "2027-02-11", "proof_required": "unknown", "notice_id_required": "unknown",
            "claim_url": "https://acme.com/claim", "official_site": "https://acme.com/",
            "first_seen": "2026-12-01", "last_verified": "2026-12-23"}
    return {**base, **extra}


class Merge(unittest.TestCase):
    def test_same_site_merges(self):
        other = record(source="claimdepot", source_url="https://c/1", name="Totally different", proof_required="yes",
                       claim_url="https://acme.com/form/claim", deadline="2027-02-10")
        out = merge.build([record(), other], "2026-12-23")
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["proof_required"], out[0]["deadline"]), ("yes", "2027-02-10"))
        self.assertFalse(out[0]["url_disagreement"])

    def test_name_merge_flags_url_disagreement(self):
        other = record(source="claimdepot", source_url="https://c/1", name="Acme class action settlement",
                       claim_url="https://acme-claims.net/x", official_site="https://acme-claims.net/")
        out = merge.build([record(), other], "2026-12-23")
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["url_disagreement"])

    def test_same_defendant_and_deadline_merges_and_flags_sites(self):
        a = record(name="$8.9M Krave kratom settlement", company="Ashlynn", claim_url="https://krave.com/x", official_site="https://krave.com/")
        b = record(source="claimdepot", source_url="https://c/1", name="Krave & 7-OH Kratom $13.15 Million settlement", company="Ashlynn",
                   claim_url="https://portal.azurewebsites.net/claims", official_site=None)
        out = merge.build([a, b], "2026-12-23")
        self.assertEqual((len(out), out[0]["url_disagreement"]), (1, True))

    def test_similar_names_with_other_deadlines_stay_apart(self):
        other = record(source="claimdepot", source_url="https://c/1", deadline="2027-09-09",
                       claim_url="https://other.com/x", official_site="https://other.com/")
        self.assertEqual(len(merge.build([record(), other], "2026-12-23")), 2)

    def test_shared_admin_host_does_not_merge(self):
        a = record(name="Alpha", claim_url="https://forms.admin.com/a/new", official_site="https://alpha.com/")
        b = record(name="Beta", source_url="https://t/2", claim_url="https://forms.admin.com/b/new", official_site="https://beta.com/")
        self.assertEqual(len(merge.build([a, b], "2026-12-23")), 2)

    def test_admin_site_with_a_path_does_not_merge(self):
        a = record(name="Alpha", claim_url="https://admin.com/alpha", official_site="https://admin.com/alpha")
        b = record(name="Beta", source_url="https://t/2", claim_url="https://admin.com/beta", official_site="https://admin.com/beta")
        self.assertEqual(len(merge.build([a, b], "2026-12-23")), 2)

    def test_expired_hidden(self):
        self.assertEqual(merge.build([record(deadline="2026-12-22")], "2026-12-23"), [])
        self.assertEqual(len(merge.build([record(deadline="2026-12-23")], "2026-12-23")), 1)


class Reply:
    def __init__(self, status=200, body=b"hi", **headers):
        self.status, self.body, self.headers = status, body, email.message.Message()
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = value

    def read(self, _):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class Fetching(unittest.TestCase):
    def fetcher(self, replies, state=None):
        self.now, self.requests = [1e6], []

        def opener(request, timeout):
            self.requests.append(request)
            return replies.pop(0)
        return Fetcher({} if state is None else state, clock=lambda: self.now[0],
                       sleep=lambda s: self.now.__setitem__(0, self.now[0] + s), opener=opener)

    def test_hourly_limit_etag_and_delay(self):
        f = self.fetcher([Reply(404), Reply(ETag="v1"), Reply(304, b"")])
        self.assertEqual(f.get("https://a.com/x"), "hi")
        self.assertGreaterEqual(self.now[0], 1e6 + 5)
        self.assertIsNone(f.get("https://a.com/x"))
        self.assertEqual(len(self.requests), 2)
        self.now[0] += 3601
        self.assertIsNone(f.get("https://a.com/x"))
        self.assertEqual(self.requests[2].get_header("If-none-match"), "v1")
        self.assertIn("ClaimWatchBot", self.requests[0].get_header("User-agent"))

    def test_robots_and_blocks(self):
        f = self.fetcher([Reply(body=b"User-agent: *\nDisallow: /private")])
        with self.assertRaises(Blocked):
            f.get("https://a.com/private/x")
        self.assertEqual(len(self.requests), 1)
        f = self.fetcher([Reply(403)])
        with self.assertRaisesRegex(Blocked, "refused robots.txt"):
            f.get("https://a.com/x")
        f = self.fetcher([Reply(404), Reply(403)])
        with self.assertRaises(Blocked):
            f.get("https://a.com/x")


class Source:
    def __init__(self, name, scan):
        self.NAME, self.scan = name, scan


class Runner(unittest.TestCase):
    def test_failure_is_isolated_and_counted(self):
        def broken(*_):
            raise ValueError("boom")
        good = Source("good", lambda *_: Result(records=[record()], seen=1))
        records, cache = {}, {}
        for _ in range(3):
            _, health = run([Source("bad", broken), good], None, records, cache, NOW)
        self.assertEqual(len(records), 1)
        self.assertEqual(list(alerts_needed(health)), ["bad"])
        self.assertEqual(records["https://t/1"]["first_seen"], "2026-12-23")

    def test_parser_change_drops_validators_but_keeps_hourly_limit(self):
        cache = {"http": {"u": {"at": 5, "etag": "v"}}, "memory": {"s": {"pages": {"p": {"read": 9}}}}}
        reread_after_parser_change(cache)
        self.assertEqual((cache["http"], cache["memory"]["s"]["pages"]["p"]["read"]), ({"u": {"at": 5}}, 0))

    def test_zero_results_alert_and_closed_removed(self):
        records = {"https://t/1": record()}
        _, health = run([Source("s", lambda *_: Result(seen=0, closed=["https://t/1"]))], None, records, {}, NOW)
        self.assertEqual(records, {})
        self.assertIn("s", alerts_needed(health))

    def test_page_inside_hourly_limit_is_not_marked_read(self):
        class Fake:
            clock = staticmethod(lambda: NOW)
            due = staticmethod(lambda url, every=3600: False)
            get = staticmethod(lambda url: None)
        memory = {"pages": {"u": {"read": 0, "status": claimdepot.OPEN}}}
        claimdepot.scan(Fake, memory, "2026-12-23")
        self.assertEqual(memory["pages"]["u"]["read"], 0)

    def test_claimdepot_end_to_end(self):
        class Fake:
            clock = staticmethod(lambda: NOW)
            due = staticmethod(lambda url, every=3600: "_page" not in url)
            get = staticmethod(lambda url: page("claimdepot_list.html" if url == claimdepot.LIST else "claimdepot_detail.html"))
        result = claimdepot.scan(Fake, {}, "2026-12-23")
        self.assertEqual((result.seen, len(result.records)), (3, 1))


class Alerts(unittest.TestCase):
    def setUp(self):
        self.sent, self.state = [], {}

    def go(self, items, day="2026-12-23", hour=15, caught_up=True, send=None):
        now = datetime.fromisoformat(f"{day}T{hour:02}:00:00-06:00").timestamp()
        alerts.settlement_alerts(merge.build(items, day), self.state, day, now, "t", "https://site/", caught_up, send or self.sent.append)

    def test_first_read_is_quiet_then_new_ones_push_once(self):
        far = "2027-06-01"
        self.go([record(deadline=far)], caught_up=False)
        self.go([record(deadline=far), record(source_url="https://t/2", name="Two", claim_url="https://b.com/c", official_site=None, deadline=far)])
        self.assertEqual(self.sent, [])
        three = record(source_url="https://t/3", name="Three", claim_url="https://c.com/c", official_site=None, deadline=far)
        for _ in range(2):
            self.go([record(deadline=far), three])
        self.assertEqual([(m["title"], m["click"]) for m in self.sent], [("New settlement", "https://c.com/c")])

    def test_reminders_at_seven_days_and_one_day_once_each(self):
        item = [record(deadline="2026-12-30")]
        self.go(item, day="2026-12-22")
        self.go(item, hour=7)
        self.assertEqual(self.sent, [])
        for day in ("2026-12-23", "2026-12-23", "2026-12-26", "2026-12-29", "2026-12-30"):
            self.go(item, day=day)
        self.assertEqual([m["title"] for m in self.sent], ["Closing within 7 days: 1", "Closing by tomorrow: 1"])

    def test_failed_push_is_retried(self):
        self.go([record(deadline="2027-06-01")])
        two = [record(deadline="2027-06-01"), record(source_url="https://t/2", name="Two", claim_url="https://b.com/c", official_site=None, deadline="2027-06-01")]

        def fail(_):
            raise OSError("down")
        with self.assertRaises(OSError):
            self.go(two, send=fail)
        self.go(two)
        self.assertEqual(len(self.sent), 1)

    def test_source_alert_once_and_recovery(self):
        health = {"s": {"failures": 3, "zero": 0}}
        for needed in ({"s": "boom"}, {"s": "boom"}):
            alerts.source_alerts(health, needed, "ops", self.sent.append)
        health["s"]["failures"] = 0
        alerts.source_alerts(health, {}, "ops", self.sent.append)
        self.assertEqual(len(self.sent), 2)


if __name__ == "__main__":
    unittest.main()
