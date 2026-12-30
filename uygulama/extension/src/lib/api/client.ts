import {
  getEngineUrl,
  getValidTokenWithStatus,
  isAbortError,
  logout,
  refreshSessionWithStatus,
} from '../auth/session';
import { BEKLEME_MESAJI, HATA_MESAJI } from '../ui/copy';
import { AnalyzeMineResponse, type AnalyzeMineData } from './schema';

const ANALYZE_TIMEOUT_MS = 60_000;

export interface AnalyzeMineParams {
  jobText: string;
  sourceDomain: string;
  language?: 'tr' | 'en';
}

export type AnalyzeMineErrorCode =
  | 'consent_required'
  | 'saved_cv_not_found'
  | 'rate_limited'
  | 'quota_exceeded'
  | 'job_posting_not_a_job_posting'
  | 'job_posting_no_requirements'
  | 'scoring_no_requirements'
  | 'job_posting_extraction_failed'
  | 'llm_unavailable'
  | 'request_validation_error'
  | 'payload_too_large'
  | 'invalid_response'
  | 'network_error'
  | 'session_expired'
  | 'unknown';

export type AnalyzeMineResult =
  | { ok: true; data: AnalyzeMineData }
  | {
      ok: false;
      code: AnalyzeMineErrorCode;
      message: string;
      requiresLogin?: boolean;
    };

type RequestOutcome =
  | { kind: 'unauthorized' }
  | { kind: 'payload_too_large' }
  | { kind: 'error'; code: string | null; retryAfter: string | null }
  | { kind: 'invalid_json' }
  | { kind: 'ok'; json: unknown };

type KnownServerErrorCode =
  | 'consent_required'
  | 'saved_cv_not_found'
  | 'rate_limited'
  | 'quota_exceeded'
  | 'job_posting_not_a_job_posting'
  | 'job_posting_no_requirements'
  | 'scoring_no_requirements'
  | 'job_posting_extraction_failed'
  | 'llm_unavailable'
  | 'request_validation_error';

const ERROR_MESSAGE_BY_CODE: Readonly<Record<KnownServerErrorCode, string>> = {
  consent_required: HATA_MESAJI.consent_required,
  saved_cv_not_found: HATA_MESAJI.saved_cv_not_found,
  rate_limited: HATA_MESAJI.rate_limited,
  quota_exceeded: HATA_MESAJI.quota_exceeded,
  job_posting_not_a_job_posting: HATA_MESAJI.job_posting_not_a_job_posting,
  job_posting_no_requirements: HATA_MESAJI.job_posting_no_requirements,
  scoring_no_requirements: HATA_MESAJI.scoring_no_requirements,
  job_posting_extraction_failed: HATA_MESAJI.job_posting_extraction_failed,
  llm_unavailable: HATA_MESAJI.llm_unavailable,
  request_validation_error: HATA_MESAJI.request_validation_error,
};

function resolveKnownServerErrorCode(
  code: string | null,
): KnownServerErrorCode | 'unknown' {
  if (
    code !== null &&
    Object.prototype.hasOwnProperty.call(ERROR_MESSAGE_BY_CODE, code)
  ) {
    return code as KnownServerErrorCode;
  }
  return 'unknown';
}

async function readJsonWithAbort(
  response: Response,
  signal: AbortSignal,
): Promise<unknown> {
  if (signal.aborted) {
    throw new DOMException('The operation was aborted.', 'AbortError');
  }
  return new Promise<unknown>((resolve, reject) => {
    const onAbort = () => {
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
    response.json().then(
      (value: unknown) => {
        signal.removeEventListener('abort', onAbort);
        resolve(value);
      },
      (error: unknown) => {
        signal.removeEventListener('abort', onAbort);
        reject(error);
      },
    );
  });
}

async function extractErrorCode(
  response: Response,
  signal: AbortSignal,
): Promise<string | null> {
  try {
    const json = await readJsonWithAbort(response, signal);
    if (typeof json === 'object' && json !== null && 'code' in json) {
      const code = (json as { code?: unknown }).code;
      return typeof code === 'string' ? code : null;
    }
    return null;
  } catch (error) {
    if (signal.aborted || isAbortError(error)) {
      throw error;
    }
    return null;
  }
}

async function postAnalyzeMine(
  body: string,
  token: string,
): Promise<RequestOutcome> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), ANALYZE_TIMEOUT_MS);

  try {
    const response = await fetch(`${getEngineUrl()}/api/v1/match/analyze-mine`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body,
      signal: controller.signal,
    });

    if (response.status === 401) {
      return { kind: 'unauthorized' };
    }

    if (response.status === 413) {
      return { kind: 'payload_too_large' };
    }

    if (!response.ok) {
      const code = await extractErrorCode(response, controller.signal);
      return { kind: 'error', code, retryAfter: response.headers.get('Retry-After') };
    }

    try {
      const json = await readJsonWithAbort(response, controller.signal);
      return { kind: 'ok', json };
    } catch (error) {
      if (controller.signal.aborted || isAbortError(error)) {
        throw error;
      }
      return { kind: 'invalid_json' };
    }
  } finally {
    clearTimeout(timer);
  }
}

/** Retry-After yalnız 1–3600 arası tam sayı saniye ise kullanılır (F3 AC-35). */
function beklemeSaniyesi(deger: string | null): number | null {
  if (deger === null || !/^\d{1,4}$/.test(deger.trim())) return null;
  const n = Number(deger.trim());
  return n >= 1 && n <= 3600 ? n : null;
}

function mapOutcome(outcome: Exclude<RequestOutcome, { kind: 'unauthorized' }>): AnalyzeMineResult {
  if (outcome.kind === 'payload_too_large') {
    return {
      ok: false,
      code: 'payload_too_large',
      message: HATA_MESAJI.payload_too_large,
    };
  }

  if (outcome.kind === 'error') {
    const code = resolveKnownServerErrorCode(outcome.code);
    const bekleme = code === 'rate_limited' ? beklemeSaniyesi(outcome.retryAfter) : null;
    const message =
      bekleme !== null
        ? BEKLEME_MESAJI(bekleme)
        : code === 'unknown'
          ? HATA_MESAJI.unknown_error
          : ERROR_MESSAGE_BY_CODE[code];
    return { ok: false, code, message };
  }

  if (outcome.kind === 'invalid_json') {
    return {
      ok: false,
      code: 'invalid_response',
      message: HATA_MESAJI.invalid_response,
    };
  }

  const parsed = AnalyzeMineResponse.safeParse(outcome.json);
  if (!parsed.success) {
    return {
      ok: false,
      code: 'invalid_response',
      message: HATA_MESAJI.invalid_response,
    };
  }

  return { ok: true, data: parsed.data };
}

function mapFailureCode(
  message: string,
  requiresLogin: boolean,
): AnalyzeMineErrorCode {
  if (requiresLogin) return 'session_expired';
  if (message === HATA_MESAJI.network_error) return 'network_error';
  return 'unknown';
}

/** Score the authenticated candidate's evidence bank against a job posting text. */
export async function analyzeMine(
  params: AnalyzeMineParams,
): Promise<AnalyzeMineResult> {
  try {
    const tokenResult = await getValidTokenWithStatus();
    if (!tokenResult.ok) {
      return tokenResult.requiresLogin
        ? {
            ok: false,
            code: 'session_expired',
            requiresLogin: true,
            message: tokenResult.message,
          }
        : {
            ok: false,
            code: mapFailureCode(tokenResult.message, false),
            message: tokenResult.message,
          };
    }

    const body = JSON.stringify({
      job_text: params.jobText,
      source_domain: params.sourceDomain,
      language: params.language ?? 'tr',
    });

    let outcome: RequestOutcome;
    try {
      outcome = await postAnalyzeMine(body, tokenResult.token);
    } catch {
      return {
        ok: false,
        code: 'network_error',
        message: HATA_MESAJI.network_error,
      };
    }

    if (outcome.kind === 'unauthorized') {
      const refreshResult = await refreshSessionWithStatus();
      if (!refreshResult.ok) {
        return refreshResult.requiresLogin
          ? {
              ok: false,
              code: 'session_expired',
              requiresLogin: true,
              message: refreshResult.message,
            }
          : {
              ok: false,
              code: mapFailureCode(refreshResult.message, false),
              message: refreshResult.message,
            };
      }

      try {
        outcome = await postAnalyzeMine(body, refreshResult.token);
      } catch {
        return {
          ok: false,
          code: 'network_error',
          message: HATA_MESAJI.network_error,
        };
      }

      if (outcome.kind === 'unauthorized') {
        await logout();
        return {
          ok: false,
          code: 'session_expired',
          requiresLogin: true,
          message: HATA_MESAJI.session_expired,
        };
      }
    }

    return mapOutcome(outcome);
  } catch {
    return { ok: false, code: 'unknown', message: HATA_MESAJI.unknown_error };
  }
}
