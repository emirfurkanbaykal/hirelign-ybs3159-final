// The panel's modules (G4, G5, G7): the addresses, the menu, the lists, the pasted posting, the skill set,
// the tailored CV and the introduction. Fictional data only.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as router from "../js/router.js";
import * as menu from "../js/menu.js";
import * as skills from "../js/skills.js";
import * as paste from "../js/paste.js";
import * as detail from "../js/detail.js";
import * as tailor from "../js/tailor.js";
import * as panel from "../js/panel.js";
import * as onboarding from "../js/onboarding.js";
import * as saved from "../js/saved.js";
import { blankFilters } from "../js/jobs.js";
import { TEXTS } from "../js/i18n.js";

const h = (tag, attrs, ...children) => ({ tag, attrs: attrs || {}, children: children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false), set textContent(v) { this.children = [v]; } });
const textOf = (n) => (n === null || n === undefined || n === false ? "" : typeof n === "string" || typeof n === "number" ? String(n) : Array.isArray(n) ? n.map(textOf).join(" ") : (n.children || []).map(textOf).join(" "));
const find = (node, pred, out = []) => {
  if (Array.isArray(node)) { node.forEach((n) => find(n, pred, out)); return out; }
  if (node && typeof node === "object") { if (pred(node)) out.push(node); (node.children || []).forEach((n) => find(n, pred, out)); }
  return out;
};
const byId = (node, id) => find(node, (n) => n.attrs.id === id)[0];
const NOTE = saved.TEXT.scoreDefinition[1];
const example = (name) => JSON.parse(readFileSync(new URL(`../../contracts/examples/${name}`, import.meta.url), "utf8"));
const CV = { contact: { full_name: "Örnek Aday" }, languages: [{ name: "Türkçe", proficiency: "Ana dil" }], skills: { technical_skills: ["SQL", "Excel"], soft_skills: [] }, work_experience: [], education: [] };
const analysis = (score) => ({ analysis_version: 1, score, analyzed_at: "2026-12-20T08:00:00Z", experience: { required_years: null, found_years: null, loss: 0 },
  requirements: [{ requirement: "Power BI", kind: "mandatory", type: "skill", status: "missing", closest: null, loss: 30 }, { requirement: "SQL", kind: "mandatory", type: "skill", status: "matched", closest: null, loss: 0 }] });
const job = (n, extra = {}) => ({ id: String(n).padStart(16, "0"), url: `https://www.kariyer.net/is-ilani/ornek-${n}`, title: `Veri Analisti ${n}`, company: "Örnek A.Ş.", place: null, source: "kariyer.net", status: "liked", saved_at: "2026-12-19T08:00:00Z", applied_at: null, score: null, color_code: null, has_posting: true, analysis: analysis(60), ...extra });

test("both languages of every module have a text in each pair", () => {
  const walk = (value, path) => {
    if (Array.isArray(value) && value.every((x) => typeof x === "string")) { assert.equal(value.length, 2, path); assert.ok(value[0].trim() && value[1].trim(), path); return; }
    if (value && typeof value === "object") for (const [k, v] of Object.entries(value)) walk(v, `${path}.${k}`);
  };
  for (const [name, module] of Object.entries({ menu, skills, paste, detail, tailor, panel, onboarding, saved })) walk(module.TEXT, name);
  assert.deepEqual(Object.keys(TEXTS.en), Object.keys(TEXTS.tr));
});

test("no screen speaks of the evidence bank, the lock at 65 or a CV that is not kept", () => {
  for (const file of readdirSync(new URL("../js/", import.meta.url))) {
    const text = readFileSync(new URL(`../js/${file}`, import.meta.url), "utf8");
    assert.doesNotMatch(text, /kanıt bankan|evidence bank|evidence_not_found|saklamayı seçmedikçe|unless you choose to keep/i, file);
  }
});

test("addresses: every page, a posting, the old address and an unknown one", () => {
  const pages = { "": "panel", "#": "panel", "#kayitli": "saved", "#basvurulan": "applied", "#ilan-yapistir": "paste", "#nasil-kullanilir": "howto", "#mulakat": "interview", "#skill-set": "skills", "#profil": "profile", "#paketler": "plans", "#biz-kimiz": "about", "#kayitli-ilanlar": "saved", "#yok": "panel", "#__proto__": "panel" };
  for (const [hash, page] of Object.entries(pages)) assert.deepEqual(router.parseHash(hash), { page, id: null }, hash);
  assert.deepEqual(router.parseHash("#kayitli/00000000000000ab"), { page: "detail", id: "00000000000000ab" });
  assert.equal(router.parseHash("#kayitli/<b>").page, "saved");
  assert.equal(router.hashFor("detail", "ab"), "#kayitli/ab");
  for (const id of menu.ORDER) assert.equal(router.parseHash(router.hashFor(id)).page, id);
});

test("menu: the order, only the profile before the consents, Tab stays inside and Escape closes", () => {
  assert.deepEqual(menu.ORDER, ["panel", "profile", "saved", "applied", "interview", "skills", "plans", "about", "howto"]);
  assert.deepEqual(menu.itemsFor(false), ["profile"]);
  const button = menu.menuButton({ h, lang: "tr", open: false, toggle() {} });
  assert.deepEqual([button.attrs["aria-expanded"], button.attrs["aria-controls"], button.attrs["aria-label"]], ["false", "menu", "Menüyü aç"]);
  let focused = null; let closed = 0;
  const nodes = [0, 1, 2].map((n) => ({ focus() { focused = n; } }));
  const press = (key, target, shiftKey = false) => { let stopped = false; menu.menuKeys({ key, target, shiftKey, preventDefault() { stopped = true; } }, nodes, () => { closed += 1; }); return stopped; };
  assert.ok(press("Tab", nodes[2]) && focused === 0);
  assert.ok(press("Tab", nodes[0], true) && focused === 2);
  assert.equal(press("Tab", nodes[1]), false);
  assert.ok(press("Escape", nodes[1]) && closed === 1);
  const view = menu.menuView({ h, lang: "tr", theme: "dark", page: "saved", accepted: true, close() {}, setLang() {}, setTheme() {}, signOut() {} });
  assert.equal(textOf(find(view, (n) => n.attrs["aria-current"] === "page")), "Kayıtlı ilanlar");
});

test("skills: an added one is marked by hand, twice is refused, removing cleans both lists", () => {
  const { cv, error } = skills.addSkill(CV, "  Power   BI ");
  assert.equal(error, null);
  assert.deepEqual(cv.skills.technical_skills, ["SQL", "Excel", "Power BI"]);
  assert.deepEqual(cv.skills.user_attested, ["Power BI"]);
  assert.deepEqual(CV.skills.technical_skills, ["SQL", "Excel"]); // the first CV is untouched
  assert.equal(skills.addSkill(cv, "power bi").error, "exists");
  assert.equal(skills.addSkill(cv, " ").error, "empty");
  assert.equal(skills.addSkill(cv, "x".repeat(101)).error, "long");
  const full = { ...CV, skills: { technical_skills: Array.from({ length: 100 }, (_, i) => `s${i}`) } };
  assert.equal(skills.addSkill(full, "new").error, "full");
  const less = skills.removeSkill(cv, "Power BI").cv;
  assert.deepEqual([less.skills.technical_skills, less.skills.user_attested], [["SQL", "Excel"], []]);
  assert.deepEqual(cv.work_experience, []); // no experience is written for it
});

test("languages: a level is required and the same language is not added twice", () => {
  assert.equal(skills.addLanguage(CV, "Almanca", "").error, "level");
  const { cv } = skills.addLanguage(CV, "Almanca", "B2");
  assert.match(cv.languages[1].proficiency, /B2/);
  assert.deepEqual(cv.skills.user_attested_languages, ["Almanca"]);
  assert.equal(skills.addLanguage(cv, "German", "A1").error, "exists");
  assert.equal(skills.removeLanguage(cv, "Almanca").cv.languages.length, 1);
});

test("a skill typed in the long form is marked too, one the PDF had is not", () => {
  const after = { ...CV, skills: { technical_skills: ["SQL", "Tableau"], soft_skills: [], user_attested: ["Excel"] } };
  assert.deepEqual(skills.markAdded(CV, after).skills.user_attested, ["Tableau"]);
  assert.equal("user_attested" in skills.markAdded(CV, CV).skills, false);
});

test("paste: 300 to 15,000 characters after the blanks are squeezed, only an https link", () => {
  assert.equal(paste.textProblem("a ".repeat(100) + " ".repeat(500)), "short");
  assert.equal(paste.textProblem("a".repeat(300)), null);
  assert.equal(paste.textProblem("a".repeat(15001)), "long");
  assert.equal(paste.cleanLink(""), null);
  for (const bad of ["http://a.example.com/1", "javascript:alert(1)", "ilan"]) assert.equal(paste.cleanLink(bad), false, bad);
  assert.equal(paste.cleanLink("https://a.example.com/1"), "https://a.example.com/1");
  assert.deepEqual(paste.analyzeBody("Aranan nitelikler\nSQL", "tr"), { job_text: "Aranan nitelikler\nSQL", source_domain: "web", language: "tr" });
});

test("paste: what is saved has the requirements, no evidence line and no posting text", () => {
  const answer = example("analyze-mine.ok.json");
  const body = paste.saveBody(answer, "https://a.example.com/1", " Örnek A.Ş. ", "İlan");
  assert.deepEqual(Object.keys(body).sort(), ["analysis", "company", "posting", "title", "url"]);
  assert.deepEqual(body.posting, answer.posting);
  assert.doesNotMatch(JSON.stringify(body), /evidence|similarity/);
  assert.deepEqual(Object.keys(body.analysis.requirements[0]).sort(), ["closest", "kind", "loss", "requirement", "status", "type"]);
});

test("paste page: the score comes with the required sentence; no link, no saving", () => {
  const form = { ...paste.blankPaste(), text: "x", scored: "x", result: example("analyze-mine.ok-kosullar.json") };
  const ctx = { h, lang: "tr", form, busy: false, hasCv: true, canSave: true, analyze() {}, save() {}, touched() {} };
  const text = textOf(paste.pastePage(ctx));
  assert.ok(text.includes(NOTE) && text.includes("Haftada en az 3 gün çalışabilecek olmak") && text.includes("Psikoloji"));
  assert.ok(text.includes("Kaydetmek için ilan bağlantısını ekle."));
  assert.equal(byId(paste.pastePage(ctx), "pt-save").attrs.disabled, true);
  form.link = "https://a.example.com/1";
  assert.equal(byId(paste.pastePage(ctx), "pt-save").attrs.disabled, false);
  form.text = "y"; // the text changed after the score
  assert.equal(byId(paste.pastePage(ctx), "pt-save").attrs.disabled, true);
});

test("detail: bands, losses, met criteria, conditions outside the score", () => {
  assert.deepEqual([80, 79, 65, 64].map((n) => detail.bandText(n, "tr")), ["İyi eşleşme", "Orta eşleşme", "Orta eşleşme", "Zayıf eşleşme"]);
  const full = { ...job(1), posting: { soft_skills: ["İletişim"], other_requirements: ["Ehliyet", "iletişim"] } };
  const ctx = { h, lang: "tr", job: full, busy: false, setStatus() {}, remove() {}, tailor: null, shortcut: null };
  const text = textOf(detail.detailPage(ctx));
  for (const part of ["Skoru düşürenler", "Power BI", "Karşılanan kriterler", "SQL", "Skora girmeyen koşullar", "İletişim", "Ehliyet", "Başvurdum", "Kaldır", NOTE]) assert.ok(text.includes(part), part);
  assert.deepEqual(detail.unscoredOf(full.posting), ["İletişim", "Ehliyet"]);
  assert.ok(textOf(detail.detailPage({ ...ctx, job: { ...full, status: "applied" } })).includes("Başvurmadım, geri al"));
  assert.ok(textOf(detail.detailPage({ ...ctx, job: false })).includes("Bu ilan artık listende yok."));
  assert.ok(textOf(detail.detailPage({ ...ctx, job: { ...full, analysis: null, posting: null } })).includes("Henüz analiz edilmedi"));
});

test("tailored CV: when the button is there and what a low score says", () => {
  const card = (extra) => tailor.tailorCard({ h, lang: "tr", score: 40, hasPosting: true, hasCv: true, language: "tr", making: false, busy: false, done: false, setLanguage() {}, make() {}, ...extra });
  assert.equal(byId(card(), "tl-make").attrs.disabled, false); // a low score does not lock it
  assert.ok(textOf(card()).includes("Eksik beceriler CV'ne eklenmez"));
  assert.ok(!textOf(card({ score: 65 })).includes("Eksik beceriler CV'ne eklenmez"));
  assert.equal(byId(card({ hasPosting: false }), "tl-make"), undefined);
  assert.ok(textOf(card({ hasPosting: false })).includes("Önce ilanı aç, eklentide uyumuna bakıp kaydet."));
  assert.ok(textOf(card({ hasCv: false })).includes("Önce CV'ni kaydet."));
  assert.equal(byId(card({ making: true }), "tl-make").attrs.disabled, true);
});

test("tailored CV: a score that did not rise is shown as it is; unchanged and fallback say so", () => {
  const view = (status, uplift = null) => textOf(tailor.resultView({ h, lang: "tr", outcome: { cv: CV, tailoring: { status, warning: status === "fallback" ? "Sunucu uyarısı" : null, fallback_where: [] }, uplift, cover_letter: { letter: { content: "Merhaba" } } }, busy: false, summary: () => null, pdf() {}, setRefs() {}, copy() {} }));
  const same = view("optimized", { original_score: 60, optimized_score: 58, delta: -2, surfaced_skills: [], stuffing: null });
  assert.ok(same.includes("%60") && same.includes("%58 (-2)") && same.includes(NOTE) && same.includes("Bu CV hesabında saklanmaz."));
  assert.ok(view("unchanged").includes("CV'nde yeniden yazılacak bir bölüm bulunmadı."));
  assert.ok(view("fallback").includes("Güvenli bir düzenleme üretilemedi") && view("fallback").includes("Sunucu uyarısı"));
});

const panelCtx = (extra = {}) => ({ h, lang: "tr", busy: false, hasCv: true, canSave: true, filters: blankFilters(), searching: false, found: null, record: { jobs: [] }, listStatus: "ready", skillCount: 2, search() {}, mark() {}, unmark() {}, reload() {}, ...extra });

test("panel: the two lists, their order and their empty, loading and error states", () => {
  const jobs = [job(1, { analysis: analysis(60) }), job(2, { analysis: null, score: 95 }), job(3, { analysis: analysis(85) }), job(4, { status: "applied", applied_at: "2026-12-01T00:00:00Z" }), job(5, { status: "applied", applied_at: "2026-12-10T00:00:00Z" }), job(6, { status: "hidden" })];
  const split = panel.lists({ jobs });
  assert.deepEqual(split.saved.map((j) => j.title), ["Veri Analisti 3", "Veri Analisti 1", "Veri Analisti 2"]);
  assert.deepEqual(split.applied.map((j) => j.title), ["Veri Analisti 5", "Veri Analisti 4"]);
  const page = panel.panelPage(panelCtx({ record: { jobs } }));
  const box = byId(page, "list-saved");
  assert.deepEqual([box.attrs.tabindex, box.attrs.role, box.attrs["aria-labelledby"]], ["0", "region", "list-saved-t"]);
  assert.ok(textOf(box).includes("Henüz analiz edilmedi") && !textOf(box).includes("%95")); // an estimate is no score
  assert.ok(!textOf(page).includes("Veri Analisti 6"));
  assert.ok(textOf(page).includes(NOTE));
  assert.ok(textOf(panel.panelPage(panelCtx())).includes("Henüz kayıtlı ilanın yok."));
  assert.ok(textOf(panel.panelPage(panelCtx({ record: null, listStatus: "loading" }))).includes("Yükleniyor…"));
  const failed = panel.panelPage(panelCtx({ record: null, listStatus: "error" }));
  assert.ok(textOf(failed).includes("Yeniden dene") && !textOf(failed).includes("Henüz kayıtlı ilanın yok."));
});

test("panel: search results carry a hint, not a score, and no analyse button", () => {
  const listing = { title: "Veri Analisti", url: "https://a.example.com/1", company: "Örnek", place: "İstanbul", work_mode: "remote", compatibility_label: "Çok Uyumlu", compatibility_level: "high", score_available: true, score: 91, link_status: "unknown" };
  const ctx = panelCtx({ found: { listings: [listing, { ...listing, url: "https://www.kariyer.net/2", manual_extension_required: true }], keywords: ["iş analisti"], location: "İstanbul" } });
  const text = textOf(panel.panelPage(ctx));
  assert.ok(text.includes("Çok Uyumlu") && text.includes("skor değildir") && text.includes("Detaylı analiz için eklentiyi kullan."));
  assert.ok(!text.includes("91") && !text.includes("Analiz et"));
  const links = find(panel.panelPage(ctx), (n) => n.attrs.target === "_blank");
  assert.ok(text.includes("Kariyer.net") && text.includes("a.example.com") && text.includes("uygun 2 ilan"));
  assert.ok(links.some((n) => n.attrs.href === "https://www.kariyer.net/is-ilanlari/istanbul-is+analisti"));
  assert.ok(links.length === 5 && links.every((n) => n.attrs.rel === "noopener noreferrer"));
  assert.ok(textOf(panel.panelPage(panelCtx({ found: { listings: [] } }))).includes("Bu filtrelere uyan ilan bulamadık."));
  assert.equal(byId(panel.panelPage(panelCtx({ searching: true })), "p-go").attrs.disabled, true);
  assert.equal(byId(panel.panelPage(panelCtx({ hasCv: false })), "p-go").attrs.disabled, true);
  assert.ok(textOf(panel.panelPage(panelCtx({ hasCv: false }))).includes("Arama ve uyum skoru için önce CV'ni kaydet."));
});

test("saved page: the hidden ones open below and can be taken back", () => {
  const ctx = panelCtx({ record: { jobs: [job(1), job(2, { status: "hidden" })] }, toggleHidden() {}, restore() {} });
  assert.ok(textOf(panel.listPage(ctx, "saved")).includes("Gizlediklerin (1)"));
  assert.ok(!textOf(panel.listPage(ctx, "saved")).includes("Veri Analisti 2"));
  assert.ok(textOf(panel.listPage({ ...ctx, showHidden: true }, "saved")).includes("Veri Analisti 2"));
  assert.ok(!textOf(panel.listPage(ctx, "applied")).includes("Gizlediklerin"));
});

test("introduction: where it starts; no step 2 without a saved CV; the limited way out", () => {
  const base = { accepted: true, doneAt: null, hasCv: false, limited: false };
  assert.equal(onboarding.startStep(base), 1);
  assert.equal(onboarding.startStep({ ...base, hasCv: true }), 2);
  assert.equal(onboarding.startStep({ ...base, limited: true }), null);
  assert.equal(onboarding.startStep({ ...base, doneAt: "2026-12-22T00:00:00Z" }), null);
  assert.equal(onboarding.startStep({ ...base, accepted: false }), null);
  let limited = 0;
  const first = onboarding.profileStep({ h, lang: "tr", busy: false, upload() {}, byHand() {}, goLimited() { limited += 1; } });
  byId(first, "ob-limited").attrs.onClick();
  assert.equal(limited, 1);
  assert.ok(textOf(first).includes("Adım 1 / 3") && !textOf(first).includes("Kurdum"));
});

test("introduction: the seven steps, the missing package, a phone", () => {
  const ctx = { h, lang: "tr", busy: false, zip: true, canInstall: true, go() {}, copy() {} };
  const text = textOf(onboarding.extensionStep(ctx));
  assert.equal(onboarding.TEXT.steps.length, 7);
  assert.ok(text.includes("Sonra kurarım") && text.includes("ZIP indir"));
  const none = textOf(onboarding.extensionStep({ ...ctx, zip: false, canInstall: false }));
  assert.ok(none.includes("Eklenti dosyası bu sunucuda henüz yok.") && !none.includes("ZIP indir") && none.includes("Eklenti bilgisayarda Chrome ile çalışır."));
  assert.ok(none.includes("Sonra kurarım"));
  assert.equal(onboarding.canInstall("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/159.0.0.0 Safari/537.36"), true);
  assert.equal(onboarding.canInstall("Mozilla/5.0 (Linux; Android 15) Chrome/159.0.0.0 Mobile Safari/537.36"), false);
  assert.equal(onboarding.canInstall("Mozilla/5.0 (Windows NT 10.0; rv:140.0) Gecko/20100101 Firefox/140.0"), false);
  assert.equal(onboarding.TEXT.cards.length, 6);
});

test("a low score with no single loss says the criteria are missing together", () => {
  const none = { ...analysis(0), requirements: analysis(0).requirements.map((r) => ({ ...r, loss: 0 })) };
  assert.match(saved.topLossText(none, "tr"), /Birçok kriter birlikte eksik/);
  assert.equal(saved.topLossText({ ...none, requirements: none.requirements.filter((r) => r.status === "matched") }, "tr"), "Skoru düşüren kriter yok.");
});

test("paste: the next field keeps the focus, and an old address never overwrites another posting", () => {
  const app = readFileSync(new URL("../js/app.js", import.meta.url), "utf8");
  assert.match(app, /touched: \(\) => \{ if \(form\.result\) setTimeout\(render, 0\); \}/);
  assert.match(app, /form\.savedLink === link && text !== form\.scored/);
});

test("enough years are a met criterion, not a row that lowers the score by nothing", () => {
  const view = (experience) => textOf(detail.analysisView({ h, lang: "tr", analysis: { ...analysis(60), experience }, posting: null }));
  const enough = view({ required_years: 2, found_years: 5, loss: 0 });
  assert.ok(enough.indexOf("Deneyim süresi") > enough.indexOf("Karşılanan kriterler"));
  const short = view({ required_years: 5, found_years: 2, loss: 12 });
  assert.ok(short.indexOf("Deneyim süresi") < short.indexOf("Karşılanan kriterler"));
  assert.equal(view({ required_years: null, found_years: null, loss: 0 }).includes("Deneyim süresi"), false);
});

test("hiding postings does not change how many the search says it found", () => {
  const listings = [1, 2, 3, 4, 5, 6].map((n) => ({ title: "Veri Analisti", company: "Örnek", url: `https://www.kariyer.net/az-${n}` }));
  const record = { jobs: listings.slice(0, 2).map((l, i) => ({ id: `g${i}`, url: l.url, title: l.title, status: "hidden" })) };
  const note = "ilan bulabildik";
  assert.ok(!textOf(panel.panelPage(panelCtx({ record, found: { listings } }))).includes(note));
  assert.ok(textOf(panel.panelPage(panelCtx({ record, found: { listings: listings.slice(0, 4) } }))).includes(`uygun 4 ${note}`));
});
