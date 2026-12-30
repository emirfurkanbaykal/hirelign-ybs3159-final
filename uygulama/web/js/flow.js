// Pure logic of the interface (no DOM, no network): what the analysis offers for confirmation,
// how a confirmed skill or language enters the CV, which language the result is written in.
// It mirrors frontend/flow.py of the Streamlit client, and it is tested with `node --test`.

export const ATTESTED = "user_attested";
export const ATTESTED_LANGUAGES = "user_attested_languages";
export const MAX_SKILLS = 100;
export const MAX_SKILL_CHARS = 100;
export const MAX_ENTRIES = 50;
export const MAX_OTHER_REQUIREMENTS = 20;
export const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];

const TR_WORDS = { A1: "Başlangıç", A2: "Temel", B1: "Orta", B2: "Orta-üstü", C1: "İleri", C2: "Üst düzey" };
const EN_WORDS = { A1: "Beginner", A2: "Elementary", B1: "Intermediate", B2: "Upper-intermediate", C1: "Advanced", C2: "Proficient" };
const LANGUAGES = {
  english: ["English", "İngilizce", ["english", "ingilizce"]],
  german: ["German", "Almanca", ["german", "almanca", "deutsch"]],
  french: ["French", "Fransızca", ["french", "fransizca", "francais"]],
  spanish: ["Spanish", "İspanyolca", ["spanish", "ispanyolca", "espanol"]],
  italian: ["Italian", "İtalyanca", ["italian", "italyanca", "italiano"]],
  russian: ["Russian", "Rusça", ["russian", "rusca"]],
  arabic: ["Arabic", "Arapça", ["arabic", "arapca"]],
  turkish: ["Turkish", "Türkçe", ["turkish", "turkce"]],
  japanese: ["Japanese", "Japonca", ["japanese", "japonca"]],
  chinese: ["Chinese", "Çince", ["chinese", "mandarin", "cince"]],
  korean: ["Korean", "Korece", ["korean", "korece"]],
  portuguese: ["Portuguese", "Portekizce", ["portuguese", "portekizce"]],
  dutch: ["Dutch", "Felemenkçe", ["dutch", "hollandaca", "felemenkce"]],
  persian: ["Persian", "Farsça", ["persian", "farsca", "farsi"]],
  polish: ["Polish", "Lehçe", ["polish", "lehce", "polonyaca"]],
};

const oneLine = (text) => String(text).split(/\s+/).filter(Boolean).join(" ");
const fold = (text) =>
  String(text).replaceAll("İ", "i").replaceAll("I", "ı").toLowerCase()
    .replace(/[çğıöşüâîû]/g, (c) => "cgiosuaiu"["çğıöşüâîû".indexOf(c)]).trim();
const clone = (value) => JSON.parse(JSON.stringify(value));
const listed = (cv, key) => {
  const items = cv && cv.skills && Array.isArray(cv.skills[key]) ? cv.skills[key] : [];
  return items.filter((item) => typeof item === "string");
};

export function languageKey(name) {
  const folded = fold(String(name).split(/[(\-–,:/]/)[0]);
  for (const [key, [, , names]] of Object.entries(LANGUAGES)) if (names.includes(folded)) return key;
  return null;
}

function entries(languages) {
  return (languages || [])
    .filter((item) => item && typeof item.name === "string")
    .map((item) => [item.name, typeof item.proficiency === "string" ? item.proficiency : ""]);
}

function cvIsTurkish(languages) {
  return entries(languages).some(([name]) => {
    const key = languageKey(name);
    return key !== null && fold(name) === fold(LANGUAGES[key][1]) && fold(name) !== fold(LANGUAGES[key][0]);
  });
}

export function nameInCvStyle(postingName, languages) {
  const key = languageKey(postingName);
  return key !== null && cvIsTurkish(languages) ? LANGUAGES[key][1] : String(postingName).trim();
}

export function levelText(level, languages) {
  if (!LEVELS.includes(level)) throw new Error("the level must be one of A1 to C2");
  const list = entries(languages);
  const styled = list
    .map(([, p]) => /^(.*?)\s*\(\s*([ABC][12])\s*\)\s*$/i.exec(p.trim()))
    .filter(Boolean);
  if (list.some(([, p]) => LEVELS.includes(p.trim().toUpperCase())) && styled.length === 0) return level;
  for (const m of styled) if (m[2].toUpperCase() === level && m[1].trim()) return `${m[1].trim()} (${level})`;
  const turkishWords = new Set([...Object.values(TR_WORDS).map(fold), "ana dil"]);
  const turkish = cvIsTurkish(languages) || styled.some((m) => turkishWords.has(fold(m[1])));
  return `${(turkish ? TR_WORDS : EN_WORDS)[level]} (${level})`;
}

export function missingSkills(analysis, cv) {
  if (!analysis || !cv) return [];
  const bd = analysis.scoring && analysis.scoring.breakdown;
  let gaps = bd && Array.isArray(bd.gaps) ? [...bd.gaps] : [];
  if (gaps.length === 0) {
    gaps = (analysis.scoring.missing_critical_skills || []).map((r) => ({ requirement: r, kind: "mandatory", type: "skill" }));
    gaps.push(...(analysis.scoring.improvable_points || []).map((r) => ({ requirement: r, kind: "preferred", type: "skill" })));
  }
  gaps.sort((a, b) => (a.kind !== "mandatory") - (b.kind !== "mandatory"));
  const have = new Set(listed(cv, "technical_skills").map((s) => s.toLowerCase()));
  const offered = [];
  for (const gap of gaps) {
    const name = oneLine(gap.requirement || "");
    if ((gap.type || "skill") !== "skill") continue;
    if (!name || name.length > MAX_SKILL_CHARS || have.has(name.toLowerCase())) continue;
    have.add(name.toLowerCase());
    offered.push({ name, kind: gap.kind });
  }
  return offered;
}

export function otherRequirements(analysis) {
  const raw = analysis && analysis.job && analysis.job.other_requirements;
  const out = [];
  for (const item of Array.isArray(raw) ? raw : []) {
    const text = typeof item === "string" ? oneLine(item) : "";
    if (text && !out.includes(text)) out.push(text);
  }
  return out.slice(0, MAX_OTHER_REQUIREMENTS);
}

export function missingLanguages(analysis) {
  const bd = analysis && analysis.scoring && analysis.scoring.breakdown;
  const gaps = (bd && bd.gaps ? bd.gaps : []).filter((g) => g.type === "language");
  gaps.sort((a, b) => (a.kind !== "mandatory") - (b.kind !== "mandatory"));
  const offers = [];
  const seen = new Set();
  for (const gap of gaps) {
    const label = oneLine(gap.requirement || "");
    const m = /^(.*?)\s*\(([ABC][12])\)\s*$/.exec(label);
    const name = m ? m[1] : label;
    const level = m ? m[2] : null;
    const key = languageKey(name) || name.toLowerCase();
    if (!name || name.length > MAX_SKILL_CHARS || seen.has(key)) continue;
    seen.add(key);
    offers.push({ name, level, kind: gap.kind });
  }
  return offers;
}

export function confirmSkills(cv, analysis, names) {
  const offered = new Map(missingSkills(analysis, cv).map((o) => [o.name.toLowerCase(), o.name]));
  const wanted = [];
  for (const raw of names) {
    const match = offered.get(oneLine(raw).toLowerCase());
    if (match && !wanted.includes(match)) wanted.push(match);
  }
  const room = Math.max(MAX_SKILLS - listed(cv, "technical_skills").length, 0);
  const take = wanted.slice(0, room);
  if (take.length === 0) return { cv, added: 0 };
  const updated = clone(cv);
  const skills = updated.skills && typeof updated.skills === "object" ? updated.skills : {};
  skills.technical_skills = [...listed(updated, "technical_skills"), ...take];
  skills[ATTESTED] = [...listed(updated, ATTESTED), ...take];
  updated.skills = skills;
  return { cv: updated, added: take.length };
}

export function confirmLanguages(cv, analysis, picks) {
  const offered = new Map(missingLanguages(analysis).map((o) => [o.name.toLowerCase(), o]));
  const updated = clone(cv);
  const languages = Array.isArray(updated.languages) ? [...updated.languages] : [];
  const confirmed = listed(updated, ATTESTED_LANGUAGES);
  let added = 0;
  for (const [name, level] of Object.entries(picks)) {
    const offer = offered.get(oneLine(name).toLowerCase());
    if (!offer || !LEVELS.includes(level)) continue;
    const key = languageKey(offer.name) || offer.name.toLowerCase();
    const text = levelText(level, languages);
    const position = languages.findIndex(
      (item) => item && typeof item.name === "string" && (languageKey(item.name) || item.name.toLowerCase()) === key,
    );
    let written;
    if (position >= 0) {
      languages[position] = { ...languages[position], proficiency: text };
      written = String(languages[position].name);
    } else if (languages.length < MAX_ENTRIES) {
      written = nameInCvStyle(offer.name, languages);
      languages.push({ name: written, proficiency: text });
    } else continue;
    if (!confirmed.some((c) => c.toLowerCase() === written.toLowerCase())) confirmed.push(written);
    added += 1;
  }
  if (added === 0) return { cv, added: 0 };
  updated.languages = languages;
  const skills = updated.skills && typeof updated.skills === "object" ? updated.skills : {};
  skills[ATTESTED_LANGUAGES] = confirmed;
  updated.skills = skills;
  return { cv: updated, added };
}

export function confirmedCount(cv) {
  return listed(cv, ATTESTED).length + listed(cv, ATTESTED_LANGUAGES).length;
}

const TR_STOP = new Set(["ve", "ile", "için", "bir", "bu", "da", "de", "olan", "olarak", "veya", "gibi", "daha", "çok", "ise", "ancak", "sahip", "bulunan", "tercihen", "deneyim", "deneyimi", "çalışma", "arayan", "aranan", "nitelikler", "takım", "ekip", "bilgi", "ilgili", "üniversite", "mezun"]);
const EN_STOP = new Set(["the", "and", "with", "for", "of", "to", "in", "is", "are", "you", "we", "our", "your", "will", "be", "as", "or", "on", "at", "by", "experience", "skills", "team", "work", "working", "strong", "knowledge", "ability", "required", "preferred", "years"]);

// "tr", "en", or null when the text is too short or too even to tell.
export function detectLanguage(text) {
  const words = String(text).toLocaleLowerCase("tr").match(/[a-zçğıöşü]+/g) || [];
  if (words.length < 8) return null;
  let tr = 0;
  let en = 0;
  for (const w of words) {
    if (TR_STOP.has(w)) tr += 1;
    if (EN_STOP.has(w)) en += 1;
  }
  const letters = (String(text).match(/[çğıöşüÇĞİÖŞÜ]/g) || []).length;
  tr += Math.floor((letters * 10) / words.length);
  if (tr === en) return null;
  return tr > en ? "tr" : "en";
}

// The language the CV is written in (its sentences, not its names), or null when that is not clear.
export function cvLanguage(cv) {
  if (!cv) return null;
  const entries = [...(cv.work_experience || []), ...(cv.projects || []), ...(cv.leadership_and_volunteering || [])];
  return detectLanguage([cv.summary, ...entries.flatMap((e) => [e.description, ...(e.bullet_points || [])])].filter(Boolean).join(" "));
}

// choice: "auto" | "tr" | "en"; jobLanguage: what detectLanguage found in the posting.
export function resultLanguage(choice, jobLanguage, uiLanguage) {
  if (choice === "tr" || choice === "en") return choice;
  return jobLanguage || uiLanguage || "en";
}

export function hasReferences(cv) {
  return Boolean(cv && Array.isArray(cv.references) && cv.references.length > 0);
}

// A place in the CV, as the server names it (work_experience[0].bullet_points[1]), in words.
const PLACES = {
  summary: ["Summary", "Özet"],
  work_experience: ["Experience", "Deneyim"],
  projects: ["Project", "Proje"],
  education: ["Education", "Eğitim"],
  skills: ["Skills", "Beceriler"],
  leadership: ["Leadership", "Liderlik"],
  certifications: ["Certificate", "Sertifika"],
  languages: ["Languages", "Diller"],
};
const PARTS = {
  bullet_points: ["bullet", "madde"],
  description: ["description", "açıklama"],
  job_title: ["title", "unvan"],
  technologies: ["technologies", "teknolojiler"],
};
export function placeName(path, lang = "tr") {
  const i = lang === "tr" ? 1 : 0;
  const words = [];
  for (const piece of String(path).split(".")) {
    const m = piece.match(/^([a-z_]+)(?:\[(\d+)\])?$/);
    if (!m) return String(path);
    const label = (PLACES[m[1]] || PARTS[m[1]] || [m[1].replace(/_/g, " "), m[1].replace(/_/g, " ")])[i];
    words.push(m[2] === undefined ? label : `${label} ${Number(m[2]) + 1}`);
  }
  return words.join(", ");
}

// The change of the match score, in the language of the page (not of the result).
export function scoreChangeText(uplift, lang = "tr") {
  const { original_score: before, optimized_score: after, delta } = uplift;
  if (lang === "tr") {
    return delta === 0 ? `Uyum skorun değişmedi (%${before}).` : `Uyum skorun %${before} → %${after}: ${delta > 0 ? "+" : ""}${delta} puan.`;
  }
  return delta === 0 ? `Your match score did not change (${before}%).` : `Your match score went from ${before}% to ${after}%: ${delta > 0 ? "+" : ""}${delta} points.`;
}
