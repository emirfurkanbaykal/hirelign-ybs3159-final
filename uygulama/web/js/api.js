// The backend is on the same origin (FastAPI serves this app), so there is no CORS and no URL to set.
export class ApiError extends Error {
  constructor(key, status, detail) { super(key); this.key = key; this.status = status; this.detail = detail || null; }
}

async function errorFor(response, signingIn) {
  let body = null;
  try { body = await response.json(); } catch { /* not JSON */ }
  const code = body && typeof body.code === "string" ? body.code : null;
  const message = body && typeof body.error === "string" ? body.error.slice(0, 300) : null;
  const status = response.status;
  const byCode = { current_password_incorrect: "errWrongPassword", email_not_verified: "errNotVerified", too_many_attempts: "errTooMany", invalid_link: "errLink", signup_closed: "errSignupClosed", google_sign_in_failed: "errGoogle" };
  if (code && byCode[code]) return new ApiError(byCode[code], status);
  if (status === 401) return new ApiError(signingIn ? "errLogin" : "errSession", status);
  if (status === 403 && code === "consent_required") return new ApiError("errConsent", status);
  if (status === 409 && code === "policy_version_mismatch") return new ApiError("errPolicy", status);
  if (code === "alert_needs_email") return new ApiError("errAlertEmail", status);
  if (code === "mail_not_configured") return new ApiError("errMailOff", status);
  if (code === "alert_limit_reached") return new ApiError("errAlertLimit", status);
  if (code === "alert_hours_limit") return new ApiError("errAlertHours", status);
  if (code === "saved_cv_not_found") return new ApiError("errNoSavedCv", status);
  if (code === "saved_job_not_found") return new ApiError("errNoSavedJob", status);
  if (code === "posting_missing") return new ApiError("errNoPosting", status);
  if (code === "vault_not_configured") return new ApiError("errVaultOff", status);
  if (code === "job_source_unavailable") return new ApiError("errJobsSource", status);
  if (code === "job_source_not_configured") return new ApiError("errJobsConfig", status);
  if (code === "pdf_engine_unavailable") return new ApiError("errPdfEngine", status);
  if (status === 413) return new ApiError("errSize", status);
  if (code === "quota_exceeded") return new ApiError("errQuota", status);
  if (status === 429) return new ApiError("errBusy", status);
  if (status === 422 && message) return new ApiError("raw", status, message);
  if ([502, 503, 504].includes(status)) return new ApiError("errDown", status);
  if (status >= 500) return new ApiError("errServer", status);
  return new ApiError(message ? "raw" : "errServer", status, message);
}

export function createApi(getToken, base = "") {
  async function send(method, path, { json, form, files, signingIn = false, blob = false, timeoutMs = 180000 } = {}) {
    const headers = {};
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    let body;
    if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
    else if (form) body = new URLSearchParams(form);
    else if (files) body = files;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let response;
    try { response = await fetch(base + path, { method, headers, body, signal: controller.signal, cache: "no-store" }); }
    catch { throw new ApiError("errNet", 0); }
    finally { clearTimeout(timer); }
    if (!response.ok) throw await errorFor(response, signingIn);
    if (response.status === 204) return null;
    return blob ? response.blob() : response.json();
  }
  return {
    login: (username, password) => send("POST", "/api/v1/auth/login", { form: { username, password }, signingIn: true }),
    refresh: () => send("POST", "/api/v1/auth/refresh", { timeoutMs: 30000 }),
    consent: () => send("GET", "/api/v1/consent/me"),
    accept: (version, { explicitConsent, abroadTransfer, marketingOptIn }) => send("PUT", "/api/v1/consent/me", { json: { policy_version: version, explicit_consent: explicitConsent, abroad_transfer: abroadTransfer, marketing_opt_in: marketingOptIn } }),
    parse: (file) => { const f = new FormData(); f.append("file", file, "cv.pdf"); return send("POST", "/api/v1/cv/parse", { files: f, timeoutMs: 300000 }); },
    setMarketing: (allow) => send("PUT", "/api/v1/consent/me/marketing", { json: { allow } }),
    withdrawConsent: () => send("DELETE", "/api/v1/consent/me"),
    analyzeMine: (body) => send("POST", "/api/v1/match/analyze-mine", { json: body, timeoutMs: 200000 }),
    interviewPool: () => send("GET", "/api/v1/interview/pool", { timeoutMs: 30000 }),
    interviewCategory: (id) => send("GET", `/api/v1/interview/pool/${encodeURIComponent(id)}`, { timeoutMs: 30000 }),
    interviewMore: (body) => send("POST", "/api/v1/interview/more", { json: body, timeoutMs: 200000 }),
    interviewFeedback: (body) => send("POST", "/api/v1/interview/feedback", { json: body, timeoutMs: 200000 }),
    findJobs: (body) => send("POST", "/api/v1/jobs/search", { json: body, timeoutMs: 240000 }),
    savedJobs: () => send("GET", "/api/v1/vault/jobs"),
    savedJob: (id) => send("GET", `/api/v1/vault/jobs/${encodeURIComponent(id)}`),
    markJob: (card) => send("PUT", "/api/v1/vault/jobs", { json: card }),
    removeSavedJob: (id) => send("DELETE", `/api/v1/vault/jobs/${encodeURIComponent(id)}`),
    deleteSavedJobs: () => send("DELETE", "/api/v1/users/me/saved-jobs"),
    optimize: (cv, job, companyName, language) =>
      send("POST", "/api/v1/match/optimize", { json: { cv, job, company_name: companyName || null, language }, timeoutMs: 200000 }),
    optimizeSaved: (id, language) => send("POST", "/api/v1/match/optimize-saved", { json: { job_id: id, language }, timeoutMs: 200000 }),
    render: (cv, language, includeReferences) =>
      send("POST", "/api/v1/cv/render", { json: { cv, language, include_references: includeReferences }, blob: true }),
    vaultStatus: () => send("GET", "/api/v1/vault/cv/status"),
    vaultCv: () => send("GET", "/api/v1/vault/cv"),
    saveCv: (cv) => send("PUT", "/api/v1/vault/cv", { json: cv }),
    deleteSavedCv: () => send("DELETE", "/api/v1/users/me/saved-cv"),
    getAlert: () => send("GET", "/api/v1/vault/alert"),
    setAlert: (settings) => send("PUT", "/api/v1/vault/alert", { json: settings }),
    runAlert: () => send("POST", "/api/v1/vault/alert/run", { timeoutMs: 240000 }),
    seenAlert: () => send("POST", "/api/v1/vault/alert/seen"),
    deleteAlert: () => send("DELETE", "/api/v1/users/me/alert"),
    deleteAccount: () => send("DELETE", "/api/v1/users/me"),
    exportData: () => send("GET", "/api/v1/users/me/export", { blob: true }),
    legal: () => send("GET", "/api/v1/legal"),
    authConfig: () => send("GET", "/api/v1/auth/config"),
    signUp: (email, password) => send("POST", "/api/v1/auth/signup", { json: { email, password }, signingIn: true }),
    resend: (email) => send("POST", "/api/v1/auth/resend", { json: { email }, signingIn: true }),
    forgot: (email) => send("POST", "/api/v1/auth/forgot", { json: { email }, signingIn: true }),
    reset: (token, newPassword) => send("POST", "/api/v1/auth/reset", { json: { token, new_password: newPassword }, signingIn: true }),
    google: (credential) => send("POST", "/api/v1/auth/google", { json: { credential }, signingIn: true }),
    profile: () => send("GET", "/api/v1/users/me"),
    setCareer: (body) => send("PUT", "/api/v1/users/me/career", { json: body }),
    usage: () => send("GET", "/api/v1/usage/me"),
    changePassword: (current, next) => send("POST", "/api/v1/auth/password", { json: { current_password: current, new_password: next } }),
    finishOnboarding: () => send("PUT", "/api/v1/users/me/onboarding"),
    hasZip: async (path) => { try { return (await fetch(base + path, { method: "HEAD", cache: "no-store" })).ok; } catch { return false; } },
    health: () => send("GET", "/health"),
  };
}
