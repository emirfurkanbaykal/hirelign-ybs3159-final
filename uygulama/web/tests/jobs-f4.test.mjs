// F4 (kırmızı iskelet, architect): F4-AC-42 (spec/F4-SPEC.md §5.5, E106).
// Eski "İşler" sayfasındaki başvuru tarihi, kayıtlı ilanlar listesiyle aynı biçimde.
// Koruma (G6, F3 kapı gözlemi): etiket düğmelerinde aria-pressed, kariyer görünümünde fieldset/legend.
// Kurgusal veri: "Örnek … A.Ş.".
import test from "node:test";
import assert from "node:assert/strict";
import * as saved from "../js/saved.js";
import * as jobsUi from "../js/jobs.js";
import * as career from "../js/career.js";

const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) });
const textOf = (n) => (n === null || n === undefined ? "" : typeof n === "string" || typeof n === "number" ? String(n) : Array.isArray(n) ? n.map(textOf).join(" ") : (n.children || []).map(textOf).join(" "));
const find = (node, pred, out = []) => {
  if (Array.isArray(node)) { node.forEach((n) => find(n, pred, out)); return out; }
  if (node && typeof node === "object") { if (pred(node)) out.push(node); (node.children || []).forEach((n) => find(n, pred, out)); }
  return out;
};

const APPLIED_AT = "2026-12-12T09:00:00Z";
const DAY = "12.12.2026";

test("AC-42: jobs.js başvuru tarihi saved.js ile aynı biçimde", () => {
  assert.deepEqual(jobsUi.TEXT.appliedOn, ["I applied · {d}", "Başvurdum · {d}"]);
  for (const [lang, i] of [["en", 0], ["tr", 1]]) {
    assert.equal(jobsUi.TEXT.appliedOn[i].replace("{d}", DAY), saved.statusText("applied", lang, APPLIED_AT));
  }
  assert.equal(saved.statusText("applied", "tr", APPLIED_AT), `Başvurdum · ${DAY}`);
  assert.doesNotMatch(JSON.stringify(jobsUi.TEXT), /Başvuruldu/);
});

test("AC-42 koruma: kayıtlı ilan satırının etiket düğmeleri aria-pressed taşır", () => {
  const reqs = [{ requirement: "Power BI", kind: "mandatory", type: "skill", status: "missing", closest: null, loss: 40 }];
  const job = {
    id: "0000000000000001", url: "https://www.kariyer.net/is-ilani/ornek-veri-1", title: "Veri Analisti Stajyeri", company: "Örnek Veri A.Ş.", place: null,
    source: "kariyer.net", status: "applied", saved_at: "2026-12-10T08:00:00Z", applied_at: APPLIED_AT, score: 60, color_code: "YELLOW",
    analysis: { analysis_version: 1, score: 60, requirements: reqs, experience: { required_years: null, found_years: null, loss: 0 }, analyzed_at: "2026-12-10T08:00:00Z" },
  };
  const nodes = saved.savedPage({ h, lang: "tr", saved: { jobs: [job] }, showHidden: false, openId: null, busy: false,
    setLabel() {}, remove() {}, toggleHidden() {}, toggleOpen() {} });
  const pressed = find(nodes, (n) => n.tag === "button" && "aria-pressed" in n.attrs);
  assert.equal(pressed.length, 3);
  const on = pressed.filter((n) => n.attrs["aria-pressed"] === "true");
  assert.equal(on.length, 1);
  assert.equal(textOf(on[0]), `Başvurdum · ${DAY}`);
});

test("AC-42 koruma: kariyer görünümü fieldset ve legend içerir", () => {
  const nodes = career.careerView({ h, lang: "tr", status: "interviewing", changedAt: "2026-12-18T22:30:00Z", busy: false, onChange() {} });
  const sets = find(nodes, (n) => n.tag === "fieldset");
  assert.ok(sets.length >= 1);
  assert.ok(find(sets, (n) => n.tag === "legend").length >= 1);
});
