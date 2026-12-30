// The tailored CV of one posting: the button with its conditions, and the result. It only draws.
import { hasReferences, placeName, scoreChangeText } from "./flow.js";
import { TEXT as SAVED } from "./saved.js";
import { LOCKED } from "./detail.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  title: ["A CV for this posting", "Bu ilana özel CV"],
  make: ["Tailor my CV to this posting", "Bu ilana özel CV üret"], again: ["Make it again", "Yeniden üret"],
  making: ["Tailoring your CV to this posting…", "CV'n bu ilana göre hazırlanıyor…"],
  language: ["Language of the headings and the letter", "Başlıkların ve ön yazının dili"], tr: ["Turkish", "Türkçe"], en: ["English", "İngilizce"],
  noPosting: ["Open the posting first, check the fit in the extension and save it.", "Önce ilanı aç, eklentide uyumuna bakıp kaydet."],
  noCv: ["Save your CV first.", "Önce CV'ni kaydet."], profile: ["Profile", "Profil"],
  low: ["Missing skills are not added to your CV; only what is already there is brought forward.", "Eksik beceriler CV'ne eklenmez, yalnız CV'nde olanlar bu ilana göre öne çıkarılır."],
  notKept: ["This CV is not kept in your account. Download it before you leave.", "Bu CV hesabında saklanmaz. Sayfadan ayrılmadan indir."],
  unchanged: ["There was nothing in your CV to rewrite.", "CV'nde yeniden yazılacak bir bölüm bulunmadı."],
  fallback: ["A safe edit could not be made, so your CV is unchanged.", "Güvenli bir düzenleme üretilemedi, CV'n olduğu gibi duruyor."],
  kept: ["Left as they were", "Olduğu gibi kalan yerler"],
  before: ["Before", "Önce"], after: ["After", "Sonra"], surfaced: ["Brought forward", "Öne çıkarılanlar"],
  stuffing: ["Some keywords were repeated too often, so points were taken off.", "Bazı anahtar kelimeler çok tekrarlandığı için puan düşürüldü."],
  refs: ["Put my references in the PDF", "PDF'e referanslarımı ekle"], pdf: ["Download PDF", "PDF indir"], pdfing: ["Preparing the PDF…", "PDF hazırlanıyor…"],
  letter: ["Cover letter", "Ön yazı"], copy: ["Copy", "Kopyala"], copied: ["Copied", "Kopyalandı"],
};

// What stands in the place of the button: "ready", "noCv" or "noPosting".
export const readiness = ({ hasCv, hasPosting }) => (!hasPosting ? "noPosting" : !hasCv ? "noCv" : "ready");

export function tailorCard(ctx) {
  const { h, lang, score, language, making, busy, done } = ctx;
  const state = readiness(ctx);
  const body = [];
  if (state === "noPosting") body.push(h("p", {}, pick(TEXT.noPosting, lang)));
  else if (state === "noCv") body.push(h("p", {}, pick(TEXT.noCv, lang), " ", h("a", { href: "#profil" }, pick(TEXT.profile, lang))));
  else {
    body.push(h("div", { class: "add-row" },
      h("div", {}, h("label", { for: "tl-lang" }, pick(TEXT.language, lang)),
        h("select", { id: "tl-lang", disabled: making, onChange: (e) => ctx.setLanguage(e.target.value) }, ["tr", "en"].map((l) => h("option", { value: l, selected: language === l }, pick(TEXT[l], lang))))),
      h("button", { id: "tl-make", class: done ? "ghost" : "", disabled: making || busy, onClick: ctx.make }, pick(done ? TEXT.again : TEXT.make, lang))));
    if (typeof score === "number" && score < LOCKED) body.push(h("p", { class: "muted" }, pick(TEXT.low, lang)));
    if (making) body.push(h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.making, lang)));
  }
  return h("section", { class: "card" }, h("h2", {}, pick(TEXT.title, lang)), body);
}

const chips = (h, items, cls = "") => h("div", {}, items.map((x) => h("span", { class: `chip ${cls}` }, x)));

function letterView(ctx, cover) {
  const { h, lang } = ctx;
  if (!cover) return null;
  if (!cover.letter) return cover.warning ? h("div", { class: "notice warn" }, cover.warning) : null;
  const copy = h("button", { class: "ghost", onClick: async () => { if (await ctx.copy(cover.letter.content)) copy.textContent = pick(TEXT.copied, lang); } }, pick(TEXT.copy, lang));
  return h("section", { class: "card" }, h("h2", {}, pick(TEXT.letter, lang)), h("div", { class: "cover" }, cover.letter.content), h("p", {}, copy));
}

// ctx.outcome: the "outcome" of /match/optimize or /match/optimize-saved. A new score that is not higher is shown as it is.
export function resultView(ctx) {
  const { h, lang, outcome, busy, pdfBusy } = ctx;
  const { cv, tailoring, uplift } = outcome;
  const head = [];
  if (tailoring.status === "unchanged") head.push(h("div", { class: "notice" }, pick(TEXT.unchanged, lang)));
  if (tailoring.status === "fallback") head.push(h("div", { class: "notice warn" }, pick(TEXT.fallback, lang), tailoring.warning ? ` ${tailoring.warning}` : ""));
  if (tailoring.fallback_where?.length) head.push(h("p", { class: "muted" }, `${pick(TEXT.kept, lang)}: ${tailoring.fallback_where.map((p) => placeName(p, lang)).join("; ")}`));
  if (uplift) {
    head.push(h("table", { class: "uplift" }, h("tr", {}, h("th", {}, pick(TEXT.before, lang)), h("th", {}, pick(TEXT.after, lang))),
      h("tr", {}, h("td", {}, `%${uplift.original_score}`), h("td", {}, `%${uplift.optimized_score} (${uplift.delta >= 0 ? "+" : ""}${uplift.delta})`))));
    head.push(h("p", {}, scoreChangeText(uplift, lang)), h("p", { class: "muted" }, pick(SAVED.scoreDefinition, lang)));
    if (uplift.stuffing?.detected) head.push(h("div", { class: "notice warn" }, pick(TEXT.stuffing, lang)));
    if (uplift.surfaced_skills?.length) head.push(h("h3", {}, pick(TEXT.surfaced, lang)), chips(h, uplift.surfaced_skills, "ok"));
  }
  const refs = hasReferences(cv) ? h("label", { class: "inline" }, h("input", { type: "checkbox", id: "tl-refs", checked: ctx.includeRefs, onChange: (e) => ctx.setRefs(e.target.checked) }), pick(TEXT.refs, lang)) : null;
  const entry = (title, lines) => h("div", {}, h("h3", {}, title), lines.length ? h("ul", {}, lines.map((b) => h("li", {}, b))) : null);
  const jobs = [...(cv.work_experience || []).map((w) => entry([w.job_title, w.company].filter(Boolean).join(" · "), w.bullet_points || [])),
    ...(cv.projects || []).map((p) => entry(p.name || "", [p.description, ...(p.bullet_points || [])].filter(Boolean)))];
  return [
    h("section", { class: "card", id: "tl-result" }, head, h("p", { class: "notice" }, pick(TEXT.notKept, lang)), refs,
      h("p", {}, h("button", { id: "tl-pdf", disabled: busy, onClick: ctx.pdf }, pick(TEXT.pdf, lang))),
      pdfBusy ? h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.pdfing, lang)) : null),
    ctx.summary(cv),
    cv.summary || jobs.length ? h("section", { class: "card" }, cv.summary ? h("p", {}, cv.summary) : null, jobs) : null,
    letterView(ctx, outcome.cover_letter),
  ].filter(Boolean);
}
