// "Paste a posting": the way to a fit score without the extension. Pure rules first, then the view.
import { analysisView } from "./detail.js";
import { TEXT as SAVED } from "./saved.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];
export const MIN_CHARS = 300;
export const MAX_CHARS = 15000;
const MAX_NAME = 120;

export const TEXT = {
  title: ["Paste a posting", "İlan metni yapıştır"],
  lead: ["Copy the whole posting with its headings and paste it here. The text is not kept.", "İlanın tamamını başlıklarıyla kopyalayıp buraya yapıştır. Metin saklanmaz."],
  text: ["Posting text", "İlan metni"], link: ["Posting link (optional)", "İlan bağlantısı (isteğe bağlı)"], company: ["Company (optional)", "Şirket (isteğe bağlı)"],
  count: ["{n} / 15,000 characters", "{n} / 15.000 karakter"],
  short: ["The posting text must be at least 300 characters.", "İlan metni en az 300 karakter olmalı."],
  long: ["The posting text can be at most 15,000 characters.", "İlan metni en çok 15.000 karakter olabilir."],
  badLink: ["The link must start with https.", "Bağlantı https ile başlamalı."],
  go: ["See the fit", "Uyumu gör"], going: ["Reading the posting and scoring it…", "İlan okunuyor ve skor hesaplanıyor…"],
  needCv: ["Save your CV first to search and see your fit score.", "Arama ve uyum skoru için önce CV'ni kaydet."],
  save: ["Save posting", "İlanı kaydet"], saved: ["Saved", "Kaydedildi"], needLink: ["Add the posting link to save it.", "Kaydetmek için ilan bağlantısını ekle."],
  changed: ["The text changed after this score. Press \"See the fit\" again.", "Bu skordan sonra metin değişti. Yeniden \"Uyumu gör\"e bas."],
  untitled: ["Posting", "İlan"],
};

export const blankPaste = () => ({ text: "", link: "", company: "", result: null, scored: null, savedId: null });
export const squeezed = (text) => String(text || "").split(/\s+/).filter(Boolean).join(" ");

// null, or the reason the text cannot be sent. Blanks do not count, on the server either.
export function textProblem(text) {
  const n = squeezed(text).length;
  return n < MIN_CHARS ? "short" : n > MAX_CHARS ? "long" : null;
}

// The link as it will be kept, null when the field is empty, false when it is not an https address.
export function cleanLink(link) {
  const text = String(link || "").trim();
  if (!text) return null;
  try { const url = new URL(text); return url.protocol === "https:" && url.hostname.includes(".") ? url.href : false; } catch { return false; }
}

// The lines go as they are: the reader finds the headings of the posting in them.
export const analyzeBody = (text, language) => ({ job_text: text, source_domain: "web", language });

const name = (text) => [...squeezed(text)].slice(0, MAX_NAME).join("").trim() || null;

// The same body as the extension's: no posting text, no evidence line, no similarity.
export function saveBody(answer, link, company, fallbackTitle) {
  return {
    url: link, title: name(answer.job.title) || fallbackTitle, company: name(company),
    analysis: {
      analysis_version: 1, score: answer.score,
      requirements: answer.requirements.map(({ requirement, kind, type, status, closest, loss }) => ({ requirement, kind, type, status, closest, loss })),
      experience: { required_years: answer.experience.required_years, found_years: answer.experience.found_years, loss: answer.experience.loss },
    },
    posting: answer.posting,
  };
}

export function pastePage(ctx) {
  const { h, lang, form, busy, hasCv } = ctx;
  const live = h("p", { class: "muted small", id: "pt-count" });
  const count = () => { live.textContent = pick(TEXT.count, lang).replace("{n}", squeezed(form.text).length.toLocaleString(lang === "tr" ? "tr-TR" : "en-GB")); };
  const area = h("textarea", { id: "pt-text", rows: 12, "aria-describedby": "pt-count", disabled: !hasCv, onInput: (e) => { form.text = e.target.value; count(); }, onChange: ctx.touched }, form.text);
  count();
  const input = (id, key, label, type) => h("div", {}, h("label", { for: id }, pick(label, lang)), h("input", { type, id, value: form[key], maxlength: key === "link" ? "2000" : "120", disabled: !hasCv, autocomplete: "off", onInput: (e) => { form[key] = e.target.value; }, onChange: ctx.touched }));
  const out = [h("section", { class: "card" }, h("h2", {}, pick(TEXT.title, lang)), h("p", { class: "muted" }, pick(TEXT.lead, lang)), ctx.notices,
    hasCv ? null : h("div", { class: "notice warn" }, pick(TEXT.needCv, lang), " ", h("a", { href: "#profil" }, pick(["Profile", "Profil"], lang))),
    h("label", { for: "pt-text" }, pick(TEXT.text, lang)), area, live,
    h("div", { class: "grid" }, input("pt-link", "link", TEXT.link, "url"), input("pt-company", "company", TEXT.company, "text")),
    h("p", {}, h("button", { id: "pt-go", disabled: busy || !hasCv, onClick: ctx.analyze }, pick(TEXT.go, lang))),
    ctx.analyzing ? h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.going, lang)) : null)];
  const r = form.result;
  if (!r) return out;
  const link = cleanLink(form.link);
  const stale = form.scored !== form.text;
  out.push(h("section", { class: "card", id: "pt-result" }, h("h2", {}, r.job.title || pick(TEXT.untitled, lang)),
    stale ? h("div", { class: "notice warn" }, pick(TEXT.changed, lang)) : null,
    analysisView({ h, lang, analysis: r, posting: r.posting, unscored: r.unscored_requirements || [], notCounted: r.not_counted || [] }),
    h("p", { class: "muted" }, pick(SAVED.decision, lang)),
    h("div", { class: "row" },
      form.savedId ? h("a", { class: "btn ghost", href: `#kayitli/${form.savedId}` }, `✓ ${pick(TEXT.saved, lang)}`)
        : h("button", { id: "pt-save", class: "ghost", disabled: busy || !link || stale || !ctx.canSave, onClick: ctx.save }, pick(TEXT.save, lang)),
      link || form.savedId ? null : h("span", { class: "muted" }, pick(link === false ? TEXT.badLink : TEXT.needLink, lang)))));
  if (!stale) out.push(ctx.tailor, ...(ctx.shortcut ? [ctx.shortcut] : []));
  return out;
}
