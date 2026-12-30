// The session: renewed while the person works, a warning before it ends, and their work kept when it does.
// Pure functions (no DOM, no network) so they can be tested with node.

export const RENEW_BEFORE_MS = 5 * 60 * 1000; // renew this long before the token expires...
export const ACTIVE_WINDOW_MS = 10 * 60 * 1000; // ...if the person did something this recently
export const WARN_BEFORE_MS = 2 * 60 * 1000; // otherwise warn this long before it expires

// The claims the app needs from its own token: who (sub) and until when (exp, in ms). The signature is
// the server's business: a token that does not even decode is treated as expired.
export function claimsOf(token) {
  if (typeof token !== "string") return null;
  const part = token.split(".")[1];
  if (!part) return null;
  try {
    const text = atob(part.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(part.length / 4) * 4, "="));
    const claims = JSON.parse(text);
    if (typeof claims.exp !== "number" || typeof claims.sub !== "string") return null;
    return { sub: claims.sub, exp: claims.exp * 1000 };
  } catch {
    return null;
  }
}

// What to do now: "renew" (quietly), "warn" (the person seems away), "expired", or "wait".
export function nextStep(now, token, lastActivity) {
  const claims = claimsOf(token);
  if (!claims) return "expired";
  const left = claims.exp - now;
  if (left <= 0) return "expired";
  if (left <= RENEW_BEFORE_MS && now - lastActivity <= ACTIVE_WINDOW_MS) return "renew";
  if (left <= WARN_BEFORE_MS) return "warn";
  return "wait";
}

// Whole minutes left (at least 1 while the token is valid), for the warning.
export function minutesLeft(now, token) {
  const claims = claimsOf(token);
  return claims ? Math.max(1, Math.ceil((claims.exp - now) / 60000)) : 0;
}

// Whether two tokens belong to the same account: the work on screen is kept only for that account.
export function sameAccount(a, b) {
  const first = claimsOf(a);
  const second = claimsOf(b);
  return Boolean(first && second && first.sub === second.sub);
}
