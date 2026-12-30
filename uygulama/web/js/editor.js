// The "Review and edit" screen: every field of the CV, in forms. Nothing here talks to the server.
import { CONTACT_FIELDS, SECTIONS, SKILL_LISTS, blankEntry, MAX_ENTRIES } from "./cvedit.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export function field(h, lang, spec, row, id) {
  const label = pick(spec.label, lang) + (spec.kind === "lines" ? ` (${lang === "tr" ? "her satıra bir madde" : "one per line"})` : "");
  let input;
  if (spec.kind === "lines" || spec.kind === "long") {
    input = h("textarea", { id, rows: spec.kind === "lines" ? 4 : 3, style: { "min-height": "96px" }, onInput: (e) => { row[spec.key] = e.target.value; } }, row[spec.key]);
  } else {
    input = h("input", { type: "text", id, value: row[spec.key], placeholder: spec.kind === "date" ? "YYYY-MM" : null, autocomplete: "off", onInput: (e) => { row[spec.key] = e.target.value; } });
  }
  return h("div", { class: spec.kind === "lines" || spec.kind === "long" ? "wide" : "" }, h("label", { for: id }, label), input);
}

function details(h, state, key, title, count, open, body) {
  const el = h("details", { class: "acc", open: state.sectionState.has(key) ? state.sectionState.get(key) : open, onToggle: (e) => { state.sectionState.set(key, e.target.open); } },
    h("summary", {}, title, count === null ? null : h("span", { class: "chip" }, String(count))), h("div", { class: "acc-body" }, body));
  return el;
}

export function editorView(ctx) {
  const { h, t, lang, state, rerender } = ctx;
  const draft = state.draft;
  const out = [];
  out.push(h("p", { class: "muted" }, t("editIntro")), h("p", { class: "muted" }, t("datesHint")));

  out.push(details(h, state, "contact", lang === "tr" ? "İletişim" : "Contact", null, true,
    h("div", { class: "grid2" }, CONTACT_FIELDS.map((spec) => field(h, lang, spec, draft.contact, `c-${spec.key}`)))));

  out.push(details(h, state, "summary", lang === "tr" ? "Özet" : "Summary", null, true, [
    h("p", { class: "muted" }, t("summaryHint")),
    h("textarea", { "aria-label": lang === "tr" ? "Özet" : "Summary", rows: 5, onInput: (e) => { draft.summary = e.target.value; } }, draft.summary)]));

  for (const spec of SECTIONS) {
    const rows = draft[spec.key];
    const singular = pick(spec.singular, lang);
    const entries = rows.map((row, i) => h("div", { class: "entry" },
      h("div", { class: "row between" }, h("strong", {}, t("entryLabel", { x: singular.replace(/^./, (c) => c.toLocaleUpperCase(lang)), n: i + 1 })),
        h("button", { class: "ghost small", "aria-label": `${t("removeEntry")}: ${singular} ${i + 1}`, onClick: () => { rows.splice(i, 1); rerender(); } }, t("removeEntry"))),
      h("div", { class: "grid2" }, spec.fields.map((fl) => field(h, lang, fl, row, `${spec.key}-${i}-${fl.key}`)))));
    out.push(details(h, state, spec.key, pick(spec.title, lang), rows.length, rows.length > 0 && spec.key === "work_experience", [
      rows.length ? entries : h("p", { class: "muted" }, t("sectionEmpty")),
      h("p", {}, h("button", { class: "ghost", disabled: rows.length >= MAX_ENTRIES, onClick: () => { rows.push(blankEntry(spec)); state.sectionState.set(spec.key, true); rerender(); } }, t("addEntry", { x: singular })))]));
  }

  out.push(details(h, state, "skills", lang === "tr" ? "Yetenekler" : "Skills", null, false, [
    h("p", { class: "muted" }, t("skillsHint")),
    SKILL_LISTS.map(([key, en, tr]) => h("div", {}, h("label", { for: `sk-${key}` }, lang === "tr" ? tr : en),
      h("textarea", { id: `sk-${key}`, rows: 5, onInput: (e) => { draft[key] = e.target.value; } }, draft[key])))]));

  const built = ctx.preview();
  if (built.errors.length) out.push(h("div", { class: "notice err", role: "alert" }, h("strong", {}, t("fixErrors")), h("ul", {}, built.errors.map((x) => h("li", {}, x)))));
  if (built.warnings.length) out.push(h("div", { class: "notice warn" }, h("strong", {}, t("warnings")), h("ul", {}, built.warnings.map((x) => h("li", {}, x)))));
  if (ctx.unsaved) out.push(h("div", { class: "notice warn", role: "status" }, t("unsaved")));
  // One forward action (filled, on the right); leaving without saving sits apart on the left.
  out.push(h("div", { class: "row sticky-actions" },
    h("button", { class: "ghost small", disabled: ctx.saving, onClick: ctx.cancel }, t("editCancel")),
    h("span", { class: "spacer" }),
    h("button", { id: "cv-save", disabled: ctx.saving, onClick: ctx.save }, t(ctx.saving ? "vaultSaving" : "saveCv"))));
  return out;
}
