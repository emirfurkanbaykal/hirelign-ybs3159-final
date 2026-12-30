// The skill set: what the person adds or takes out by hand. The first half is pure (no DOM); the view
// only draws. A skill added here also goes on the hidden list `user_attested`: the tailored CV lists it,
// but never writes a sentence of work experience about it.
import { ATTESTED, ATTESTED_LANGUAGES, LEVELS, MAX_ENTRIES, MAX_SKILLS, MAX_SKILL_CHARS, languageKey, levelText } from "./flow.js";
import { confirmedStillListed } from "./cvedit.js";

export { LEVELS };
const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];
const tidy = (text) => String(text ?? "").split(/\s+/).filter(Boolean).join(" ");
const low = (text) => String(text).toLocaleLowerCase("tr").replaceAll("i̇", "i").replaceAll("ı", "i");
const list = (cv, key) => (cv && cv.skills && Array.isArray(cv.skills[key]) ? cv.skills[key] : []);
const copy = (cv) => { const next = JSON.parse(JSON.stringify(cv)); next.skills = next.skills || { technical_skills: [], soft_skills: [] }; return next; };
const sameLanguage = (a, b) => (languageKey(a) || low(a)) === (languageKey(b) || low(b));

// Each returns { cv, error }: error is null, "empty", "long", "full", "exists" or "level"; cv is never changed in place.
export function addSkill(cv, name) {
  const skill = tidy(name);
  if (!skill) return { cv, error: "empty" };
  if (skill.length > MAX_SKILL_CHARS) return { cv, error: "long" };
  const have = list(cv, "technical_skills");
  if (have.some((s) => low(s) === low(skill))) return { cv, error: "exists" };
  if (have.length >= MAX_SKILLS) return { cv, error: "full" };
  const next = copy(cv);
  next.skills.technical_skills = [...have, skill];
  next.skills[ATTESTED] = [...list(cv, ATTESTED), skill];
  return { cv: next, error: null };
}

export function removeSkill(cv, name) {
  const next = copy(cv);
  const keep = (items) => items.filter((s) => low(s) !== low(name));
  next.skills.technical_skills = keep(list(cv, "technical_skills"));
  if (ATTESTED in next.skills) next.skills[ATTESTED] = keep(list(cv, ATTESTED));
  if (Array.isArray(next.skills.categories)) {
    next.skills.categories = next.skills.categories.map((g) => ({ ...g, skills: keep(g.skills || []) })).filter((g) => g.skills.length);
  }
  return { cv: next, error: null };
}

export function addLanguage(cv, name, level) {
  const language = tidy(name);
  if (!language) return { cv, error: "empty" };
  if (language.length > MAX_SKILL_CHARS) return { cv, error: "long" };
  if (!LEVELS.includes(level)) return { cv, error: "level" };
  const have = Array.isArray(cv.languages) ? cv.languages : [];
  if (have.some((l) => sameLanguage(l.name || "", language))) return { cv, error: "exists" };
  if (have.length >= MAX_ENTRIES) return { cv, error: "full" };
  const next = copy(cv);
  next.languages = [...have, { name: language, proficiency: levelText(level, have) }];
  next.skills[ATTESTED_LANGUAGES] = [...list(cv, ATTESTED_LANGUAGES), language];
  return { cv: next, error: null };
}

export function removeLanguage(cv, name) {
  const next = copy(cv);
  next.languages = (cv.languages || []).filter((l) => low(l.name || "") !== low(name));
  if (ATTESTED_LANGUAGES in next.skills) next.skills[ATTESTED_LANGUAGES] = list(cv, ATTESTED_LANGUAGES).filter((s) => low(s) !== low(name));
  return { cv: next, error: null };
}

// A CV changed in the long form: the skills and languages typed there are marked like the ones above.
export function markAdded(before, after) {
  const next = copy(after);
  const added = (now, old) => now.filter((x) => !old.some((y) => low(y) === low(x)));
  const mark = (key, now, old) => {
    const marked = confirmedStillListed([...list(after, key), ...added(now, old)], now);
    if (marked.length || key in next.skills) next.skills[key] = marked;
  };
  const names = (cv) => (cv && Array.isArray(cv.languages) ? cv.languages : []).map((l) => String(l.name || "")).filter(Boolean);
  mark(ATTESTED, list(after, "technical_skills"), list(before, "technical_skills"));
  mark(ATTESTED_LANGUAGES, names(after), names(before));
  return next;
}

export const skillCount = (cv) => list(cv, "technical_skills").length;

export const TEXT = {
  title: ["My skill set", "Skill Set'im"],
  lead: ["The skills in your saved CV. Your fit score and tailored CVs use this list.", "Kayıtlı CV'ndeki becerilerin. Uyum skorun ve ilana özel CV'lerin bu listeyi kullanır."],
  honest: ["Add only the skills you can really use.", "Yalnızca gerçekten kullanabildiğin becerileri ekle."],
  skills: ["Skills", "Beceriler"], languages: ["Languages", "Diller"],
  newSkill: ["New skill", "Yeni beceri"], skillEx: ["e.g. Power BI", "ör. Power BI"], add: ["Add a skill", "Beceri ekle"],
  newLanguage: ["Language", "Dil"], languageEx: ["e.g. German", "ör. Almanca"], level: ["Level", "Seviye"], choose: ["Choose", "Seç"], addLanguage: ["Add a language", "Dil ekle"],
  remove: ["Remove", "Kaldır"], none: ["No skill yet.", "Henüz beceri yok."], noLanguage: ["No language yet.", "Henüz dil yok."],
  save: ["Save", "Kaydet"], saving: ["Saving…", "Kaydediliyor…"], discard: ["Discard changes", "Değişiklikleri geri al"],
  unsaved: ["You have unsaved changes.", "Kaydetmediğin değişiklikler var."],
  needCv: ["Save your CV first: your skill set is part of it.", "Önce CV'ni kaydet: Skill Set'in onun bir parçası."], toProfile: ["Go to my profile", "Profilime git"],
  errors: {
    empty: ["Type a name first.", "Önce bir ad yaz."], long: ["At most 100 characters.", "En çok 100 karakter."], full: ["The list is full.", "Liste dolu."],
    exists: ["This skill is already in your list.", "Bu beceri listende var."], level: ["Choose a level from A1 to C2.", "A1 ile C2 arasında bir seviye seç."],
    languageExists: ["This language is already in your list.", "Bu dil listende var."],
  },
};

export function skillsPage(ctx) {
  const { h, lang, cv, form, busy, unsaved } = ctx;
  const head = [h("h2", {}, pick(TEXT.title, lang)), h("p", { class: "muted" }, pick(TEXT.lead, lang)), ctx.notices];
  if (!cv) return [h("section", { class: "card" }, head, h("div", { class: "notice warn" }, pick(TEXT.needCv, lang)), h("p", {}, h("a", { class: "btn", href: "#profil" }, pick(TEXT.toProfile, lang))))];
  const chip = (name, text, remove, id) => h("li", { class: "chip skill-chip" }, text,
    h("button", { type: "button", class: "chip-x", id, "aria-label": `${pick(TEXT.remove, lang)}: ${name}`, disabled: busy, onClick: () => remove(name) }, "✕"));
  const problem = (key, id) => (form.error && form.at === key ? h("p", { class: "field-error", id, role: "alert" }, pick(TEXT.errors[key === "language" && form.error === "exists" ? "languageExists" : form.error], lang)) : null);
  const skills = list(cv, "technical_skills");
  const languages = cv.languages || [];
  const bad = (key) => (form.error && form.at === key ? "true" : null);
  return [
    h("section", { class: "card" }, head, h("p", { class: "notice" }, pick(TEXT.honest, lang)),
      h("h3", {}, `${pick(TEXT.skills, lang)} (${skills.length})`),
      skills.length ? h("ul", { class: "chips" }, skills.map((s, i) => chip(s, s, ctx.removeSkill, `sk-x-${i}`))) : h("p", { class: "muted" }, pick(TEXT.none, lang)),
      h("form", { class: "add-row", onSubmit: (e) => { e.preventDefault(); ctx.addSkill(); } },
        h("div", {}, h("label", { for: "sk-new" }, pick(TEXT.newSkill, lang)),
          h("input", { type: "text", id: "sk-new", value: form.skill, maxlength: "120", placeholder: pick(TEXT.skillEx, lang), autocomplete: "off", "aria-invalid": bad("skill"), "aria-describedby": bad("skill") ? "sk-err" : null, onInput: (e) => { form.skill = e.target.value; } })),
        h("button", { type: "submit", class: "ghost", disabled: busy }, pick(TEXT.add, lang))),
      problem("skill", "sk-err"),
      h("h3", {}, `${pick(TEXT.languages, lang)} (${languages.length})`),
      languages.length ? h("ul", { class: "chips" }, languages.map((l, i) => chip(l.name, [l.name, l.proficiency].filter(Boolean).join(" · "), ctx.removeLanguage, `ln-x-${i}`))) : h("p", { class: "muted" }, pick(TEXT.noLanguage, lang)),
      h("form", { class: "add-row", onSubmit: (e) => { e.preventDefault(); ctx.addLanguage(); } },
        h("div", {}, h("label", { for: "ln-new" }, pick(TEXT.newLanguage, lang)),
          h("input", { type: "text", id: "ln-new", value: form.language, maxlength: "120", placeholder: pick(TEXT.languageEx, lang), autocomplete: "off", "aria-invalid": bad("language"), "aria-describedby": bad("language") ? "ln-err" : null, onInput: (e) => { form.language = e.target.value; } })),
        h("div", {}, h("label", { for: "ln-level" }, pick(TEXT.level, lang)),
          h("select", { id: "ln-level", onChange: (e) => { form.level = e.target.value; } }, h("option", { value: "", selected: !form.level }, pick(TEXT.choose, lang)), LEVELS.map((l) => h("option", { value: l, selected: form.level === l }, l)))),
        h("button", { type: "submit", class: "ghost", disabled: busy }, pick(TEXT.addLanguage, lang))),
      problem("language", "ln-err")),
    h("div", { class: "row sticky-actions" },
      unsaved ? h("span", { role: "status" }, pick(TEXT.unsaved, lang)) : null, h("span", { class: "spacer" }),
      h("button", { class: "ghost small", disabled: !unsaved || busy, onClick: ctx.discard }, pick(TEXT.discard, lang)),
      h("button", { disabled: !unsaved || busy, onClick: ctx.save }, pick(ctx.saving ? TEXT.saving : TEXT.save, lang))),
  ];
}
