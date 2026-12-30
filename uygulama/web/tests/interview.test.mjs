import test from "node:test";
import assert from "node:assert/strict";
import { moreBody, feedbackBody, wordCount, blankInterview, normalize, matchCategory, gapSkills, shortcuts, visibleQuestions, safeSponsor, LEVELS } from "../js/interview.js";

// What GET /api/v1/interview/pool gives (only the fields the page reads).
const CATS = [
  { id: "python", title: "Python", aliases: ["python", "django", "fastapi"] },
  { id: "sql", title: "SQL", aliases: ["sql", "postgresql", "veri tabanı", "database"] },
  { id: "aws", title: "AWS", aliases: ["aws", "amazon web services"] },
  { id: "kubernetes", title: "Kubernetes ve Docker", aliases: ["kubernetes", "k8s", "docker"] },
  { id: "data", title: "Veri analizi", aliases: ["veri analizi", "data analysis", "pandas"] },
  { id: "figma", title: "Figma ve UI/UX tasarımı", aliases: ["figma", "ui", "ux", "ui/ux"] },
  { id: "git", title: "Git", aliases: ["git", "github"] },
];

const analysis = {
  scoring: {
    missing_critical_skills: [], improvable_points: [],
    breakdown: { gaps: [
      { requirement: "AWS", kind: "preferred", type: "skill" },
      { requirement: "Kubernetes", kind: "mandatory", type: "skill" },
      { requirement: "Computer Engineering", kind: "mandatory", type: "field_of_study" },
      { requirement: "Python / Java (vb.)", kind: "mandatory", type: "options" },
      { requirement: "English (B2)", kind: "preferred", type: "language" },
      { requirement: "kubernetes", kind: "preferred", type: "skill" },
      { requirement: "Docker", kind: "preferred", type: "skill" },
    ] },
  },
};

test("the gaps are skills, options and languages, mandatory first, without a department", () => {
  assert.deepEqual(gapSkills(analysis), ["Kubernetes", "Python / Java (vb.)", "AWS", "English (B2)", "Docker"]);
  assert.deepEqual(gapSkills(null), []);
  const old = { scoring: { missing_critical_skills: ["Go"], improvable_points: ["Rust"] } };
  assert.deepEqual(gapSkills(old), ["Go", "Rust"]);
});

test("a skill name leads to a category by whole words, accents and the dotless i aside", () => {
  assert.equal(matchCategory("Python 3", CATS), "python");
  assert.equal(matchCategory("PostgreSQL", CATS), "sql");
  assert.equal(matchCategory("VERİ TABANI yönetimi", CATS), "sql");
  assert.equal(matchCategory("Veri Analizi", CATS), "data");
  assert.equal(matchCategory("UI/UX Design", CATS), "figma");
  assert.equal(matchCategory("Amazon Web Services (AWS)", CATS), "aws");
  assert.equal(matchCategory("Build tools", CATS), null);   // "ui" is not inside "build"
  assert.equal(matchCategory("Digital marketing", CATS), null);
  assert.equal(matchCategory("", CATS), null);
  assert.equal(matchCategory("Python", []), null);
  assert.equal(normalize("  VERİ  Analizi "), " veri analizi ");
});

test("the shortcuts group the gaps by category, in the order of the gaps, at most four", () => {
  const items = shortcuts(analysis, CATS);
  assert.deepEqual(items.map((i) => i.id), ["kubernetes", "python", "aws"]);
  assert.deepEqual(items[0].skills, ["Kubernetes", "Docker"]);
  assert.equal(items[0].title, "Kubernetes ve Docker");
  assert.deepEqual(shortcuts(analysis, null), []);   // before the categories are loaded
  assert.deepEqual(shortcuts({ scoring: { missing_critical_skills: ["Cooking"], improvable_points: [] } }, CATS), []);
});

test("the call for more questions carries the category and what is on screen, never a CV", () => {
  const texts = Array.from({ length: 40 }, (_, n) => `Soru ${n}`);
  const body = moreBody("python", "senior", texts, "tr");
  assert.deepEqual(Object.keys(body).sort(), ["category", "count", "exclude", "language", "level"]);
  assert.equal(body.level, "senior"); assert.equal(body.exclude.length, 30); assert.equal(body.exclude[29], "Soru 39");
  assert.equal(moreBody("sql", "any", [], "en").level, null);
});

test("the answer is trimmed and capped, and the points of the question go with it", () => {
  const question = { question: "Q?".repeat(300), category: "git", points: ["a", "b", "c", "d", "e", "f", "g"] };
  const body = feedbackBody(question, `  ${"a".repeat(3100)} `, "tr");
  assert.equal(body.answer.length, 3000); assert.equal(body.question.length, 400);
  assert.equal(body.category, "git"); assert.equal(body.points.length, 6);
  assert.deepEqual(feedbackBody({ question: "Q?", category: "git" }, "x", "en").points, []);
});

test("the questions on screen are the pool first, then the AI's, filtered by level", () => {
  const page = { ...blankInterview(), pool: { questions: [{ id: "a", level: "junior" }, { id: "b", level: "senior" }] }, extra: [{ id: "c", level: "senior" }] };
  assert.deepEqual(visibleQuestions(page).map((q) => q.id), ["a", "b", "c"]);
  assert.deepEqual(visibleQuestions({ ...page, level: "senior" }).map((q) => q.id), ["b", "c"]);
  assert.deepEqual(visibleQuestions(blankInterview()), []);
  assert.deepEqual(LEVELS, ["any", "junior", "mid", "senior"]);
});

test("only an https sponsor link is ever drawn", () => {
  assert.ok(safeSponsor({ url: "https://example.com/kurs?ref=x", label: "Sponsorlu" }));
  assert.equal(safeSponsor({ url: "http://example.com" }), null);
  assert.equal(safeSponsor({ url: "javascript:alert(1)" }), null);
  assert.equal(safeSponsor(null), null);
});

test("words are counted and a fresh page keeps nothing", () => {
  assert.equal(wordCount("  bir iki\n üç "), 3); assert.equal(wordCount(""), 0);
  const page = blankInterview();
  assert.deepEqual(page.answers, {}); assert.deepEqual(page.feedback, {}); assert.equal(page.catId, null);
});
