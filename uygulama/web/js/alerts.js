// The job alert's search hours: the person chooses the hours of the day (Turkish time) when the
// alert is searched, up to what the plan allows. "Search now" is extra and has its own limit.
// Pure helpers only; app.js draws the form and makes the calls.

export const FREE_HOURS = 3;
export const PAID_HOURS = 5;
export const DEFAULT_HOUR = 3; // an alert that chose none is searched at 03:00 (the server does the same)
export const NIGHT = [0, 1, 2, 3, 4, 5]; // the hours we suggest: the night is cheaper and the mail is waiting in the morning

// The server tells the limit with the alert (hours_limit); before there is an alert the plan decides.
export function hoursLimit(plan, serverLimit) {
  if (Number.isInteger(serverLimit) && serverLimit > 0) return serverLimit;
  return !plan || plan === "free" ? FREE_HOURS : PAID_HOURS;
}

export const hourLabel = (hour) => `${String(hour).padStart(2, "0")}:00`;
export const isNight = (hour) => NIGHT.includes(hour);

// Click on an hour: take it off, or add it while there is room. Always sorted, never twice.
export function toggleHour(hours, hour, limit) {
  const chosen = new Set(hours);
  if (chosen.has(hour)) chosen.delete(hour);
  else if (chosen.size < limit) chosen.add(hour);
  return [...chosen].sort((a, b) => a - b);
}

// The hours a form starts with: what the alert has, or the default one (never an empty list).
export const formHours = (alert) => {
  const hours = alert && alert.settings && Array.isArray(alert.settings.hours) ? alert.settings.hours : [];
  return hours.length ? [...hours].sort((a, b) => a - b) : [DEFAULT_HOUR];
};

// What PUT /api/v1/vault/alert is sent. The hours are cut to the limit and kept to 0-23.
export function alertBody(form, enabled, limit) {
  const hours = [...new Set((form.hours || []).filter((h) => Number.isInteger(h) && h >= 0 && h <= 23))].sort((a, b) => a - b).slice(0, limit);
  return {
    focus: (form.focus || "").trim() || null,
    location: (form.location || "").trim() || null,
    min_score: Math.max(0, Math.min(100, Number(form.min) || 0)),
    enabled,
    email_consent: Boolean(form.mail),
    hours: hours.length ? hours : [DEFAULT_HOUR],
  };
}

// "03:00, 04:00" for the line under the form.
export const hoursText = (hours) => [...hours].sort((a, b) => a - b).map(hourLabel).join(", ");
