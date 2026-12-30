import { z } from 'zod';
import { HATA_MESAJI } from '../ui/copy';

const DEFAULT_ENGINE_URL = 'http://localhost:8000';
const DEFAULT_WEB_URL = 'http://localhost:8000/panel';
const SESSION_STORAGE_KEY = 'hirelign_session';
const REFRESH_THRESHOLD_MS = 5 * 60 * 1000;
const AUTH_TIMEOUT_MS = 30_000;

interface StoredSession {
  access_token: string;
  expires_at: number;
}

export type LoginResult =
  | { ok: true }
  | { ok: false; message: string };

export type RefreshResult =
  | { ok: true; token: string }
  | { ok: false; requiresLogin: boolean; message: string };

const TokenPayloadSchema = z.object({
  access_token: z.string().min(1),
  token_type: z.literal('bearer').optional(),
  expires_in: z.number().int().positive(),
});

let refreshInFlight: Promise<RefreshResult> | null = null;
let sessionEpoch = 0;

/** Check whether an unknown thrown value represents an aborted request. */
export function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    'name' in error &&
    (error as { name?: unknown }).name === 'AbortError'
  );
}

/** Resolve the Hirelign API base URL from build env or localhost default. */
export function getEngineUrl(): string {
  const configured = import.meta.env.WXT_ENGINE_URL;
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, '');
  }
  return DEFAULT_ENGINE_URL;
}

/** Resolve the Hirelign web application URL from build env or localhost default. */
export function getWebUrl(): string {
  const configured = import.meta.env.WXT_WEB_URL;
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, '');
  }
  return DEFAULT_WEB_URL;
}

function isStoredSession(value: unknown): value is StoredSession {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.access_token === 'string' &&
    candidate.access_token.length > 0 &&
    typeof candidate.expires_at === 'number' &&
    Number.isFinite(candidate.expires_at)
  );
}

async function readStoredSession(): Promise<StoredSession | null> {
  try {
    const result = await chrome.storage.session.get(SESSION_STORAGE_KEY);
    const raw = result?.[SESSION_STORAGE_KEY];
    return isStoredSession(raw) ? raw : null;
  } catch {
    return null;
  }
}

async function writeStoredSession(accessToken: string, expiresInSeconds: number): Promise<void> {
  const session: StoredSession = {
    access_token: accessToken,
    expires_at: Date.now() + expiresInSeconds * 1000,
  };
  await chrome.storage.session.set({ [SESSION_STORAGE_KEY]: session });
}

async function parseTokenResponse(response: Response): Promise<z.infer<typeof TokenPayloadSchema> | null> {
  try {
    const json: unknown = await response.json();
    const parsed = TokenPayloadSchema.safeParse(json);
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

async function readErrorCode(response: Response): Promise<string | null> {
  try {
    const json: unknown = await response.json();
    if (typeof json === 'object' && json !== null && 'code' in json) {
      const code = (json as { code?: unknown }).code;
      return typeof code === 'string' ? code : null;
    }
    return null;
  } catch {
    return null;
  }
}

/** Sign in with username and password using OAuth2 password form without consent_policy_version. */
export async function login(username: string, password: string): Promise<LoginResult> {
  const loginEpoch = ++sessionEpoch;
  refreshInFlight = null;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AUTH_TIMEOUT_MS);

  try {
    const body = new URLSearchParams({
      username,
      password,
    }).toString();

    const response = await fetch(`${getEngineUrl()}/api/v1/auth/login`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body,
      signal: controller.signal,
    });

    if (!response.ok) {
      const code = await readErrorCode(response);
      if (code === 'email_not_verified') {
        return { ok: false, message: HATA_MESAJI.email_not_verified };
      }
      if (response.status === 401 || code === 'invalid_credentials') {
        return { ok: false, message: HATA_MESAJI.invalid_credentials };
      }
      if (
        response.status === 429 ||
        code === 'too_many_attempts' ||
        code === 'rate_limited'
      ) {
        return { ok: false, message: HATA_MESAJI.too_many_attempts };
      }
      return { ok: false, message: HATA_MESAJI.unknown_error };
    }

    const tokenPayload = await parseTokenResponse(response);
    if (!tokenPayload) {
      return { ok: false, message: HATA_MESAJI.invalid_response };
    }

    if (sessionEpoch !== loginEpoch) {
      return { ok: false, message: HATA_MESAJI.session_expired };
    }

    await writeStoredSession(tokenPayload.access_token, tokenPayload.expires_in);
    return { ok: true };
  } catch {
    return { ok: false, message: HATA_MESAJI.network_error };
  } finally {
    clearTimeout(timer);
  }
}

async function performRefresh(): Promise<RefreshResult> {
  const startEpoch = sessionEpoch;
  const current = await readStoredSession();
  if (!current) {
    return {
      ok: false,
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    };
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AUTH_TIMEOUT_MS);

  try {
    const response = await fetch(`${getEngineUrl()}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${current.access_token}`,
      },
      signal: controller.signal,
    });

    if (response.status === 401) {
      if (sessionEpoch === startEpoch) {
        await logout();
      }
      return {
        ok: false,
        requiresLogin: true,
        message: HATA_MESAJI.session_expired,
      };
    }

    if (!response.ok) {
      return {
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.unknown_error,
      };
    }

    const tokenPayload = await parseTokenResponse(response);
    if (!tokenPayload) {
      return {
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.unknown_error,
      };
    }

    if (sessionEpoch !== startEpoch) {
      return {
        ok: false,
        requiresLogin: true,
        message: HATA_MESAJI.session_expired,
      };
    }

    await writeStoredSession(tokenPayload.access_token, tokenPayload.expires_in);
    return { ok: true, token: tokenPayload.access_token };
  } catch (error) {
    if (controller.signal.aborted || isAbortError(error)) {
      return {
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.unknown_error,
      };
    }
    return {
      ok: false,
      requiresLogin: false,
      message: HATA_MESAJI.network_error,
    };
  } finally {
    clearTimeout(timer);
  }
}

/** Refresh the current session token and return either the token or a structured failure. */
export async function refreshSessionWithStatus(): Promise<RefreshResult> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  const inFlight = performRefresh().finally(() => {
    if (refreshInFlight === inFlight) {
      refreshInFlight = null;
    }
  });
  refreshInFlight = inFlight;
  return inFlight;
}

/** Refresh the current session token using Authorization: Bearer <token>. */
export async function refreshSession(): Promise<string | null> {
  const result = await refreshSessionWithStatus();
  return result.ok ? result.token : null;
}

/** Return a valid access token or structured failure, refreshing proactively under 5 minutes. */
export async function getValidTokenWithStatus(): Promise<RefreshResult> {
  const session = await readStoredSession();
  if (!session) {
    return {
      ok: false,
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    };
  }

  if (session.expires_at - Date.now() < REFRESH_THRESHOLD_MS) {
    return refreshSessionWithStatus();
  }

  return { ok: true, token: session.access_token };
}

/** Return a valid access token, refreshing proactively when less than 5 minutes remain. */
export async function getValidToken(): Promise<string | null> {
  const result = await getValidTokenWithStatus();
  return result.ok ? result.token : null;
}

/** Remove the stored session key from chrome.storage.session. */
export async function logout(): Promise<void> {
  sessionEpoch += 1;
  refreshInFlight = null;
  try {
    await chrome.storage.session.remove(SESSION_STORAGE_KEY);
  } catch {
    // Session cleanup must never throw to callers.
  }
}
