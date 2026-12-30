// F3 kapanış düzeltmeleri: K-F3-5 (E90), Gemini bulguları 7, 8, 9, 15.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as saved from "../js/saved.js";
import * as jobsUi from "../js/jobs.js";

const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) });
const textOf = (n) => (n === null || n === undefined ? "" : typeof n === "string" || typeof n === "number" ? String(n) : Array.isArray(n) ? n.map(textOf).join(" ") : (n.children || []).map(textOf).join(" "));
const find = (node, pred, out = []) => {
  if (Array.isArray(node)) { node.forEach((n) => find(n, pred, out)); return out; }
  if (node && typeof node === "object") { if (pred(node)) out.push(node); (node.children || []).forEach((n) => find(n, pred, out)); }
  return out;
};
const reqs = [{ requirement: "Power BI", kind: "mandatory", type: "skill", status: "missing", closest: null, loss: 0 }];
const job = (n, extra = {}) => ({
  id: String(n).padStart(16, "0"), url: `https://www.kariyer.net/is-ilani/ornek-${n}`, title: `Veri Analisti ${n}`, company: "Örnek A.Ş.", place: null,
  source: "kariyer.net", status: "liked", saved_at: "2026-12-19T08:00:00Z", applied_at: null, score: 60, color_code: "YELLOW",
  analysis: { analysis_version: 1, score: 60, requirements: reqs, experience: { required_years: 3, found_years: 1, loss: 20 }, analyzed_at: "2026-12-19T08:00:00Z" }, ...extra,
});
const page = (jobs, extra = {}, lang = "tr") => saved.savedPage({ h, lang, saved: { jobs }, showHidden: false, openId: null, busy: false,
  setLabel() {}, remove() {}, toggleHidden() {}, toggleOpen() {}, ...extra });

test("A: eski İşler sayfası: boş metin, sekme adı, bant etiketi (E140) ve zorunlu cümle", () => {
  assert.equal(jobsUi.TEXT.emptyApplied[1], 'Henüz "Başvurdum" işaretlediğin ilan yok.');
  assert.equal(jobsUi.TEXT.tabs.applied[1], "Başvurdum");
  assert.deepEqual(Object.values(jobsUi.TEXT.band).map((pair) => pair[1]), ["İYİ EŞLEŞME", "ORTA EŞLEŞME", "ZAYIF EŞLEŞME"]);
  const ctx = { h, lang: "tr", page: { tab: "liked", filters: jobsUi.blankFilters() }, results: null, notices: null, back() {}, setTab() {}, canSave: true, hasCv: true,
    search() {}, searching: false, busy: false, mark() {}, unmark() {}, analyse() {}, day: (d) => d,
    saved: { jobs: [{ url: "https://a.example.com/1", title: "Örnek", score: 72, color_code: "YELLOW", status: "liked" }], counts: { liked: 1, applied: 0 } } };
  const text = textOf(jobsUi.jobsPage(ctx));
  assert.ok(text.includes("72%"));
  assert.ok(text.includes("ORTA EŞLEŞME"));
  assert.ok(text.includes("Uyum skoru işe alınma şansı değildir."));
});

test("B: yükleniyor ve hata durumunda boş durum kutusu yok (AC-48)", () => {
  const empty = saved.TEXT.empty[1];
  assert.ok(textOf(page([])).includes(empty));
  const loading = textOf(page([], { status: "loading" }));
  assert.ok(loading.includes("Yükleniyor…") && !loading.includes(empty));
  const failed = textOf(page([], { status: "error" }));
  assert.ok(failed.includes(saved.TEXT.loadError[1]) && !failed.includes(empty));
  assert.ok(textOf(page([], { status: "error" }, "en")).includes(saved.TEXT.loadError[0]));
  assert.ok(textOf(page([job(1)], { status: "ready" })).includes("Veri Analisti 1"));
});

test("C: deneyim kaybı metni dile göre (AC-41)", () => {
  const a = job(1).analysis;
  assert.equal(saved.topLossText(a, "en"), "Biggest drop: Years of experience (\u221220)");
  assert.equal(saved.topLossText(a, "tr"), "En çok düşüren: Deneyim süresi (\u221220)");
  assert.deepEqual(saved.topLoss(a, "en"), { label: "Years of experience", loss: 20 });
});

test("D: openId ayrıntıyı açar, showHidden gizlileri listeler, kayıp 0 '−0' görünür", () => {
  const j = job(1);
  assert.equal(find(page([j]), (n) => n.attrs.class === "saved-detail").length, 0);
  const open = page([j], { openId: j.id });
  assert.equal(find(open, (n) => n.attrs.class === "saved-detail").length, 1);
  assert.ok(textOf(open).includes("\u22120"));
  assert.ok(textOf(open).includes("Kapat") || textOf(open).includes("Ayrıntıyı kapat"));
  const hid = job(2, { status: "hidden" });
  assert.ok(!textOf(page([j, hid])).includes("Veri Analisti 2"));
  const shown = textOf(page([j, hid], { showHidden: true }));
  assert.ok(shown.includes("Veri Analisti 2") && shown.includes("Gizlediklerini kapat (1)"));
});

test("E: doCareer başında careerSaved sıfırlanır (AC-49)", () => {
  const app = readFileSync(new URL("../js/app.js", import.meta.url), "utf8");
  assert.match(app, /async function doCareer\(option\) \{[\s\S]{0,200}setState\(\{ busy: "career", careerSaved: false,/);
});
