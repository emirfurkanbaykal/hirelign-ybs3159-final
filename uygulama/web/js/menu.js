// The menu behind the ☰ button: links to the pages, the language, the theme and the way out.
// It only draws; app.js opens and closes it, and puts the focus where it belongs.
import { hashFor } from "./router.js";

const pick = (pair, lang) => pair[lang === "tr" ? 1 : 0];

export const TEXT = {
  open: ["Open the menu", "Menüyü aç"], close: ["Close the menu", "Menüyü kapat"], label: ["Menu", "Menü"],
  panel: ["Panel", "Panel"], profile: ["Profile", "Profil"], saved: ["Saved postings", "Kayıtlı ilanlar"], applied: ["Applied postings", "Başvurulan ilanlar"],
  interview: ["Interviews", "Mülakatlar"], skills: ["Skill Set", "Skill Set"], plans: ["Plans", "Paketler"], about: ["About us", "Biz kimiz"], howto: ["How does it work?", "Nasıl kullanılır?"],
  toLang: ["Türkçe", "English"], light: ["Light theme", "Açık tema"], dark: ["Dark theme", "Koyu tema"], signOut: ["Sign out", "Çıkış yap"], site: ["Home page", "Ana sayfa"],
  locked: ["The other pages open after the required consents.", "Öteki sayfalar zorunlu onaylardan sonra açılır."],
};
export const ORDER = ["panel", "profile", "saved", "applied", "interview", "skills", "plans", "about", "howto"];

// Before the consents only the profile is open (plus the language, the theme and the way out).
export const itemsFor = (accepted) => (accepted ? ORDER : ["profile"]);

export function menuButton({ h, lang, open, toggle }) {
  return h("button", { class: "ghost menu-btn", id: "menu-btn", type: "button", "aria-expanded": String(open), "aria-controls": "menu", "aria-label": pick(open ? TEXT.close : TEXT.open, lang), onClick: toggle },
    h("span", { "aria-hidden": "true" }, open ? "✕" : "☰"));
}

// Tab stays inside, Escape closes, a click outside closes.
export function menuKeys(event, nodes, close) {
  if (event.key === "Escape") { event.preventDefault(); close(); return; }
  if (event.key !== "Tab" || !nodes.length) return;
  const last = nodes.length - 1;
  const at = nodes.indexOf(event.target);
  if (event.shiftKey && at <= 0) { event.preventDefault(); nodes[last].focus(); }
  else if (!event.shiftKey && at === last) { event.preventDefault(); nodes[0].focus(); }
}

export function menuView({ h, lang, theme, page, accepted, close, setLang, setTheme, signOut }) {
  const links = itemsFor(accepted).map((id) =>
    h("a", { href: hashFor(id), id: `menu-${id}`, class: "menu-item", "aria-current": page === id ? "page" : null, onClick: close }, pick(TEXT[id], lang)));
  const box = h("nav", { id: "menu", class: "menu", "aria-label": pick(TEXT.label, lang), onKeydown: (e) => menuKeys(e, [...box.querySelectorAll("a, button")], close) },
    links,
    accepted ? null : h("p", { class: "muted small" }, pick(TEXT.locked, lang)),
    h("hr", {}),
    h("button", { type: "button", class: "menu-item", id: "menu-lang", lang: lang === "tr" ? "en" : "tr", onClick: setLang }, pick(TEXT.toLang, lang)),
    h("button", { type: "button", class: "menu-item", id: "menu-theme", onClick: setTheme }, pick(theme === "dark" ? TEXT.light : TEXT.dark, lang)),
    h("a", { href: "/", id: "menu-site", class: "menu-item" }, pick(TEXT.site, lang)),
    h("button", { type: "button", class: "menu-item danger-text", id: "menu-out", onClick: signOut }, pick(TEXT.signOut, lang)));
  return h("div", { class: "menu-layer", onClick: (e) => { if (e.target === e.currentTarget) close(); } }, box);
}
