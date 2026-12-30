import test from "node:test";
import assert from "node:assert/strict";
import * as saved from "../js/saved.js";

const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) });
const textOf = (n) => (typeof n === "string" ? n : (n.children || []).map(textOf).join(" "));
const req = (requirement, kind, loss, closest = null) => ({ requirement, kind, type: "skill", status: "missing", closest, loss });
const analysis = (found, required = 7) => ({ score: 4, requirements: [req("sektör deneyimi", "preferred", 8), req("Jira", "mandatory", 2, "Jira"), req("BPMN", "mandatory", 2)], experience: { required_years: required, found_years: found, loss: 4 } });

test("a large gap in years is named first, in words", () => {
  assert.equal(saved.topLossText(analysis(0.17), "tr"), "Öne çıkan neden: ilan 7 yıl deneyim istiyor, CV'nde yaklaşık 2 ay var.");
  assert.match(saved.topLossText(analysis(1.5), "en"), /asks for 7 years of experience, your CV shows 1\.5 years/);
  assert.match(saved.topLossText(analysis(5), "tr"), /^En çok düşüren/);
  assert.match(saved.topLossText(analysis(null), "tr"), /^En çok düşüren/);
});

test("years, then required, then preferred; a tool the CV writes about is not called unproven", () => {
  const text = textOf(saved.detail({ h, lang: "tr" }, { analysis: analysis(0.17) }));
  const at = ["Deneyim süresi", "Jira", "BPMN", "sektör deneyimi"].map((x) => text.indexOf(x));
  assert.deepEqual(at, [...at].sort((a, b) => a - b));
  assert.ok(text.includes("CV'nde geçiyor, beceri listende yok") && text.includes("Kanıt yok"));
});
