import assert from "node:assert/strict";
import test from "node:test";
import { commonName, datesClash, leakMatch, match, nameMatch, toConfirm } from "../site/match.js";

const s = (extra) => ({ name: "$1.99M Mixbook discounts settlement", company: "Mixbook", kind: "buyers", states: ["CA", "OR"],
  class_period: { start: "2022-06-01", end: "2026-03-01" }, proof_required: "no", notice_id_required: "unknown", deadline: "2026-12-28",
  claim_url: "https://a.com", official_site: "https://a.com", ...extra });
const p = (extra) => ({ states: [], companies: [], breaches: [], ...extra });
const used = (name, from = "", to = "") => ({ name, from, to });

test("names", () => {
  assert.equal(nameMatch("mixbook", s()), "full");
  assert.equal(nameMatch("Mix Book", s()), "full");
  assert.equal(nameMatch("Mixbook photo albums", s()), "part");
  assert.equal(nameMatch("book", s()), "");
  assert.equal(nameMatch("settlement", s()), "");
  assert.equal(nameMatch("health", s({ name: "Covenant Health data breach settlement", company: "Covenant Health" })), "");
  assert.equal(nameMatch("Kia", s({ name: "Hyundai and Kia airbag settlement", company: "Hyundai and Kia airbag" })), "full");
  assert.equal(nameMatch("Bank of America", s({ name: "Bank of the West settlement", company: "Bank of the West" })), "");
});

test("names made of common words, and common names", () => {
  const boa = s({ name: "Bank of America $4.28M Unpaid Vacation Time Settlement", company: "Bank of America NA" });
  assert.equal(nameMatch("Bank of America", boa), "full");
  assert.equal(nameMatch("bank", boa), "");
  assert.equal(commonName(boa), "Bank of America NA");
  assert.equal(commonName(s({ name: "Glenn Beck Cruise $1M settlement", company: "Mercury One" })), "Glenn Beck Cruise");
  assert.equal(commonName(s({ name: "PragerU $2.5 Million Video Privacy settlement", company: "unknown" })), "PragerU Video Privacy");
  assert.equal(commonName(s({ name: "High 5 Casino Virtual Coin Purchase settlement", company: "PTT" })), "High 5 Casino Virtual Coin Purchase");
});

test("a car maker alone is maybe, the model makes it likely", () => {
  const car = s({ name: "$1.43M Hyundai Sonata Plug-In Hybrid battery warranty settlement", company: "Hyundai Motor America", kind: "vehicle", states: "unknown", class_period: "unknown" });
  assert.equal(match(car, p({ companies: [used("Hyundai")] })).level, "maybe");
  assert.equal(match(car, p({ companies: [used("Hyundai Sonata")] })).level, "likely");
});

test("likely when company, state and dates fit", () => {
  const m = match(s(), p({ states: ["CA"], companies: [used("Mixbook", "2023", "2024")] }));
  assert.equal(m.level, "likely");
  assert.equal(m.why.length, 2);
  assert.deepEqual(m.doubts, []);
});

test("other state or other dates drop to maybe with a reason", () => {
  assert.equal(match(s(), p({ states: ["IL"], companies: [used("Mixbook")] })).level, "maybe");
  const m = match(s(), p({ companies: [used("Mixbook", "2010", "2012")] }));
  assert.equal(m.level, "maybe");
  assert.match(m.doubts[0], /outside the period/);
});

test("a breach needs a notice to be likely", () => {
  const b = s({ kind: "breach", states: ["US"], class_period: "unknown" });
  assert.equal(match(b, p({ companies: [used("Mixbook")] })).level, "maybe");
  assert.equal(match(b, p({ breaches: [{ name: "Mixbook" }] })).level, "likely");
});

test("a breach found by email is only ever maybe", () => {
  const b = s({ kind: "breach", states: ["US"], class_period: { start: "2023-05-01", end: "2023-06-01" } });
  const m = match(b, p({ breaches: [{ name: "MixBook", year: 2023, via: "email" }] }));
  assert.equal(m.level, "maybe");
  assert.match(m.doubts[0], /same breach/);
});

test("a breach at a similarly named company does not match", () => {
  const h = s({ name: "Heritage Holdings Data Breach settlement", company: "Heritage Holdings", kind: "breach" });
  assert.ok(!leakMatch({ name: "HeritageFoundation", domain: "heritage.org" }, h));
  assert.ok(leakMatch({ name: "HeritageHoldings" }, h));
});

test("breach list names are cleaned up", () => {
  const d = s({ name: "DoorDash data breach settlement", company: "DoorDash" });
  assert.ok(leakMatch({ name: "Doordash-2026" }, d));
  assert.ok(leakMatch({ name: "DD-Leak", domain: "doordash.com" }, d));
  assert.ok(!leakMatch({ name: "Adobe", domain: "adobe.com" }, d));
});

test("not knowing the first year never counts against anyone", () => {
  assert.equal(datesClash(used("x", "", "2024"), { start: "2018-01-01", end: "2020-01-01" }), false);
});

test("workers and investors are never likely for a customer", () => {
  assert.equal(match(s({ kind: "investors", states: ["US"] }), p({ companies: [used("Mixbook")] })).level, "maybe");
});

test("a state alone is maybe, and nationwide alone is nothing", () => {
  assert.equal(match(s(), p({ states: ["OR"] })).level, "maybe");
  assert.equal(match(s({ states: ["US"] }), p({ states: ["OR"] })).level, "none");
  assert.equal(match(s(), p()).level, "none");
});

test("rough dates get a year of slack", () => {
  const period = { start: "2022-06-01", end: "2023-01-01" };
  assert.equal(datesClash(used("x", "2020", "2021"), period), false);
  assert.equal(datesClash(used("x", "2018", "2020"), period), true);
  assert.equal(datesClash(used("x", "2018", ""), period), false);
  assert.equal(datesClash(used("x", "2018"), "unknown"), false);
});

test("unknown facts become things to confirm", () => {
  const checks = toConfirm(s({ states: "unknown", class_period: "unknown", proof_required: "unknown", deadline: "unknown" }));
  assert.equal(checks.length, 4);
});
