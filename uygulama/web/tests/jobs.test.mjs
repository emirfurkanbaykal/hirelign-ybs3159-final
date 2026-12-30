import test from "node:test";
import assert from "node:assert/strict";
import { matchBand, searchBody, cardOf, withMarks, tabItems, blankFilters, compatInfo, needsExtension, siteName, siteSearches, jobsPage, MAX_RESULTS } from "../js/jobs.js";

const listing = (n, extra = {}) => ({ title: `Dev ${n}`, company: `Firma ${n}`, url: `https://jobs.example.com/${n}`, snippet: "text", place: "İstanbul", score: 80, color_code: "GREEN", top_gaps: [], link_status: "ok", ...extra });

test("the traffic light becomes a match band", () => {
  assert.equal(matchBand({ color_code: "GREEN" }), "good");
  assert.equal(matchBand({ color_code: "YELLOW" }), "fair");
  assert.equal(matchBand({ color_code: "RED" }), "weak");
  assert.equal(matchBand({ color_code: null }), null);
});

test("the search body carries the filters and falls back to safe values", () => {
  const f = { ...blankFilters(), focus: "  data analyst ", location: "", work_mode: "remote", level: "new_grad", days: "7" };
  assert.deepEqual(searchBody({ c: 1 }, f, "tr"), { cv: { c: 1 }, location: null, focus: "data analyst", limit: 15, language: "tr", work_mode: "remote", level: "new_grad", posted_within_days: 7 });
  const bad = searchBody({}, { ...blankFilters(), work_mode: "moon", level: "boss", days: 5 }, "en");
  assert.equal(bad.work_mode, "any"); assert.equal(bad.level, "any"); assert.equal(bad.posted_within_days, 30);
});

test("only the card of a listing is kept, never its text", () => {
  const card = cardOf(listing(1), "liked");
  assert.deepEqual(Object.keys(card).sort(), ["color_code", "company", "place", "score", "status", "title", "url"]);
  assert.equal(card.status, "liked");
});

test("marks are shown on the results and hidden postings disappear", () => {
  const saved = { jobs: [{ url: "https://jobs.example.com/1/", status: "liked" }, { url: "https://jobs.example.com/2", status: "hidden" }, { url: "https://jobs.example.com/3", status: "applied", applied_at: "2026-12-01T10:00:00Z" }] };
  const items = withMarks([listing(1), listing(2), listing(3), listing(4)], saved);
  assert.deepEqual(items.map((i) => [i.url.slice(-1), i.status]), [["1", "liked"], ["3", "applied"], ["4", null]]);
  assert.equal(withMarks(null, null).length, 0);
});

test("the tabs list liked and applied postings apart", () => {
  const saved = { jobs: [{ url: "https://a.example.com/1", status: "applied" }, { url: "https://a.example.com/2", status: "liked" }, { url: "https://a.example.com/3", status: "hidden" }] };
  assert.equal(tabItems(saved, "liked").length, 1);
  assert.equal(tabItems(saved, "applied")[0].url, "https://a.example.com/1");
  assert.deepEqual(tabItems(null, "liked"), []);
});

test("the date filter goes back three months at most", () => {
  const f = { ...blankFilters(), days: 90 };
  assert.equal(searchBody({ c: 1 }, f, "tr").posted_within_days, 90);
  assert.equal(searchBody({ c: 1 }, { ...f, days: 180 }, "tr").posted_within_days, 30);
});

// --- the discovery list: a label, never a number ---
const found = (n, extra = {}) => ({ ...listing(n), score: null, color_code: null, score_available: true, manual_extension_required: false, source: "web_search", compatibility_label: "Orta Uyumlu", compatibility_level: "medium", ...extra });

test("the search asks for at most fifteen listings", () => {
  assert.equal(MAX_RESULTS, 15);
  assert.equal(searchBody({}, blankFilters(), "tr").limit, 15);
});

test("a label becomes a badge; the English page words it by level", () => {
  assert.deepEqual(compatInfo(found(1), "tr"), { level: "medium", fallback: false, text: "Orta Uyumlu" });
  assert.equal(compatInfo(found(1, { compatibility_label: "Çok Uyumlu", compatibility_level: "high" }), "en").text, "High match");
  assert.equal(compatInfo(found(1, { compatibility_label: "Az Uyumlu", compatibility_level: "low" }), "tr").text, "Az Uyumlu");
});

test("a result with no label is shown as Düşük İlgi, never as not scored", () => {
  const none = compatInfo(found(1, { compatibility_label: null, compatibility_level: null }), "tr");
  assert.deepEqual(none, { level: "low", fallback: true, text: "Düşük İlgi" });
  assert.equal(compatInfo(found(1, { compatibility_label: "Düşük İlgi", compatibility_level: "low" }), "en").text, "Low interest");
});

test("an unread posting and saved cards get no badge", () => {
  const unread = found(2, { compatibility_label: null, score_available: false, manual_extension_required: true });
  assert.equal(needsExtension(unread), true);
  assert.equal(compatInfo(unread, "tr"), null);
  assert.equal(compatInfo({ title: "Saved", url: "https://a.example.com/1", score: null }, "tr"), null);
});

// A tiny element factory: enough to read the text of the cards.
const h = (tag, props, ...kids) => ({ tag, props: props || {}, kids: kids.flat(Infinity).filter((k) => k !== null && k !== undefined) });
const textOf = (node) => (typeof node === "string" ? node : (node.kids || []).map(textOf).join(" "));
const ctxOf = (listings) => ({ h, lang: "tr", page: { tab: "found", filters: blankFilters() }, results: { listings, keywords: [], dropped: 0 }, saved: null, canSave: false, hasCv: true, busy: false, searching: false, notices: [], setTab() {}, back() {}, search() {}, analyse() {}, mark() {}, unmark() {}, day: (d) => d });

test("the cards show the label, an unread posting shows only İlana Git and the extension note", () => {
  const unread = found(2, { compatibility_label: null, score_available: false, manual_extension_required: true, snippet: null });
  const out = jobsPage(ctxOf([found(1), unread]));
  const all = out.map(textOf).join(" | ");
  assert.match(all, /Orta Uyumlu/);
  assert.match(all, /İlana Git/);
  assert.match(all, /Detaylı analiz için eklentiyi kullan/);
  assert.doesNotMatch(all, /Puanlan/);
  assert.doesNotMatch(all, /\d+%/);
  const cards = out.filter((n) => n.props && n.props.class === "job-card");
  assert.equal(cards.length, 2);
  assert.doesNotMatch(textOf(cards[1]), /Uyumlu|İlgi|Analiz et/);  // no badge, no analyse button
});

test("a card names its site, and the same search opens on the sites themselves", () => {
  assert.equal(siteName("https://tr.linkedin.com/jobs/view/1"), "LinkedIn");
  assert.equal(siteName("https://www.kariyer.net/is-ilani/x-1"), "Kariyer.net");
  assert.equal(siteName("https://notlinkedin.com/1"), "notlinkedin.com");
  assert.equal(siteName("bozuk"), null);
  const urls = Object.fromEntries(siteSearches("İş Analisti", "İstanbul"));
  assert.equal(urls["Kariyer.net"], "https://www.kariyer.net/is-ilanlari/istanbul-is+analisti");
  assert.equal(new URL(urls.LinkedIn).searchParams.get("keywords"), "İş Analisti");
  assert.deepEqual(siteSearches("", "İstanbul"), []);
});
