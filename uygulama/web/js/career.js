// The career status in the profile: the person says where they are in the search (or says nothing).
// Pure helpers and a view builder that gets `h`; app.js makes the call. No sharing is claimed here.

export const OPTIONS = ["seeking", "applied", "interviewing", "hired", "paused", null];

export const TEXT = {
  tr: {
    title: "Kariyer durumun",
    seeking: "İş arıyorum", applied: "Başvurdum", interviewing: "Mülakattayım", hired: "İş buldum", paused: "Ara verdim", none: "Belirtmek istemiyorum",
    saved: "Kaydedildi",
    changed: "Son değişiklik: {d}",
    help: "Bu bilgiyi yalnızca sen değiştirirsin. İstersen boş bırakabilirsin.",
  },
  en: {
    title: "Your career status",
    seeking: "Looking for a job", applied: "Applied", interviewing: "Interviewing", hired: "Found a job", paused: "Taking a break", none: "Prefer not to say",
    saved: "Saved",
    changed: "Last changed: {d}",
    help: "Only you change this. You can leave it empty.",
  },
};

const words = (lang) => TEXT[lang] || TEXT.tr;

export function optionText(option, lang) {
  return words(lang)[OPTIONS.includes(option) && option !== null ? option : "none"];
}

export function careerBody(value) {
  return { status: OPTIONS.includes(value) ? value : null };
}

// dd.mm.yyyy in Turkish time (UTC+3, no daylight saving), "" when there is no valid date.
export function changedDate(iso) {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const d = new Date(ms + 3 * 3600 * 1000);
  const two = (n) => String(n).padStart(2, "0");
  return `${two(d.getUTCDate())}.${two(d.getUTCMonth() + 1)}.${d.getUTCFullYear()}`;
}

export function careerView({ h, lang, status, changedAt, busy, saved, onChange }) {
  const w = words(lang);
  const current = OPTIONS.includes(status) ? status : null;
  const rows = OPTIONS.map((option, i) => {
    const id = `career-${i}`;
    const input = h("input", { type: "radio", name: "career", id, value: option === null ? "" : option, checked: option === current, disabled: Boolean(busy), onChange: () => onChange(option) });
    return h("label", { class: "inline", for: id }, input, optionText(option, lang));
  });
  const date = changedDate(changedAt);
  return [h("section", { class: "card" },
    h("fieldset", { class: "consent-boxes" }, h("legend", {}, w.title), ...rows),
    saved ? h("p", { class: "muted", role: "status" }, w.saved) : null,
    date ? h("p", { class: "muted small" }, w.changed.replace("{d}", date)) : null,
    h("p", { class: "muted small" }, w.help))];
}
