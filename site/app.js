import { STATES, commonName, leakMatch, list, match, toConfirm } from "./match.js";

const KEY = "claimwatch.v1";
const LOOKUP = "https://api.xposedornot.com/v1/breach-analytics?email=";
const EMPTY = { states: [], companies: [], breaches: [], filed: {}, hidden: [] };
const MAX_AGE_HOURS = 6;
const $ = (id) => document.getElementById(id);
const known = (v) => v && v !== "unknown";

let settlements = [], status = {}, saveWorks = true, emailResult = null;
let slide = "start", tab = "likely", at = 0;
let me = load();

// Saving

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "{}");
    return Object.fromEntries(Object.entries(EMPTY).map(([k, v]) =>
      [k, saved && saved[k] && typeof saved[k] === "object" && Array.isArray(saved[k]) === Array.isArray(v) ? saved[k] : structuredClone(v)]));
  } catch { return structuredClone(EMPTY); }
}
function save() {
  try { localStorage.setItem(KEY, JSON.stringify(me)); saveWorks = true; } catch { saveWorks = false; }
  $("nosave").hidden = saveWorks;
}
const hasAnswers = () => me.states.length + me.companies.length + me.breaches.length > 0;

// Small helpers

/** Build an element. Text always goes in as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return node;
}
const button = (text, onclick, cls = "") => el("button", { type: "button", class: cls, onclick }, text);
function link(url, text, cls = "") {
  let safe = null;
  try { safe = /^https?:$/.test(new URL(url).protocol) ? url : null; } catch { /* not a link */ }
  return safe ? el("a", { href: safe, target: "_blank", rel: "noopener noreferrer", class: cls }, text) : null;
}
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const pad = (n) => String(n).padStart(2, "0");
const isoToday = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const asDate = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const daysLeft = (iso) => Math.round((asDate(iso) - asDate(isoToday())) / 864e5);
const long = (iso) => asDate(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const short = (iso) => (daysLeft(iso) > 300 ? asDate(iso).toLocaleDateString("en-US", { month: "short", year: "numeric" })
  : asDate(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" }));
const leftText = (iso) => { const n = daysLeft(iso); return n === 0 ? "Today" : n === 1 ? "Tomorrow" : `${n} days left`; };
const usd = (n) => Number(n).toLocaleString("en-US", { style: "currency", currency: "USD" });

// Moving between slides

const ORDER = ["start", "states", "companies", "years", "breaches", "results"];
const STEP = { states: 1, companies: 2, years: 3, breaches: 4 };
const DRAW = { states: () => drawStates(), companies: () => drawCompanies(), years: () => drawYears(), breaches: () => drawBreaches(), results: () => drawResults() };

function go(to, direction = 1) {
  if (to === "years" && !me.companies.length) to = direction > 0 ? "breaches" : "companies";
  slide = to;
  for (const s of document.querySelectorAll(".slide")) s.hidden = s.dataset.slide !== to;
  const step = STEP[to];
  $("progress").hidden = !step;
  $("progress").setAttribute("aria-label", step ? `Question ${step} of 4` : "");
  [...$("progress").children].forEach((dot, i) => dot.classList.toggle("on", i < step));
  $("edit").hidden = to !== "results";
  DRAW[to]?.();
  drawNav();
  const node = document.querySelector(`[data-slide=${to}]`);
  animate(node, direction);
  scrollTo(0, 0);
  node.querySelector("h2").focus({ preventScroll: true });
}

function animate(node, direction) {
  node.classList.remove("from-left", "from-right");
  void node.offsetWidth; // restart the animation
  node.classList.add(direction > 0 ? "from-right" : "from-left");
}

function drawNav() {
  const back = $("back"), next = $("next");
  $("nav").hidden = slide === "start";
  back.disabled = next.disabled = false;
  if (slide !== "results") {
    const picked = { states: me.states.length, companies: me.companies.length, years: 1, breaches: me.breaches.length }[slide];
    back.textContent = "Back";
    next.textContent = slide === "breaches" ? "See matches" : picked ? "Next" : "Skip";
    $("place").textContent = "";
    return;
  }
  const rows = deckRows();
  $("nav").hidden = !rows || !rows.length;
  if (!rows) return;
  back.textContent = "Previous";
  back.disabled = at === 0;
  next.textContent = "Next";
  $("place").textContent = at < rows.length ? `${at + 1} of ${rows.length}` : "";
  next.disabled = at >= rows.length;
}

function step(direction) {
  if (slide === "results") {
    const rows = deckRows();
    if (!rows || !rows.length) return;
    const to = Math.min(Math.max(at + direction, 0), rows.length);
    if (to === at) return;
    at = to;
    drawResults(); drawNav();
    const deck = $("panel").firstElementChild;
    if (deck) animate(deck, direction);
    scrollTo(0, 0);
    return;
  }
  const to = ORDER[ORDER.indexOf(slide) + direction];
  if (to === "results") showMatches(); else go(to, direction);
}

function showMatches() {
  const groups = sorted();
  tab = groups.likely.length || !groups.maybe.length ? "likely" : "maybe";
  at = 0;
  go("results");
}

// Questions

const MAP = { AK: [0, 0], ME: [0, 10], VT: [1, 9], NH: [1, 10], WA: [2, 0], ID: [2, 1], MT: [2, 2], ND: [2, 3], MN: [2, 4], IL: [2, 5],
  WI: [2, 6], MI: [2, 7], NY: [2, 8], RI: [2, 9], MA: [2, 10], OR: [3, 0], NV: [3, 1], WY: [3, 2], SD: [3, 3], IA: [3, 4], IN: [3, 5],
  OH: [3, 6], PA: [3, 7], NJ: [3, 8], CT: [3, 9], CA: [4, 0], UT: [4, 1], CO: [4, 2], NE: [4, 3], MO: [4, 4], KY: [4, 5], WV: [4, 6],
  VA: [4, 7], MD: [4, 8], DE: [4, 9], AZ: [5, 1], NM: [5, 2], KS: [5, 3], AR: [5, 4], TN: [5, 5], NC: [5, 6], SC: [5, 7], DC: [5, 8],
  OK: [6, 3], LA: [6, 4], MS: [6, 5], AL: [6, 6], GA: [6, 7], HI: [7, 0], TX: [7, 3], FL: [7, 8] };

function drawStates() {
  if (!$("map").children.length) {
    for (const [code, [row, col]] of Object.entries(MAP)) {
      const tile = el("button", { type: "button", "aria-label": STATES[code], title: STATES[code], onclick: () => {
        me.states = me.states.includes(code) ? me.states.filter((s) => s !== code) : [...me.states, code];
        save(); drawStates(); drawNav();
      } }, code);
      tile.style.gridArea = `${row + 1} / ${col + 1}`;
      tile.dataset.code = code;
      $("map").append(tile);
    }
  }
  for (const tile of $("map").children) tile.setAttribute("aria-pressed", me.states.includes(tile.dataset.code));
  $("states-said").textContent = me.states.length ? `${me.states.map((s) => STATES[s]).join(", ")}.` : "Tap every state that applies.";
}

const suggested = (breach) => [...new Set(settlements.filter((s) => (s.kind === "breach") === breach && s.kind !== "investors").map(commonName))]
  .sort((a, b) => a.localeCompare(b));

/** Tap list with a search box that can also add a name that is not listed. */
function drawPicks(kind, input, box, add, names, extra) {
  const query = $(input).value.trim();
  const picked = me[kind].filter((x) => x.via !== "email").map((x) => x.name);
  const all = [...picked, ...names.filter((n) => !picked.includes(n))];
  const shown = query ? all.filter((n) => n.toLowerCase().includes(query.toLowerCase())) : all;
  $(add).hidden = !query || all.some((n) => n.toLowerCase() === query.toLowerCase());
  const top = $(box).scrollTop;
  $(box).replaceChildren(...shown.map((name) => el("button", { type: "button", "aria-pressed": String(picked.includes(name)), onclick: () => {
    me[kind] = picked.includes(name) ? me[kind].filter((x) => x.name !== name || x.via === "email") : [...me[kind], { name, ...extra }];
    save(); drawPicks(kind, input, box, add, names, extra); drawNav();
  } }, name)));
  if (!shown.length) $(box).append(el("p", { class: "hint" }, `"${query}" has no open settlement right now. Add it and it will be checked each time you visit.`));
  $(box).scrollTop = top;
}
const drawCompanies = () => drawPicks("companies", "company", "company-list", "company-add", suggested(false), { from: "", to: "" });
function drawBreaches() {
  drawPicks("breaches", "breach", "breach-list", "breach-add", suggested(true), {});
  drawEmailResult();
}
function addTyped(kind, input, extra, redraw) {
  const name = $(input).value.trim();
  if (name && !me[kind].some((x) => x.via !== "email" && x.name.toLowerCase() === name.toLowerCase())) me[kind].push({ name, ...extra });
  $(input).value = "";
  save(); redraw(); drawNav();
}

function drawYears() {
  const now = new Date().getFullYear();
  const years = Array.from({ length: now - 1999 }, (_, i) => String(now - i));
  const select = (c, key, label, blank) => {
    const box = el("select", { onchange: (e) => {
      c[key] = e.target.value;
      if (c.from && c.to && c.from > c.to) [c.from, c.to] = [c.to, c.from];
      save(); drawYears();
    } }, el("option", { value: "" }, blank), years.map((y) => el("option", { value: y }, y)));
    box.value = c[key] || "";
    return el("label", {}, label, box);
  };
  $("years").replaceChildren(...me.companies.map((c) => el("div", { class: "year" }, el("b", {}, c.name),
    select(c, "from", "From", "Not sure"), select(c, "to", "To", "Now or not sure"))));
}

// Email check. The address goes from this browser to XposedOrNot and is never stored here.

async function checkEmail(event) {
  event.preventDefault();
  const email = $("email").value.trim();
  if (!email) return;
  $("email-go").disabled = true;
  emailResult = { state: "busy" };
  drawEmailResult();
  try {
    const response = await fetch(LOOKUP + encodeURIComponent(email), { credentials: "omit", referrerPolicy: "no-referrer", signal: AbortSignal.timeout(20000) });
    if (response.status === 429) throw new Error("limit");
    if (!response.ok && response.status !== 404) throw new Error("down");
    const data = await response.json();
    const found = (data?.ExposedBreaches?.breaches_details || []).filter((b) => typeof b.breach === "string")
      .map((b) => ({ name: b.breach.slice(0, 80), domain: String(b.domain || "").slice(0, 80), year: Number(String(b.xposed_date).slice(0, 4)) || null, via: "email" }));
    me.breaches = [...me.breaches.filter((b) => b.via !== "email" || !found.some((f) => f.name === b.name)), ...found];
    save();
    emailResult = { state: "done", count: found.length };
    $("email").value = "";
  } catch (error) {
    emailResult = { state: error.message === "limit" ? "limit" : "down" };
  }
  $("email-go").disabled = false;
  drawBreaches(); drawNav();
}

function drawEmailResult() {
  const leaks = me.breaches.filter((b) => b.via === "email");
  const box = $("email-result");
  const text = [];
  if (emailResult?.state === "busy") text.push("Checking.");
  else if (emailResult?.state === "limit") text.push("The breach checker has a limit of 25 checks an hour. Try again later, or pick from the list below.");
  else if (emailResult?.state === "down") text.push("The breach checker did not answer. Try again, or pick from the list below.");
  else {
    if (emailResult?.count === 0) text.push("That email is not in any breach it knows about. Small companies are often missing, so check the list below too.");
    if (leaks.length) {
      const hits = settlements.filter((s) => leaks.some((b) => leakMatch(b, s)));
      text.push(`Found in ${plural(leaks.length, "breach", "breaches")}: ${leaks.slice(0, 5).map((b) => b.name).join(", ")}${leaks.length > 5 ? ` and ${leaks.length - 5} more` : ""}.`);
      text.push(hits.length ? `${plural(hits.length, "open settlement")} may be about ${hits.length === 1 ? "one" : "some"} of them.`
        : "None has an open settlement right now. They are saved here and checked each time you visit.");
    }
  }
  box.hidden = !text.length;
  box.replaceChildren(...text.map((t) => el("p", {}, t)), leaks.length ? button("Clear these", () => {
    me.breaches = me.breaches.filter((b) => b.via !== "email"); emailResult = null; save(); drawBreaches(); drawNav();
  }, "quiet") : "");
}

// Results

// A settlement keeps its source pages even if its id changes after a merge.
const filedKey = (s) => Object.keys(me.filed).find((k) => k === s.id || (me.filed[k].source_urls || []).some((u) => s.source_urls.includes(u)));
const isHidden = (s) => me.hidden.some((h) => s.source_urls.includes(h));

function sorted() {
  const today = isoToday();
  const out = { likely: [], maybe: [], all: [], hidden: 0 };
  for (const s of settlements) {
    if ((known(s.deadline) && s.deadline < today) || filedKey(s)) continue;
    const hidden = isHidden(s);
    if (hidden) out.hidden++;
    const row = { s, m: match(s, me), hidden };
    if (!hidden || $("showhidden").checked) out.all.push(row);
    if (!hidden && row.m.level !== "none") out[row.m.level].push(row);
  }
  return out;
}
const wanted = ({ s }) => !$("noproof").checked || s.proof_required === "no";
const deckRows = () => (tab === "likely" || tab === "maybe" ? sorted()[tab].filter(wanted) : null);

function drawResults() {
  const groups = sorted();
  const counts = { likely: groups.likely.length, maybe: groups.maybe.length, all: groups.all.length, filed: Object.keys(me.filed).length };
  for (const t of $("tabs").children) {
    const on = t.dataset.tab === tab;
    t.setAttribute("aria-selected", on);
    t.tabIndex = on ? 0 : -1;
    t.querySelector("span").textContent = counts[t.dataset.tab];
  }
  $("panel").setAttribute("aria-labelledby", `tab-${tab}`);
  $("filters").hidden = tab === "filed" || !counts[tab];
  $("search-wrap").hidden = tab !== "all";
  $("hidden-wrap").hidden = tab !== "all" || !groups.hidden;
  if (tab === "filed") return $("panel").replaceChildren(...drawFiled());
  if (tab === "all") return drawList(groups.all);
  const rows = groups[tab].filter(wanted);
  if (at > rows.length) at = rows.length;
  $("panel").replaceChildren(!rows.length ? nothing(groups) : at === rows.length ? finished(groups, rows.length) : el("div", { class: "deck" }, card(rows[at], true)));
}

function nothing(groups) {
  if (groups[tab].length) return el("div", { class: "empty" }, el("p", {}, "None of these are marked no proof required."), button("Show them all", clearFilters));
  if (!hasAnswers()) return el("div", { class: "empty" }, el("p", {}, "Answer the questions to see settlements that fit you."), button("Start", () => go("states"), "primary"));
  if (tab === "likely") return el("div", { class: "empty" }, el("p", {}, "No likely matches right now."),
    groups.maybe.length ? button(`See ${plural(groups.maybe.length, "maybe")}`, () => setTab("maybe"), "primary") : button("Edit answers", () => go("states", -1), "primary"));
  return el("div", { class: "empty" }, el("p", {}, "No maybes right now."), button("Browse all settlements", () => setTab("all"), "primary"));
}
function finished(groups, count) {
  return el("div", { class: "empty" }, el("p", {}, `That is all ${plural(count, tab === "likely" ? "likely match" : "maybe", tab === "likely" ? "likely matches" : "maybes")}.`),
    tab === "likely" && groups.maybe.length ? button(`See ${plural(groups.maybe.length, "maybe")}`, () => setTab("maybe"), "primary") : button("Browse all settlements", () => setTab("all"), "primary"));
}
function clearFilters() { $("noproof").checked = false; $("search").value = ""; at = 0; drawResults(); drawNav(); }

function drawList(rows) {
  const query = $("search").value.trim().toLowerCase();
  const shown = rows.filter(wanted).filter(({ s }) => !query || `${s.name} ${s.company}`.toLowerCase().includes(query));
  if (!shown.length) return $("panel").replaceChildren(el("div", { class: "empty" },
    el("p", {}, settlements.length ? "Nothing here fits that search." : "The list has not loaded."), settlements.length ? button("Clear search", clearFilters) : ""));
  $("panel").replaceChildren(el("div", { class: "list" }, shown.map((row) => {
    const { s } = row, dated = known(s.deadline);
    const box = el("details", { ontoggle: () => { if (box.open && box.children.length === 1) box.append(el("div", { class: "body" }, card(row, false))); } },
      el("summary", {}, el("span", { class: `d${dated && daysLeft(s.deadline) <= 7 ? " soon" : ""}` }, dated ? short(s.deadline) : "No date"),
        el("span", {}, s.name, el("small", {}, known(s.payout) ? s.payout : "Payout: unknown", s.proof_required === "no" ? ". No proof required" : ""))));
    return box;
  })));
}

function whoLine(s) {
  const parts = [known(s.who_qualifies) ? s.who_qualifies : "Who qualifies was not clear from our sources"];
  if (known(s.states)) parts.push(s.states[0] === "US" ? " in the US" : ` in ${list(s.states.map((x) => STATES[x]))}`);
  if (known(s.class_period)) parts.push(`, ${long(s.class_period.start)} to ${long(s.class_period.end)}`);
  return `${parts.join("")}.`;
}
const PROOF = { no: "No proof required", yes: "Proof required", varies: "Proof depends on the claim", unknown: "Proof: unknown" };
const NOTICE = { yes: ". Notice ID required.", varies: ". Notice ID may be needed." };
const sourceName = (url) => (url.includes("topclassactions.com") ? "Top Class Actions" : url.includes("claimdepot.com") ? "ClaimDepot" : new URL(url).hostname);

function card({ s, m, hidden }, personal) {
  const checks = toConfirm(s), dated = known(s.deadline);
  return el("article", { class: "card" },
    el("div", { class: `due${dated && daysLeft(s.deadline) <= 7 ? " soon" : ""}` }, el("b", {}, dated ? short(s.deadline) : "No date"), el("span", {}, dated ? leftText(s.deadline) : "Deadline unknown")),
    el("h3", {}, s.name),
    el("p", { class: "pay" }, known(s.payout) ? s.payout : "Payout: unknown"),
    el("p", { class: "who" }, whoLine(s)),
    el("p", { class: "facts" }, s.proof_required === "no" ? el("mark", {}, PROOF.no) : PROOF[s.proof_required] || PROOF.unknown, NOTICE[s.notice_id_required] || ""),
    m.why.length ? el("div", { class: "why" }, m.why.map((w) => el("p", {}, w)), m.doubts.map((d) => el("p", { class: "doubt" }, d))) : null,
    s.url_disagreement ? el("div", { class: "bad-url" }, el("p", {}, "Our sources give different claim sites. Check your notice before you use either."),
      Object.values(s.claim_urls).map((url) => el("p", {}, link(url, new URL(url).hostname)))) : null,
    checks.length ? el("details", { class: "checks" }, el("summary", {}, `Confirm ${plural(checks.length, "thing")} first`), el("ul", {}, checks.map((c) => el("li", {}, c)))) : null,
    el("div", { class: "actions" }, s.url_disagreement ? null : link(s.claim_url, "Open official claim", "primary"),
      button("Mark filed", () => openFiled(s)), hidden ? button("Put back", () => unhide(s), "quiet") : button("Not me", () => hide(s), "quiet")),
    el("p", { class: "sources" }, "Full definition: ", s.source_urls.flatMap((u, i) => [i ? " and " : "", link(u, sourceName(u))]), `. Checked ${long(s.last_verified)}.`));
}

function refresh() { drawResults(); drawNav(); }
function hide(s) {
  me.hidden.push(...s.source_urls.filter((u) => !me.hidden.includes(u)));
  save(); refresh();
  if ($("panel").firstElementChild?.className === "deck") animate($("panel").firstElementChild, 1);
  toast(`${commonName(s)} hidden.`, () => unhide(s));
}
function unhide(s) { me.hidden = me.hidden.filter((u) => !s.source_urls.includes(u)); save(); refresh(); }

function setTab(next, focus) {
  tab = next; at = 0;
  refresh();
  if (focus) $(`tab-${next}`).focus();
}

let toastTimer;
function toast(text, undo) {
  const box = $("toast"), b = box.querySelector("button");
  box.querySelector("span").textContent = text;
  b.hidden = !undo;
  b.onclick = () => { box.hidden = true; undo?.(); };
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 6000);
}

// Filed claims keep a small copy of the settlement, because it leaves the list after its deadline.
let filing = null;
function openFiled(s, key = null) {
  const old = key ? me.filed[key] : {};
  filing = { s, key: key || s.id };
  $("filed-name").textContent = s.name;
  $("filed-date").value = old.date || isoToday();
  $("filed-date").max = isoToday();
  $("filed-conf").value = old.confirmation || "";
  $("filed-pay").value = old.payout ?? "";
  $("filed-dialog").showModal();
}
function drawFiled() {
  const rows = Object.entries(me.filed).sort(([, a], [, b]) => b.date.localeCompare(a.date));
  if (!rows.length) return [el("div", { class: "empty" }, el("p", {}, "Claims you mark as filed show up here, with your confirmation number and expected payout."))];
  const total = rows.reduce((sum, [, f]) => sum + (Number(f.payout) || 0), 0);
  return [el("p", { class: "total" }, `${rows.length} filed. Expected payouts add up to ${usd(total)}.`),
    ...rows.map(([key, f]) => el("article", { class: "filed" },
      el("h3", {}, f.name),
      el("p", { class: "pay" }, f.payout ? `Expecting ${usd(f.payout)}` : "No expected payout entered"),
      el("p", { class: "who" }, `Filed ${long(f.date)}. ${f.confirmation ? `Confirmation number ${f.confirmation}.` : "No confirmation number entered."}`),
      el("div", { class: "actions" }, link(f.official_site || f.claim_url, "Open settlement site"), button("Edit", () => openFiled(f, key)),
        button("Remove", () => { delete me.filed[key]; save(); refresh(); toast("Removed from Filed.", () => { me.filed[key] = f; save(); refresh(); }); }, "quiet"))))];
}

// Wiring

function wire() {
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-go]");
    if (b) { if (b.dataset.tab) { tab = b.dataset.tab; at = 0; } go(b.dataset.go); }
  });
  $("back").onclick = () => step(-1);
  $("next").onclick = () => step(1);
  $("edit").onclick = () => go("states", -1);
  $("company").oninput = drawCompanies;
  $("breach").oninput = drawBreaches;
  $("company-form").onsubmit = (e) => { e.preventDefault(); addTyped("companies", "company", { from: "", to: "" }, drawCompanies); };
  $("breach-form").onsubmit = (e) => { e.preventDefault(); addTyped("breaches", "breach", {}, drawBreaches); };
  $("email-form").onsubmit = checkEmail;
  $("tabs").onclick = (e) => { const b = e.target.closest("[data-tab]"); if (b) setTab(b.dataset.tab); };
  $("tabs").onkeydown = (e) => {
    const names = ["likely", "maybe", "all", "filed"], move = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (move) { e.preventDefault(); e.stopPropagation(); setTab(names[(names.indexOf(tab) + move + 4) % 4], true); }
  };
  document.addEventListener("keydown", (e) => {
    const move = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (move && slide === "results" && !e.target.closest("input, select, dialog, [role=tab]")) step(move);
  });
  let startX = null, startY = 0;
  $("panel").addEventListener("touchstart", (e) => { startX = e.touches.length === 1 ? e.touches[0].clientX : null; startY = e.touches[0].clientY; }, { passive: true });
  $("panel").addEventListener("touchend", (e) => {
    if (startX === null || !deckRows()) return;
    const dx = e.changedTouches[0].clientX - startX, dy = e.changedTouches[0].clientY - startY;
    if (Math.abs(dx) > 55 && Math.abs(dx) > 2 * Math.abs(dy)) step(dx < 0 ? 1 : -1);
    startX = null;
  }, { passive: true });
  for (const id of ["noproof", "showhidden"]) $(id).onchange = () => { at = 0; refresh(); };
  $("search").oninput = drawResults;
  $("filed-cancel").onclick = () => $("filed-dialog").close();
  $("filed-form").onsubmit = () => {
    const { s, key } = filing;
    me.filed[key] = { name: s.name, company: s.company, claim_url: s.claim_url, official_site: known(s.official_site) ? s.official_site : "",
      source_urls: s.source_urls, date: $("filed-date").value, confirmation: $("filed-conf").value.trim(), payout: $("filed-pay").value.replace(/,/g, "") };
    save(); refresh(); toast("Saved to Filed.");
  };
  $("export").onclick = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ exported: new Date().toISOString(), ...me }, null, 2)], { type: "application/json" }));
    el("a", { href: url, download: `claim-watch-${isoToday()}.json` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };
  $("delete").onclick = () => $("delete-dialog").showModal();
  $("delete-dialog").onclose = (e) => {
    if (e.target.returnValue !== "delete") return;
    e.target.returnValue = "";
    try { localStorage.removeItem(KEY); } catch { /* nothing was saved */ }
    me = structuredClone(EMPTY); emailResult = null;
    go("start", -1); toast("Your data was deleted.");
  };
}

function showFreshness() {
  const when = status.last_success ? new Date(status.last_success) : null;
  const valid = when && !Number.isNaN(when.getTime());
  const hours = valid ? (Date.now() - when) / 36e5 : Infinity;
  $("fresh").textContent = valid ? `Last scan ${when.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}.` : "Last scan time unknown.";
  $("stale").hidden = hours <= MAX_AGE_HOURS;
  $("stale").textContent = valid ? `The last successful scan was ${Math.floor(hours)} hours ago. New settlements may be missing, so check deadlines on the official sites.`
    : "We cannot tell when this list was last updated. Check deadlines on the official sites.";
}

async function start() {
  wire();
  if (!hasAnswers()) go("start");
  try {
    const get = async (path) => { const r = await fetch(path, { cache: "no-cache" }); if (!r.ok) throw new Error(path); return r.json(); };
    [settlements, status] = await Promise.all([get("data/settlements.json"), get("data/status.json").catch(() => ({}))]);
  } catch {
    $("count").textContent = "The settlement list did not load.";
    $("stale").textContent = "The settlement list did not load. Check your connection and reload the page.";
    $("stale").hidden = false;
    if (hasAnswers()) go("start");
    return;
  }
  const open = settlements.filter((s) => !known(s.deadline) || s.deadline >= isoToday());
  $("count").textContent = `${open.length} are open right now. ${open.filter((s) => known(s.deadline) && daysLeft(s.deadline) <= 7).length} close within a week.`;
  if (/^[\w-]{1,64}$/.test(status.ntfy_topic || "")) {
    $("alerts").append("Get phone alerts for new settlements and deadlines: subscribe to ", link(`https://ntfy.sh/${status.ntfy_topic}`, `ntfy.sh/${status.ntfy_topic}`), ". Alerts are the same for everyone and contain nothing about you.");
    $("alerts").hidden = false;
  }
  showFreshness();
  setInterval(showFreshness, 6e4);
  if (hasAnswers()) showMatches(); else if (slide !== "start") DRAW[slide]?.();
}
start();
