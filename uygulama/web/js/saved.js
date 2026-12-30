// "Kaydettiğin ilanlar" (F3-SPEC §5.1): the postings the browser extension saved, with the score of the
// moment they were saved. The views here only draw (plain text nodes, no HTML is ever parsed);
// every server call is passed in by app.js.

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  title: ["Saved postings", "Kaydettiğin ilanlar"],
  navButton: ["Saved postings", "Kayıtlı ilanlar"],
  scoreDefinition: ["The fit score is calculated from how well your CV proves the posting's required and preferred criteria. It does not show your chance of being hired.",
    "Uyum skoru, ilandaki zorunlu ve tercih edilen kriterlerin CV'nde ne kadar kanıtlandığına göre hesaplanır. İşe alınma şansı değildir."],
  snapshotNote: ["Each score is the analysis from the moment you saved the posting. If you analyse the same posting again, the result may differ.",
    "Her skor, ilanı kaydettiğin anki analizdir. Aynı ilanı yeniden analiz edersen sonuç farklı çıkabilir."],
  empty: ["No saved postings yet. After seeing the fit of a posting in the extension, press \"Save posting\".",
    "Henüz kaydettiğin ilan yok. Eklentide bir ilanın uyumunu gördükten sonra \"İlanı kaydet\"e bas."],
  noScore: ["This saved posting has no fit score.", "Bu kaydın uyum skoru yok."],
  savedDay: ["Saved on", "Kaydettiğin gün"],
  topLoss: ["Biggest drop", "En çok düşüren"],
  noLoss: ["No criterion lowers the score.", "Skoru düşüren kriter yok."],
  jointLoss: ["Several criteria are missing together: meeting only one of them would not raise the score.", "Birçok kriter birlikte eksik: yalnızca birini karşılamak skoru yükseltmez."],
  experience: ["Years of experience", "Deneyim süresi"],
  mainYears: ["Main reason: the posting asks for {r} years of experience, your CV shows {f}.", "Öne çıkan neden: ilan {r} yıl deneyim istiyor, CV'nde {f} var."],
  aboutMonths: ["about {n} months", "yaklaşık {n} ay"], aboutYears: ["{n} years", "{n} yıl"],
  statuses: { liked: ["Saved", "Kaydettim"], applied: ["I applied", "Başvurdum"], hidden: ["Hide", "Gizle"] },
  open: ["Open posting", "İlana git"],
  remove: ["Remove", "Kaldır"],
  detail: ["Details", "Ayrıntı"],
  hideDetail: ["Close details", "Ayrıntıyı kapat"],
  hiddenToggle: ["Hidden ({n})", "Gizlediklerin ({n})"],
  hiddenClose: ["Close the hidden ones ({n})", "Gizlediklerini kapat ({n})"],
  colLoss: ["Loss", "Kayıp"], colRequirement: ["Criterion", "Kriter"], colKind: ["Type", "Tür"], colStatus: ["Evidence", "Kanıt"],
  kinds: { mandatory: ["Required", "Zorunlu"], preferred: ["Preferred", "Tercih"] },
  labels: {
    matched: ["Evidence found", "Kanıt var"],
    nearMiss: ["Similar skill found · closest:", "Benzer beceri var · en yakın:"],
    levelUnknown: ["Language found, level not written", "Dil var, seviye yazmıyor"],
    missing: ["No evidence", "Kanıt yok"],
    written: ["Written in your CV, but not in your skill list", "CV'nde geçiyor, beceri listende yok"],
  },
  expWanted: ["The posting asks for {r} years of experience,", "İlan {r} yıl deneyim istiyor,"],
  expFound: ["{f} years found in your CV.", "CV'nde {f} yıl bulundu."],
  expNone: ["No years of experience found in your CV.", "CV'nde deneyim süresi bulunamadı."],
  zeroNote: ["\u22120 means that meeting only this criterion would not change the score yet: several mandatory criteria are missing at once.",
    "\u22120, yalnız bu kriter karşılansa da skorun henüz değişmeyeceği anlamına gelir; çünkü aynı anda birden çok zorunlu kriter eksik."],
  lossNote: ["Each loss is calculated on its own: it shows how much the score would rise if only that criterion were met. The losses may not add up to the difference. When many required criteria are missing, each one looks small; that does not make it unimportant.",
    "Her kayıp tek başına hesaplanır: yalnızca o kriter karşılansaydı skorun ne kadar artacağını gösterir. Kayıpların toplamı aradaki farka eşit olmayabilir. Çok sayıda zorunlu kriter eksikse her birinin payı küçük görünür; bu, önemsiz oldukları anlamına gelmez."],
  advice: ["We suggest earning a missing criterion, not writing it into your CV.", "Eksik bir kriteri CV'ne yazmayı değil, kazanmayı öneririz."],
  decision: ["It is your decision whether to apply.", "Başvurup başvurmamak senin kararın."],
  loading: ["Loading…", "Yükleniyor…"],
  loadError: ["Saved postings could not be loaded. Try again in a moment.", "Kayıtlı ilanlar yüklenemedi. Biraz sonra yeniden dene."],
  back: ["Back", "Geri"],
};

export const STATUSES = ["liked", "applied", "hidden"];

const MINUS = "\u2212";

// Turkey has no daylight saving time: UTC+3 all year.
export function formatDay(iso) {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const d = new Date(ms + 3 * 3600 * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getUTCDate())}.${p(d.getUTCMonth() + 1)}.${d.getUTCFullYear()}`;
}

const scoreOf = (job) => (job && job.analysis && typeof job.analysis.score === "number" ? job.analysis.score : null);
const analysedAt = (job) => { const t = Date.parse((job.analysis && job.analysis.analyzed_at) || ""); return Number.isNaN(t) ? 0 : t; };

// Score high to low; the newer analysis first on a tie; then the title. Postings with no analysis (marked on the
// old Jobs page) go last: their first-estimate score is not used. Hidden ones come back apart.
export function sortSaved(jobs) {
  const order = (a, b) => {
    const sa = scoreOf(a), sb = scoreOf(b);
    if (sa === null && sb !== null) return 1;
    if (sb === null && sa !== null) return -1;
    if (sa !== null && sb !== null && sa !== sb) return sb - sa;
    if (analysedAt(a) !== analysedAt(b)) return analysedAt(b) - analysedAt(a);
    return String(a.title || "").localeCompare(String(b.title || ""), "tr");
  };
  const all = (jobs || []).slice().sort(order);
  return { shown: all.filter((j) => j.status !== "hidden"), hidden: all.filter((j) => j.status === "hidden") };
}

// The criterion that lowers the score most. On a tie the required one comes first, then the posting's order.
export function topLoss(analysis, lang = "tr") {
  if (!analysis) return null;
  const candidates = [];
  for (const r of analysis.requirements || []) {
    if (r.status !== "matched" && r.loss > 0) candidates.push({ label: r.requirement, loss: r.loss, mandatory: r.kind === "mandatory" });
  }
  const exp = analysis.experience;
  if (exp && exp.loss > 0) candidates.push({ label: pick(TEXT.experience, lang), loss: exp.loss, mandatory: false });
  let best = null;
  for (const c of candidates) {
    if (!best || c.loss > best.loss || (c.loss === best.loss && c.mandatory && !best.mandatory)) best = c;
  }
  return best ? { label: best.label, loss: best.loss } : null;
}

// Years far under what is asked lower the whole score, whatever single criterion looks the largest.
export function mainYearsText(analysis, lang) {
  const exp = analysis && analysis.experience;
  if (!exp || !exp.required_years || typeof exp.found_years !== "number" || !(exp.loss > 0) || exp.found_years >= exp.required_years / 3) return null;
  const months = Math.round(exp.found_years * 12);
  const found = exp.found_years < 1 ? pick(TEXT.aboutMonths, lang).replace("{n}", String(months)) : pick(TEXT.aboutYears, lang).replace("{n}", lang === "tr" ? num(exp.found_years) : String(exp.found_years));
  return pick(TEXT.mainYears, lang).replace("{r}", num(exp.required_years)).replace("{f}", found);
}

export function topLossText(analysis, lang) {
  const years = mainYearsText(analysis, lang);
  if (years) return years;
  const top = topLoss(analysis, lang);
  if (!top) return pick((analysis.requirements || []).some((r) => r.status !== "matched") ? TEXT.jointLoss : TEXT.noLoss, lang);
  return `${pick(TEXT.topLoss, lang)}: ${top.label} (${MINUS}${top.loss})`;
}

// The same four labels as the extension's panel (E11). Never "uncertain".
export function requirementLabel(row, lang) {
  if (row.status === "matched") return pick(TEXT.labels.matched, lang);
  if (row.status === "near_miss") return `${pick(TEXT.labels.nearMiss, lang)} ${row.closest || ""}`.trim();
  if (row.status === "level_unknown") return pick(TEXT.labels.levelUnknown, lang);
  if (row.closest && row.closest === row.requirement) return pick(TEXT.labels.written, lang);
  return pick(TEXT.labels.missing, lang);
}

export function statusText(status, lang, appliedAt) {
  const text = pick(TEXT.statuses[status], lang);
  if (status === "applied" && appliedAt) { const d = formatDay(appliedAt); return d ? `${text} · ${d}` : text; }
  return text;
}

// The body of PUT /api/v1/vault/jobs for a label change: the card and the status, never the analysis,
// so the saved snapshot stays as it was.
export function labelBody(job, status) {
  return { url: job.url, title: job.title, company: job.company || null, place: job.place || null, status };
}

const isHttps = (url) => { try { return new URL(url).protocol === "https:"; } catch { return false; } };
const colorOf = (job) => ({ GREEN: "var(--ok)", YELLOW: "var(--warn)", RED: "var(--bad)" }[job.color_code] || "var(--muted)");
const num = (n) => String(n).replace(".", ",");

function experienceLine(exp, lang) {
  if (!exp || exp.required_years === null || exp.required_years === undefined) return null;
  const wanted = pick(TEXT.expWanted, lang).replace("{r}", num(exp.required_years));
  const found = exp.found_years === null || exp.found_years === undefined ? pick(TEXT.expNone, lang) : pick(TEXT.expFound, lang).replace("{f}", num(exp.found_years));
  return `${wanted} ${found}`;
}

// A missing mandatory criterion that costs nothing by itself: the score is held down by the others.
export const zeroLoss = (analysis) => (analysis.requirements || []).some((r) => r.status !== "matched" && r.kind === "mandatory" && r.loss === 0);

export function detail(ctx, job) {
  const { h, lang } = ctx;
  const a = job.analysis;
  const lossCell = (n) => `${MINUS}${n}`; // E57: kayıp 0 da "−0" olarak görünür, panelle aynı
  // Saved records keep the order they were saved in: the required ones come first here as well.
  const ordered = [...(a.requirements || [])].sort((x, y) => (x.kind === "preferred") - (y.kind === "preferred"));
  const rows = ordered.map((r) => h("tr", {},
    h("td", {}, lossCell(r.loss)), h("td", {}, r.requirement), h("td", {}, pick(TEXT.kinds[r.kind] || TEXT.kinds.preferred, lang)), h("td", {}, requirementLabel(r, lang))));
  const exp = a.experience;
  const expLine = experienceLine(exp, lang);
  if (expLine) rows.unshift(h("tr", {}, h("td", {}, lossCell(exp.loss)), h("td", {}, pick(TEXT.experience, lang)), h("td", {}, "\u2014"), h("td", {}, expLine)));
  return h("div", { class: "saved-detail" },
    h("div", { class: "tbl-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, [TEXT.colLoss, TEXT.colRequirement, TEXT.colKind, TEXT.colStatus].map((c) => h("th", {}, pick(c, lang))))),
      h("tbody", {}, rows))),
    zeroLoss(a) ? h("p", { class: "muted" }, pick(TEXT.zeroNote, lang)) : null,
    h("p", { class: "muted" }, pick(TEXT.lossNote, lang)),
    h("p", { class: "muted" }, pick(TEXT.advice, lang)));
}

function row(ctx, job) {
  const { h, lang, busy } = ctx;
  const score = scoreOf(job);
  const open = ctx.openId === job.id;
  const meta = [job.company, job.source].filter(Boolean).join(" \u00b7 ");
  const day = score !== null ? formatDay(job.analysis.analyzed_at || job.saved_at) : "";
  const ring = score !== null
    ? h("div", { class: "mini-score" }, h("div", { class: "ring sm", style: { "--v": score, "--ring": colorOf(job) }, role: "img", "aria-label": `${score}/100` }, h("span", {}, `${score}%`)))
    : h("div", { class: "mini-score" }, h("p", { class: "muted" }, pick(TEXT.noScore, lang)));
  const labels = STATUSES.map((s) => {
    const on = job.status === s;
    return h("button", { class: `ghost small ${on ? "on" : ""}`, "aria-pressed": String(on), disabled: busy, onClick: () => ctx.setLabel(job, s) }, statusText(s, lang, on ? job.applied_at : null));
  });
  return h("article", { class: "job-card saved-row" },
    h("div", { class: "job-main" },
      h("h3", {}, job.title),
      meta || day ? h("p", { class: "muted" }, [meta, day ? `${pick(TEXT.savedDay, lang)}: ${day}` : null].filter(Boolean).join(" \u00b7 ")) : null,
      score !== null ? h("p", {}, topLossText(job.analysis, lang)) : null),
    ring,
    h("div", { class: "row job-actions" }, labels,
      h("span", { class: "spacer" }),
      isHttps(job.url) ? h("a", { class: "btn ghost small", href: job.url, target: "_blank", rel: "noopener noreferrer" }, pick(TEXT.open, lang)) : null,
      score !== null ? h("button", { class: "ghost small", "aria-expanded": String(open), onClick: () => ctx.toggleOpen(job) }, pick(open ? TEXT.hideDetail : TEXT.detail, lang)) : null,
      h("button", { class: "ghost small", disabled: busy, onClick: () => ctx.remove(job) }, pick(TEXT.remove, lang))),
    open && score !== null ? detail(ctx, job) : null);
}

export function savedPage(ctx) {
  const { h, lang } = ctx;
  const jobs = (ctx.saved && ctx.saved.jobs) || [];
  const { shown, hidden } = sortSaved(jobs);
  const hasScore = jobs.some((j) => scoreOf(j) !== null);
  const head = h("section", { class: "card saved-page" },
    h("div", { class: "row between" }, h("h2", {}, pick(TEXT.title, lang)), ctx.back ? h("button", { class: "ghost small", onClick: ctx.back }, pick(TEXT.back, lang)) : null),
    ctx.notices || null,
    h("p", { class: "muted" }, pick(TEXT.scoreDefinition, lang)),
    hasScore ? h("p", { class: "muted" }, pick(TEXT.snapshotNote, lang)) : null);
  const out = [head];
  if (ctx.status === "loading") out.push(h("p", { class: "muted", role: "status" }, pick(TEXT.loading, lang)));
  else if (ctx.status === "error") out.push(h("div", { class: "notice err", role: "alert" }, pick(TEXT.loadError, lang)));
  else if (!jobs.length) out.push(h("div", { class: "notice" }, pick(TEXT.empty, lang)));
  out.push(...shown.map((j) => row(ctx, j)));
  if (hidden.length) {
    const t = pick(ctx.showHidden ? TEXT.hiddenClose : TEXT.hiddenToggle, lang).replace("{n}", String(hidden.length));
    out.push(h("button", { class: "ghost small", "aria-expanded": String(Boolean(ctx.showHidden)), onClick: ctx.toggleHidden }, t));
    if (ctx.showHidden) out.push(...hidden.map((j) => row(ctx, j)));
  }
  if (jobs.length) out.push(h("p", { class: "muted" }, pick(TEXT.decision, lang)));
  return out;
}
