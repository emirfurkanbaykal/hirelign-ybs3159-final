import test from "node:test";
import assert from "node:assert/strict";
import * as e from "../js/cvedit.js";

const full = () => ({
  contact: { full_name: "Ada Lovelace", email: "ada@example.com", phone: null, location: "Bursa", linkedin_url: null, github_url: null, website_url: null },
  summary: "Engineer.",
  education: [{ institution: "Uni", degree: "BSc", field_of_study: "MIS", location: null, start_date: "2022-09", end_date: "2028", gpa: null, highlights: [] }],
  work_experience: [{ company: "Acme", job_title: "Dev", location: null, subtitle: "Team A", start_date: "2026-07", end_date: "Present", bullet_points: ["Built X", "Ran Y"] }],
  skills: { technical_skills: ["Python", "SQL"], soft_skills: [], categories: [{ name: "Languages", skills: ["Python"] }], user_attested: ["SQL"], user_attested_languages: ["Almanca"] },
  projects: [{ name: "P", description: "D", technologies: ["a"], url: null, role: "Lead", organization_or_supervisor: null, start_date: null, end_date: null, bullet_points: [] }],
  certifications: [{ name: "C", issuer: "I", date: "2025" }],
  languages: [{ name: "Almanca", proficiency: "Orta (B1)" }],
  leadership_and_volunteering: [{ organization: "Club", role: "Chair", start_date: "2024", end_date: null, bullet_points: ["Led"] }],
  references: [{ name: "Prof", title: null, organization: null, email: null, phone: null }],
});

test("pressing Save on an untouched CV changes nothing", () => {
  const cv = full();
  const built = e.buildCv(e.draftFromCv(cv));
  assert.deepEqual(built.errors, []);
  assert.ok(e.sameCv(built.cv, cv));
});

test("a key the CV never had stays out until the person fills it in", () => {
  const cv = full();
  delete cv.work_experience[0].subtitle; delete cv.leadership_and_volunteering; delete cv.references; delete cv.skills.categories; delete cv.skills.user_attested;
  const built = e.buildCv(e.draftFromCv(cv)).cv;
  assert.ok(!("subtitle" in built.work_experience[0]));
  assert.ok(!("leadership_and_volunteering" in built) && !("references" in built) && !("categories" in built.skills));
  const draft = e.draftFromCv(cv);
  draft.work_experience[0].subtitle = "Now filled";
  assert.equal(e.buildCv(draft).cv.work_experience[0].subtitle, "Now filled");
});

test("blank entries are dropped, and an entry that names nothing is an error", () => {
  const draft = e.draftFromCv(full());
  draft.certifications.push(e.blankEntry(e.SECTIONS.find((s) => s.key === "certifications")));
  assert.equal(e.buildCv(draft).cv.certifications.length, 1);
  const bad = e.blankEntry(e.SECTIONS.find((s) => s.key === "projects")); bad.description = "only a description";
  draft.projects.push(bad);
  const got = e.buildCv(draft, "en");
  assert.equal(got.cv, null);
  assert.match(got.errors[0], /Project 2: fill in the name/);
  assert.match(e.buildCv(draft, "tr").errors[0], /Proje 2: ad alanını doldur/);
});

test("dates: odd formats warn, never block; start after end warns", () => {
  const draft = e.draftFromCv(full());
  draft.work_experience[0].start_date = "July 2026";
  draft.education[0].start_date = "2029"; draft.education[0].end_date = "2028";
  const got = e.buildCv(draft);
  assert.ok(got.cv);
  assert.equal(got.warnings.length, 2);
  assert.equal(e.dateProblem("2026-07"), null);
  assert.equal(e.dateProblem("Devam ediyor"), null);
  assert.equal(e.dateProblem("2026-13"), "format");
});

test("lines: bullet symbols and blank lines go, each line is one point", () => {
  assert.deepEqual(e.cleanLines("• one\n\n- two\n  three  four \n*notabullet"), ["one", "two", "three four", "*notabullet"]);
});

test("a confirmed skill stays confirmed only while it is listed", () => {
  const draft = e.draftFromCv(full());
  assert.deepEqual(e.buildCv(draft).cv.skills.user_attested, ["SQL"]);
  draft.technical_skills = "Python";
  const cv = e.buildCv(draft).cv;
  assert.deepEqual(cv.skills.user_attested, []);
  assert.deepEqual(e.buildCv(draft).cv.skills.categories, [{ name: "Languages", skills: ["Python"] }]);
  draft.languages = []; 
  assert.deepEqual(e.buildCv(draft).cv.skills.user_attested_languages, []);
});

test("skills are split on lines and commas, once each, in any case", () => {
  assert.deepEqual(e.skillsFromText("Python, sql\nPYTHON\n  Docker  "), ["Python", "sql", "Docker"]);
});

test("limits are errors", () => {
  const draft = e.draftFromCv(full());
  draft.contact.full_name = "x".repeat(2001);
  draft.technical_skills = Array.from({ length: 101 }, (_, i) => `s${i}`).join("\n");
  draft.certifications = Array.from({ length: 51 }, (_, i) => ({ _extra: [], name: `c${i}`, issuer: "", date: "" }));
  const got = e.buildCv(draft);
  assert.equal(got.cv, null);
  assert.equal(got.errors.length, 3);
});

test("a CV from nothing has every key and fills in by hand", () => {
  const draft = e.draftFromCv(e.emptyCv());
  draft.contact.full_name = "  Ada   Lovelace ";
  draft.languages.push({ ...e.blankEntry(e.SECTIONS.find((s) => s.key === "languages")), name: "English", proficiency: "C1" });
  const cv = e.buildCv(draft).cv;
  assert.equal(cv.contact.full_name, "Ada Lovelace");
  assert.deepEqual(cv.languages, [{ name: "English", proficiency: "C1" }]);
  assert.deepEqual(Object.keys(cv), ["contact", "summary", "education", "work_experience", "skills", "projects", "certifications", "languages"]);
});

test("a summary of several lines is points; one line is a paragraph", () => {
  const draft = e.draftFromCv(full());
  draft.summary = "• a\n• b";
  assert.equal(e.buildCv(draft).cv.summary, "a\nb");
  draft.summary = "";
  assert.equal(e.buildCv(draft).cv.summary, null);
});
