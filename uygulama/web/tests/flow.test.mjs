// Run with: node --test web/tests   (the logic of the interface: no browser needed)
import test from "node:test";
import assert from "node:assert/strict";
import * as f from "../js/flow.js";

const gap = (requirement, kind = "mandatory", type = "skill") => ({ requirement, kind, type, similarity: 0 });
const analysis = (gaps, extra = {}) => ({ scoring: { breakdown: { gaps }, missing_critical_skills: [], improvable_points: [] }, job: {}, ...extra });
const cv = (extra = {}) => ({ skills: { technical_skills: ["Python"] }, languages: [], ...extra });

test("missing skills: required first, no duplicates, no skill the CV has, no languages", () => {
  const a = analysis([gap("Docker", "preferred"), gap("python"), gap("Kubernetes"), gap("Docker"), gap("English (B2)", "mandatory", "language")]);
  assert.deepEqual(f.missingSkills(a, cv()).map((o) => o.name), ["Kubernetes", "Docker"]);
});

test("missing skills falls back to the two lists when there are no gaps", () => {
  const a = { scoring: { breakdown: null, missing_critical_skills: ["Go"], improvable_points: ["Rust"] }, job: {} };
  assert.deepEqual(f.missingSkills(a, cv()).map((o) => o.kind), ["mandatory", "preferred"]);
});

test("a skill that is too long to be a skill is never offered", () => {
  assert.deepEqual(f.missingSkills(analysis([gap("x".repeat(101))]), cv()), []);
});

test("confirming a skill adds it once, marks it, and changes nothing else", () => {
  const a = analysis([gap("Docker")]);
  const before = cv();
  const { cv: after, added } = f.confirmSkills(before, a, ["docker", "Not offered", "Docker"]);
  assert.equal(added, 1);
  assert.deepEqual(after.skills.technical_skills, ["Python", "Docker"]);
  assert.deepEqual(after.skills.user_attested, ["Docker"]);
  assert.deepEqual(before.skills.technical_skills, ["Python"]); // the original is untouched
});

test("a skill that was not offered is refused", () => {
  assert.equal(f.confirmSkills(cv(), analysis([gap("Docker")]), ["Kubernetes"]).added, 0);
});

test("the skill list is full at MAX_SKILLS", () => {
  const full = cv({ skills: { technical_skills: Array.from({ length: f.MAX_SKILLS }, (_, i) => `s${i}`) } });
  assert.equal(f.confirmSkills(full, analysis([gap("Docker")]), ["Docker"]).added, 0);
});

test("missing languages: the level asked is parsed, each language once", () => {
  const a = analysis([gap("English (B2)", "mandatory", "language"), gap("English", "preferred", "language"), gap("Almanca", "preferred", "language")]);
  assert.deepEqual(f.missingLanguages(a).map((o) => [o.name, o.level]), [["English", "B2"], ["Almanca", null]]);
});

test("a confirmed language needs a level from A1 to C2 and is written in the CV's own style", () => {
  const a = analysis([gap("German (B1)", "mandatory", "language")]);
  const turkish = cv({ languages: [{ name: "İngilizce", proficiency: "Orta-üstü (B2)" }] });
  assert.equal(f.confirmLanguages(turkish, a, { German: "" }).added, 0);
  assert.equal(f.confirmLanguages(turkish, a, { German: "Z9" }).added, 0);
  const { cv: after, added } = f.confirmLanguages(turkish, a, { German: "B1" });
  assert.equal(added, 1);
  assert.deepEqual(after.languages.at(-1), { name: "Almanca", proficiency: "Orta (B1)" });
  assert.deepEqual(after.skills.user_attested_languages, ["Almanca"]);
});

test("a language the CV already lists gets the new level", () => {
  const a = analysis([gap("English (C1)", "mandatory", "language")]);
  const before = cv({ languages: [{ name: "English", proficiency: "B2" }] });
  const { cv: after } = f.confirmLanguages(before, a, { English: "C1" });
  assert.deepEqual(after.languages, [{ name: "English", proficiency: "C1" }]);
});

test("level text copies the CV's word, or uses bare codes", () => {
  assert.equal(f.levelText("B2", [{ name: "x", proficiency: "Upper (B2)" }]), "Upper (B2)");
  assert.equal(f.levelText("C1", [{ name: "x", proficiency: "B2" }]), "C1");
  assert.equal(f.levelText("A2", []), "Elementary (A2)");
  assert.throws(() => f.levelText("D1", []));
});

test("other requirements: one line each, once, at most 20", () => {
  const a = { job: { other_requirements: ["  A   degree ", "A degree", 5, ...Array.from({ length: 30 }, (_, i) => `r${i}`)] } };
  const got = f.otherRequirements(a);
  assert.equal(got[0], "A degree");
  assert.equal(got.length, f.MAX_OTHER_REQUIREMENTS);
});

test("language detection", () => {
  assert.equal(f.detectLanguage("Python bilen, takım çalışmasına yatkın ve deneyimli bir mühendis arayan ekibimiz için"), "tr");
  assert.equal(f.detectLanguage("We are looking for an engineer with strong skills and experience to join our team"), "en");
  assert.equal(f.detectLanguage("too short"), null);
});

test("the result language follows the choice, then the posting, then the interface", () => {
  assert.equal(f.resultLanguage("tr", "en", "en"), "tr");
  assert.equal(f.resultLanguage("auto", "en", "tr"), "en");
  assert.equal(f.resultLanguage("auto", null, "tr"), "tr");
});

test("confirmed count and references", () => {
  assert.equal(f.confirmedCount({ skills: { user_attested: ["a"], user_attested_languages: ["b", "c"] } }), 3);
  assert.equal(f.hasReferences({ references: [{ name: "x" }] }), true);
  assert.equal(f.hasReferences({ references: [] }), false);
});

test("a place in the CV is named in words, in the language of the page", () => {
  assert.equal(f.placeName("work_experience[0].bullet_points[1]", "tr"), "Deneyim 1, madde 2");
  assert.equal(f.placeName("summary", "tr"), "Özet");
  assert.equal(f.placeName("projects[2].description", "en"), "Project 3, description");
  assert.equal(f.placeName("odd path!", "tr"), "odd path!");
});

test("the score change is said in the language of the page", () => {
  assert.equal(f.scoreChangeText({ original_score: 93, optimized_score: 93, delta: 0 }, "tr"), "Uyum skorun değişmedi (%93).");
  assert.equal(f.scoreChangeText({ original_score: 70, optimized_score: 78, delta: 8 }, "tr"), "Uyum skorun %70 → %78: +8 puan.");
  assert.equal(f.scoreChangeText({ original_score: 70, optimized_score: 78, delta: 8 }, "en"), "Your match score went from 70% to 78%: +8 points.");
});

test("the language of a CV is that of its sentences, not of its names", () => {
  const cv = { contact: { full_name: "Öykü Çağrı Şığın" }, summary: "Student with experience in machine learning.", education: [{ institution: "Örnek Üniversitesi" }], projects: [{ name: "Çiçek", bullet_points: ["Built a dashboard for the sales team and wrote the reports."] }] };
  assert.equal(f.cvLanguage(cv), "en");
  assert.equal(f.cvLanguage({ summary: "Veri analizi ve raporlama için bir ekip ile çalışan öğrenci." }), "tr");
  assert.equal(f.cvLanguage({ summary: null }), null);
  assert.equal(f.cvLanguage(null), null);
});
