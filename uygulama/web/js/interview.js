// The "Interview practice" page: a hand-written pool of questions by skill (Python, SQL, AWS, ...),
// a typed answer and feedback on it. Answers live in memory only (never in localStorage) and the
// server keeps none of them. The pool is the same for everyone and has nothing to do with the CV;
// the only link is a shortcut from an analysis to the category of a missing skill.
// The views only draw; the calls are passed in by app.js.

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  title: ["Interview practice", "Mülakat çalışma sayfası"],
  lead: ["Pick a skill and practise its interview questions. Open the tips when you are stuck, type your answer and get feedback.",
    "Bir yetkinlik seç, mülakat sorularıyla çalış. Takılırsan ipuçlarını aç, cevabını yaz ve geri bildirim al."],
  private: ["Your answers are not saved anywhere: they are gone when you leave this page.", "Cevapların hiçbir yerde saklanmaz: bu sayfadan çıkınca silinir."],
  loading: ["Loading…", "Yükleniyor…"],
  count: ["{n} questions", "{n} soru"],
  basis: ["Based on", "Dayanak"],
  back: ["Back", "Geri"], allSkills: ["All skills", "Tüm yetkinlikler"],
  level: ["Level", "Seviye"],
  levels: { any: ["All levels", "Tüm seviyeler"], junior: ["Junior", "Başlangıç"], mid: ["Mid", "Orta"], senior: ["Senior", "İleri"] },
  kinds: { concept: ["Concept", "Kavram"], practical: ["Hands-on", "Uygulama"], scenario: ["Scenario", "Senaryo"] },
  ai: ["AI-written", "Yapay zekâ yazdı"],
  aiNote: ["AI-written questions and tips are not checked by a person: verify the facts.", "Yapay zekânın yazdığı soruları ve ipuçlarını bir insan kontrol etmedi: bilgileri doğrula."],
  more: ["Write more questions with AI", "Yapay zekâyla yeni soru yaz"], making: ["Writing questions…", "Sorular yazılıyor…"],
  none: ["There is no question at this level yet.", "Bu seviyede henüz soru yok."],
  showPoints: ["Show what a good answer contains", "İyi bir cevapta olması gerekenleri göster"],
  hidePoints: ["Hide the tips", "İpuçlarını gizle"],
  pointsTitle: ["What a good answer contains", "İyi bir cevapta olması gerekenler"],
  answer: ["Your answer", "Cevabın"],
  placeholder: ["Write as you would say it. Try before you open the tips.", "Söyler gibi yaz. İpuçlarını açmadan önce bir dene."],
  words: ["{n} words", "{n} kelime"],
  wordsHint: ["About 100–250 words is 1–2 minutes spoken.", "100–250 kelime, konuşurken yaklaşık 1–2 dakikadır."],
  feedback: ["Get feedback", "Geri bildirim al"], checking: ["Reading your answer…", "Cevabın okunuyor…"],
  covered: ["Covers {n} of {m} points", "{m} noktadan {n} tanesini kapsıyor"],
  overall: ["Overall: {n}/5", "Genel: {n}/5"],
  strengths: ["What works", "İyi olanlar"], improvements: ["What to change", "Değiştir"],
  outline: ["A better order for the same answer", "Aynı cevap için daha iyi bir sıra"],
  outlineNote: ["Only what you wrote; [brackets] mark what to add from your own experience.", "Yalnızca senin yazdıkların; [köşeli parantez] kendi deneyiminden eklemen gerekenleri gösterir."],
  length: { short: ["Short: add detail.", "Kısa: ayrıntı ekle."], ok: ["Good length.", "Uzunluk iyi."], long: ["Long: keep to the point.", "Uzun: sadeleştir."] },
  next: ["Next question", "Sonraki soru"],
  sponsorNote: ["Paid placement. It does not change your questions, and nothing about you is sent to the sponsor.",
    "Ücretli yerleştirme. Sorularını değiştirmez; sponsora senin hakkında hiçbir bilgi gönderilmez."],
  sponsorOpen: ["Take a look", "İncele"],
  shortcutTitle: ["Practise what you are missing", "Eksik becerilerine göre mülakat çalış"],
  shortcutLead: ["Your analysis shows gaps in these skills. Practise their interview questions:",
    "Analizinde şu becerilerde eksik görünüyor. Mülakat sorularıyla çalış:"],
  shortcutGo: ["{name} interview", "{name} mülakatı"],
};

export const LEVELS = ["any", "junior", "mid", "senior"];
export const blankInterview = () => ({
  cats: null, notice: "", catId: null, pool: null, extra: [], level: "any", current: null, answers: {}, feedback: {}, shown: {},
});

export const wordCount = (text) => (String(text || "").trim() ? String(text).trim().split(/\s+/).length : 0);

// --- from an analysis to a category: a shortcut, no data sent anywhere ---------------------------

// "VERİ Analizi" and "veri analizi" are the same; accents and the Turkish dotless i do not matter.
export const normalize = (text) => ` ${String(text || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/ı/g, "i")
  .replace(/[^\p{L}\p{N}+#]+/gu, " ").trim()} `;

// The category a skill name leads to (or null). Whole words only: "ui" is not in "build".
export function matchCategory(skill, cats) {
  const name = normalize(skill);
  if (!name.trim()) return null;
  for (const cat of cats || []) for (const alias of cat.aliases) if (name.includes(normalize(alias))) return cat.id;
  return null;
}

// The missing skills, groups of options and languages of an analysis (a department is not a skill).
// Mandatory ones first, at most 15.
export function gapSkills(analysis) {
  if (!analysis || !analysis.scoring) return [];
  const bd = analysis.scoring.breakdown;
  let gaps = bd && Array.isArray(bd.gaps) ? bd.gaps.filter((g) => ["skill", "options", "language"].includes(g.type || "skill")) : null;
  if (!gaps || !gaps.length) {
    gaps = [...(analysis.scoring.missing_critical_skills || []).map((r) => ({ requirement: r, kind: "mandatory" })),
      ...(analysis.scoring.improvable_points || []).map((r) => ({ requirement: r, kind: "preferred" }))];
  }
  const sorted = [...gaps].sort((a, b) => (a.kind !== "mandatory") - (b.kind !== "mandatory"));
  const seen = new Set();
  const out = [];
  for (const g of sorted) {
    const name = String(g.requirement || "").trim();
    if (name && !seen.has(name.toLowerCase())) { seen.add(name.toLowerCase()); out.push(name); }
  }
  return out.slice(0, 15);
}

// [{ id, title, skills }] for the categories the gaps lead to, in the order of the gaps, at most 4.
export function shortcuts(analysis, cats) {
  if (!cats || !cats.length) return [];
  const byId = new Map();
  for (const skill of gapSkills(analysis)) {
    const id = matchCategory(skill, cats);
    if (!id) continue;
    if (!byId.has(id)) byId.set(id, { id, title: cats.find((c) => c.id === id).title, skills: [] });
    byId.get(id).skills.push(skill);
  }
  return [...byId.values()].slice(0, 4);
}

export function shortcutCard({ h, lang, items, open }) {
  if (!items.length) return null;
  return h("section", { class: "card shortcut" },
    h("h2", {}, pick(TEXT.shortcutTitle, lang)), h("p", { class: "muted" }, pick(TEXT.shortcutLead, lang)),
    h("div", { class: "row wrap" }, items.map((item) => h("button", { class: "ghost", title: item.skills.join(", "), onClick: () => open(item.id) },
      `${pick(TEXT.shortcutGo, lang).replace("{name}", item.title)} →`))));
}

// --- the bodies of the calls ----------------------------------------------------------------------

export function moreBody(catId, level, shownTexts, language) {
  return {
    category: catId, level: level === "any" ? null : level, count: 3, language,
    exclude: shownTexts.slice(-30).map((t) => String(t).slice(0, 400)),
  };
}

export function feedbackBody(question, answer, language) {
  return {
    question: question.question.slice(0, 400), category: question.category,
    answer: String(answer).trim().slice(0, 3000), language,
    points: (question.points || []).slice(0, 6).map((p) => String(p).slice(0, 300)),
  };
}

// The questions on the screen: the pool first, then what the AI wrote, filtered by level.
export function visibleQuestions(page) {
  const all = [...(page.pool ? page.pool.questions : []), ...page.extra];
  return page.level === "any" ? all : all.filter((q) => q.level === page.level);
}

export const safeSponsor = (sponsor) => (sponsor && /^https:\/\/[^\s]+$/.test(sponsor.url || "") ? sponsor : null);

// --- views -----------------------------------------------------------------------------------------

function sponsorCard(h, lang, sponsor) {
  const s = safeSponsor(sponsor);
  if (!s) return null;
  return h("aside", { class: "sponsor", "aria-label": s.label },
    h("div", { class: "row between" }, h("span", { class: "chip warn" }, s.label),
      h("a", { class: "sponsor-link", href: s.url, target: "_blank", rel: "sponsored noopener noreferrer nofollow" }, `${pick(TEXT.sponsorOpen, lang)} →`)),
    h("p", {}, h("strong", {}, s.title), h("span", { class: "muted" }, ` · ${s.provider}`)),
    s.description ? h("p", { class: "muted small" }, s.description) : null,
    h("p", { class: "muted small" }, pick(TEXT.sponsorNote, lang)));
}

function questionCard(ctx, q) {
  const { h, lang, page } = ctx;
  const open = page.current === q.id;
  const done = Boolean(page.feedback[q.id]);
  const head = h("button", { class: `q-head ${open ? "on" : ""}`, "aria-expanded": String(open), onClick: () => ctx.open(open ? null : q.id) },
    h("span", { class: "chip" }, pick(TEXT.levels[q.level] || TEXT.levels.mid, lang)),
    h("span", { class: "chip" }, pick(TEXT.kinds[q.kind] || TEXT.kinds.concept, lang)),
    q.source === "ai" ? h("span", { class: "chip warn" }, pick(TEXT.ai, lang)) : null,
    done ? h("span", { class: "chip ok" }, "✓") : null,
    h("span", { class: "q-text" }, q.question));
  if (!open) return h("article", { class: "q-card" }, head);
  const text = page.answers[q.id] || "";
  const area = h("textarea", { id: `ans-${q.id}`, rows: 8, maxlength: "3000", placeholder: pick(TEXT.placeholder, lang),
    onInput: (e) => { page.answers[q.id] = e.target.value; const c = document.getElementById(`wc-${q.id}`); if (c) c.textContent = pick(TEXT.words, lang).replace("{n}", String(wordCount(e.target.value))); } }, text);
  const shown = Boolean(page.shown[q.id]);
  return h("article", { class: "q-card open" }, head, h("div", { class: "q-body" },
    h("label", { for: `ans-${q.id}` }, pick(TEXT.answer, lang)), area,
    h("p", { class: "muted small" }, h("span", { id: `wc-${q.id}` }, pick(TEXT.words, lang).replace("{n}", String(wordCount(text)))), " · ", pick(TEXT.wordsHint, lang)),
    h("div", { class: "row" },
      h("button", { class: "ghost", onClick: () => ctx.togglePoints(q.id) }, pick(shown ? TEXT.hidePoints : TEXT.showPoints, lang)),
      h("span", { class: "spacer" }),
      h("button", { disabled: ctx.busy, onClick: () => ctx.check(q) }, pick(TEXT.feedback, lang))),
    shown ? h("div", { class: "points" }, h("h4", {}, pick(TEXT.pointsTitle, lang)), h("ul", {}, q.points.map((p) => h("li", {}, p))),
      q.source === "ai" ? h("p", { class: "muted small" }, pick(TEXT.aiNote, lang)) : null) : null,
    ctx.checking === q.id ? h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.checking, lang)) : null,
    feedbackView(ctx, q)));
}

function feedbackView(ctx, q) {
  const { h, lang, page } = ctx;
  const f = page.feedback[q.id];
  if (!f) return null;
  const out = [h("div", { class: "row between" },
    h("strong", {}, pick(TEXT.overall, lang).replace("{n}", String(f.overall))),
    f.points.length ? h("span", {}, pick(TEXT.covered, lang).replace("{n}", String(f.covered_count)).replace("{m}", String(f.points.length))) : null,
    h("span", { class: "muted" }, pick(TEXT.length[f.length_hint], lang)))];
  if (f.points.length) out.push(h("div", { class: "star-grid" }, f.points.map((p) => h("div", { class: `star-part ${p.covered ? "yes" : "no"}` },
    h("b", {}, `${p.covered ? "✓" : "○"} ${p.point}`), p.note ? h("span", {}, p.note) : null))));
  if (f.strengths.length) out.push(h("h4", {}, pick(TEXT.strengths, lang)), h("ul", {}, f.strengths.map((x) => h("li", {}, x))));
  if (f.improvements.length) out.push(h("h4", {}, pick(TEXT.improvements, lang)), h("ul", {}, f.improvements.map((x) => h("li", {}, x))));
  if (f.outline.length) out.push(h("h4", {}, pick(TEXT.outline, lang)), h("ol", {}, f.outline.map((x) => h("li", {}, x))), h("p", { class: "muted small" }, pick(TEXT.outlineNote, lang)));
  const list = visibleQuestions(page);
  const index = list.findIndex((x) => x.id === q.id);
  if (index >= 0 && index < list.length - 1) out.push(h("p", { class: "row end" }, h("button", { class: "ghost", onClick: () => ctx.open(list[index + 1].id) }, `${pick(TEXT.next, lang)} →`)));
  return h("div", { class: "feedback" }, out);
}

function categoryGrid(ctx) {
  const { h, lang, page } = ctx;
  if (!page.cats) return [h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.loading, lang))];
  return [h("div", { class: "cat-grid" }, page.cats.map((c) => h("button", { class: "cat-card", onClick: () => ctx.openCategory(c.id) },
    h("strong", {}, c.title), h("span", { class: "muted" }, c.description),
    h("span", { class: "chip" }, pick(TEXT.count, lang).replace("{n}", String(c.count))))))];
}

function categoryView(ctx) {
  const { h, lang, page } = ctx;
  if (!page.pool) return [h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.loading, lang))];
  const info = page.pool.category;
  const list = visibleQuestions(page);
  const levelSelect = h("div", {}, h("label", { for: "iv-level" }, pick(TEXT.level, lang)),
    h("select", { id: "iv-level", onChange: (e) => ctx.setLevel(e.target.value) }, LEVELS.map((v) => h("option", { value: v, selected: page.level === v }, pick(TEXT.levels[v], lang)))));
  const out = [h("div", { class: "row between wrap" }, h("div", {}, h("h3", {}, info.title), h("p", { class: "muted" }, info.description),
    h("p", { class: "muted small" }, `${pick(TEXT.basis, lang)}: ${info.basis}`)),
    h("button", { class: "ghost small", onClick: ctx.closeCategory }, pick(TEXT.allSkills, lang))),
  sponsorCard(h, lang, page.pool.sponsor),
  h("div", { class: "filters" }, levelSelect,
    h("div", { class: "filters-go" }, h("button", { class: "ghost", disabled: ctx.busy, onClick: ctx.more }, pick(TEXT.more, lang))))];
  if (ctx.making) out.push(h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.making, lang)));
  if (page.extra.length) out.push(h("p", { class: "muted small" }, pick(TEXT.aiNote, lang)));
  out.push(...(list.length ? list.map((q) => questionCard(ctx, q)) : [h("p", { class: "muted" }, pick(TEXT.none, lang))]));
  return out;
}

export function interviewPage(ctx) {
  const { h, lang, page } = ctx;
  const head = h("section", { class: "card interview" },
    h("div", { class: "row between" }, h("h2", {}, pick(TEXT.title, lang)), h("button", { class: "ghost small", onClick: ctx.back }, pick(TEXT.back, lang))),
    h("p", { class: "muted" }, pick(TEXT.lead, lang)),
    h("div", { class: "notice" }, pick(TEXT.private, lang)),
    page.notice ? h("p", { class: "muted small" }, page.notice) : null,
    ctx.notices,
    ...(page.catId ? categoryView(ctx) : categoryGrid(ctx)));
  return [head];
}
