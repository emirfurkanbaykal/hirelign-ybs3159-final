// The panel: the search with its results, the two lists on the side, the two tiles at the bottom, and
// the full pages of the same two lists. It only draws; app.js makes the calls.
import * as jobs from "./jobs.js";
import * as saved from "./saved.js";
import { TEXT as DETAIL, bandText, ring } from "./detail.js";
import { hashFor } from "./router.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  search: ["Search postings", "İlan ara"], focus: ["Role or field", "Pozisyon veya alan"], focusEx: ["Search a role or field", "Pozisyon veya alan ara"], go: ["Search", "Ara"],
  searching: ["Searching postings… This can take a few minutes.", "İlanlar aranıyor… Bu birkaç dakika sürebilir."],
  start: ["Type a role, or leave it empty to search by your CV.", "Pozisyon yaz ya da boş bırak, CV'ne göre arayalım."],
  none: ["No posting matched these filters. Widen them and try again.", "Bu filtrelere uyan ilan bulamadık. Filtreleri genişletip tekrar dene."],
  few: ["Only {n} matching postings were found, even with older ones. Try another city or a wider role.", "Daha eski ilanlara da baktık, uygun {n} ilan bulabildik. Başka bir şehir ya da daha geniş bir pozisyon dene."],
  alsoOn: ["Same search on:", "Aynı aramayı sitede aç:"],
  needCv: ["Save your CV first to search and see your fit score.", "Arama ve uyum skoru için önce CV'ni kaydet."], toProfile: ["Complete my profile", "Profilimi tamamla"],
  paste: ["Paste a posting", "İlan metni yapıştır"], results: ["Search results", "Arama sonuçları"],
  hint: ["A quick hint from the title and summary, not a score. Open the posting in the extension for the fit score.", "Başlık ve özetten hızlı bir ipucu, skor değildir. Uyum skoru için ilanı eklentide aç."],
  save: ["Save", "Kaydet"], saved: ["Saved", "Kaydedildi"], applied: ["Applied", "Başvuruldu"],
  savedList: ["Saved postings", "Kayıtlı ilanlar"], appliedList: ["Applied postings", "Başvurulan ilanlar"],
  savedNone: ["No saved postings yet. A posting you save appears here.", "Henüz kayıtlı ilanın yok. Bir ilanı kaydedince burada görünür."],
  appliedNone: ["Postings you mark as applied appear here.", "Başvurdum diye işaretlediğin ilanlar burada görünür."],
  vaultOff: ["Saving is not set up on this server.", "Kaydetme bu sunucuda kurulu değil."], retry: ["Try again", "Yeniden dene"],
  interview: ["Practise for interviews", "Mülakat çalış"], skills: ["My skill set · {n} skills", "Skill Set'im · {n} beceri"],
  remind: ["Install the extension or paste a posting to see your fit score.", "Uyum skoru için eklentiyi kur ya da ilan metnini yapıştır."], how: ["How?", "Nasıl?"], dismiss: ["Close", "Kapat"],
  hidden: ["Hidden ({n})", "Gizlediklerin ({n})"], limited: ["You are using the limited version: search, analysis and tailored CVs open when your CV is saved.", "Şimdilik sınırlı kullanıyorsun: arama, analiz ve ilana özel CV, CV'ni kaydedince açılır."],
  appliedOn: ["Applied on {d}", "Başvuru: {d}"],
};

const isHttps = (url) => { try { return new URL(url).protocol === "https:"; } catch { return false; } };

// The two lists of the side column. A posting is in one of them only.
export function lists(record) {
  const all = (record && record.jobs) || [];
  const time = (job) => { const t = Date.parse(job.applied_at || job.saved_at || ""); return Number.isNaN(t) ? 0 : t; };
  return {
    saved: saved.sortSaved(all.filter((j) => j.status === "liked")).shown,
    applied: all.filter((j) => j.status === "applied").sort((a, b) => time(b) - time(a)),
    hidden: all.filter((j) => j.status === "hidden"),
  };
}

function searchCard(ctx) {
  const { h, lang, filters: f, hasCv, searching } = ctx;
  const select = (id, label, key, values, names) => h("div", {}, h("label", { for: id }, pick(label, lang)),
    h("select", { id, disabled: !hasCv, onChange: (e) => { f[key] = e.target.value; } }, values.map((v) => h("option", { value: v, selected: f[key] === v }, pick(names[v], lang)))));
  return h("section", { class: "card" },
    h("form", { role: "search", onSubmit: (e) => { e.preventDefault(); if (hasCv && !searching) ctx.search(); } },
      h("h2", { class: "sr-only" }, pick(TEXT.search, lang)),
      h("div", { class: "search-row" }, h("input", { type: "search", id: "p-focus", "aria-label": pick(TEXT.focus, lang), placeholder: pick(TEXT.focusEx, lang), maxlength: "100", value: f.focus, disabled: !hasCv, onInput: (e) => { f.focus = e.target.value; } }),
        h("button", { type: "submit", id: "p-go", disabled: !hasCv || searching }, pick(TEXT.go, lang))),
      h("div", { class: "filters" }, select("p-mode", jobs.TEXT.mode, "work_mode", jobs.MODES, jobs.TEXT.modes), select("p-level", jobs.TEXT.level, "level", jobs.LEVELS, jobs.TEXT.levels),
        h("div", {}, h("label", { for: "p-city" }, pick(jobs.TEXT.location, lang)), h("input", { type: "text", id: "p-city", maxlength: "100", value: f.location, disabled: !hasCv, onInput: (e) => { f.location = e.target.value; } })))),
    h("p", {}, h("a", { href: hashFor("paste") }, pick(TEXT.paste, lang))),
    hasCv ? null : h("div", { class: "notice warn row" }, h("span", {}, pick(ctx.limited ? TEXT.limited : TEXT.needCv, lang)), h("span", { class: "spacer" }), h("button", { class: "small", onClick: ctx.completeProfile }, pick(TEXT.toProfile, lang))));
}

function resultCard(ctx, item) {
  const { h, lang } = ctx;
  const info = jobs.compatInfo(item, lang);
  const mode = item.work_mode && jobs.TEXT.modes[item.work_mode] ? pick(jobs.TEXT.modes[item.work_mode], lang) : null;
  const meta = [item.company, item.place, mode, item.published, jobs.siteName(item.url)].filter(Boolean).join(" · ");
  const color = info && (info.fallback ? "var(--muted)" : { high: "var(--ok)", medium: "var(--warn)", low: "var(--bad)" }[info.level]);
  const kept = item.status === "liked" || item.status === "applied";
  return h("article", { class: "job-card" },
    h("div", { class: "job-main" }, h("h3", {}, item.title), meta ? h("p", { class: "muted" }, meta) : null, item.snippet ? h("p", { class: "snippet" }, item.snippet) : null,
      item.link_status === "unknown" ? h("p", { class: "muted small" }, pick(jobs.TEXT.linkUnknown, lang)) : null),
    info ? h("div", { class: "mini-score" }, h("strong", { class: "compat", "data-level": info.level, style: { color } }, info.text)) : null,
    h("p", { class: "muted small job-note" }, pick(info ? TEXT.hint : jobs.TEXT.viaExtension, lang)),
    h("div", { class: "row job-actions" },
      isHttps(item.url) ? h("a", { class: "btn ghost small", href: item.url, target: "_blank", rel: "noopener noreferrer" }, pick(jobs.TEXT.open, lang)) : null, h("span", { class: "spacer" }),
      ctx.canSave ? h("button", { class: `ghost small ${kept ? "on" : ""}`, "aria-pressed": String(kept), "aria-label": `${pick(kept ? TEXT.saved : TEXT.save, lang)}: ${item.title}`, disabled: ctx.busy || item.status === "applied", onClick: () => (kept ? ctx.unmark(item) : ctx.mark(item, "liked")) },
        pick(item.status === "applied" ? TEXT.applied : kept ? TEXT.saved : TEXT.save, lang)) : null,
      ctx.canSave ? h("button", { class: "ghost small", "aria-label": `${pick(jobs.TEXT.hide, lang)}: ${item.title}`, disabled: ctx.busy, onClick: () => ctx.mark(item, "hidden") }, pick(jobs.TEXT.hide, lang)) : null));
}

function resultsPart(ctx) {
  const { h, lang, found } = ctx;
  const out = [h("h2", {}, pick(TEXT.results, lang))];
  if (ctx.undo) out.push(h("div", { class: "notice good row", role: "status" }, h("span", {}, jobs.hiddenText(lang)), h("span", { class: "spacer" }), h("button", { class: "ghost small", id: "p-undo", onClick: ctx.undo }, jobs.undoText(lang))));
  if (ctx.searching) out.push(h("div", { class: "notice", role: "status" }, h("span", { class: "spinner" }), " ", pick(TEXT.searching, lang)));
  if (!found) { if (!ctx.searching && ctx.hasCv) out.push(h("div", { class: "notice" }, pick(TEXT.start, lang))); return out; }
  const items = jobs.withMarks(found.listings, ctx.record).slice(0, jobs.MAX_RESULTS);
  if (!items.length) out.push(h("div", { class: "notice" }, pick(TEXT.none, lang)));
  if (items.length && found.listings.length < 5) out.push(h("div", { class: "notice" }, pick(TEXT.few, lang).replace("{n}", String(found.listings.length))));
  out.push(...items.map((item) => resultCard(ctx, item)));
  const more = jobs.siteSearches((found.keywords || [])[0], found.location);
  if (more.length) out.push(h("p", { class: "row site-searches" }, h("span", { class: "muted" }, pick(TEXT.alsoOn, lang)), ...more.map(([name, url]) => h("a", { class: "btn ghost small", href: url, target: "_blank", rel: "noopener noreferrer" }, name))));
  return out;
}

function listRow(ctx, job, applied) {
  const { h, lang } = ctx;
  const score = job.analysis && typeof job.analysis.score === "number" ? job.analysis.score : null;
  const day = applied ? saved.formatDay(job.applied_at) : "";
  return h("li", {}, h("a", { class: "list-row", href: hashFor("detail", job.id) },
    h("span", { class: "list-main" }, h("strong", {}, job.title), h("span", { class: "muted small" }, [job.company, day ? pick(TEXT.appliedOn, lang).replace("{d}", day) : null].filter(Boolean).join(" · ")),
      h("span", { class: "small" }, score === null ? pick(DETAIL.none, lang) : bandText(score, lang))),
    score === null ? null : ring(h, score, true)));
}

// One of the two lists: a box that scrolls by itself, or (full) the page of that list.
function listCard(ctx, kind, full = false) {
  const { h, lang, record, listStatus } = ctx;
  const applied = kind === "applied";
  const items = lists(record)[kind];
  const title = pick(applied ? TEXT.appliedList : TEXT.savedList, lang);
  const id = `list-${kind}`;
  let body;
  if (!ctx.canSave) body = h("p", { class: "muted" }, pick(TEXT.vaultOff, lang));
  else if (listStatus === "error" && !record) body = h("div", { class: "notice err", role: "alert" }, pick(saved.TEXT.loadError, lang), " ", h("button", { class: "ghost small", onClick: ctx.reload }, pick(TEXT.retry, lang)));
  else if (!record) body = h("p", { class: "muted", role: "status" }, pick(saved.TEXT.loading, lang));
  else if (!items.length) body = h("p", { class: "muted" }, pick(applied ? TEXT.appliedNone : TEXT.savedNone, lang));
  else body = h("ul", { class: "list-rows" }, items.map((job) => listRow(ctx, job, applied)));
  const scored = items.some((j) => j.analysis);
  return h("section", { class: "card" }, h("h2", { id: `${id}-t` }, full ? title : h("a", { href: hashFor(applied ? "applied" : "saved") }, title), record ? ` (${items.length})` : ""),
    full ? ctx.notices : null,
    full ? body : h("div", { class: "list-box", id, tabindex: "0", role: "region", "aria-labelledby": `${id}-t` }, body),
    scored ? h("p", { class: "muted small" }, pick(saved.TEXT.scoreDefinition, lang)) : null);
}

export function panelPage(ctx) {
  const { h, lang } = ctx;
  return [h("div", { class: "panel-grid" },
    h("div", { class: "panel-main" }, ctx.notices,
      ctx.reminder ? h("div", { class: "notice row", role: "note" }, h("span", {}, pick(TEXT.remind, lang)), h("a", { href: hashFor("howto") }, pick(TEXT.how, lang)), h("span", { class: "spacer" }), h("button", { class: "ghost small", onClick: ctx.dismiss }, pick(TEXT.dismiss, lang))) : null,
      searchCard(ctx), resultsPart(ctx)),
    h("aside", { class: "panel-side" }, listCard(ctx, "saved"), listCard(ctx, "applied")),
    h("div", { class: "panel-tiles" },
      h("a", { class: "card tile", href: hashFor("interview") }, pick(TEXT.interview, lang), h("span", { "aria-hidden": "true" }, " →")),
      h("a", { class: "card tile", href: hashFor("skills") }, pick(TEXT.skills, lang).replace("{n}", String(ctx.skillCount)), h("span", { "aria-hidden": "true" }, " →"))))];
}

export function listPage(ctx, kind) {
  const { h, lang } = ctx;
  const out = [listCard(ctx, kind, true)];
  const hidden = lists(ctx.record).hidden;
  if (kind === "saved" && hidden.length) {
    out.push(h("section", { class: "card" }, h("button", { class: "ghost small", id: "hidden-toggle", "aria-expanded": String(Boolean(ctx.showHidden)), onClick: ctx.toggleHidden }, pick(TEXT.hidden, lang).replace("{n}", String(hidden.length))),
      ctx.showHidden ? h("ul", { class: "list-rows" }, hidden.map((job) => h("li", { class: "row" }, h("span", { class: "list-main" }, h("strong", {}, job.title), h("span", { class: "muted small" }, job.company || "")),
        h("span", { class: "spacer" }), h("button", { class: "ghost small", "aria-label": `${jobs.undoText(lang)}: ${job.title}`, disabled: ctx.busy, onClick: () => ctx.restore(job) }, jobs.undoText(lang))))) : null));
  }
  return out;
}
