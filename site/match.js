// Matching rules. No DOM and no network, so they can be tested with node.

const NOISE = new Set(["the", "and", "of", "inc", "llc", "corp", "co", "company", "settlement", "class", "action",
  "data", "breach", "privacy", "lawsuit", "usa", "us", "america", "american", "services", "group", "health", "medical",
  "bank", "insurance", "financial", "credit", "union", "university", "holdings", "system", "systems", "center"]);

export const STATES = { AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado",
  CT: "Connecticut", DE: "Delaware", DC: "Washington, D.C.", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho",
  IL: "Illinois", IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine",
  MD: "Maryland", MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri",
  MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico",
  NY: "New York", NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon",
  PA: "Pennsylvania", RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas",
  UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming" };

const words = (text) => (text || "").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f'.\u2019]/g, "")
  .replace(/&/g, " and ").split(/[^a-z0-9]+/).filter(Boolean);

/** "full" when everything typed is in the settlement, "part" when only the company's own name is, else "". */
export function nameMatch(typed, settlement) {
  const mine = words(typed);
  const theirs = words(`${settlement.name} ${settlement.company}`);
  if (!mine.some((w) => !NOISE.has(w) && w.length > 1)) {
    // Every word is common, as in "Bank of America", so only the exact phrase counts.
    return mine.length > 1 && [settlement.name, settlement.company].some((t) => ` ${words(t).join(" ")} `.includes(` ${mine.join(" ")} `)) ? "full" : "";
  }
  const has = new Set(theirs);
  if (mine.every((w) => has.has(w) || w === "the" || w === "and" || w === "of")) return "full";
  const joined = mine.join("");
  if (joined.length >= 5) {
    for (let i = 0; i < theirs.length; i++) {
      for (let j = i + 1, run = theirs[i]; run.length <= joined.length; run += theirs[j++] ?? "\n") {
        if (run === joined) return "full";
      }
    }
  }
  const company = words(settlement.company).filter((w) => !NOISE.has(w));
  const typedSet = new Set(mine);
  return company.length && company[0].length > 2 && company.every((w) => typedSet.has(w)) ? "part" : "";
}

/** The name people know. Court papers often name a parent company or a person instead. */
export function commonName(s) {
  const title = s.name.replace(/\$[\d.,]+\s?(?:[MBK]\b|million|billion)?/gi, " ").replace(/\s+/g, " ").replace(/\s*settlements?\s*$/i, "").trim();
  if (!known(s.company)) return title;
  const inTitle = new Set(words(s.name));
  return words(s.company).some((w) => !["the", "and", "of", "inc", "llc"].includes(w) && inTitle.has(w)) && s.company.length < 45 ? s.company : title;
}

export function list(items) {
  return items.length < 3 ? items.join(" or ") : `${items.slice(0, -1).join(", ")} or ${items.at(-1)}`;
}

const year = (iso) => Number(iso.slice(0, 4));
const known = (v) => v && v !== "unknown";

const LEGAL = new Set(["the", "inc", "llc", "lp", "ltd", "corp", "corporation", "co", "company", "na", "pllc", "pc"]);
const squeeze = (text) => words(text).filter((w) => !LEGAL.has(w)).join("");

/**
 * The whole company name must match, so the Heritage Foundation breach never points to Heritage Holdings.
 * Breach lists run names together and add years, as in "Doordash-2026".
 */
export function leakMatch(leak, settlement) {
  const names = [leak.name.replace(/[-_ ]?(?:19|20)\d\d$/, ""), (leak.domain || "").replace(/^www\./, "").split(".")[0]].map(squeeze);
  const theirs = [settlement.company, commonName(settlement)].map((n) => squeeze(n.replace(/\b(?:data (?:breach|incident)|privacy)\b.*$/i, "")));
  return names.some((n) => n.length > 3 && theirs.includes(n));
}

/** True when the person typed more than the maker, such as "Hyundai Sonata". */
function namesModel(typed, settlement) {
  const title = new Set(words(settlement.name));
  return words(typed).filter((w) => !NOISE.has(w) && w !== "motor" && title.has(w)).length > 1;
}

/** Dates are approximate, so a year either side still counts as overlapping. */
export function datesClash(entry, period) {
  if (!known(period) || (!entry.from && !entry.to)) return false;
  const from = entry.from ? Number(entry.from) : -Infinity, to = Number(entry.to || new Date().getFullYear());
  return to + 1 < year(period.start) || from - 1 > year(period.end);
}

/** { level: "likely" | "maybe" | "none", why: [], doubts: [] } */
export function match(settlement, profile) {
  const why = [], doubts = [];
  const breach = settlement.kind === "breach";
  let level = "none";
  const raise = (to) => { if (level !== "likely") level = to; };

  const notice = profile.breaches.find((b) => b.via !== "email" && nameMatch(b.name, settlement));
  const leak = notice ? null : profile.breaches.find((b) => b.via === "email" && leakMatch(b, settlement));
  const used = profile.companies.filter((c) => nameMatch(c.name, settlement));
  if (notice) {
    why.push(`You got a breach notice from ${notice.name}.`);
    if (breach && nameMatch(notice.name, settlement) === "full") raise("likely");
    else { raise("maybe"); if (!breach) doubts.push("This settlement is not described as a data breach."); }
  }
  if (leak) {
    why.push(`Your email was in the ${leak.name} breach${leak.year ? ` of ${leak.year}` : ""}.`);
    // A breach list cannot show that it is the same breach, so this alone is never a likely match.
    raise("maybe");
    doubts.push(breach ? "Check that it is about the same breach. People it covers were usually sent a notice." : "This settlement is not described as a data breach.");
  }
  if (used.length) {
    const inTime = used.find((c) => !datesClash(c, settlement.class_period));
    const entry = inTime || used[0];
    why.push(`You used ${entry.name}.`);
    if (!inTime) {
      raise("maybe");
      doubts.push(`Your dates for ${entry.name} look outside the period it covers.`);
    } else if (breach && !notice && !leak) {
      raise("maybe");
      doubts.push("It covers people whose data was exposed. They were usually sent a notice.");
    } else if (settlement.kind === "vehicle" && !namesModel(entry.name, settlement)) {
      raise("maybe");
      doubts.push("It covers certain models only. Check that yours is one of them.");
    } else if (nameMatch(entry.name, settlement) === "full" && !["employees", "investors"].includes(settlement.kind)) {
      raise("likely");
    } else {
      raise("maybe");
      if (settlement.kind === "employees") doubts.push("It covers workers or applicants.");
      if (settlement.kind === "investors") doubts.push("It covers investors, not customers.");
    }
  }

  if (known(settlement.states) && settlement.states[0] !== "US" && profile.states.length) {
    const shared = settlement.states.filter((s) => profile.states.includes(s));
    if (shared.length) {
      why.push(`It covers ${list(shared.map((s) => STATES[s]))}, where you have lived.`);
      if (level === "none") {
        level = "maybe";
        doubts.push("Nothing you listed names this company.");
      }
    } else if (level !== "none") {
      level = "maybe";
      doubts.push(`It covers ${list(settlement.states.map((s) => STATES[s]))}, which you did not list.`);
    }
  }
  return { level, why, doubts };
}

const host = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } };

/** Plain checks the person should make before filing. */
export function toConfirm(s) {
  const out = [];
  if (!known(s.class_period)) out.push("The dates it covers. Our sources did not give them clearly.");
  if (!known(s.states)) out.push("Which states it covers. Our sources did not say.");
  if (s.proof_required === "yes") out.push("That you have the receipts or records it asks for.");
  if (s.proof_required === "varies") out.push("Which payment you can claim. Some need records and some do not.");
  if (!known(s.proof_required)) out.push("Whether you need proof. Our sources did not say.");
  if (s.notice_id_required === "yes") out.push("That you have the ID or PIN from your mailed or emailed notice.");
  if (s.notice_id_required === "varies") out.push("Whether your way of filing needs an ID from a notice. Online forms often do.");
  if (!known(s.deadline)) out.push("The deadline. Our sources did not give one.");
  if (s.deadline_disagreement) out.push(`The deadline. Sources disagree: ${s.deadline_disagreement.join(" and ")}. The earlier one is shown.`);
  if (s.claim_on_other_domain && !s.url_disagreement) {
    out.push(`The web address. The form is on ${host(s.claim_url)}, while the settlement site is ${host(s.official_site)}.`);
  }
  return out;
}
