import { createApi, ApiError } from "./api.js";
import { translate } from "./i18n.js";
import * as cvedit from "./cvedit.js";
import { editorView } from "./editor.js";
import * as sessionClock from "./session.js";
import { wizardView, prepareStep } from "./wizard.js";
import * as jobsUi from "./jobs.js";
import * as interviewUi from "./interview.js";
import * as alertsUi from "./alerts.js";
import * as consentUi from "./consent.js";
import * as careerUi from "./career.js";
import * as savedUi from "./saved.js";
import * as panelUi from "./panel.js";
import * as detailUi from "./detail.js";
import * as tailorUi from "./tailor.js";
import { cvLanguage } from "./flow.js";
import * as pasteUi from "./paste.js";
import * as skillsUi from "./skills.js";
import * as onboardingUi from "./onboarding.js";
import { menuButton, menuView } from "./menu.js";
import { hashFor, parseHash } from "./router.js";

const PATH = "M0 18.5 A18.5 18.5 0 0 1 37 18.5 L37 52 L62 36 L87 52 L87 18.75 A18.75 18.75 0 0 1 124.5 18.75 L124.5 107.5 A18.5 18.5 0 0 1 106 126 L92.7 126 Q87.6 126 86.2 122 L73.25 86.07 A16.5 16.5 0 1 0 50.75 86.07 L37.8 122 Q36.4 126 31.3 126 L18.5 126 A18.5 18.5 0 0 1 0 107.5 Z";
const MAX_PDF_MB = 10;
// Browser storage: the notice's answer is stored always (it is necessary); the theme and the language only
// if the person accepted ("Accept"), never after "Necessary only".
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  remove: (k) => { try { localStorage.removeItem(k); } catch { /* private mode */ } },
};
const NOTICE_KEY = "hirelign.notice";
const PREF_KEYS = ["hirelign.lang", "hirelign.theme"];
const session = { get: (k) => { try { return sessionStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { v === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch { /* ignore */ } } };

const noticeAnswer = () => { const v = store.get(NOTICE_KEY); return v === "all" || v === "necessary" ? v : null; };
const savePref = (key, value) => { if (noticeAnswer() === "all") store.set(key, value); };
const state = {
  notice: noticeAnswer(), introDone: false, noticeOpen: false, kvkkOpen: false,
  uiLang: (noticeAnswer() === "all" && store.get("hirelign.lang")) || ((navigator.language || "en").toLowerCase().startsWith("tr") ? "tr" : "en"),
  theme: (noticeAnswer() === "all" && store.get("hirelign.theme")) || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
  token: session.get("hirelign.token"), consent: null, accepted: false, busy: null, error: null, info: null, installEvent: null, legal: null,
  googleOn: false, sessionWarn: false, sessionEnded: false, previousToken: null, authMode: "in", authConfig: null, authInfo: null, resetToken: null, pendingEmail: null,
  route: parseHash(location.hash), menuOpen: false, howto: 2, zip: null,
  profile: null, usage: null, plan: null, careerSaved: false, deleteArmed: false,
  ...blankWork(),
};
// Everything that comes from a person's CV or work on screen: gone on sign-out and on taking the consent back.
function blankWork() {
  return {
    boxes: consentUi.blankBoxes(), vault: null, alert: null, alertForm: { focus: "", location: "", min: 70, mail: false, hours: [alertsUi.DEFAULT_HOUR] },
    cv: null, // the CV kept in the account: the only one the search, the score and the tailoring use
    file: null, draft: null, editBase: null, wizard: null, sectionState: new Map(), // the CV being read, typed or edited
    skillCv: null, skillForm: { skill: "", language: "", level: "", error: null, at: null },
    filters: jobsUi.blankFilters(), found: null, searching: false, lastHidden: null,
    record: null, listStatus: "loading", showHidden: false, detail: null,
    paste: pasteUi.blankPaste(), tailorLang: null, includeRefs: true, making: false, outcome: null, outcomeFor: null,
    iv: interviewUi.blankInterview(), ob: null, obUpload: false, replacing: false, doneAt: null, limited: false, remind: false,
  };
}
const api = createApi(() => state.token);
const t = (key, vars) => translate(state.uiLang, key, vars);

// --- tiny DOM helper: text is always a text node, never markup ---
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "class") el.className = v;
    else if (k === "value") el.value = v;
    else if (k === "checked" || k === "disabled" || k === "selected") el[k] = Boolean(v);
    else if (k === "style" && typeof v === "object") for (const [a, b] of Object.entries(v)) el.style.setProperty(a, b);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
function logo(size = 34) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "-6 -6 137 138"); svg.setAttribute("width", size); svg.setAttribute("height", size); svg.setAttribute("aria-hidden", "true");
  const id = `lg${Math.random().toString(36).slice(2, 7)}`;
  const defs = document.createElementNS(svg.namespaceURI, "defs");
  const grad = document.createElementNS(svg.namespaceURI, "linearGradient");
  grad.setAttribute("id", id); grad.setAttribute("x1", "0"); grad.setAttribute("y1", "0"); grad.setAttribute("x2", "125"); grad.setAttribute("y2", "126"); grad.setAttribute("gradientUnits", "userSpaceOnUse");
  for (const [o, c] of [["0", "#A8DCFF"], ["0.5", "#6FA4FF"], ["1", "#A794FF"]]) {
    const s = document.createElementNS(svg.namespaceURI, "stop"); s.setAttribute("offset", o); s.setAttribute("stop-color", c); grad.append(s);
  }
  defs.append(grad);
  const path = document.createElementNS(svg.namespaceURI, "path"); path.setAttribute("d", PATH); path.setAttribute("fill", `url(#${id})`);
  svg.append(defs, path);
  return svg;
}

// --- state helpers ---
function applyTheme() { document.documentElement.dataset.theme = state.theme; document.documentElement.lang = state.uiLang; }
function setState(patch) { Object.assign(state, patch); render(); }
const messageOf = (err) => (err instanceof ApiError ? (err.key === "raw" ? err.detail : t(err.key)) : t("errServer"));
function fail(err) {
  if (err instanceof ApiError && err.key === "errSession") endSession();
  else setState({ busy: null, error: messageOf(err) });
}
function signOut(message = null) {
  session.set("hirelign.token", null);
  Object.assign(state, blankWork(), { previousToken: null, sessionEnded: false, sessionWarn: false, menuOpen: false, profile: null, usage: null, plan: null, token: null, consent: null, accepted: false, busy: null, error: message, info: null, deleteArmed: false });
  if (location.hash) history.replaceState(null, "", location.pathname);
  state.route = parseHash("");
  render();
}
// The session ran out (or the server refused the token): sign-in again, but the work on screen stays in
// memory. It is given back only to the same account (sameAccount), never to someone else on this tab.
function endSession() {
  session.set("hirelign.token", null);
  Object.assign(state, { previousToken: state.token || state.previousToken, token: null, consent: null, busy: null, searching: false, making: false, menuOpen: false, iv: interviewUi.blankInterview(), profile: null, sessionWarn: false, sessionEnded: true, error: null, info: null, authMode: "in" });
  render();
}
let lastActivity = Date.now();
let renewing = false;
for (const kind of ["pointerdown", "keydown", "input"]) addEventListener(kind, () => { lastActivity = Date.now(); }, { passive: true, capture: true });
async function renewSession() {
  if (renewing || !state.token) return;
  renewing = true;
  try {
    const token = await api.refresh();
    session.set("hirelign.token", token.access_token);
    state.token = token.access_token;
    if (state.sessionWarn) setState({ sessionWarn: false });
  } catch (e) {
    if (e instanceof ApiError && e.key === "errSession") endSession();
  } finally { renewing = false; }
}
function sessionTick() {
  if (!state.token) return;
  const step = sessionClock.nextStep(Date.now(), state.token, lastActivity);
  if (step === "renew") renewSession();
  else if (step === "warn") setState({ sessionWarn: true });
  else if (step === "expired") endSession();
}
setInterval(sessionTick, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) sessionTick(); });
function sessionBanner() {
  if (!state.token || !state.sessionWarn) return null;
  const n = sessionClock.minutesLeft(Date.now(), state.token);
  return h("div", { class: "notice warn row", role: "status" }, h("span", {}, t("sessionWarn", { n })), h("span", { class: "spacer" }),
    h("button", { class: "small", onClick: () => { lastActivity = Date.now(); renewSession(); } }, t("sessionExtend")));
}

// --- actions ---
async function afterSignIn() {
  try {
    const info = await api.consent();
    setState({ consent: info, accepted: !info.consent_required, error: null });
    if (state.accepted) await loadVault();
    if (state.route.page === "profile") loadProfile();
  } catch (e) { fail(e); }
}
// What the account keeps: the CV, the postings, one job alert and whether the introduction was seen.
async function loadVault() {
  const token = state.token;
  const [me, status, alert] = await Promise.all([api.profile().catch((e) => e), api.vaultStatus().catch((e) => e), api.getAlert().catch((e) => e)]);
  if (state.token !== token) return;
  const lost = [me, status, alert].find((x) => x instanceof ApiError && x.key === "errSession");
  if (lost) return fail(lost);
  if (!(me instanceof Error)) Object.assign(state, { profile: me, plan: me.plan, doneAt: me.onboarding_done_at || null });
  if (status instanceof Error) {
    state.vault = { saved: false, off: status.key === "errVaultOff" };
    if (!state.vault.off) state.error = messageOf(status);
  } else {
    let cv = null;
    if (status.saved) { try { cv = await api.vaultCv(); } catch (e) { state.error = messageOf(e); } }
    if (state.token !== token) return;
    Object.assign(state, { vault: { saved: status.saved }, cv });
  }
  if (alert instanceof Error) state.alert = null;
  else {
    const s = alert.settings;
    Object.assign(state, { alert, alertForm: { focus: s.focus || "", location: s.location || "", min: s.min_score, mail: Boolean(s.email_consent), hours: alertsUi.formHours(alert) } });
  }
  if (!(me instanceof Error) && !state.vault.off) state.ob = onboardingUi.startStep({ accepted: state.accepted, doneAt: state.doneAt, hasCv: Boolean(state.cv), limited: state.limited });
  render();
  if (!state.vault.off) loadRecord();
  if (state.route.page === "detail") loadDetail(state.route.id);
  if (["detail", "interview"].includes(state.route.page)) loadCategories();
}
async function doAlert(action) {
  setState({ busy: action === "run" ? "alert" : "alertsave", error: null, info: null });
  try {
    const f = state.alertForm;
    const limit = alertsUi.hoursLimit(state.plan, state.alert && state.alert.hours_limit);
    const body = (enabled) => alertsUi.alertBody(f, enabled, limit);
    if (action === "save") setState({ alert: await api.setAlert(body(true)), info: t("alertSaved"), busy: null });
    else if (action === "off") setState({ alert: await api.setAlert(body(false)), busy: null });
    else if (action === "run") setState({ alert: await api.runAlert(), busy: null });
    else if (action === "seen") setState({ alert: await api.seenAlert(), busy: null });
    else if (action === "delete") { await api.deleteAlert(); setState({ alert: null, info: t("alertDeleted"), busy: null }); }
  } catch (e) { fail(e); }
}
async function takeToken(token) {
  // After a session ran out, the work on screen goes on only for the same account.
  if (state.previousToken && !sessionClock.sameAccount(state.previousToken, token.access_token)) signOut();
  state.previousToken = null; state.sessionEnded = false; state.sessionWarn = false;
  session.set("hirelign.token", token.access_token);
  state.token = token.access_token; state.busy = null; state.authMode = "in"; state.authInfo = null; state.resetToken = null; state.pendingEmail = null;
  await afterSignIn();
}
async function doLogin(username, password) {
  setState({ busy: "login", error: null, authInfo: null, pendingEmail: null });
  try { await takeToken(await api.login(username, password)); }
  catch (e) {
    if (e instanceof ApiError && e.key === "errNotVerified" && username.includes("@")) state.pendingEmail = username;
    fail(e);
  }
}
async function doSignUp(email, password) {
  setState({ busy: "login", error: null, authInfo: null });
  try { await api.signUp(email, password); setState({ busy: null, authMode: "in", authInfo: t("authCheckMail") }); }
  catch (e) { fail(e); }
}
async function doForgot(email) {
  setState({ busy: "login", error: null, authInfo: null });
  try { await api.forgot(email); setState({ busy: null, authMode: "in", authInfo: t("authCheckMailReset") }); }
  catch (e) { fail(e); }
}
async function doResend(email) {
  setState({ busy: "login", error: null, authInfo: null });
  try { await api.resend(email); setState({ busy: null, pendingEmail: null, authInfo: t("authCheckMail") }); }
  catch (e) { fail(e); }
}
async function doReset(password) {
  setState({ busy: "login", error: null });
  try { await takeToken(await api.reset(state.resetToken, password)); }
  catch (e) { fail(e); }
}
async function doGoogle(credential) {
  setState({ busy: "login", error: null, authInfo: null });
  try { await takeToken(await api.google(credential)); } catch (e) { fail(e); }
}
// Google's own button (the Google Identity Services script is loaded only when a Client ID is set).
// Nothing is loaded from Google until the person chooses it.
function googleButton() {
  const id = state.authConfig && state.authConfig.google_client_id;
  if (!id) return null;
  if (!state.googleOn) return h("button", { type: "button", class: "ghost", onClick: () => setState({ googleOn: true }) }, t("authGoogle"));
  const box = h("div", { class: "google-btn" });
  const draw = () => {
    if (!window.google || !window.google.accounts) return;
    window.google.accounts.id.initialize({ client_id: id, callback: (r) => doGoogle(r.credential), ux_mode: "popup" });
    window.google.accounts.id.renderButton(box, { theme: state.theme === "dark" ? "filled_black" : "outline", size: "large", width: 300, locale: state.uiLang });
  };
  if (window.google && window.google.accounts) setTimeout(draw, 0);
  else if (!document.getElementById("gsi")) {
    const tag = document.createElement("script");
    tag.id = "gsi"; tag.src = "https://accounts.google.com/gsi/client"; tag.async = true; tag.onload = () => render();
    document.head.append(tag);
  }
  return box;
}
async function doAccept(boxes) {
  if (state.busy) return;
  setState({ busy: "consent", error: null });
  try { const info = await api.accept(state.consent.active_policy_version, boxes); setState({ consent: info, accepted: !info.consent_required, busy: null }); if (state.accepted) await loadVault(); }
  catch (e) { fail(e); }
}
// --- the CV: the one kept in the account (state.cv) and the one being read or edited ---
const previewBuild = () => (state.draft ? cvedit.buildCv(state.draft, state.uiLang) : { cv: null, errors: [], warnings: [] });
function editorDirty() {
  if (!state.editBase || !state.draft) return false;
  const built = previewBuild();
  return built.cv === null || !state.cv || !cvedit.sameCv(built.cv, state.cv);
}
const skillsDirty = () => Boolean(state.skillCv && state.cv && !cvedit.sameCv(state.skillCv, state.cv));
const unsavedWork = () => editorDirty() || Boolean(state.wizard) || skillsDirty();
const closeEditor = () => ({ obUpload: false, replacing: false, editBase: null, draft: null, wizard: null, file: null, sectionState: new Map() });
function openEditor(cv, info = null) { setState({ editBase: cv, draft: cvedit.draftFromCv(cv), wizard: null, file: null, busy: null, error: null, info }); window.scrollTo({ top: 0 }); }
async function doParse() {
  if (!state.file) return;
  if (!/\.pdf$/i.test(state.file.name)) return setState({ error: t("errPdf") });
  if (state.file.size > MAX_PDF_MB * 1024 * 1024) return setState({ error: t("errSize") });
  setState({ busy: "parse", error: null, info: null });
  try { openEditor(await api.parse(state.file), t("parsed")); } catch (e) { fail(e); }
}
// Every way of making or changing the CV ends here: it is kept in the account, then used everywhere.
async function saveCv(cv, info) {
  setState({ busy: "vault", error: null, info: null });
  try {
    await api.saveCv(cv);
    Object.assign(state, closeEditor(), { cv, skillCv: null, vault: { saved: true }, busy: null, info, outcome: null, outcomeFor: null });
    if (state.ob === 1) state.ob = 2;
    state.limited = false;
    render();
    window.scrollTo({ top: 0 });
    return true;
  } catch (e) { fail(e); return false; }
}
function saveEdited() {
  const built = previewBuild();
  if (!built.cv) return setState({ error: built.errors[0], info: null });
  return saveCv(skillsUi.markAdded(state.editBase, built.cv), t("vaultSaved"));
}
async function doDeleteSavedCv() {
  if (!window.confirm(t("vaultDeleteSure"))) return;
  setState({ busy: "vault", error: null, info: null });
  try { await api.deleteSavedCv(); setState({ vault: { saved: false }, cv: null, skillCv: null, outcome: null, outcomeFor: null, ...closeEditor(), busy: null, info: t("vaultDeleted") }); }
  catch (e) { fail(e); }
}
// "I have no CV": the wizard fills a draft of its own; the CV in the account changes only when it is saved.
function startWizard() {
  Object.assign(state, { draft: cvedit.draftFromCv(cvedit.emptyCv()), editBase: null, wizard: { index: 0, noExperience: false, tried: false } });
  prepareStep(state.draft, "contact");
  setState({ error: null, info: null });
}
function uploadCard(cancel = null) {
  const input = h("input", { type: "file", accept: "application/pdf,.pdf", class: "hidden", id: "f", onChange: (e) => setState({ file: e.target.files[0] || null, error: null }) });
  const zone = h("div", { class: "dropzone", onDragover: (e) => { e.preventDefault(); zone.classList.add("drag"); }, onDragleave: () => zone.classList.remove("drag"), onDrop: (e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setState({ file: f, error: null }); } },
    h("p", {}, t("uploadHint", { mb: MAX_PDF_MB })), input,
    h("button", { class: "ghost", id: "cv-choose", onClick: () => input.click() }, t("choose")), state.file ? h("p", {}, state.file.name) : null);
  return h("section", { class: "card" }, h("h2", {}, t("uploadTitle")), notices(), zone,
    h("p", { class: "muted" }, t("pdfNotKept")),
    h("div", { class: "row" }, h("button", { id: "cv-read", disabled: !state.file || Boolean(state.busy), onClick: doParse }, t("parse")),
      h("button", { class: "ghost", id: "cv-hand", disabled: Boolean(state.busy), onClick: startWizard }, t("byHand")),
      cancel ? h("button", { class: "ghost", onClick: cancel }, t("cancel")) : null),
    state.busy === "parse" ? busyBox("parsing") : null);
}
// The CV while it is typed or edited, or null when none is.
function cvWork() {
  if (state.wizard) {
    return h("section", { class: "card" }, h("h2", {}, t("wizardTitle")), notices(), wizardView({
      h, lang: state.uiLang, state, rerender: render, busy: Boolean(state.busy), summary: cvSummary,
      pdf: async (cv) => {
        setState({ busy: "pdf", error: null });
        try { saveFile(await api.render(cv, cvLanguage(cv) || state.uiLang, true), "cv.pdf"); setState({ busy: null }); } catch (e) { fail(e); }
      },
      finish: (cv) => saveCv(cv, t("vaultSaved")),
      cancel: () => setState(closeEditor()),
    }));
  }
  if (!state.editBase) return null;
  return h("section", { class: "card" }, h("h2", {}, t("editTitle")), notices(), editorView({
    h, t, lang: state.uiLang, state, rerender: () => render(), unsaved: editorDirty(), preview: previewBuild, saving: state.busy === "vault",
    save: saveEdited, cancel: () => { if (!editorDirty() || window.confirm(t("leaveUnsaved"))) setState({ ...closeEditor(), error: null, info: null }); },
  }));
}
function cvSummary(cv) {
  const chips = (list) => h("div", {}, list.map((x) => h("span", { class: "chip" }, x)));
  const skills = cv.skills?.technical_skills || [];
  const langs = (cv.languages || []).map((l) => `${l.name}${l.proficiency ? ` · ${l.proficiency}` : ""}`);
  return h("section", { class: "card" }, h("h3", {}, cv.contact?.full_name || t("noName")),
    h("p", { class: "muted" }, [cv.contact?.email, cv.contact?.location].filter(Boolean).join(" · ")),
    h("p", {}, `${t("experience")}: ${(cv.work_experience || []).length} ${t("positions")} · ${t("education")}: ${(cv.education || []).length}`),
    skills.length ? [h("h3", {}, t("skills")), chips(skills)] : null,
    langs.length ? [h("h3", {}, t("languages")), chips(langs)] : null);
}
// "My CV" on the profile.
function myCvCards() {
  if (!state.accepted || !state.vault) return [];
  if (state.vault.off) return [h("section", { class: "card" }, h("h3", {}, t("vaultTitle")), h("div", { class: "notice warn" }, t("errVaultOff")))];
  const work = cvWork();
  if (work) return [work];
  if (!state.cv) return [uploadCard()];
  if (state.replacing) return [uploadCard(() => setState({ replacing: false, file: null }))];
  return [h("section", { class: "card" }, h("h3", {}, t("vaultTitle")), h("p", { class: "muted" }, t("vaultSavedOn")),
    h("div", { class: "row" }, h("button", { class: "ghost", id: "cv-edit", disabled: Boolean(state.busy), onClick: () => openEditor(state.cv) }, t("cvEdit")),
      h("button", { class: "ghost", id: "cv-replace", disabled: Boolean(state.busy), onClick: () => setState({ replacing: true, error: null, info: null }) }, t("cvReplace")),
      h("a", { class: "btn ghost", href: hashFor("skills") }, skillsUi.TEXT.title[state.uiLang === "tr" ? 1 : 0]),
      h("span", { class: "spacer" }), h("button", { class: "ghost danger-outline", disabled: Boolean(state.busy), onClick: doDeleteSavedCv }, t("vaultDelete")))),
  cvSummary(state.cv)];
}
// --- the skill set ---
function skillsPageView() {
  const form = state.skillForm;
  const change = (at, result, clear) => {
    Object.assign(form, { error: result.error, at });
    if (!result.error) { state.skillCv = result.cv; Object.assign(form, clear); }
    setState({ info: null, error: null });
    if (at === "skill" && !result.error) document.getElementById("sk-new")?.focus();
  };
  const cv = state.skillCv || state.cv;
  return skillsUi.skillsPage({
    h, lang: state.uiLang, cv, form, notices: notices(), busy: Boolean(state.busy), saving: state.busy === "vault", unsaved: skillsDirty(),
    addSkill: () => change("skill", skillsUi.addSkill(cv, form.skill), { skill: "" }),
    removeSkill: (name) => change("skill", skillsUi.removeSkill(cv, name), {}),
    addLanguage: () => change("language", skillsUi.addLanguage(cv, form.language, form.level), { language: "", level: "" }),
    removeLanguage: (name) => change("language", skillsUi.removeLanguage(cv, name), {}),
    discard: () => setState({ skillCv: null, skillForm: { skill: "", language: "", level: "", error: null, at: null } }),
    save: () => saveCv(state.skillCv, t("vaultSaved")),
  });
}
// --- the postings: the search, the two lists, one posting ---
let recordAt = 0;
async function loadRecord() {
  recordAt = Date.now();
  try { state.record = await api.savedJobs(); state.listStatus = "ready"; }
  catch (e) {
    state.listStatus = "error";
    if (e instanceof ApiError && e.key === "errVaultOff") state.vault = { saved: false, off: true };
    // The list shows its own error line; only a lost session goes through fail().
    if (e instanceof ApiError && e.key === "errSession") return fail(e);
  }
  render();
}
// A posting saved in the extension shows up when this window comes to the front, at most every 15 seconds.
function refreshLists() {
  if (document.hidden || !state.token || !state.accepted || !state.vault || state.vault.off || Date.now() - recordAt < 15000) return;
  loadRecord();
}
document.addEventListener("visibilitychange", refreshLists);
addEventListener("focus", refreshLists);

async function doSearch() {
  if (!state.cv || state.searching) return;
  setState({ searching: true, error: null, info: null, lastHidden: null });
  const token = state.token;
  try {
    const found = await api.findJobs(jobsUi.searchBody(state.cv, state.filters, state.uiLang));
    if (state.token) setState({ found, searching: false });
  } catch (e) { state.searching = false; if (state.token || !token) fail(e); }
}
async function doMark(item, status) {
  if (state.busy) return;
  const id = jobsUi.savedId(state.record, item.url);
  const kept = id ? state.record.jobs.find((j) => j.id === id) : null;
  setState({ busy: "mark", error: null, info: null });
  try {
    const record = await api.markJob(kept ? savedUi.labelBody(kept, status) : jobsUi.cardOf(item, status));
    setState({ record, listStatus: "ready", busy: null, lastHidden: status === "hidden" ? { url: item.url, before: kept ? kept.status : null } : null });
  } catch (e) { fail(e); }
}
async function doRemove(job, sure = true) {
  if (state.busy || (sure && !window.confirm(t("removeSure")))) return false;
  setState({ busy: "mark", error: null, info: null });
  try { await api.removeSavedJob(job.id); setState({ record: await api.savedJobs(), busy: null, lastHidden: null }); return true; }
  catch (e) { fail(e); return false; }
}
function doUnmark(item) {
  const id = jobsUi.savedId(state.record, item.url);
  const job = id && state.record.jobs.find((j) => j.id === id);
  if (job) doRemove(job, Boolean(job.analysis || job.has_posting)); // an analysed posting is never lost by one press
}
async function doUndoHide() {
  const { url, before } = state.lastHidden;
  const id = jobsUi.savedId(state.record, url);
  const job = id && state.record.jobs.find((j) => j.id === id);
  if (!job) return setState({ lastHidden: null });
  if (before) { await doMark(job, before); setState({ lastHidden: null }); } else await doRemove(job, false);
}
function panelContext() {
  return {
    h, lang: state.uiLang, notices: notices(), busy: Boolean(state.busy), hasCv: Boolean(state.cv), limited: state.limited, canSave: !(state.vault && state.vault.off),
    filters: state.filters, searching: state.searching, found: state.found, search: doSearch, completeProfile: () => { state.limited = false; if (!state.doneAt) setState({ ob: 1 }); else go("profile"); },
    mark: doMark, unmark: doUnmark, undo: state.lastHidden ? doUndoHide : null,
    record: state.record, listStatus: state.listStatus, reload: () => { state.listStatus = "loading"; render(); loadRecord(); },
    reminder: state.remind, dismiss: () => setState({ remind: false }), skillCount: skillsUi.skillCount(state.cv),
    showHidden: state.showHidden, toggleHidden: () => setState({ showHidden: !state.showHidden }), restore: (job) => doMark(job, "liked"),
  };
}
async function loadDetail(id) {
  state.detail = null;
  render();
  try { const job = await api.savedJob(id); if (state.route.id === id) setState({ detail: job }); }
  catch (e) {
    if (e instanceof ApiError && e.status === 404) { if (state.route.id === id) setState({ detail: false }); } else { state.detail = false; fail(e); }
  }
}
async function setDetailStatus(job, status) {
  await doMark(job, status);
  if (!state.error && state.route.id === job.id) loadDetail(job.id);
}
function shortcutFor(analysis) {
  if (!analysis) return null;
  return interviewUi.shortcutCard({ h, lang: state.uiLang, items: interviewUi.shortcuts(detailUi.gapsOf(analysis), state.iv.cats), open: (id) => { go("interview"); openCategory(id); } });
}
function detailPageView() {
  const job = state.detail;
  return detailUi.detailPage({
    h, lang: state.uiLang, job, busy: Boolean(state.busy), notices: notices(), setStatus: setDetailStatus,
    remove: async (item) => { if (await doRemove(item)) go("saved"); },
    tailor: job ? tailorPart(job.id, { score: job.analysis ? job.analysis.score : null, hasPosting: Boolean(job.posting), make: (lang) => api.optimizeSaved(job.id, lang) }) : null,
    shortcut: job ? shortcutFor(job.analysis) : null,
  });
}
// --- the tailored CV of one posting; "key" says which posting the result on screen belongs to ---
const tailorLanguage = () => state.tailorLang || cvLanguage(state.cv) || state.uiLang;
async function doTailor(key, make) {
  if (state.making) return;
  const lang = tailorLanguage();
  setState({ making: key, error: null, info: null, outcome: null, outcomeFor: null });
  try {
    const answer = await make(lang);
    if (state.token) setState({ making: false, outcome: { ...answer.outcome, lang }, outcomeFor: key });
  } catch (e) { state.making = false; fail(e); }
}
async function doPdf() {
  setState({ busy: "pdf", error: null });
  try { saveFile(await api.render(state.outcome.cv, state.outcome.lang, state.includeRefs), "cv.pdf"); setState({ busy: null }); }
  catch (e) { fail(e); }
}
function tailorPart(key, { score, hasPosting, make }) {
  const done = state.outcomeFor === key && state.outcome;
  const out = [tailorUi.tailorCard({
    h, lang: state.uiLang, score, hasPosting, hasCv: Boolean(state.cv), language: tailorLanguage(), making: state.making === key, busy: Boolean(state.busy || state.making), done: Boolean(done),
    setLanguage: (lang) => setState({ tailorLang: lang }), make: () => doTailor(key, make),
  })];
  if (done) {
    out.push(...tailorUi.resultView({ h, lang: state.uiLang, outcome: done, busy: Boolean(state.busy), pdfBusy: state.busy === "pdf", includeRefs: state.includeRefs,
      setRefs: (on) => { state.includeRefs = on; }, pdf: doPdf, copy: copyText, summary: cvSummary }));
  }
  return out;
}
// --- a posting text pasted by hand ---
async function doPasteAnalyze() {
  const form = state.paste;
  const problem = pasteUi.textProblem(form.text);
  const link = pasteUi.cleanLink(form.link);
  if (problem) return setState({ error: pasteUi.TEXT[problem][state.uiLang === "tr" ? 1 : 0], info: null });
  if (link === false) return setState({ error: pasteUi.TEXT.badLink[state.uiLang === "tr" ? 1 : 0], info: null });
  const text = form.text;
  // The address of the posting saved before is not the address of this one: it would overwrite it.
  if (form.savedLink && form.savedLink === link && text !== form.scored) Object.assign(form, { link: "", company: "" });
  setState({ busy: "paste", error: null, info: null, outcome: null, outcomeFor: null });
  try {
    const result = await api.analyzeMine(pasteUi.analyzeBody(text, state.uiLang));
    Object.assign(form, { result, scored: text, savedId: null });
    setState({ busy: null });
    loadCategories();
  } catch (e) { fail(e); }
}
async function doPasteSave() {
  const form = state.paste;
  const link = pasteUi.cleanLink(form.link);
  if (!form.result || !link) return;
  setState({ busy: "mark", error: null, info: null });
  try {
    const record = await api.markJob(pasteUi.saveBody(form.result, link, form.company, pasteUi.TEXT.untitled[state.uiLang === "tr" ? 1 : 0]));
    const newest = [...record.jobs].sort((a, b) => Date.parse(b.saved_at) - Date.parse(a.saved_at))[0];
    form.savedLink = link;
    form.savedId = jobsUi.savedId(record, link) || (newest && newest.id);
    setState({ record, listStatus: "ready", busy: null });
  } catch (e) { fail(e); }
}
function pastePageView() {
  const form = state.paste; const r = form.result;
  return pasteUi.pastePage({
    h, lang: state.uiLang, form, notices: notices(), busy: Boolean(state.busy), analyzing: state.busy === "paste", hasCv: Boolean(state.cv), canSave: !(state.vault && state.vault.off),
    analyze: doPasteAnalyze, save: doPasteSave, touched: () => { if (form.result) setTimeout(render, 0); }, // after the next field has the focus
    tailor: r ? tailorPart("paste", { score: r.score, hasPosting: true, make: (lang) => api.optimize(state.cv, r.posting, form.company.trim(), lang) }) : null,
    shortcut: r ? shortcutFor(r) : null,
  });
}
// --- the introduction ---
async function checkZip() {
  if (state.zip !== null) return;
  state.zip = await api.hasZip(onboardingUi.ZIP);
  render();
}
async function finishOnboarding() {
  Object.assign(state, { ob: null, doneAt: new Date().toISOString(), info: null, error: null });
  render();
  window.scrollTo({ top: 0 });
  try { await api.finishOnboarding(); } catch { /* the panel opens anyway; the next sign-in shows it again */ }
}
function onboardingView(step, again) {
  if (step === 1) {
    const work = cvWork();
    if (work) return [work];
    if (state.obUpload) return [uploadCard(() => setState({ obUpload: false, file: null, error: null }))];
    return onboardingUi.profileStep({ h, lang: state.uiLang, notices: notices(), busy: Boolean(state.busy), upload: () => setState({ obUpload: true, error: null }), byHand: startWizard, goLimited: () => setState({ limited: true, ob: null, error: null }) });
  }
  const move = (n, later) => {
    if (later !== undefined) state.remind = later;
    setState({ ...(again ? { howto: n } : { ob: n }), error: null, info: null });
    window.scrollTo({ top: 0 });
  };
  const ctx = { h, lang: state.uiLang, notices: notices(), busy: Boolean(state.busy), again, go: move, copy: copyText, zip: state.zip, canInstall: onboardingUi.canInstall(navigator.userAgent), finish: again ? () => go("panel") : finishOnboarding };
  if (step === 2) { checkZip(); return onboardingUi.extensionStep(ctx); }
  return onboardingUi.panelStep(ctx);
}
async function copyText(text) { try { await navigator.clipboard.writeText(text); return true; } catch { return false; } }
// --- interview practice: a hand-written pool by skill; answers stay in this page's memory ---
async function loadCategories() {
  if (state.iv.cats) return;
  try { const data = await api.interviewPool(); state.iv.cats = data.categories; state.iv.notice = data.notice; render(); }
  catch { /* the page shows its error when it is opened; the shortcuts just do not appear */ }
}
async function openCategory(id) {
  const iv = state.iv;
  Object.assign(iv, { catId: id, pool: null, extra: [], level: "any", current: null });
  setState({ error: null, info: null });
  try { iv.pool = await api.interviewCategory(id); render(); }
  catch (e) { Object.assign(iv, { catId: null }); fail(e); }
}
function closeCategory() { Object.assign(state.iv, { catId: null, pool: null, extra: [], current: null }); render(); }
async function doMore() {
  const iv = state.iv;
  if (!iv.catId) return;
  setState({ busy: "more", error: null });
  try {
    const answer = await api.interviewMore(interviewUi.moreBody(iv.catId, iv.level, iv.extra.map((q) => q.question), state.uiLang));
    const have = new Set([...iv.pool.questions, ...iv.extra].map((q) => q.id));
    iv.extra.push(...answer.questions.filter((q) => !have.has(q.id)));
    setState({ busy: null });
  } catch (e) { fail(e); }
}
async function doFeedback(question) {
  const text = (state.iv.answers[question.id] || "").trim();
  if (interviewUi.wordCount(text) < 5) return setState({ error: t("errShortAnswer") });
  setState({ busy: `feedback:${question.id}`, error: null });
  try {
    state.iv.feedback[question.id] = await api.interviewFeedback(interviewUi.feedbackBody(question, text, state.uiLang));
    setState({ busy: null });
  } catch (e) { fail(e); }
}
function interviewPageView() {
  return interviewUi.interviewPage({
    h, lang: state.uiLang, page: state.iv, busy: Boolean(state.busy), making: state.busy === "more",
    checking: state.busy && state.busy.startsWith("feedback:") ? state.busy.slice(9) : null, notices: notices(),
    openCategory, closeCategory, more: doMore, check: doFeedback,
    open: (id) => { state.iv.current = id; render(); },
    togglePoints: (id) => { state.iv.shown[id] = !state.iv.shown[id]; render(); },
    setLevel: (level) => { state.iv.level = level; render(); },
    back: () => go("panel"),
  });
}
// Saves a blob the API answered as a file, under a name of our choosing.
function saveFile(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
// The right of access (KVKK md. 11, GDPR art. 15/20): everything kept about the account, as JSON.
async function doExport() {
  setState({ busy: "export", error: null, info: null });
  try { saveFile(await api.exportData(), "hirelign-verilerim.json"); setState({ busy: null, info: t("exportDone") }); }
  catch (e) { fail(e); }
}
async function doMarketing(allow) {
  if (state.busy) return;
  setState({ busy: "marketing", error: null, info: null });
  try { const info = await consentUi.setMarketing(api, allow); setState({ busy: null, consent: info, info: t("marketingSaved") }); }
  catch (e) { fail(e); }
}
async function doWithdraw() {
  if (state.busy) return;
  setState({ busy: "withdraw", error: null, info: null });
  try {
    const info = await consentUi.withdrawConsent(api, () => window.confirm(t(consentUi.WITHDRAW_CONFIRM_KEY)));
    if (!info) return setState({ busy: null });
    setState({ ...blankWork(), busy: null, consent: info, accepted: false, info: t("withdrawn") });
  } catch (e) { fail(e); }
}
function consentCard() {
  if (!state.consent) return null;
  const on = Boolean(state.consent.marketing_opt_in);
  const box = h("input", { type: "checkbox", id: "mk", checked: on, disabled: Boolean(state.busy), onChange: (e) => doMarketing(e.target.checked) });
  return h("section", { class: "card" }, h("h3", {}, t("marketingLabel")),
    h("label", { class: "inline", for: "mk" }, box, t("marketingOn")),
    state.accepted ? h("p", {}, h("button", { class: "ghost danger-outline", disabled: Boolean(state.busy), onClick: doWithdraw }, t("withdrawBtn"))) : null);
}
async function doDelete() {
  try { await api.deleteAccount(); signOut(t("deleted")); } catch (e) { fail(e); }
}

// --- views ---
// --- the pages: the address part after "#" says which one is open ---
function go(page, id = null) {
  const hash = hashFor(page, id);
  if (parseHash(location.hash).page === page && page !== "detail") { state.menuOpen = false; openRoute(); return; }
  location.hash = hash;
}
function openRoute() {
  const route = parseHash(location.hash);
  const same = route.page === state.route.page && route.id === state.route.id;
  // Edits that were not saved are not thrown away by a link: the person is asked first.
  if (!same && state.token && unsavedWork() && !(state.ob === 1 && route.page === "panel")) {
    if (!window.confirm(t("leaveUnsaved"))) { history.replaceState(null, "", hashFor(state.route.page, state.route.id)); state.menuOpen = false; render(); return; }
    Object.assign(state, closeEditor(), { skillCv: null });
  }
  Object.assign(state, { route, menuOpen: false, error: null, info: null, replacing: false, careerSaved: false, deleteArmed: false });
  if (route.page === "howto") state.howto = 2;
  render();
  if (!same) window.scrollTo({ top: 0 });
  loadRoute();
}
function loadRoute() {
  if (!state.token) return;
  const { page, id } = state.route;
  if (page === "profile") return void loadProfile();
  if (!state.accepted) return;
  if (page === "detail") { loadDetail(id); loadCategories(); }
  else if (page === "interview") loadCategories();
  else if (["panel", "saved", "applied"].includes(page) && state.vault && Date.now() - recordAt > 1000) loadRecord();
}
function setMenu(open) {
  setState({ menuOpen: open });
  (open ? document.querySelector("#menu a, #menu button") : document.getElementById("menu-btn"))?.focus();
}
function switchTheme() { state.theme = state.theme === "dark" ? "light" : "dark"; savePref("hirelign.theme", state.theme); render(); }
function switchLang() { state.uiLang = state.uiLang === "tr" ? "en" : "tr"; savePref("hirelign.lang", state.uiLang); render(); }
function topbar() {
  const tools = [];
  if (state.installEvent) tools.push(h("button", { class: "ghost", onClick: async () => { const e = state.installEvent; state.installEvent = null; e.prompt(); await e.userChoice; render(); } }, t("install")));
  if (!state.token) {
    tools.push(h("a", { class: "btn ghost", href: "/" }, t("homePage")),
      h("button", { class: "ghost", id: "top-lang", "aria-label": t("uiLang"), onClick: switchLang }, state.uiLang === "tr" ? "EN" : "TR"),
      h("button", { class: "ghost", id: "top-theme", "aria-label": t("theme"), onClick: switchTheme }, state.theme === "dark" ? t("light") : t("dark")));
  }
  return h("header", { class: "topbar" },
    h("div", { class: "row" }, state.token ? menuButton({ h, lang: state.uiLang, open: state.menuOpen, toggle: () => setMenu(!state.menuOpen) }) : null,
      h("a", { class: "brand", href: "#", "aria-label": "Hirelign" }, logo(), h("span", {}, "hire", h("b", {}, "lign")))),
    h("div", { class: "tools" }, tools));
}
const notices = () => [
  state.error ? h("div", { class: "notice err", role: "alert" }, state.error) : null,
  state.info ? h("div", { class: "notice good", role: "status" }, state.info) : null,
];
const busyBox = (key) => h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", t(key));

function loginView() {
  const mode = state.resetToken ? "reset" : state.authMode;
  const cfg = state.authConfig || { email_signup: false, google_client_id: null };
  const mail = h("input", { type: "text", id: "u", autocomplete: mode === "in" ? "username" : "email", required: true, value: state.pendingEmail || "" });
  const pass = h("input", { type: "password", id: "p", autocomplete: mode === "in" ? "current-password" : "new-password", required: true });
  const go = (m) => setState({ authMode: m, error: null, authInfo: null, pendingEmail: null });
  const link = (m, key) => h("button", { type: "button", class: "ghost small", onClick: () => go(m) }, t(key));
  const busy = state.busy === "login";
  const submit = (e) => {
    e.preventDefault();
    if (mode === "in") doLogin(mail.value.trim(), pass.value);
    else if (mode === "up") doSignUp(mail.value.trim(), pass.value);
    else if (mode === "forgot") doForgot(mail.value.trim());
    else doReset(pass.value);
  };
  const title = { in: "signInTitle", up: "authSignUpTitle", forgot: "authForgotTitle", reset: "authResetTitle" }[mode];
  const fields = [];
  if (mode !== "reset") fields.push(h("label", { for: "u" }, t(mode === "in" ? "authIdentifier" : "authEmail")), mail);
  if (mode !== "forgot") fields.push(h("label", { for: "p" }, t(mode === "in" ? "password" : "authNewPassword")), pass);
  if (mode === "up" || mode === "reset") fields.push(h("p", { class: "muted" }, t("authPasswordRule")));
  const submitKey = { in: "signIn", up: "authSignUp", forgot: "authSendReset", reset: "authSetPassword" }[mode];
  const links = [];
  if (mode === "in") { if (cfg.email_signup) links.push(link("up", "authToSignUp"), " "); links.push(link("forgot", "authForgot")); }
  else links.push(link("in", "authToSignIn"));
  return h("form", { class: "card", onSubmit: submit },
    h("h2", {}, t(title)), state.sessionEnded && mode === "in" ? h("div", { class: "notice warn", role: "status" }, t(unsavedWork() ? "sessionEndedKept" : "sessionEnded")) : null, notices(),
    state.authInfo ? h("div", { class: "notice", role: "status" }, state.authInfo) : null,
    state.pendingEmail ? h("p", {}, h("button", { type: "button", class: "ghost small", onClick: () => doResend(state.pendingEmail) }, t("authResend"))) : null,
    fields,
    mode === "in" && !cfg.email_signup ? h("p", { class: "muted" }, t("signInHint")) : null,
    h("button", { type: "submit", disabled: busy }, t(submitKey)),
    h("p", {}, links),
    mode === "in" && cfg.google_client_id ? [h("p", { class: "muted center" }, t("authOr")), googleButton()] : null,
    h("p", {}, h("button", { type: "button", class: "ghost small", id: "notice-settings", onClick: () => setState({ noticeOpen: true }) }, t("noticeSettings"))));
}
function consentView() {
  const main = h("input", { type: "checkbox", id: "c", checked: state.boxes.main, "aria-required": "true" });
  const abroad = h("input", { type: "checkbox", id: "c2", checked: state.boxes.abroad, "aria-required": "true" });
  const marketing = h("input", { type: "checkbox", id: "c3", checked: state.boxes.marketing });
  const btn = h("button", { disabled: state.busy === "consent" || !consentUi.canContinue(state.boxes), onClick: () => doAccept({ explicitConsent: main.checked, abroadTransfer: abroad.checked, marketingOptIn: marketing.checked }) }, t("consentBtn"));
  const sync = () => { state.boxes = { main: main.checked, abroad: abroad.checked, marketing: marketing.checked }; btn.disabled = state.busy === "consent" || !(main.checked && abroad.checked); };
  for (const box of [main, abroad, marketing]) box.addEventListener("change", sync);
  return h("section", { class: "card" }, h("h2", {}, t("consentTitle")), notices(), h("p", {}, t("consentBody")),
    h("div", { class: "notice" }, h("h3", {}, t("consentExplicitTitle")), h("ul", {}, [1, 2, 3, 4].map((n) => h("li", {}, t(`consentX${n}`))))),
    h("p", { class: "muted" }, t("consentCheck", { v: state.consent.active_policy_version }),
      " ", h("button", { type: "button", class: "ghost small", id: "kvkk-link", onClick: () => setState({ noticeOpen: true, kvkkOpen: true }) }, t("kvkkLink"))),
    h("fieldset", { class: "consent-boxes" }, h("legend", {}, t("consentRequired")),
      h("label", { class: "inline", for: "c" }, main, t("consentCheckMain")),
      h("label", { class: "inline", for: "c2" }, abroad, t("consentCheckAbroad"))),
    h("label", { class: "inline", for: "c3" }, marketing, t("consentCheckMarketing")), btn);
}
const when = (iso) => { try { return new Date(iso).toLocaleString(state.uiLang === "tr" ? "tr-TR" : "en-GB"); } catch { return iso; } };
// 24 buttons, one per hour of the day (Turkish time). The night hours are marked as the suggestion.
function hoursPicker(f, limit) {
  const full = f.hours.length >= limit;
  return h("div", { class: "hours", role: "group", "aria-label": t("alertHours") },
    ...Array.from({ length: 24 }, (_, hour) => {
      const on = f.hours.includes(hour);
      return h("button", {
        type: "button", class: `hour ${on ? "on" : ""} ${alertsUi.isNight(hour) ? "night" : ""}`, "aria-pressed": String(on),
        disabled: Boolean(state.busy) || (!on && full),
        onClick: () => setState({ alertForm: { ...f, hours: alertsUi.toggleHour(f.hours, hour, limit) } }),
      }, alertsUi.hourLabel(hour));
    }));
}
const COLORS = { GREEN: "var(--ok)", YELLOW: "var(--warn)", RED: "var(--bad)" };
function alertCard() {
  if (!state.vault || state.vault.off) return null;
  const a = state.alert; const f = state.alertForm;
  const focus = h("input", { type: "text", id: "af", value: f.focus, maxlength: "100", placeholder: t("jobsFocusEx"), onInput: (e) => { f.focus = e.target.value; } });
  const where = h("input", { type: "text", id: "al", value: f.location, maxlength: "100", onInput: (e) => { f.location = e.target.value; } });
  const min = h("input", { type: "number", id: "am", value: f.min, min: "0", max: "100", onInput: (e) => { f.min = e.target.value; } });
  const limit = alertsUi.hoursLimit(state.plan, a && a.hours_limit);
  const mailTick = h("input", { type: "checkbox", id: "ac", checked: f.mail, onChange: (e) => setState({ alertForm: { ...f, mail: e.target.checked } }) });
  const card = h("section", { class: "card" }, h("h3", {}, t("alertTitle")), h("p", { class: "muted" }, t("alertHint")),
    state.vault.saved ? null : h("div", { class: "notice warn" }, t("alertNeedCv")),
    h("label", { for: "af" }, t("jobsFocus")), focus, h("label", { for: "al" }, t("jobsLocation")), where, h("label", { for: "am" }, t("alertMin")), min,
    h("label", {}, t("alertHours")), h("p", { class: "muted" }, t("alertHoursHint", { n: limit })), hoursPicker(f, limit),
    h("p", { class: "muted" }, t("alertHoursChosen", { hours: alertsUi.hoursText(f.hours), n: f.hours.length, max: limit })),
    h("label", { class: "check" }, mailTick, " ", t("alertMailConsent")), h("p", { class: "muted" }, t("alertMailHint")),
    h("p", { class: "muted" }, t("alertPlan", { n: limit })),
    h("p", { class: "row" }, h("button", { class: "ghost", disabled: Boolean(state.busy) || !f.mail, onClick: () => doAlert("save") }, t("alertSet")),
      a ? h("button", { class: "ghost", disabled: Boolean(state.busy), onClick: () => doAlert(a.settings.enabled ? "off" : "save") }, a.settings.enabled ? t("alertOff") : t("alertOn")) : null,
      a ? h("span", { class: "spacer" }) : null,
      a ? h("button", { class: "ghost danger-outline", disabled: Boolean(state.busy), onClick: () => doAlert("delete") }, t("alertDelete")) : null),
    state.busy === "alert" ? busyBox("alertRunning") : null);
  if (!a) return card;
  if (!a.settings.enabled) card.append(h("p", { class: "muted" }, t("alertSwitchedOff")));
  const meta = [a.last_run_at ? `${t("alertLast")}: ${when(a.last_run_at)}` : null, a.next_run_at && a.settings.enabled ? `${t("alertNext")}: ${when(a.next_run_at)}` : null].filter(Boolean).join(" · ");
  if (meta) card.append(h("p", { class: "muted" }, meta));
  if (a.last_status === "no_cv") card.append(h("div", { class: "notice warn" }, t("alertStNoCv")));
  if (a.last_status === "error") card.append(h("div", { class: "notice warn" }, t("alertStError")));
  if (a.last_status === "mail_failed") card.append(h("div", { class: "notice warn" }, t("alertStMail")));
  if (a.last_sent) card.append(h("p", {}, t("alertSent", { n: a.last_sent })));
  const shown = a.matches.filter((m) => !m.mailed);
  if (a.new_count) card.append(h("p", {}, h("strong", {}, t("alertNewCount", { n: a.new_count })), " ", h("button", { class: "ghost small", disabled: Boolean(state.busy), onClick: () => doAlert("seen") }, t("alertSeen"))));
  if (!shown.length) card.append(h("p", { class: "muted" }, t("alertNoMatches")));
  else card.append(h("p", { class: "muted" }, t("scoreNote")));
  for (const m of shown) {
    const color = COLORS[m.color_code] || "var(--muted)";
    card.append(h("div", { class: "job-item" }, h("h3", {}, m.title, m.new ? h("span", { class: "chip attested" }, t("alertNew")) : null),
      h("p", { class: "muted" }, [m.company, m.published ? `${t("jobsPublished")}: ${m.published}` : null, when(m.found_at)].filter(Boolean).join(" · ")),
      h("div", { class: "light", style: { "--ring": color } }, h("i"), `${m.score}/100${m.color_code ? ` · ${m.color_code}` : ""}`),
      h("p", { class: "muted" }, t("jobsPrelim")),
      h("p", {}, h("a", { href: m.url, target: "_blank", rel: "noopener noreferrer" }, t("jobsOpen")))));
  }
  return card;
}
// --- the profile: the account, its CV, its use this month, the password, what is kept, and the way out ---
async function loadProfile() {
  try {
    const [profile, usage, consent] = await Promise.all([api.profile(), api.usage().catch(() => null), api.consent().catch(() => null)]);
    setState({ profile, usage, consent: consent || state.consent });
  } catch (e) { fail(e); }
}
async function doCareer(option) {
  const body = careerUi.careerBody(option);
  setState({ busy: "career", careerSaved: false, error: null, info: null });
  try {
    const res = await api.setCareer(body);
    setState({ busy: null, careerSaved: true, profile: { ...state.profile, career_status: res.status, career_changed_at: res.changed_at } });
  } catch (e) { fail(e); }
}
async function doChangePassword(current, next, form) {
  if (next.length < 12) return setState({ error: t("pwTooShort"), info: null });
  setState({ busy: "password", error: null, info: null });
  try {
    const token = await api.changePassword(current, next);
    session.set("hirelign.token", token.access_token);
    state.token = token.access_token;
    form.reset();
    setState({ busy: null, info: t("pwChanged") });
  } catch (e) { fail(e); }
}
function signInMethod(p) {
  if (!p.has_password) return t("viaGoogle");
  return p.email ? t("viaEmail") : t("viaUsername");
}
function careerCard() {
  const p = state.profile;
  return careerUi.careerView({ h, lang: state.uiLang, status: p.career_status || null, changedAt: p.career_changed_at, busy: state.busy === "career", saved: Boolean(state.careerSaved), onChange: doCareer });
}
function profileView() {
  const p = state.profile;
  if (!p) return [h("section", { class: "card" }, notices(), state.error ? h("button", { class: "ghost", onClick: loadProfile }, t("retry")) : h("span", { class: "spinner" }))];
  const who = p.email || p.username || "—";
  const date = (iso) => (iso ? new Date(iso).toLocaleDateString(state.uiLang === "tr" ? "tr-TR" : "en-GB", { year: "numeric", month: "long", day: "numeric" }) : "—");
  const paid = p.plan && p.plan !== "free";
  const header = h("section", { class: "card profile-head" },
    h("div", { class: "avatar", "aria-hidden": "true" }, who.slice(0, 1).toLocaleUpperCase(state.uiLang)),
    h("div", {}, h("h2", {}, who), h("p", { class: "muted" }, signInMethod(p), " · ", t("memberSince", { d: date(p.created_at) })),
      h("p", {}, h("span", { class: `chip ${paid ? "attested" : ""}` }, paid ? t("plan_paid") : t("plan_free")), " ",
        p.identity_verified_at || !p.email ? null : h("span", { class: "chip" }, t("notVerified"))),
      h("p", { class: "muted small" }, p.consent_policy_version ? t("consentOn", { v: p.consent_policy_version, d: date(p.consent_timestamp) }) : t("consentNone"))));
  const u = state.usage;
  const usage = u ? h("section", { class: "card" }, h("h3", {}, t("usageTitle")),
    h("div", { class: "meter", role: "meter", "aria-valuemin": 0, "aria-valuemax": u.monthly_token_quota, "aria-valuenow": u.tokens_used, "aria-label": t("usageTitle") },
      h("span", { style: { width: `${Math.min(100, Math.round((u.tokens_used / Math.max(1, u.monthly_token_quota)) * 100))}%` } })),
    h("p", { class: "muted" }, t("usageLine", { used: u.tokens_used.toLocaleString(state.uiLang), quota: u.monthly_token_quota.toLocaleString(state.uiLang), d: date(u.period_end) })),
    state.accepted ? h("p", {}, h("a", { class: "btn ghost", href: hashFor("plans") }, t("plansBtn"))) : null) : null;
  let security;
  if (p.has_password) {
    const current = h("input", { type: "password", id: "pw-now", autocomplete: "current-password", required: true });
    const next = h("input", { type: "password", id: "pw-new", autocomplete: "new-password", required: true, minLength: 12 });
    const form = h("form", { onSubmit: (e) => { e.preventDefault(); doChangePassword(current.value, next.value, form); } },
      h("div", { class: "grid" }, h("div", {}, h("label", { for: "pw-now" }, t("pwCurrent")), current), h("div", {}, h("label", { for: "pw-new" }, t("authNewPassword")), next)),
      h("p", { class: "muted" }, t("authPasswordRule"), " ", t("pwOthersOut")),
      h("p", { class: "row end" }, h("button", { type: "submit", class: "ghost", disabled: state.busy === "password" }, t("pwChange"))));
    security = h("section", { class: "card" }, h("h3", {}, t("securityTitle")), form);
  } else security = h("section", { class: "card" }, h("h3", {}, t("securityTitle")), h("p", { class: "muted" }, t("googleOnly")));
  const work = state.editBase || state.wizard; // the CV form takes the page while it is open
  if (work) return myCvCards();
  return [header, notices().some(Boolean) ? h("div", {}, notices()) : null, ...myCvCards(), careerCard(), state.accepted ? alertCard() : null, usage, security, consentCard(), privacyView()];
}
function plansView() {
  const current = state.plan === "free" || !state.plan ? "free" : "paid";
  const plan = (id, items) => h("section", { class: `plan ${id === "paid" ? "featured" : ""}` },
    h("h3", {}, t(`plan_${id}`)), h("p", { class: "price" }, t(`plan_${id}_price`)), h("p", { class: "muted" }, t(`plan_${id}_for`)),
    current === id ? h("p", {}, h("span", { class: "chip ok" }, t("planCurrent"))) : id === "paid" ? h("p", {}, h("span", { class: "chip" }, t("planSoon"))) : null,
    h("ul", {}, items.map((k) => h("li", {}, t(k)))));
  return h("section", { class: "plans-page" }, h("h2", {}, t("plansTitle")), h("p", { class: "muted center" }, t("plansLead")),
    h("div", { class: "plans" }, plan("free", ["planF1", "planF2", "planF3", "planF4"]), plan("paid", ["planP1", "planP2", "planP3", "planP4"])),
    h("p", { class: "muted center" }, t("plansNote")));
}
function aboutView() {
  return h("section", { class: "card about" }, h("h2", {}, t("aboutTitle")), h("p", {}, t("aboutLead")),
    h("h3", {}, t("aboutWhyTitle")), h("p", {}, t("aboutWhy")),
    h("h3", {}, t("aboutPromiseTitle")), h("ul", {}, [1, 2, 3, 4, 5].map((n) => h("li", {}, t(`aboutP${n}`)))),
    h("h3", {}, t("aboutTeamTitle")), h("p", { class: "muted" }, t("aboutTeam")));
}
function privacyView() {
  // Everyday actions first, the one that destroys something last and apart: cancel comes before delete.
  const danger = state.deleteArmed
    ? h("div", { class: "danger-zone", role: "group", "aria-label": t("deleteAcc") }, h("p", {}, h("strong", {}, t("deleteWarn"))),
      h("div", { class: "row" }, h("button", { class: "ghost", onClick: () => setState({ deleteArmed: false }) }, t("cancel")),
        h("button", { class: "danger", onClick: doDelete }, t("deleteSure"))))
    : h("div", { class: "danger-zone" }, h("button", { class: "ghost danger-outline", onClick: () => setState({ deleteArmed: true }) }, t("deleteAcc")));
  return h("section", { class: "card" }, h("h3", {}, t("privacy")), h("p", { class: "muted" }, t("consentBody")),
    h("div", { class: "row" },
      h("button", { class: "ghost", disabled: state.busy === "export", onClick: doExport }, state.busy === "export" ? t("exporting") : t("exportData")),
      h("button", { class: "ghost", id: "notice-settings-2", onClick: () => setState({ noticeOpen: true }) }, t("noticeSettings"))),
    danger);
}
// The first line of the privacy notice: who runs this server, from the server itself (GET /api/v1/legal).
function controllerLine() {
  const legal = state.legal;
  if (legal && legal.configured) return t("kvkkController", { name: legal.data_controller_name, contact: legal.data_controller_contact });
  return t("kvkk1");
}

function pageView() {
  const { page } = state.route;
  if (page === "profile") return profileView();
  if (!state.consent) return [h("div", { class: "card", role: "status" }, notices(), h("span", { class: "spinner" }))];
  if (!state.accepted) return [consentView()];
  if (!state.vault) return [h("div", { class: "card", role: "status" }, h("span", { class: "spinner" }))];
  if (page === "saved" || page === "applied") return panelUi.listPage(panelContext(), page);
  if (page === "detail") return detailPageView();
  if (page === "paste") return pastePageView();
  if (page === "skills") return skillsPageView();
  if (page === "interview") return interviewPageView();
  if (page === "plans") return [plansView()];
  if (page === "about") return [aboutView()];
  if (page === "howto") return onboardingView(state.howto, true);
  if (state.ob) return onboardingView(state.ob, false);
  return panelUi.panelPage(panelContext());
}
// Everything is drawn again on each change, so the place of the reader is put back: the focus, the caret,
// what was typed in a field that lives only on the page, and the scroll of each list.
const TYPED = ["u", "p", "pw-now", "pw-new"];
function keepPlace(root) {
  const at = document.activeElement;
  const id = at && root.contains(at) ? at.id : null;
  let caret = null;
  try { caret = id && typeof at.selectionStart === "number" ? [at.selectionStart, at.selectionEnd] : null; } catch { /* this kind of field has none */ }
  const typed = TYPED.map((key) => [key, document.getElementById(key)?.value]).filter(([, value]) => value);
  const scrolls = [...root.querySelectorAll(".list-box")].map((box) => [box.id, box.scrollTop]);
  return () => {
    for (const [key, value] of typed) { const el = document.getElementById(key); if (el && !el.value) el.value = value; }
    for (const [key, top] of scrolls) { const el = document.getElementById(key); if (el) el.scrollTop = top; }
    const el = id && document.getElementById(id);
    if (!el || el === document.activeElement) return;
    el.focus({ preventScroll: true });
    if (caret) { try { el.setSelectionRange(...caret); } catch { /* this kind of field has none */ } }
  };
}
let shownMode = null;
function render() {
  applyTheme();
  const root = document.getElementById("app");
  const y = window.scrollY;
  const mode = state.token ? "in" : state.resetToken ? "reset" : state.authMode;
  const restore = mode === shownMode ? keepPlace(root) : () => {};
  shownMode = mode;
  root.classList.toggle("wide", Boolean(state.token && state.accepted && state.route.page === "panel" && !state.ob));
  const parts = [topbar(), sessionBanner(), ...(state.token ? pageView() : [loginView()])].flat(Infinity).filter(Boolean);
  if (state.token && state.menuOpen) {
    parts.push(menuView({ h, lang: state.uiLang, theme: state.theme, page: state.route.page, accepted: state.accepted, close: () => setMenu(false), setLang: switchLang, setTheme: switchTheme, signOut: () => { if (!unsavedWork() || window.confirm(t("leaveUnsaved"))) signOut(); } }));
  }
  root.replaceChildren(...parts);
  window.scrollTo(0, y);
  restore();
  renderNotice();
}

// --- privacy notice (KVKK and storage) ---
function chooseNotice(value) {
  store.set(NOTICE_KEY, value);
  state.notice = value;
  if (value === "all") { store.set("hirelign.lang", state.uiLang); store.set("hirelign.theme", state.theme); }
  else PREF_KEYS.forEach((k) => store.remove(k));
  setState({ noticeOpen: false, kvkkOpen: false, info: null });
}
let lastFocusId = null;
addEventListener("focusin", (e) => { if (e.target.id && !e.target.closest("#notice")) lastFocusId = e.target.id; });
function renderNotice() {
  const wasOpen = Boolean(document.getElementById("notice"));
  document.getElementById("notice")?.remove();
  if (!(state.noticeOpen || (!state.notice && state.introDone))) { if (wasOpen && lastFocusId) document.getElementById(lastFocusId)?.focus(); return; }
  const kvkk = state.kvkkOpen ? h("div", { class: "notice", id: "kvkk" }, h("h3", {}, t("kvkkTitle")), h("ul", {}, [controllerLine(), ...[2, 3, 4, 5, 6, 7].map((n) => t(`kvkk${n}`))].map((x) => h("li", {}, x))),
    state.legal && !state.legal.configured ? h("p", { class: "notice warn" }, t("kvkkNotReady")) : null) : null;
  const accept = h("button", { onClick: () => chooseNotice("all") }, t("accept"));
  const box = h("div", { class: "box", role: "dialog", "aria-modal": "true", "aria-labelledby": "notice-title" },
    h("h2", { id: "notice-title" }, t("noticeTitle")), h("p", {}, t("noticeIntro")),
    h("ul", {}, [t("noticeSession"), t("noticeChoice"), t("noticePrefs")].map((x) => h("li", {}, x))),
    h("p", {}, h("button", { class: "ghost small", "aria-expanded": state.kvkkOpen ? "true" : "false", onClick: () => { state.kvkkOpen = !state.kvkkOpen; renderNotice(); } }, t("kvkkLink"))), kvkk,
    h("div", { class: "row" }, accept, h("button", { class: "ghost", onClick: () => chooseNotice("necessary") }, t("necessaryOnly")),
      state.notice ? h("button", { class: "ghost", onClick: () => setState({ noticeOpen: false, kvkkOpen: false }) }, t("cancel")) : null));
  const overlay = h("div", { id: "notice" }, box);
  overlay.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.notice) setState({ noticeOpen: false, kvkkOpen: false }); });
  document.body.append(overlay);
  accept.focus();
}

// --- opening animation ---
function intro() {
  const box = document.getElementById("intro");
  if (!box || session.get("hirelign.intro") === "1" || new URLSearchParams(location.search).get("intro") === "0") { box?.remove(); state.introDone = true; return; }
  const rays = [[180, "#4C9BFF", 0], [158, "#35D6B0", .1], [202, "#A27BFF", .1], [135, "#A27BFF", .2], [225, "#35D6B0", .2], [112, "#4C9BFF", .3], [248, "#4C9BFF", .3], [90, "#35D6B0", .4], [270, "#A27BFF", .4], [20, "#4C9BFF", .5], [340, "#A27BFF", .5]];
  const origin = h("div", { class: "origin" }, rays.map(([r, c, d]) => h("div", { class: "ray", style: { "--r": `${r}deg`, "--d": `${1 + d}s`, background: `linear-gradient(180deg,${c},rgba(0,0,0,0))` } })));
  const blobs = [["-8%", "-10%", "#2F7BFF", "0s", { left: "-8%", top: "-10%" }], ["", "", "#2FD6B0", ".3s", { right: "-6%", top: "10%" }], ["", "", "#8A5BFF", ".6s", { left: "30%", bottom: "-20%" }]]
    .map(([, , color, delay, pos]) => h("div", { class: "blob", style: { ...pos, width: "560px", height: "560px", background: color, "animation-delay": `2.6s, ${2.6 + parseFloat(delay)}s` } }));
  const done = () => { if (state.introDone) return; state.introDone = true; session.set("hirelign.intro", "1"); box.classList.add("leave"); setTimeout(() => box.remove(), 800); render(); };
  box.replaceChildren(...blobs, origin,
    h("div", { class: "intro-body" }, h("div", { class: "intro-logo" }, logo(150)), h("div", { class: "intro-word" }, "hire", h("b", {}, "lign")), h("div", { class: "intro-tag" }, t("tagline")),
      h("button", { class: "intro-enter", onClick: (e) => { e.stopPropagation(); done(); } }, t("enter"))));
  box.addEventListener("click", done);
  setTimeout(() => done(), 9000);
}

window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); state.installEvent = e; render(); });
window.addEventListener("offline", () => setState({ error: t("offline") }));
window.addEventListener("beforeunload", (e) => { if (state.token && unsavedWork()) e.preventDefault(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/panel/sw.js", { scope: "/panel/" }).catch(() => { /* the app works without it */ });
applyTheme();
intro();
{
  const found = new URLSearchParams(location.search).get("reset");
  if (found) { state.resetToken = found; history.replaceState(null, "", location.pathname); }
}
window.addEventListener("hashchange", openRoute);
if (state.token) { render(); afterSignIn(); } else render();
if (!state.token) api.authConfig().then((c) => setState({ authConfig: c })).catch(() => { /* the sign-in screen works without it */ });
api.legal().then((legal) => { state.legal = legal; if (state.noticeOpen || !state.notice) renderNotice(); }).catch(() => { /* the notice keeps its general text */ });
