// F3 (kırmızı iskelet): profilde kariyer durumu (F3-SPEC §5.2), F3-AC-49, F3-AC-50.
import test from "node:test";
import assert from "node:assert/strict";
import * as career from "../js/career.js";

const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) });
const textOf = (node) => (node === null || node === undefined ? "" : typeof node === "string" || typeof node === "number" ? String(node) : Array.isArray(node) ? node.map(textOf).join(" ") : (node.children || []).map(textOf).join(" "));
const find = (node, pred, out = []) => {
  if (Array.isArray(node)) { node.forEach((n) => find(n, pred, out)); return out; }
  if (node && typeof node === "object") { if (pred(node)) out.push(node); (node.children || []).forEach((n) => find(n, pred, out)); }
  return out;
};

test("AC-49: seçenekler sırasıyla ve metinleriyle, gövde kuralı", () => {
  assert.deepEqual(career.OPTIONS.map((o) => [o, career.optionText(o, "tr")]), [
    ["seeking", "İş arıyorum"],
    ["applied", "Başvurdum"],
    ["interviewing", "Mülakattayım"],
    ["hired", "İş buldum"],
    ["paused", "Ara verdim"],
    [null, "Belirtmek istemiyorum"],
  ]);
  assert.deepEqual(career.careerBody("hired"), { status: "hired" });
  assert.deepEqual(career.careerBody(null), { status: null });
  assert.deepEqual(career.careerBody("moon"), { status: null });
});

test("AC-50: mevcut değer seçili, son değişiklik tarihi, paylaşım iddiası yok", () => {
  const nodes = career.careerView({ h, lang: "tr", status: "interviewing", changedAt: "2026-12-18T22:30:00Z", busy: false, onChange() {} });
  const radios = find(nodes, (n) => n.tag === "input" && n.attrs.type === "radio");
  assert.equal(radios.length, 6);
  assert.deepEqual(radios.filter((r) => r.attrs.checked).map((r) => r.attrs.value), ["interviewing"]);
  const text = textOf(nodes);
  assert.ok(text.includes("Kariyer durumun"));
  assert.ok(text.includes("Son değişiklik: 19.12.2026"));
  assert.ok(text.includes("Bu bilgiyi yalnızca sen değiştirirsin. İstersen boş bırakabilirsin."));
  for (const word of ["CRM", "ekip", "paylaş"]) assert.ok(!text.includes(word), word);
  const all = JSON.stringify(career.TEXT).replace(/Başvurdum(?![a-zçğıöşü])/gi, "").toLocaleLowerCase("tr");
  for (const word of ["başvur", "kesinlikle", "mükemmel", "devrim", "garanti", "belirsiz"]) assert.ok(!all.includes(word), word);
});
