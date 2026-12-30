// The address part after "#" and the page it opens. Pure functions, no DOM.

const PAGES = {
  "": "panel", kayitli: "saved", basvurulan: "applied", "ilan-yapistir": "paste", "nasil-kullanilir": "howto",
  mulakat: "interview", "skill-set": "skills", profil: "profile", paketler: "plans", "biz-kimiz": "about",
};
const OLD = { "kayitli-ilanlar": "kayitli" }; // addresses the extension and older links still use
const HASHES = Object.fromEntries(Object.entries(PAGES).map(([hash, page]) => [page, hash]));
const ID = /^[A-Za-z0-9_-]{1,64}$/;

// { page, id }: an unknown address opens the panel; an id only makes sense on a saved posting.
export function parseHash(hash) {
  const [first, second, ...rest] = String(hash || "").replace(/^#\/?/, "").split("/");
  const name = Object.hasOwn(OLD, first) ? OLD[first] : first;
  if (!Object.hasOwn(PAGES, name) || rest.length) return { page: "panel", id: null };
  if (second) return name === "kayitli" && ID.test(second) ? { page: "detail", id: second } : { page: PAGES[name], id: null };
  return { page: PAGES[name], id: null };
}

export function hashFor(page, id = null) {
  if (page === "detail") return `#${HASHES.saved}/${id}`;
  return HASHES[page] ? `#${HASHES[page]}` : "#";
}
