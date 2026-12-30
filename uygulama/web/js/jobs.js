// The "Jobs" page (review issue #6): search with filters, then like, hide or mark a posting as applied.
// The search is a discovery list (up to 15 postings): each card has a three-step compatibility label,
// never a number. The exact score comes from the analysis of the posting (step 2) or the extension.
// Every site is shown the same way; the card names the site its link goes to.
// The lists are kept sealed in the account (PUT /api/v1/vault/jobs); only the card is kept, never the
// posting's text. The views here only draw: every server call is passed in by app.js.

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  title: ["Jobs", "İşler"],
  lead: ["Up to 15 postings found with your job titles and skills, with a quick compatibility hint. Your name and contact details are never sent.",
    "İş unvanların ve becerilerinle bulunan, hızlı uyumluluk etiketli en fazla 15 ilan. Adın ve iletişim bilgilerin hiçbir zaman gönderilmez."],
  tabs: { found: ["Recommended", "Önerilenler"], liked: ["Liked", "Beğendiklerim"], applied: ["Applied", "Başvurdum"] },
  focus: ["Role or field", "Pozisyon veya alan"],
  focusEx: ["e.g. data analyst", "ör. veri analisti"],
  location: ["City", "Şehir"],
  mode: ["Work mode", "Çalışma şekli"],
  level: ["Experience", "Deneyim"],
  days: ["Posted", "Yayın tarihi"],
  search: ["Find jobs", "İş bul"],
  searching: ["Searching postings…", "İlanlar aranıyor…"],
  needCv: ["Add your CV first (step 1): postings are matched against it.", "Önce CV'ni ekle (1. adım): ilanlar ona göre eşleştirilir."],
  none: ["No posting matched these filters. Try a wider date or another city.", "Bu filtrelere uyan ilan yok. Tarihi genişlet ya da başka bir şehir dene."],
  start: ["Choose your filters and press \"Find jobs\".", "Filtreleri seç ve \"İş bul\"a bas."],
  emptyLiked: ["Nothing liked yet. Press \"Like\" on a posting to keep it here.", "Henüz beğendiğin ilan yok. Bir ilanda \"Beğen\"e basınca burada durur."],
  emptyApplied: ["No postings marked \"I applied\" yet.", "Henüz \"Başvurdum\" işaretlediğin ilan yok."],
  scoreNote: ["The fit score is not a chance of being hired.", "Uyum skoru işe alınma şansı değildir."],
  band: { good: ["GOOD MATCH", "İYİ EŞLEŞME"], fair: ["FAIR MATCH", "ORTA EŞLEŞME"], weak: ["WEAK MATCH", "ZAYIF EŞLEŞME"] },
  compat: { low: ["Low match", "Az Uyumlu"], medium: ["Medium match", "Orta Uyumlu"], high: ["High match", "Çok Uyumlu"] },
  lowInterest: ["Low interest", "Düşük İlgi"],
  goTo: ["Go to posting", "İlana Git"],
  viaExtension: ["Use the extension for a detailed analysis.", "Detaylı analiz için eklentiyi kullan."],
  prelim: ["A quick hint from the title and the summary of the posting, not a score. Press \"Analyse\" for the exact score.", "İlanın başlığından ve özetinden hızlı bir ipucu; puan değil. Kesin puan için \"Analiz et\"e bas."],
  gaps: ["Missing", "Eksikler"],
  like: ["Like", "Beğen"], liked: ["Liked", "Beğenildi"],
  applied: ["I applied", "Başvurdum"], appliedOn: ["I applied · {d}", "Başvurdum · {d}"],
  hide: ["Hide", "Gizle"], hidden: ["Hidden. It will not come up again.", "Gizlendi. Bir daha gösterilmeyecek."],
  undo: ["Undo", "Geri al"], remove: ["Remove", "Kaldır"],
  open: ["Open posting", "İlana git"], analyse: ["Analyse", "Analiz et"],
  linkUnknown: ["We could not check whether this posting is still open. Look at it before you apply.", "Bu ilanın hâlâ açık olduğu doğrulanamadı. Başvurmadan önce ilana bak."],
  searched: ["Searched for: {k}{p}", "Aranan: {k}{p}"],
  dropped: ["{n} postings were left out (their page could not be opened).", "{n} ilan elendi (sayfası açılamadı)."],
  vaultOff: ["Saving postings is not set up on this server; the search still works.", "Bu sunucuda ilan kaydetme kurulu değil; arama yine çalışır."],
  kept: ["Only the card (title, company, city, score, link) is kept, encrypted, until you remove it.", "Yalnızca kart (unvan, şirket, şehir, puan, bağlantı) şifreli saklanır; sen kaldırana kadar."],
  back: ["Back", "Geri"],
  modes: { any: ["Any", "Hepsi"], remote: ["Remote", "Uzaktan"], hybrid: ["Hybrid", "Hibrit"], onsite: ["On-site", "Ofiste"] },
  levels: { any: ["Any", "Hepsi"], intern: ["Internship", "Staj"], new_grad: ["New graduate", "Yeni mezun"], junior: ["Junior", "Junior"], mid: ["Mid-level", "Orta seviye"], senior: ["Senior", "Kıdemli"] },
  daysOptions: { 1: ["Last 24 hours", "Son 24 saat"], 3: ["Last 3 days", "Son 3 gün"], 7: ["Last week", "Son 1 hafta"], 14: ["Last 2 weeks", "Son 2 hafta"], 30: ["Last month", "Son 1 ay"], 60: ["Last 2 months", "Son 2 ay"], 90: ["Last 3 months", "Son 3 ay"] },
};

export const MODES = ["any", "remote", "hybrid", "onsite"];
export const LEVELS = ["any", "intern", "new_grad", "junior", "mid", "senior"];
export const DAYS = [1, 3, 7, 14, 30, 60, 90];
export const MAX_RESULTS = 15;
export const blankFilters = () => ({ focus: "", location: "", work_mode: "any", level: "any", days: 30 });

// The colour of the score says how good the match is (the same traffic light as the analysis).
// Only for a card saved with a number earlier; the search itself gives no number.
export function matchBand(item) {
  return { GREEN: "good", YELLOW: "fair", RED: "weak" }[item && item.color_code] || null;
}

// A listing whose text was not read: no label, no score; only a link, and the text goes by the extension.
export const needsExtension = (item) => Boolean(item && (item.manual_extension_required === true));

// The site a posting is on ("LinkedIn", "Kariyer.net", or the host name), or null for a broken address.
const SITES = { "linkedin.com": "LinkedIn", "kariyer.net": "Kariyer.net", "indeed.com": "Indeed", "youthall.com": "Youthall", "techcareer.net": "Techcareer" };
export function siteName(url) {
  let host;
  try { host = new URL(url).hostname.toLowerCase().replace(/^www\./, ""); } catch { return null; }
  const known = Object.keys(SITES).find((site) => host === site || host.endsWith(`.${site}`));
  return known ? SITES[known] : host || null;
}

// The same search on the sites themselves (the person's own browser opens it): [name, address].
export function siteSearches(role, city) {
  const what = (role || "").trim(), where = (city || "").trim();
  if (!what) return [];
  const slug = (text) => text.toLocaleLowerCase("tr").replace(/[çğıöşü]/g, (c) => "cgiosu"["çğıöşü".indexOf(c)]).replace(/[^a-z0-9]+/g, "+").replace(/^\+|\+$/g, "");
  const params = (pairs) => new URLSearchParams(pairs.filter(([, v]) => v)).toString();
  return [
    ["LinkedIn", `https://www.linkedin.com/jobs/search/?${params([["keywords", what], ["location", where || "Türkiye"]])}`],
    ["Kariyer.net", `https://www.kariyer.net/is-ilanlari/${[slug(where), slug(what)].filter(Boolean).join("-")}`],
    ["Indeed", `https://tr.indeed.com/jobs?${params([["q", what], ["l", where]])}`],
  ];
}

// The badge of a search result: { level: low | medium | high, fallback, text } or null when there is none
// to show (a listing whose text was not read, or a saved card, which carries no label). A result of the search that
// came without a label is never "not scored": it gets the default "Düşük İlgi".
export function compatInfo(item, lang) {
  if (!item || needsExtension(item)) return null;
  const fromSearch = "compatibility_label" in item || "score_available" in item;
  if (!fromSearch) return null;
  const level = ["low", "medium", "high"].includes(item.compatibility_level) ? item.compatibility_level : "low";
  const fallback = !item.compatibility_label || item.compatibility_label === pick(TEXT.lowInterest, "tr");
  const text = lang === "tr" ? (item.compatibility_label || pick(TEXT.lowInterest, "tr"))
    : fallback ? pick(TEXT.lowInterest, "en") : pick(TEXT.compat[level], "en");
  return { level, fallback, text };
}

// The body of POST /api/v1/jobs/search for these filters.
export function searchBody(cv, filters, language, limit = MAX_RESULTS) {
  const text = (value) => (value || "").trim() || null;
  return {
    cv, location: text(filters.location), focus: text(filters.focus), limit, language,
    work_mode: MODES.includes(filters.work_mode) ? filters.work_mode : "any",
    level: LEVELS.includes(filters.level) ? filters.level : "any",
    posted_within_days: DAYS.includes(Number(filters.days)) ? Number(filters.days) : 30,
  };
}

// What is kept of a listing when it is marked: only the card.
export function cardOf(item, status) {
  return {
    url: item.url, title: item.title, company: item.company || null, place: item.place || null,
    score: typeof item.score === "number" ? item.score : null, color_code: item.color_code || null, status,
  };
}

const plainUrl = (url) => { try { const u = new URL(url); u.hash = ""; return u.href.replace(/\/$/, ""); } catch { return url; } };

// The id of the kept entry with this address, or null: an address never goes in a request line.
export function savedId(saved, url) {
  const job = ((saved && saved.jobs) || []).find((item) => plainUrl(item.url) === plainUrl(url));
  return job ? job.id : null;
}

// The search results with the person's marks on them; hidden postings are left out.
export function withMarks(listings, saved) {
  const marks = new Map(((saved && saved.jobs) || []).map((job) => [plainUrl(job.url), job]));
  return (listings || [])
    .map((item) => { const mark = marks.get(plainUrl(item.url)); return { ...item, status: mark ? mark.status : null, applied_at: mark ? mark.applied_at : null }; })
    .filter((item) => item.status !== "hidden");
}

// The "Liked" and "Applied" tabs. A posting applied to is listed under "Applied" only.
export function tabItems(saved, tab) {
  const jobs = (saved && saved.jobs) || [];
  return jobs.filter((job) => job.status === tab).map((job) => ({ ...job, top_gaps: [], snippet: null, link_status: "ok" }));
}

function select(h, id, label, value, options, onChange) {
  return h("div", {}, h("label", { for: id }, label),
    h("select", { id, onChange: (e) => onChange(e.target.value) }, options.map(([v, l]) => h("option", { value: String(v), selected: String(value) === String(v) }, l))));
}

function filterBar(ctx) {
  const { h, lang, page, busy } = ctx;
  const f = page.filters;
  const text = (id, key, label, placeholder) => h("div", {}, h("label", { for: id }, label),
    h("input", { type: "text", id, value: f[key], maxlength: "100", placeholder, onInput: (e) => { f[key] = e.target.value; },
      onKeydown: (e) => { if (e.key === "Enter" && !busy) ctx.search(); } }));
  return h("div", { class: "filters" },
    text("jp-focus", "focus", pick(TEXT.focus, lang), pick(TEXT.focusEx, lang)),
    text("jp-loc", "location", pick(TEXT.location, lang), null),
    select(h, "jp-mode", pick(TEXT.mode, lang), f.work_mode, MODES.map((m) => [m, pick(TEXT.modes[m], lang)]), (v) => { f.work_mode = v; }),
    select(h, "jp-level", pick(TEXT.level, lang), f.level, LEVELS.map((m) => [m, pick(TEXT.levels[m], lang)]), (v) => { f.level = v; }),
    select(h, "jp-days", pick(TEXT.days, lang), f.days, DAYS.map((d) => [d, pick(TEXT.daysOptions[d], lang)]), (v) => { f.days = Number(v); }),
    h("div", { class: "filters-go" }, h("button", { disabled: busy || !ctx.hasCv, onClick: ctx.search }, pick(TEXT.search, lang))));
}

// True when the card shows a number: then the page must say what the score is not.
const showsScore = (item, lang) => typeof item.score === "number" && !compatInfo(item, lang) && Boolean(matchBand(item));

function badge(h, item, lang) {
  const info = compatInfo(item, lang);
  if (info) {
    const color = info.fallback ? "var(--muted)" : { high: "var(--ok)", medium: "var(--warn)", low: "var(--bad)" }[info.level];
    return h("div", { class: "mini-score" }, h("strong", { class: "compat", "data-level": info.level, style: { color } }, info.text));
  }
  // A card saved earlier with a number keeps its ring; nothing else says "not scored".
  const band = matchBand(item);
  if (typeof item.score === "number" && band) {
    const color = { good: "var(--ok)", fair: "var(--warn)", weak: "var(--bad)" }[band];
    return h("div", { class: "mini-score" }, h("div", { class: "ring sm", style: { "--v": item.score, "--ring": color }, role: "img", "aria-label": `${item.score}/100` }, h("span", {}, `${item.score}%`)),
      h("strong", { style: { color } }, pick(TEXT.band[band], lang)));
  }
  return null;
}

function jobCard(ctx, item) {
  const { h, lang, busy } = ctx;
  const manual = needsExtension(item);
  const score = badge(h, item, lang);
  const mode = item.work_mode ? pick(TEXT.modes[item.work_mode], lang) : null;
  const where = [item.company, item.place, mode && mode.toLocaleLowerCase(lang) !== (item.place || "").toLocaleLowerCase(lang) ? mode : null, item.published].filter(Boolean).join(" · ");
  const marked = (status) => item.status === status;
  const toggle = (status) => (marked(status) ? ctx.unmark(item.url) : ctx.mark(item, status));
  const actions = h("div", { class: "row job-actions" },
    h("a", { class: manual ? "btn small" : "btn ghost small", href: item.url, target: "_blank", rel: "noopener noreferrer" }, pick(manual ? TEXT.goTo : TEXT.open, lang)),
    !manual && item.snippet ? h("button", { class: "ghost small", disabled: busy, onClick: () => ctx.analyse(item) }, pick(TEXT.analyse, lang)) : null,
    h("span", { class: "spacer" }),
    ctx.canSave && item.status !== "applied" ? h("button", { class: `ghost small ${marked("liked") ? "on" : ""}`, "aria-pressed": String(marked("liked")), onClick: () => toggle("liked") }, pick(marked("liked") ? TEXT.liked : TEXT.like, lang)) : null,
    ctx.canSave ? h("button", { class: `ghost small ${marked("applied") ? "on" : ""}`, "aria-pressed": String(marked("applied")), onClick: () => toggle("applied") },
      marked("applied") && item.applied_at ? pick(TEXT.appliedOn, lang).replace("{d}", ctx.day(item.applied_at)) : pick(TEXT.applied, lang)) : null,
    ctx.canSave && ctx.tab === "found" && item.status !== "applied" ? h("button", { class: "ghost small", onClick: () => ctx.mark(item, "hidden") }, pick(TEXT.hide, lang)) : null,
    ctx.canSave && ctx.tab !== "found" ? h("button", { class: "ghost small", onClick: () => ctx.unmark(item.url) }, pick(TEXT.remove, lang)) : null);
  return h("article", { class: "job-card" },
    h("div", { class: "job-main" }, h("h3", {}, item.title), where ? h("p", { class: "muted" }, where) : null,
      (item.top_gaps || []).length ? h("p", { class: "gaps" }, `${pick(TEXT.gaps, lang)}: `, item.top_gaps.slice(0, 3).map((g) => h("span", { class: "chip" }, g))) : null,
      manual ? h("p", { class: "muted" }, pick(TEXT.viaExtension, lang)) : null,
      !manual && item.link_status === "unknown" ? h("p", { class: "muted" }, pick(TEXT.linkUnknown, lang)) : null),
    score, actions);
}

// The results of a search, as cards (the same on the Jobs page and in the quick card of the match step).
function foundResults(ctx) {
  const { h, lang, results, saved } = ctx;
  const card = { ...ctx, tab: "found" };
  if (!results) return [h("p", { class: "muted center" }, pick(TEXT.start, lang))];
  const items = withMarks(results.listings, saved);
  const words = (results.keywords || []).join(", ");
  const place = results.location ? ` · ${results.location}` : "";
  return [
    words ? h("p", { class: "muted" }, pick(TEXT.searched, lang).replace("{k}", words).replace("{p}", place)) : null,
    !items.length ? h("div", { class: "notice" }, pick(TEXT.none, lang)) : null,
    ...items.map((item) => jobCard(card, item)),
    items.some((i) => compatInfo(i, lang)) ? h("p", { class: "muted" }, pick(TEXT.prelim, lang)) : null,
    items.some((i) => showsScore(i, lang)) ? h("p", { class: "muted" }, pick(TEXT.scoreNote, lang)) : null,
    results.dropped ? h("p", { class: "muted" }, pick(TEXT.dropped, lang).replace("{n}", String(results.dropped))) : null,
  ].filter(Boolean);
}

// "Find postings now": the filters, the search button and the results in one block. It needs no alert and
// no saved CV: it searches with the CV on screen, right now (a service apart from the scheduled alert).
export function quickFind(ctx) {
  const { h, lang } = ctx;
  return [
    filterBar(ctx),
    !ctx.hasCv ? h("div", { class: "notice warn" }, pick(TEXT.needCv, lang)) : null,
    ctx.searching ? h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.searching, lang)) : null,
    ...foundResults(ctx),
  ].filter(Boolean);
}

export function jobsPage(ctx) {
  const { h, lang, page, results, saved } = ctx;
  const counts = (saved && saved.counts) || { liked: 0, applied: 0 };
  const tabs = h("div", { class: "tabs", role: "tablist" }, ["found", "liked", "applied"].map((id) =>
    h("button", { role: "tab", class: `tab ${page.tab === id ? "on" : ""}`, "aria-selected": String(page.tab === id), onClick: () => ctx.setTab(id) },
      pick(TEXT.tabs[id], lang), id === "found" ? null : h("span", { class: "count" }, String(counts[id] || 0)))));
  const out = [h("section", { class: "card jobs-page" },
    h("div", { class: "row between" }, h("h2", {}, pick(TEXT.title, lang)), h("button", { class: "ghost small", onClick: ctx.back }, pick(TEXT.back, lang))),
    h("p", { class: "muted" }, pick(TEXT.lead, lang)), ctx.notices, tabs,
    page.tab === "found" ? filterBar(ctx) : null,
    page.tab === "found" && !ctx.hasCv ? h("div", { class: "notice warn" }, pick(TEXT.needCv, lang)) : null,
    ctx.searching ? h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.searching, lang)) : null,
    !ctx.canSave ? h("p", { class: "muted" }, pick(TEXT.vaultOff, lang)) : null)];
  const card = { ...ctx, tab: page.tab };
  if (page.tab === "found") {
    out.push(...foundResults(ctx));
  } else {
    const items = tabItems(saved, page.tab);
    if (!items.length) out.push(h("div", { class: "notice" }, pick(page.tab === "liked" ? TEXT.emptyLiked : TEXT.emptyApplied, lang)));
    out.push(...items.map((item) => jobCard(card, item)));
    if (items.length) out.push(h("p", { class: "muted" }, pick(TEXT.kept, lang)));
    if (items.some((i) => typeof i.score === "number")) out.push(h("p", { class: "muted" }, pick(TEXT.scoreNote, lang)));
  }
  return out;
}

export const hiddenText = (lang) => pick(TEXT.hidden, lang);
export const undoText = (lang) => pick(TEXT.undo, lang);
