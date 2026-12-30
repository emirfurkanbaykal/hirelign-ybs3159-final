// The introduction, shown once: the profile, the extension, the panel. The steps 2 and 3 open again from
// the menu ("How does it work?"). It only draws; app.js keeps the state and makes the calls.
const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const ZIP = "/panel/downloads/hirelign-eklenti.zip";
export const CHROME_PAGE = "chrome://extensions";

export const TEXT = {
  step: ["Step {n} / 3", "Adım {n} / 3"],
  title1: ["Your profile", "Profilin"], lead1: ["Hirelign searches, scores and tailors with your CV. Save it once.", "Hirelign aramayı, skoru ve ilana özel CV'yi senin CV'nle hazırlar. Bir kez kaydetmen yeter."],
  upload: ["Upload my CV", "CV'mi yükle"], uploadText: ["Choose a PDF, check what was read, save.", "PDF seç, okunanı kontrol et, kaydet."],
  hand: ["Enter it by hand", "Elle gir"], handText: ["No CV yet? Build one in a few short steps.", "Henüz CV'n yok mu? Birkaç kısa adımda oluştur."],
  limited: ["Continue with limits for now", "Şimdilik sınırlı devam et"], limitedText: ["You can look at your saved postings and practise for interviews. Search, analysis and tailored CVs stay locked until you save a CV.", "Kayıtlı ilanlarına bakabilir ve mülakat çalışabilirsin. CV'ni kaydedene kadar arama, analiz ve ilana özel CV kilitli kalır."],
  back: ["Back", "Geri"],
  title2: ["Install the extension", "Eklentiyi kur"], lead2: ["The extension shows your fit score on the page of the posting.", "Eklenti, uyum skorunu ilanın kendi sayfasında gösterir."],
  steps: [
    ["Download the extension.", "Eklentiyi indir."],
    ["Extract the file into a folder. Do not delete this folder: the extension runs from it.", "İndirdiğin dosyayı bir klasöre çıkar. Bu klasörü silme, eklenti oradan çalışır."],
    ["Open chrome://extensions in Chrome.", "Chrome'da chrome://extensions adresini aç."],
    ["Turn on Developer mode at the top right.", "Sağ üstten Geliştirici modu'nu aç."],
    ["Press Load unpacked and choose the folder you extracted.", "Paketlenmemiş öğe yükle'ye bas, çıkardığın klasörü seç."],
    ["Press the puzzle icon and pin Hirelign.", "Yapboz simgesine bas, Hirelign'ı sabitle."],
    ["Open a posting, press the Hirelign icon and sign in with the same account.", "Bir ilan aç, Hirelign simgesine bas ve aynı hesabınla giriş yap."],
  ],
  zip: ["Download the ZIP", "ZIP indir"], noZip: ["The extension file is not on this server yet.", "Eklenti dosyası bu sunucuda henüz yok."],
  copy: ["Copy the address", "Adresi kopyala"], copied: ["Copied", "Kopyalandı"],
  notChrome: ["The extension works with Chrome on a computer. On a phone you can paste the posting text to see your fit.", "Eklenti bilgisayarda Chrome ile çalışır. Telefonda ilan metnini yapıştırarak uyumuna bakabilirsin."],
  installed: ["I installed it", "Kurdum"], later: ["I will install it later", "Sonra kurarım"],
  title3: ["Your panel", "Panelin"], lead3: ["Six things you can do here:", "Burada yapabileceğin altı şey:"],
  cards: [
    [["Search", "Arama"], ["Find current postings by role, city and work mode.", "Pozisyona, şehre ve çalışma şekline göre güncel ilan bul."]],
    [["Saved postings", "Kayıtlı ilanlar"], ["See the fit score and what lowers it.", "Uyum skorunu ve skoru neyin düşürdüğünü gör."]],
    [["Applied postings", "Başvurulan ilanlar"], ["Keep track of where you applied.", "Nerelere başvurduğunu takip et."]],
    [["A CV for the posting", "İlana özel CV"], ["Bring forward what you already have. Nothing is invented.", "CV'nde zaten olanı öne çıkar. Hiçbir şey uydurulmaz."]],
    [["Interview", "Mülakat"], ["Practise questions and get feedback.", "Sorularla çalış, geri bildirim al."]],
    [["Skill Set", "Skill Set"], ["Add the skills you can really use.", "Gerçekten kullanabildiğin becerileri ekle."]],
  ],
  finish: ["Go to the panel", "Panele geç"], next: ["Continue", "Devam"], close: ["Back to the panel", "Panele dön"],
};

// Where the introduction starts, or null when it is not shown. Without a saved CV nothing opens step 2.
export function startStep({ accepted, doneAt, hasCv, limited }) {
  if (!accepted || doneAt) return null;
  if (hasCv) return 2;
  return limited ? null : 1;
}

// Chrome (or another Chromium with chrome://extensions) on a computer.
export function canInstall(userAgent) {
  const ua = String(userAgent || "");
  return /Chrome\/\d+/.test(ua) && !/Android|Mobile|iPhone|iPad/.test(ua);
}

function frame(ctx, n, title, lead, ...body) {
  const { h, lang } = ctx;
  return [h("section", { class: "card onboarding" },
    h("p", { class: "muted" }, pick(TEXT.step, lang).replace("{n}", String(n))),
    h("div", { class: "wizard-bar", role: "progressbar", "aria-valuemin": "1", "aria-valuemax": "3", "aria-valuenow": String(n), "aria-label": pick(TEXT.step, lang).replace("{n}", String(n)) }, h("span", { style: { width: `${Math.round((n / 3) * 100)}%` } })),
    h("h2", {}, pick(title, lang)), h("p", {}, pick(lead, lang)), ctx.notices, body)];
}

export function profileStep(ctx) {
  const { h, lang } = ctx;
  const choice = (id, title, text, go) => h("button", { type: "button", class: "cat-card", id, disabled: ctx.busy, onClick: go }, h("strong", {}, pick(title, lang)), h("span", {}, pick(text, lang)));
  return frame(ctx, 1, TEXT.title1, TEXT.lead1,
    h("div", { class: "cat-grid" }, choice("ob-upload", TEXT.upload, TEXT.uploadText, ctx.upload), choice("ob-hand", TEXT.hand, TEXT.handText, ctx.byHand)),
    h("div", { class: "danger-zone" }, h("p", { class: "muted" }, pick(TEXT.limitedText, lang)), h("button", { type: "button", class: "ghost", id: "ob-limited", onClick: ctx.goLimited }, pick(TEXT.limited, lang))));
}

export function extensionStep(ctx) {
  const { h, lang } = ctx;
  const extra = (i) => {
    if (i === 0) return ctx.zip === false ? h("p", { class: "notice warn" }, pick(TEXT.noZip, lang)) : h("p", {}, h("a", { class: "btn ghost small", id: "ob-zip", href: ZIP, download: "hirelign-eklenti.zip" }, pick(TEXT.zip, lang)));
    if (i === 2) { const copy = h("button", { type: "button", class: "ghost small", id: "ob-copy", onClick: async () => { if (await ctx.copy(CHROME_PAGE)) copy.textContent = pick(TEXT.copied, lang); } }, pick(TEXT.copy, lang)); return h("p", {}, copy); }
    return null;
  };
  return frame(ctx, 2, TEXT.title2, TEXT.lead2,
    ctx.canInstall ? null : h("div", { class: "notice warn" }, pick(TEXT.notChrome, lang)),
    h("ol", { class: "how" }, TEXT.steps.map((text, i) => h("li", {}, h("img", { src: `/panel/icons/adim-${i + 1}.svg`, alt: "", width: "160", height: "100", loading: "lazy" }), h("div", {}, h("p", {}, pick(text, lang)), extra(i))))),
    h("div", { class: "row end" }, ctx.again ? h("button", { onClick: () => ctx.go(3) }, pick(TEXT.next, lang))
      : [h("button", { class: "ghost", id: "ob-later", onClick: () => ctx.go(3, true) }, pick(TEXT.later, lang)), h("button", { id: "ob-installed", onClick: () => ctx.go(3, false) }, pick(TEXT.installed, lang))]));
}

export function panelStep(ctx) {
  const { h, lang } = ctx;
  return frame(ctx, 3, TEXT.title3, TEXT.lead3,
    h("div", { class: "cat-grid" }, TEXT.cards.map(([title, text]) => h("div", { class: "cat-card" }, h("strong", {}, pick(title, lang)), h("span", {}, pick(text, lang))))),
    h("div", { class: "row end" }, h("button", { class: "ghost", onClick: () => ctx.go(2) }, pick(TEXT.back, lang)), h("button", { id: "ob-finish", disabled: ctx.busy, onClick: ctx.finish }, pick(ctx.again ? TEXT.close : TEXT.finish, lang))));
}
