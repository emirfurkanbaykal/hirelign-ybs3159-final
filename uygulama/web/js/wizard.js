// "I have no CV": the same CV draft as the editor, one section at a time, with a word of advice for each.
// Nothing here talks to the server; the result is an ordinary CV (cvedit.buildCv), so every later step
// (matching, tailoring, the PDF) works on it unchanged.
import { CONTACT_FIELDS, SECTIONS, blankEntry, buildCv, MAX_ENTRIES } from "./cvedit.js";
import { field } from "./editor.js";

export const STEPS = ["contact", "education", "work_experience", "projects", "skills", "summary", "review"];
const SKIPPABLE = new Set(["work_experience", "projects", "summary"]);
const ESSENTIAL_CONTACT = ["full_name", "email", "phone", "location", "linkedin_url"];
const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];
const spec = (key) => SECTIONS.find((s) => s.key === key);
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const TEXT = {
  title: ["Build your CV", "CV'ni oluşturalım"],
  stepOf: ["Step {n} of {m}", "Adım {n} / {m}"],
  names: {
    contact: ["Contact", "İletişim"], education: ["Education", "Eğitim"], work_experience: ["Experience", "Deneyim"],
    projects: ["Projects", "Projeler"], skills: ["Skills and languages", "Yetenekler ve diller"], summary: ["Summary", "Özet"], review: ["Review", "Kontrol"],
  },
  advice: {
    contact: ["How an employer reaches you. Your name and an e-mail or a phone are needed. Leave out a photo, your birth date and marital status: an ATS-friendly CV does not need them, and they can lead to discrimination.",
      "İşverenin sana nasıl ulaşacağı. Ad soyad ve e-posta ya da telefon gerekli. Fotoğraf, doğum tarihi ve medeni durum ekleme: ATS uyumlu bir CV'de gerekmez ve ayrımcılığa yol açabilir."],
    education: ["Start with the most recent school. Not graduated yet? Write the expected date as the end date (for example 2027-06). High school is not needed once you are at university.",
      "En yeni okuldan başla. Henüz mezun olmadıysan bitiş tarihine beklenen tarihi yaz (ör. 2027-06). Üniversitedeysen lise bilgisi gerekmez."],
    work_experience: ["Internships, part-time jobs and volunteering count. Under \"What you did\" write one result per line: start with a verb and give a number when you can (\"Cut the report time by 30%\").",
      "Staj, yarı zamanlı iş ve gönüllü çalışma da sayılır. \"Ne yaptın\" kısmına her satıra bir sonuç yaz: fiille başla, mümkünse sayı ver (\"Rapor hazırlama süresini %30 kısalttım\")."],
    projects: ["School, graduation and personal projects are your strongest evidence when your experience is short. Put each technology on its own line.",
      "Deneyimin azken okul, bitirme ve kişisel projeler en güçlü kanıtındır. Kullandığın her teknolojiyi ayrı satıra yaz."],
    skills: ["Technical skills are tools, languages and methods (Excel, Python, SQL), one per line. Write only what you can really use: your match score stays honest and the interview will not surprise you.",
      "Teknik yetenekler araçlar, diller ve yöntemlerdir (Excel, Python, SQL); her satıra bir tane. Yalnızca gerçekten kullanabildiklerini yaz: eşleşme skorun dürüst kalır, mülakatta da sürpriz yaşamazsın."],
    summary: ["Two or three sentences: who you are, what you are good at, what you are looking for. You can leave it empty.",
      "İki üç cümle: kim olduğun, neyde iyi olduğun, ne aradığın. İstersen boş bırakabilirsin."],
    review: ["Check it once more. Go back to any step to change it; you can still edit everything later.",
      "Bir kez daha kontrol et. Değiştirmek için istediğin adıma dönebilirsin; her şeyi sonra da düzenleyebilirsin."],
  },
  noExperience: ["I have no work experience yet", "Henüz iş deneyimim yok"],
  noExperienceHint: ["That is fine: your projects and education will carry your CV.", "Sorun değil: projelerin ve eğitimin CV'ni taşıyacak."],
  add: ["Add another {x}", "Bir {x} daha ekle"],
  remove: ["Remove", "Kaldır"],
  back: ["Back", "Geri"], next: ["Next", "İleri"], skip: ["Skip", "Atla"], finish: ["Use this CV", "Bu CV'yi kullan"], cancel: ["Cancel", "Vazgeç"],
  pdf: ["Download as PDF", "PDF olarak indir"],
  needName: ["Write your full name.", "Ad soyadını yaz."],
  needReach: ["Write an e-mail or a phone number.", "E-posta veya telefon yaz."],
  badEmail: ["The e-mail address does not look right.", "E-posta adresi doğru görünmüyor."],
  needSkill: ["Write at least one technical skill.", "En az bir teknik yetenek yaz."],
  fewSkills: ["Five or more skills give a fairer match score.", "Beş ve daha fazla yetenek daha adil bir eşleşme skoru verir."],
  spoken: ["Languages you speak (for example English, level B2)", "Konuştuğun diller (ör. İngilizce, seviye B2)"],
};
const say = (key, lang, vars = {}) => {
  let text = pick(TEXT[key], lang);
  for (const [k, v] of Object.entries(vars)) text = text.replaceAll(`{${k}}`, String(v));
  return text;
};

// A draft holding only one section, so buildCv reports the problems of that section alone.
function onlySection(draft, key) {
  const copy = { contact: {}, summary: "", technical_skills: "", soft_skills: "", groups: [], extra: draft.extra };
  for (const s of SECTIONS) copy[s.key] = s.key === key ? draft[s.key] : [];
  return copy;
}

// What stops the person from leaving ``step`` (errors) and what is only advice (warnings).
export function stepProblems(draft, step, lang = "en", noExperience = false) {
  const errors = []; const warnings = [];
  if (step === "contact") {
    const c = draft.contact || {};
    const filled = (k) => typeof c[k] === "string" && c[k].trim() !== "";
    if (!filled("full_name")) errors.push(say("needName", lang));
    if (!filled("email") && !filled("phone")) errors.push(say("needReach", lang));
    if (filled("email") && !EMAIL.test(c.email.trim())) errors.push(say("badEmail", lang));
    const only = { contact: c, summary: "", technical_skills: "", soft_skills: "", groups: [], extra: draft.extra };
    for (const s of SECTIONS) only[s.key] = [];
    errors.push(...buildCv(only, lang).errors);
  } else if (["education", "work_experience", "projects"].includes(step)) {
    if (!(step === "work_experience" && noExperience)) {
      const built = buildCv(onlySection(draft, step), lang);
      errors.push(...built.errors); warnings.push(...built.warnings);
    }
  } else if (step === "skills") {
    const skills = String(draft.technical_skills || "").split(/[\n,;]/).map((x) => x.trim()).filter(Boolean);
    if (skills.length === 0) errors.push(say("needSkill", lang));
    else if (skills.length < 5) warnings.push(say("fewSkills", lang));
    errors.push(...buildCv(onlySection(draft, "languages"), lang).errors);
  } else if (step === "summary" || step === "review") {
    const built = buildCv(draft, lang);
    if (step === "review") { errors.push(...built.errors); warnings.push(...built.warnings); }
  }
  return { errors, warnings };
}

// The first entry of a section is there already: an empty form is easier to start than a button.
export function prepareStep(draft, step) {
  const s = spec(step);
  if (s && draft[step].length === 0) draft[step].push(blankEntry(s));
}

export function wizardView(ctx) {
  const { h, lang, state, rerender } = ctx;
  const w = state.wizard;
  const draft = state.draft;
  const step = STEPS[w.index];
  const out = [];
  const bar = h("div", { class: "wizard-bar", role: "progressbar", "aria-valuemin": 1, "aria-valuemax": STEPS.length, "aria-valuenow": w.index + 1 },
    h("span", { style: { width: `${((w.index + 1) / STEPS.length) * 100}%` } }));
  out.push(h("p", { class: "muted" }, say("stepOf", lang, { n: w.index + 1, m: STEPS.length }), " · ", pick(TEXT.names[step], lang)), bar);
  out.push(h("h3", {}, pick(TEXT.names[step], lang)), h("p", { class: "advice" }, pick(TEXT.advice[step], lang)));

  if (step === "contact") {
    const fields = CONTACT_FIELDS.filter((c) => ESSENTIAL_CONTACT.includes(c.key));
    out.push(h("div", { class: "grid2" }, fields.map((c) => field(h, lang, c, draft.contact, `w-c-${c.key}`))));
  } else if (spec(step)) {
    const s = spec(step);
    if (step === "work_experience") {
      out.push(h("label", { class: "check" }, h("input", { type: "checkbox", checked: w.noExperience, onChange: (e) => { w.noExperience = e.target.checked; rerender(); } }), " ", say("noExperience", lang)));
    }
    if (step === "work_experience" && w.noExperience) out.push(h("p", { class: "muted" }, say("noExperienceHint", lang)));
    else {
      const rows = draft[step];
      const singular = pick(s.singular, lang);
      rows.forEach((row, i) => out.push(h("div", { class: "entry" },
        rows.length > 1 ? h("div", { class: "row end" }, h("button", { class: "ghost small", "aria-label": `${say("remove", lang)}: ${singular} ${i + 1}`, onClick: () => { rows.splice(i, 1); rerender(); } }, say("remove", lang))) : null,
        h("div", { class: "grid2" }, s.fields.filter((fl) => !fl.optional).map((fl) => field(h, lang, fl, row, `w-${step}-${i}-${fl.key}`))))));
      out.push(h("p", {}, h("button", { class: "ghost", disabled: rows.length >= MAX_ENTRIES, onClick: () => { rows.push(blankEntry(s)); rerender(); } }, say("add", lang, { x: singular }))));
    }
  } else if (step === "skills") {
    out.push(h("label", { for: "w-tech" }, lang === "tr" ? "Teknik yetenekler (her satıra bir tane)" : "Technical skills (one per line)"),
      h("textarea", { id: "w-tech", rows: 6, onInput: (e) => { draft.technical_skills = e.target.value; } }, draft.technical_skills),
      h("label", { for: "w-soft" }, lang === "tr" ? "Kişisel yetenekler (isteğe bağlı)" : "Soft skills (optional)"),
      h("textarea", { id: "w-soft", rows: 3, onInput: (e) => { draft.soft_skills = e.target.value; } }, draft.soft_skills),
      h("h3", {}, say("spoken", lang)));
    const s = spec("languages");
    const rows = draft.languages;
    rows.forEach((row, i) => out.push(h("div", { class: "grid2" }, s.fields.map((fl) => field(h, lang, fl, row, `w-lang-${i}-${fl.key}`)))));
    out.push(h("p", {}, h("button", { class: "ghost", disabled: rows.length >= MAX_ENTRIES, onClick: () => { rows.push(blankEntry(s)); rerender(); } }, say("add", lang, { x: pick(s.singular, lang) }))));
  } else if (step === "summary") {
    out.push(h("textarea", { "aria-label": pick(TEXT.names.summary, lang), rows: 5, onInput: (e) => { draft.summary = e.target.value; } }, draft.summary));
  } else if (step === "review") {
    const built = buildCv(draft, lang);
    if (built.cv) out.push(ctx.summary(built.cv), h("p", {}, h("button", { class: "ghost", disabled: ctx.busy, onClick: () => ctx.pdf(built.cv) }, say("pdf", lang))));
  }

  const problems = w.tried ? stepProblems(draft, step, lang, w.noExperience) : { errors: [], warnings: [] };
  if (problems.errors.length) out.push(h("div", { class: "notice err", role: "alert" }, h("ul", {}, problems.errors.map((x) => h("li", {}, x)))));
  if (problems.warnings.length) out.push(h("div", { class: "notice warn" }, h("ul", {}, problems.warnings.map((x) => h("li", {}, x)))));

  const go = (delta) => {
    if (delta > 0) {
      const found = stepProblems(draft, step, lang, w.noExperience);
      if (found.errors.length) { w.tried = true; rerender(); return; }
    }
    w.tried = false;
    w.index = Math.max(0, Math.min(STEPS.length - 1, w.index + delta));
    prepareStep(draft, STEPS[w.index]);
    rerender();
    window.scrollTo({ top: 0 });
  };
  const skip = () => {
    if (step === "work_experience") w.noExperience = true;
    else if (spec(step)) draft[step] = [];
    else if (step === "summary") draft.summary = "";
    w.tried = false; w.index += 1; prepareStep(draft, STEPS[w.index]); rerender(); window.scrollTo({ top: 0 });
  };
  const finish = () => {
    if (w.noExperience) draft.work_experience = [];
    const built = buildCv(draft, lang);
    if (built.errors.length) { w.tried = true; rerender(); return; }
    ctx.finish(built.cv);
  };
  out.push(h("div", { class: "row sticky-actions" },
    w.index === 0 ? h("button", { class: "ghost small", onClick: ctx.cancel }, say("cancel", lang)) : h("button", { class: "ghost", onClick: () => go(-1) }, `← ${say("back", lang)}`),
    h("span", { class: "spacer" }),
    SKIPPABLE.has(step) ? h("button", { class: "ghost", onClick: skip }, say("skip", lang)) : null,
    step === "review" ? h("button", { onClick: finish }, `${say("finish", lang)} →`) : h("button", { onClick: () => go(1) }, `${say("next", lang)} →`)));
  return out;
}
