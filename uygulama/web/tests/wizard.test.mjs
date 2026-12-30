import test from "node:test";
import assert from "node:assert/strict";
import { STEPS, stepProblems, prepareStep } from "../js/wizard.js";
import { draftFromCv, emptyCv, buildCv } from "../js/cvedit.js";

const fresh = () => draftFromCv(emptyCv());

test("the steps go from contact to review, and each section starts with one open entry", () => {
  assert.deepEqual(STEPS, ["contact", "education", "work_experience", "projects", "skills", "summary", "review"]);
  const draft = fresh();
  prepareStep(draft, "education");
  prepareStep(draft, "education");
  assert.equal(draft.education.length, 1);
});

test("contact needs a name and a way to reach the person, in the person's language", () => {
  const draft = fresh();
  assert.deepEqual(stepProblems(draft, "contact", "tr").errors, ["Ad soyadını yaz.", "E-posta veya telefon yaz."]);
  draft.contact.full_name = "Ayşe Yılmaz";
  draft.contact.email = "not-an-address";
  assert.deepEqual(stepProblems(draft, "contact", "en").errors, ["The e-mail address does not look right."]);
  draft.contact.email = "ayse@example.com";
  assert.deepEqual(stepProblems(draft, "contact", "en").errors, []);
});

test("a section is checked alone, and no experience is a valid answer", () => {
  const draft = fresh();
  prepareStep(draft, "work_experience");
  draft.work_experience[0].bullet_points = "Did things";  // neither company nor title
  assert.equal(stepProblems(draft, "work_experience", "en").errors.length, 1);
  assert.deepEqual(stepProblems(draft, "work_experience", "en", true).errors, []);
  assert.deepEqual(stepProblems(draft, "education", "en").errors, []);  // its problem is not here
});

test("skills need one, and fewer than five is only advice", () => {
  const draft = fresh();
  assert.equal(stepProblems(draft, "skills", "en").errors.length, 1);
  draft.technical_skills = "Excel\nSQL";
  const found = stepProblems(draft, "skills", "en");
  assert.deepEqual(found.errors, []);
  assert.equal(found.warnings.length, 1);
});

test("what the wizard builds is an ordinary CV", () => {
  const draft = fresh();
  Object.assign(draft.contact, { full_name: "Ayşe Yılmaz", email: "ayse@example.com" });
  prepareStep(draft, "education");
  Object.assign(draft.education[0], { institution: "ODTÜ", degree: "Lisans", field_of_study: "Bilgisayar Mühendisliği", end_date: "2027-06" });
  draft.technical_skills = "Python\nSQL";
  const built = buildCv(draft, "tr");
  assert.deepEqual(built.errors, []);
  assert.equal(built.cv.education[0].field_of_study, "Bilgisayar Mühendisliği");
  assert.deepEqual(built.cv.skills.technical_skills, ["Python", "SQL"]);
  assert.deepEqual(stepProblems(draft, "review", "tr").errors, []);
});
