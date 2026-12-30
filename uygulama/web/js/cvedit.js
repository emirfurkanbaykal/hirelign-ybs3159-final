// The CV form without the form: from a CV to a draft the person edits (every field a string), and
// from the draft back to a CV with the exact shape of the schema, or the reasons it cannot be made.
// It mirrors frontend/cv_edit.py of the Streamlit client and is tested with `node --test`.

export const MAX_TEXT_CHARS = 2000;
export const MAX_LINE_CHARS = 1000;
export const MAX_LINES = 50;
export const MAX_SKILLS = 100;
export const MAX_SKILL_CHARS = 100;
export const MAX_ENTRIES = 50;
const PRESENT = new Set(["present", "current", "ongoing", "devam ediyor", "halen", "günümüz"]);
const BULLET = /^\s*(?:[•·▪●◦‣–—]|[-*](?=\s))\s*/;
const YEAR = /^(\d{4})$/;
const YEAR_MONTH = /^(\d{4})-(0[1-9]|1[0-2])$/;

// label: [English, Turkish]. kind: text | long | lines | date. optional: a key of schema v2.
const f = (key, en, tr, kind = "text", optional = false) => ({ key, label: [en, tr], kind, optional });
export const CONTACT_FIELDS = [
  f("full_name", "Full name", "Ad soyad"), f("email", "E-mail", "E-posta"), f("phone", "Phone", "Telefon"),
  f("location", "Location", "Konum"), f("linkedin_url", "LinkedIn URL", "LinkedIn adresi"),
  f("github_url", "GitHub URL", "GitHub adresi"), f("website_url", "Website URL", "Web sitesi"),
];
export const SKILL_LISTS = [["technical_skills", "Technical skills", "Teknik yetenekler"], ["soft_skills", "Soft skills", "Kişisel yetenekler"]];
const ONE_PER_LINE = ["(one point per line)", "(her satıra bir madde)"];
export const SECTIONS = [
  { key: "work_experience", title: ["Work experience", "İş deneyimi"], singular: ["work experience entry", "iş deneyimi kaydı"], identify: ["company", "job_title"], optional: false,
    fields: [f("company", "Company", "Şirket"), f("job_title", "Job title", "Unvan"), f("subtitle", "Subtitle (team, topic, supervisor)", "Alt başlık (ekip, konu, danışman)", "text", true),
      f("location", "Location", "Konum"), f("start_date", "Start date", "Başlangıç", "date"), f("end_date", "End date", "Bitiş", "date"),
      f("bullet_points", "What you did", "Ne yaptın", "lines")] },
  { key: "education", title: ["Education", "Eğitim"], singular: ["education entry", "eğitim kaydı"], identify: ["institution", "degree", "field_of_study"], optional: false,
    fields: [f("institution", "Institution", "Kurum"), f("degree", "Degree", "Derece"), f("field_of_study", "Field of study", "Bölüm"), f("location", "Location", "Konum"),
      f("start_date", "Start date", "Başlangıç", "date"), f("end_date", "End date", "Bitiş", "date"), f("gpa", "GPA", "Not ortalaması"), f("highlights", "Notes", "Notlar", "lines")] },
  { key: "projects", title: ["Projects", "Projeler"], singular: ["project", "proje"], identify: ["name"], optional: false,
    fields: [f("name", "Name", "Ad"), f("role", "Your role", "Rolün", "text", true), f("organization_or_supervisor", "Organization or supervisor", "Kurum veya danışman", "text", true),
      f("start_date", "Start date", "Başlangıç", "date", true), f("end_date", "End date", "Bitiş", "date", true), f("url", "Link", "Bağlantı"),
      f("description", "Description", "Açıklama", "long"), f("technologies", "Technologies", "Teknolojiler", "lines"), f("bullet_points", "What you did", "Ne yaptın", "lines")] },
  { key: "certifications", title: ["Certifications", "Sertifikalar"], singular: ["certification", "sertifika"], identify: ["name"], optional: false,
    fields: [f("name", "Name", "Ad"), f("issuer", "Issuer", "Veren kurum"), f("date", "Date", "Tarih", "date")] },
  { key: "languages", title: ["Languages", "Diller"], singular: ["language", "dil"], identify: ["name"], optional: false,
    fields: [f("name", "Language", "Dil"), f("proficiency", "Level", "Seviye")] },
  { key: "leadership_and_volunteering", title: ["Leadership and volunteering", "Liderlik ve gönüllülük"], singular: ["leadership or volunteering role", "liderlik veya gönüllülük görevi"], identify: ["organization", "role"], optional: true,
    fields: [f("organization", "Organization", "Kurum"), f("role", "Role", "Görev"), f("start_date", "Start date", "Başlangıç", "date"), f("end_date", "End date", "Bitiş", "date"), f("bullet_points", "What you did", "Ne yaptın", "lines")] },
  { key: "references", title: ["References", "Referanslar"], singular: ["reference", "referans"], identify: ["name"], optional: true,
    fields: [f("name", "Name", "Ad"), f("title", "Title", "Unvan"), f("organization", "Organization", "Kurum"), f("email", "E-mail", "E-posta"), f("phone", "Phone", "Telefon")] },
];
export { ONE_PER_LINE };

const MESSAGES = {
  tooLong: ["{where}: longer than {n} characters.", "{where}: {n} karakterden uzun."],
  lines: ["{where}: at most {n} lines.", "{where}: en fazla {n} satır."],
  lineLong: ["{where}: a line is longer than {n} characters.", "{where}: bir satır {n} karakterden uzun."],
  identify: ["{where}: fill in the {names}, or remove the entry.", "{where}: {names} alanını doldur ya da kaydı sil."],
  or: [" or ", " veya "],
  entries: ["{where}: at most {n} entries.", "{where}: en fazla {n} kayıt."],
  skills: ["{where}: at most {n} skills.", "{where}: en fazla {n} yetenek."],
  skillLong: ["{where}: a skill is longer than {n} characters.", "{where}: bir yetenek {n} karakterden uzun."],
  date: ["{where} ({v}): the safest format is YYYY-MM (or YYYY, or Present); another format may not be read as a date.", "{where} ({v}): en güvenli biçim YYYY-AA (veya YYYY, veya Devam ediyor); başka bir biçim tarih olarak okunmayabilir."],
  order: ["{where}: it starts after it ends.", "{where}: bitişten sonra başlıyor."],
  contact: ["Contact", "İletişim"], summary: ["Summary", "Özet"],
};
function msg(key, lang, vars = {}) {
  let text = MESSAGES[key][lang === "tr" ? 1 : 0];
  for (const [k, v] of Object.entries(vars)) text = text.replaceAll(`{${k}}`, String(v));
  return text;
}
const idx = (lang) => (lang === "tr" ? 1 : 0);
const oneLine = (text) => String(text).split(/\s+/).filter(Boolean).join(" ");
const cleanText = (value, kind) => {
  if (typeof value !== "string") return null;
  const cleaned = kind === "long" ? value.trim() : oneLine(value);
  return cleaned || null;
};
export function cleanLines(value) {
  const raw = typeof value === "string" ? value.split(/\r?\n/) : Array.isArray(value) ? value : [];
  const out = [];
  for (const item of raw) {
    if (typeof item !== "string") continue;
    const text = oneLine(item.replace(BULLET, ""));
    if (text) out.push(text);
  }
  return out;
}
export function skillsFromText(value) {
  const out = []; const seen = new Set();
  for (const raw of Array.isArray(value) ? value : String(value ?? "").split(/\r?\n|,/)) {
    const skill = oneLine(String(raw));
    if (skill && !seen.has(skill.toLowerCase())) { seen.add(skill.toLowerCase()); out.push(skill); }
  }
  return out;
}
export function dateProblem(text) {
  const v = text.trim();
  return YEAR.test(v) || YEAR_MONTH.test(v) || PRESENT.has(v.toLowerCase()) ? null : "format";
}
function dateKey(text) {
  if (text == null) return null;
  let m = YEAR.exec(text); if (m) return [Number(m[1]), 0];
  m = YEAR_MONTH.exec(text); if (m) return [Number(m[1]), Number(m[2])];
  return null;
}
const str = (value) => (typeof value === "string" ? value : "");
const asList = (value) => (Array.isArray(value) ? value.filter((x) => typeof x === "string") : []);

export function emptyCv() {
  return { contact: Object.fromEntries(CONTACT_FIELDS.map((c) => [c.key, null])), summary: null, education: [], work_experience: [],
    skills: { technical_skills: [], soft_skills: [] }, projects: [], certifications: [], languages: [] };
}

// CV -> draft: every field a string, the lines of a field joined by newlines, plus what the CV had.
export function draftFromCv(cv) {
  const source = cv && typeof cv === "object" ? cv : {};
  const contact = source.contact || {};
  const skills = source.skills && typeof source.skills === "object" ? source.skills : {};
  const draft = {
    contact: Object.fromEntries(CONTACT_FIELDS.map((c) => [c.key, str(contact[c.key])])),
    summary: str(source.summary),
    technical_skills: asList(skills.technical_skills).join("\n"),
    soft_skills: asList(skills.soft_skills).join("\n"),
    groups: Array.isArray(skills.categories) ? skills.categories : [],
    extra: {
      groups: "categories" in skills, attested: asList(skills.user_attested), attestedKey: "user_attested" in skills,
      attestedLanguages: asList(skills.user_attested_languages), attestedLanguagesKey: "user_attested_languages" in skills,
      sections: SECTIONS.filter((s) => s.optional && s.key in source).map((s) => s.key),
    },
  };
  for (const spec of SECTIONS) {
    draft[spec.key] = (Array.isArray(source[spec.key]) ? source[spec.key] : []).filter((e) => e && typeof e === "object").map((entry) => {
      const row = { _extra: spec.fields.filter((fl) => fl.optional && fl.key in entry).map((fl) => fl.key) };
      for (const fl of spec.fields) row[fl.key] = fl.kind === "lines" ? asList(entry[fl.key]).join("\n") : str(entry[fl.key]);
      return row;
    });
  }
  return draft;
}
export function blankEntry(spec) {
  const row = { _extra: [] };
  for (const fl of spec.fields) row[fl.key] = "";
  return row;
}
const isBlank = (entry, spec) => spec.fields.every((fl) => (fl.kind === "lines" ? cleanLines(entry[fl.key]).length === 0 : cleanText(entry[fl.key], fl.kind) === null));

function buildEntry(entry, spec, label, lang, errors, warnings) {
  const built = {};
  for (const fl of spec.fields) {
    const where = `${label}, ${fl.label[idx(lang)].toLowerCase()}`;
    if (fl.kind === "lines") {
      const lines = cleanLines(entry[fl.key]);
      if (lines.length > MAX_LINES) errors.push(msg("lines", lang, { where, n: MAX_LINES }));
      if (lines.some((l) => l.length > MAX_LINE_CHARS)) errors.push(msg("lineLong", lang, { where, n: MAX_LINE_CHARS }));
      built[fl.key] = lines;
      continue;
    }
    const text = cleanText(entry[fl.key], fl.kind);
    if (text !== null && text.length > MAX_TEXT_CHARS) errors.push(msg("tooLong", lang, { where, n: MAX_TEXT_CHARS }));
    if (text !== null && fl.kind === "date" && dateProblem(text)) warnings.push(msg("date", lang, { where, v: text }));
    built[fl.key] = text;
  }
  if (!spec.identify.some((k) => built[k])) {
    const names = spec.identify.map((k) => spec.fields.find((fl) => fl.key === k).label[idx(lang)].toLowerCase()).join(msg("or", lang));
    errors.push(msg("identify", lang, { where: label, names }));
  }
  const start = dateKey(built.start_date); const end = dateKey(built.end_date);
  if (start && end && (start[0] > end[0] || (start[0] === end[0] && start[1] > end[1]))) warnings.push(msg("order", lang, { where: label }));
  const had = new Set(asList(entry._extra));
  for (const fl of spec.fields) if (fl.optional && built[fl.key] === null && !had.has(fl.key)) delete built[fl.key];
  return built;
}

export function confirmedStillListed(confirmed, listed) {
  const present = new Set(listed.map((s) => s.toLowerCase()));
  const kept = [];
  for (const skill of confirmed) {
    const key = skill.toLowerCase();
    if (present.has(key) && !kept.some((k) => k.toLowerCase() === key)) kept.push(skill);
  }
  return kept;
}

// draft -> {cv, errors, warnings}: cv is null if a rule is broken.
export function buildCv(draft, lang = "en") {
  const errors = []; const warnings = [];
  const contactIn = draft.contact || {};
  const contact = {};
  for (const c of CONTACT_FIELDS) {
    const text = cleanText(contactIn[c.key], "text");
    if (text !== null && text.length > MAX_TEXT_CHARS) errors.push(msg("tooLong", lang, { where: `${msg("contact", lang)}, ${c.label[idx(lang)].toLowerCase()}`, n: MAX_TEXT_CHARS }));
    contact[c.key] = text;
  }
  const summaryLines = cleanLines(draft.summary);
  const summaryWhere = msg("summary", lang);
  if (summaryLines.length > 1) {
    if (summaryLines.length > MAX_LINES) errors.push(msg("lines", lang, { where: summaryWhere, n: MAX_LINES }));
    if (summaryLines.some((l) => l.length > MAX_LINE_CHARS)) errors.push(msg("lineLong", lang, { where: summaryWhere, n: MAX_LINE_CHARS }));
  }
  const summary = summaryLines.join("\n") || null;
  if (summary !== null && summary.length > MAX_TEXT_CHARS) errors.push(msg("tooLong", lang, { where: summaryWhere, n: MAX_TEXT_CHARS }));

  const skills = {};
  for (const [key, en, tr] of SKILL_LISTS) {
    skills[key] = skillsFromText(draft[key]);
    const where = lang === "tr" ? tr : en;
    if (skills[key].length > MAX_SKILLS) errors.push(msg("skills", lang, { where, n: MAX_SKILLS }));
    if (skills[key].some((s) => s.length > MAX_SKILL_CHARS)) errors.push(msg("skillLong", lang, { where, n: MAX_SKILL_CHARS }));
  }
  const extra = draft.extra || {};
  const cv = { contact, summary };
  for (const spec of SECTIONS) {
    const built = [];
    (Array.isArray(draft[spec.key]) ? draft[spec.key] : []).forEach((entry, i) => {
      if (!entry || entry._remove || isBlank(entry, spec)) return;
      const label = `${spec.singular[idx(lang)].replace(/^./, (c) => c.toLocaleUpperCase(lang))} ${i + 1}`;
      built.push(buildEntry(entry, spec, label, lang, errors, warnings));
    });
    if (built.length > MAX_ENTRIES) errors.push(msg("entries", lang, { where: spec.title[idx(lang)], n: MAX_ENTRIES }));
    cv[spec.key] = built;
  }
  // skill groups: the technical list is the truth, a skill taken out of it leaves its group
  const listed = new Set(skills.technical_skills.map((s) => s.toLowerCase()));
  const groups = [];
  for (const g of Array.isArray(draft.groups) ? draft.groups : []) {
    const name = g && typeof g.name === "string" ? oneLine(g.name) : "";
    const kept = asList(g && g.skills).filter((s) => listed.has(s.toLowerCase()));
    if (name && kept.length) groups.push({ name, skills: kept });
  }
  if (groups.length || extra.groups === true) skills.categories = groups;
  const attested = confirmedStillListed(asList(extra.attested), skills.technical_skills);
  if (attested.length || extra.attestedKey === true) skills.user_attested = attested;
  const spoken = confirmedStillListed(asList(extra.attestedLanguages), cv.languages.map((l) => String(l.name || "")));
  if (spoken.length || extra.attestedLanguagesKey === true) skills.user_attested_languages = spoken;
  const had = new Set(asList(extra.sections));
  const ordered = { contact: cv.contact, summary: cv.summary, education: cv.education, work_experience: cv.work_experience, skills, projects: cv.projects, certifications: cv.certifications, languages: cv.languages };
  for (const spec of SECTIONS) if (spec.optional && (cv[spec.key].length || had.has(spec.key))) ordered[spec.key] = cv[spec.key];
  return errors.length ? { cv: null, errors, warnings } : { cv: ordered, errors: [], warnings };
}

const canonical = (value) =>
  Array.isArray(value) ? value.map(canonical)
    : value && typeof value === "object" ? Object.fromEntries(Object.keys(value).sort().map((k) => [k, canonical(value[k])]))
      : value;
// Same content, whatever the order of the keys.
export function sameCv(a, b) {
  return JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));
}
