// One analysed posting: the score, what lowers it, what the CV meets and what the score leaves out.
// The same drawing for a saved posting (#kayitli/<id>) and for a posting text pasted a moment ago.
import * as saved from "./saved.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];
export const APPROVED = 80; // the bands of the engine (APPROVED_THRESHOLD, LOCKED_THRESHOLD)
export const LOCKED = 65;

export const TEXT = {
  score: ["Fit score", "Uyum skoru"],
  band: { good: ["Good match", "İyi eşleşme"], fair: ["Fair match", "Orta eşleşme"], weak: ["Weak match", "Zayıf eşleşme"] },
  none: ["Not analysed yet", "Henüz analiz edilmedi"],
  drops: ["What lowers the score", "Skoru düşürenler"], met: ["Criteria your CV meets", "Karşılanan kriterler"],
  metNone: ["No criterion is met yet.", "Henüz karşılanan bir kriter yok."],
  unscored: ["Conditions the score leaves out", "Skora girmeyen koşullar"],
  unscoredHint: ["The posting asks for these; a CV cannot prove them, so they do not change the score.", "İlan bunları istiyor; CV ile kanıtlanamadıkları için skoru değiştirmezler."],
  notCounted: ["Names left out", "Sayılmayanlar"],
  notCountedHint: ["These only appear in the duties or the description, not among the requirements.", "Bunlar gereksinimlerde değil, yalnız görev ya da tanıtım metninde geçiyor."],
  back: ["Back to saved postings", "Kayıtlı ilanlara dön"], open: ["Open posting", "İlana git"],
  save: ["Save posting", "İlanı kaydet"], applied: ["I applied", "Başvurdum"], unapplied: ["I did not apply, undo", "Başvurmadım, geri al"], remove: ["Remove", "Kaldır"],
  unhide: ["Take it back to saved", "Gizlemeyi kaldır"],
  missing: ["This posting is no longer in your list.", "Bu ilan artık listende yok."],
};

export const bandOf = (score) => (score >= APPROVED ? "good" : score >= LOCKED ? "fair" : "weak");
export const bandText = (score, lang) => pick(TEXT.band[bandOf(score)], lang);
const COLORS = { good: "var(--ok)", fair: "var(--warn)", weak: "var(--bad)" };

export function ring(h, score, small = false) {
  return h("div", { class: `ring ${small ? "sm" : ""}`, style: { "--v": score, "--ring": COLORS[bandOf(score)] }, role: "img", "aria-label": `${score}/100` }, h("span", {}, `%${score}`));
}

const texts = (value) => (Array.isArray(value) ? value.filter((x) => typeof x === "string" && x.trim()) : []);

// The conditions of a posting that never enter the score, once each.
export function unscoredOf(posting, extra = []) {
  const all = [...texts(posting && posting.soft_skills), ...texts(posting && posting.other_requirements), ...texts(extra)];
  return all.filter((x, i) => all.findIndex((y) => y.toLocaleLowerCase("tr") === x.toLocaleLowerCase("tr")) === i);
}

// What the interview shortcuts read, made from the requirements of an analysis.
export const gapsOf = (analysis) => ({ scoring: { breakdown: { gaps: (analysis ? analysis.requirements : []).filter((r) => r.status !== "matched") } } });

// analysis: { score, requirements, experience }; posting: the requirements as the reader wrote them.
export function analysisView({ h, lang, analysis, posting, unscored = [], notCounted = [] }) {
  const out = [];
  out.push(h("div", { class: "score" }, ring(h, analysis.score),
    h("div", {}, h("p", {}, h("strong", { class: "band", style: { color: COLORS[bandOf(analysis.score)] } }, bandText(analysis.score, lang))),
      h("p", {}, saved.topLossText(analysis, lang)), h("p", { class: "muted" }, pick(saved.TEXT.scoreDefinition, lang)))));
  const years = analysis.experience && analysis.experience.required_years !== null && analysis.experience.required_years !== undefined ? analysis.experience : null;
  const lowers = Boolean(years && years.loss > 0); // years that are there lower nothing: they are a met criterion
  const drops = { ...analysis, experience: lowers ? years : null, requirements: analysis.requirements.filter((r) => r.status !== "matched") };
  const met = analysis.requirements.filter((r) => r.status === "matched");
  out.push(h("h3", {}, pick(TEXT.drops, lang)));
  if (drops.requirements.length || lowers) out.push(saved.detail({ h, lang }, { analysis: drops }));
  else out.push(h("p", { class: "muted" }, pick(saved.TEXT.noLoss, lang)));
  out.push(h("h3", {}, pick(TEXT.met, lang)));
  const enough = years && !lowers && years.found_years !== null && years.found_years >= years.required_years;
  const items = met.map((r) => h("li", {}, h("strong", {}, r.requirement), ` · ${pick(saved.TEXT.labels.matched, lang)}`));
  if (enough) items.push(h("li", {}, h("strong", {}, pick(saved.TEXT.experience, lang)), ` · ${pick(saved.TEXT.labels.matched, lang)}`));
  out.push(items.length ? h("ul", { class: "met" }, items) : h("p", { class: "muted" }, pick(TEXT.metNone, lang)));
  const conditions = unscoredOf(posting, unscored);
  if (conditions.length) out.push(h("h3", {}, pick(TEXT.unscored, lang)), h("p", { class: "muted" }, pick(TEXT.unscoredHint, lang)), h("ul", {}, conditions.map((x) => h("li", {}, x))));
  if (notCounted.length) out.push(h("h3", {}, pick(TEXT.notCounted, lang)), h("p", { class: "muted" }, pick(TEXT.notCountedHint, lang)), h("p", {}, notCounted.join(", ")));
  return out;
}

const isHttps = (url) => { try { return new URL(url).protocol === "https:"; } catch { return false; } };

// The page of a saved posting. ctx.job is the full record, null while it loads, false when it is gone.
export function detailPage(ctx) {
  const { h, lang, job, busy } = ctx;
  const back = h("a", { class: "btn ghost small", href: job && job.status === "applied" ? "#basvurulan" : "#kayitli" }, `← ${pick(TEXT.back, lang)}`);
  if (job === null) return [h("section", { class: "card" }, back, ctx.notices, h("p", { class: "muted", role: "status" }, pick(saved.TEXT.loading, lang)))];
  if (job === false) return [h("section", { class: "card" }, back, ctx.notices, h("div", { class: "notice warn" }, pick(TEXT.missing, lang)))];
  const meta = [job.company, job.place, job.source].filter(Boolean).join(" · ");
  const applied = job.status === "applied";
  return [
    h("section", { class: "card" }, h("p", {}, back), h("h2", {}, job.title), meta ? h("p", { class: "muted" }, meta) : null, ctx.notices,
      h("div", { class: "row" },
        isHttps(job.url) ? h("a", { class: "btn ghost small", href: job.url, target: "_blank", rel: "noopener noreferrer" }, pick(TEXT.open, lang)) : null,
        h("button", { class: `ghost small ${applied ? "on" : ""}`, disabled: busy, onClick: () => ctx.setStatus(job, applied || job.status === "hidden" ? "liked" : "applied") },
          pick(applied ? TEXT.unapplied : job.status === "hidden" ? TEXT.unhide : TEXT.applied, lang)),
        h("span", { class: "spacer" }),
        h("button", { class: "ghost small danger-outline", disabled: busy, onClick: () => ctx.remove(job) }, pick(TEXT.remove, lang)))),
    ctx.tailor,
    h("section", { class: "card" }, h("h2", {}, pick(TEXT.score, lang)),
      job.analysis ? [analysisView({ h, lang, analysis: job.analysis, posting: job.posting }), h("p", { class: "muted" }, pick(saved.TEXT.snapshotNote, lang))]
        : [h("p", {}, pick(TEXT.none, lang)), unscoredOf(job.posting).length ? h("ul", {}, unscoredOf(job.posting).map((x) => h("li", {}, x))) : null],
      h("p", { class: "muted" }, pick(saved.TEXT.decision, lang))),
    ctx.shortcut,
  ].filter(Boolean);
}
