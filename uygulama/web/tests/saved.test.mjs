// F3 (kırmızı iskelet): "Kaydettiğin ilanlar" (F3-SPEC §5.1), F3-AC-40 … F3-AC-48.
// Kurgusal veri: "Örnek … A.Ş.". Görünümler sahte bir h() ile çizilir ve metinleri toplanır.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as saved from "../js/saved.js";
import * as jobsUi from "../js/jobs.js";

const SCORE_DEFINITION = "Uyum skoru, ilandaki zorunlu ve tercih edilen kriterlerin CV'nde ne kadar kanıtlandığına göre hesaplanır. İşe alınma şansı değildir.";
const SNAPSHOT_NOTE = "Her skor, ilanı kaydettiğin anki analizdir. Aynı ilanı yeniden analiz edersen sonuç farklı çıkabilir.";
const EMPTY = "Henüz kaydettiğin ilan yok. Eklentide bir ilanın uyumunu gördükten sonra \"İlanı kaydet\"e bas.";

// A tiny h(): elements are plain objects, text stays text (no HTML is ever parsed).
const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false) });
const textOf = (node) => (node === null || node === undefined ? "" : typeof node === "string" || typeof node === "number" ? String(node) : Array.isArray(node) ? node.map(textOf).join(" ") : (node.children || []).map(textOf).join(" "));
const find = (node, pred, out = []) => {
  if (Array.isArray(node)) { node.forEach((n) => find(n, pred, out)); return out; }
  if (node && typeof node === "object") { if (pred(node)) out.push(node); (node.children || []).forEach((n) => find(n, pred, out)); }
  return out;
};

const rows = () => [
  { requirement: "Power BI", kind: "mandatory", type: "skill", status: "missing", closest: null, loss: 37 },
  { requirement: "İngilizce (B2)", kind: "preferred", type: "language", status: "level_unknown", closest: "İngilizce (iyi)", loss: 10 },
  { requirement: "Tableau", kind: "preferred", type: "skill", status: "near_miss", closest: "Power Query", loss: 8 },
  { requirement: "Python", kind: "mandatory", type: "skill", status: "matched", closest: null, loss: 0 },
];
const entry = (n, score, extra = {}) => ({
  id: String(n).padStart(16, "0"), url: `https://www.kariyer.net/is-ilani/ornek-${n}`, title: `Veri Analisti ${n}`, company: `Örnek ${n} A.Ş.`, place: null,
  source: "kariyer.net", status: "liked", saved_at: "2026-12-19T08:00:00Z", applied_at: null, score, color_code: score >= 80 ? "GREEN" : score >= 65 ? "YELLOW" : "RED",
  analysis: score === null ? null : { analysis_version: 1, score, requirements: rows(), experience: { required_years: null, found_years: null, loss: 0 }, analyzed_at: "2026-12-19T08:00:00Z" },
  ...extra,
});

test("AC-40: skor azalan, eşitlikte yeni analiz önce, skorsuzlar sonda, gizlenenler ayrı", () => {
  const jobs = [
    entry(1, 45),
    entry(2, 80, { analysis: { ...entry(2, 80).analysis, analyzed_at: "2026-12-10T08:00:00Z" } }),
    entry(3, 80, { analysis: { ...entry(3, 80).analysis, analyzed_at: "2026-12-18T08:00:00Z" } }),
    entry(4, null, { score: 90 }), // eski "İşler" kaydı: ön tahmin skoru sıralamaya girmez
    entry(5, 99, { status: "hidden" }),
    entry(6, 70, { status: "applied", applied_at: "2026-12-12T09:00:00Z" }),
  ];
  const { shown, hidden } = saved.sortSaved(jobs);
  assert.deepEqual(shown.map((j) => j.title), ["Veri Analisti 3", "Veri Analisti 2", "Veri Analisti 6", "Veri Analisti 1", "Veri Analisti 4"]);
  assert.deepEqual(hidden.map((j) => j.title), ["Veri Analisti 5"]);
});

test("AC-41: en çok düşüren kriter, eşitlikte zorunlu önce, deneyim de yarışır, kayıp yoksa null", () => {
  const a = entry(1, 45).analysis;
  assert.deepEqual(saved.topLoss(a), { label: "Power BI", loss: 37 });
  assert.equal(saved.topLossText(a, "tr"), "En çok düşüren: Power BI (\u221237)");

  const tie = { ...a, requirements: [{ ...rows()[2], loss: 12 }, { ...rows()[0], loss: 12 }] };
  assert.equal(saved.topLoss(tie).label, "Power BI");

  const years = { ...a, experience: { required_years: 3, found_years: 0.5, loss: 40 } };
  assert.deepEqual(saved.topLoss(years), { label: "Deneyim süresi", loss: 40 });

  const none = { ...a, requirements: [rows()[3]], experience: { required_years: null, found_years: null, loss: 0 } };
  assert.equal(saved.topLoss(none), null);
  assert.equal(saved.topLossText(none, "tr"), "Skoru düşüren kriter yok.");
});

test("AC-42: E11 etiketleri panelle aynı, 'Belirsiz' yok", () => {
  const r = rows();
  assert.equal(saved.requirementLabel(r[3], "tr"), "Kanıt var");
  assert.equal(saved.requirementLabel(r[2], "tr"), "Benzer beceri var · en yakın: Power Query");
  assert.equal(saved.requirementLabel(r[1], "tr"), "Dil var, seviye yazmıyor");
  assert.equal(saved.requirementLabel(r[0], "tr"), "Kanıt yok");
  assert.doesNotMatch(JSON.stringify(saved.TEXT), /belirsiz/i);
});

test("AC-43: etiket gövdesi kart + durum (görüntü yok), kaldırma kimlikle", () => {
  const job = entry(1, 45);
  assert.deepEqual(saved.labelBody(job, "applied"), { url: job.url, title: job.title, company: job.company, place: null, status: "applied" });
  assert.equal(saved.STATUSES.map((s) => saved.statusText(s, "tr")).join(" · "), "Kaydettim · Başvurdum · Gizle");
  assert.equal(saved.statusText("applied", "tr", "2026-12-12T09:00:00Z"), "Başvurdum · 12.12.2026");
  const api = readFileSync(new URL("../js/api.js", import.meta.url), "utf8");
  assert.match(api, /removeSavedJob: \(id\) => send\("DELETE", `\/api\/v1\/vault\/jobs\/\$\{encodeURIComponent\(id\)\}`\)/);
});

function page(jobs, extra = {}) {
  const calls = [];
  const ctx = {
    h, lang: "tr", saved: { jobs }, showHidden: false, openId: null, busy: false,
    setLabel: (job, status) => calls.push(["label", job.id, status]), remove: (job) => calls.push(["remove", job.id]),
    toggleHidden: () => calls.push(["hidden"]), toggleOpen: (job) => calls.push(["open", job.id]), ...extra,
  };
  return { nodes: saved.savedPage(ctx), calls };
}

test("AC-44: skor görünen her web görünümünde skor cümlesi", () => {
  const { nodes } = page([entry(1, 45)]);
  assert.ok(textOf(nodes).includes(SCORE_DEFINITION));

  const ctx = {
    h, lang: "tr", page: { tab: "liked", filters: jobsUi.blankFilters() }, results: null,
    saved: { jobs: [{ url: "https://jobs.example.com/1", title: "Örnek Yazılım A.Ş. Geliştirici", company: "Örnek Yazılım A.Ş.", score: 72, color_code: "YELLOW", status: "liked" }], counts: { liked: 1, applied: 0 } },
    notices: null, back() {}, setTab() {}, canSave: true, hasCv: true, search() {}, searching: false, busy: false,
    mark() {}, unmark() {}, analyse() {}, day: (d) => d,
  };
  assert.ok(textOf(jobsUi.jobsPage(ctx)).includes("Uyum skoru işe alınma şansı değildir."));
});

test("AC-45: her skorlu satırda kayıt günü, anlık görüntü notu bir kez", () => {
  const { nodes } = page([entry(1, 45), entry(2, 80)]);
  const text = textOf(nodes);
  assert.equal(text.split("Kaydettiğin gün: 19.12.2026").length - 1, 2);
  assert.equal(text.split(SNAPSHOT_NOTE).length - 1, 1);
  assert.equal(saved.formatDay("2026-12-18T22:30:00Z"), "19.12.2026"); // Türkiye saati (UTC+3)
});

test("AC-46: yasak ifade ve yönlendirme yok, 'Başvurdum' izinli", () => {
  const all = JSON.stringify(saved.TEXT).replaceAll("Başvurup başvurmamak senin kararın.", "").replace(/Başvurdum(?![a-zçğıöşü])/gi, "");
  for (const word of ["başvur", "kesinlikle", "mükemmel", "devrim", "garanti", "belirsiz"]) {
    assert.ok(!all.toLocaleLowerCase("tr").includes(word), word);
  }
  const { nodes } = page([entry(1, 45)]);
  const buttons = find(nodes, (n) => n.tag === "button" || n.tag === "a").map(textOf);
  assert.ok(!buttons.some((b) => /başvur(?!dum)/i.test(b)), buttons.join(" | "));
});

test("AC-47: 'İlana git' yalnız https, yeni sekmede güvenli; başlık metin olarak kalır", () => {
  const evil = "<img src=x onerror=alert(1)>";
  const { nodes } = page([entry(1, 45, { title: evil }), entry(2, 60, { url: "http://www.kariyer.net/is-ilani/2" })]);
  const links = find(nodes, (n) => n.tag === "a");
  assert.equal(links.length, 1);
  assert.equal(links[0].attrs.href, "https://www.kariyer.net/is-ilani/ornek-1");
  assert.equal(links[0].attrs.target, "_blank");
  assert.equal(links[0].attrs.rel, "noopener noreferrer");
  assert.ok(textOf(nodes).includes(evil));
  assert.equal(find(nodes, (n) => n.tag === "img").length, 0);
  assert.ok(!JSON.stringify(nodes).includes("innerHTML"));
});

test("AC-48: boş liste metni ve gizlenen sayısı", () => {
  assert.ok(textOf(page([]).nodes).includes(EMPTY));
  const { nodes } = page([entry(1, 45), entry(2, 50, { status: "hidden" }), entry(3, 60, { status: "hidden" })]);
  assert.ok(textOf(nodes).includes("Gizlediklerin (2)"));
});
