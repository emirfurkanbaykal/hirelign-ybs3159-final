import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { analyzeMine } from '../../../src/lib/api/client';
import { HATA_MESAJI } from '../../../src/lib/ui/copy';

const ORNEK_BASARILI_YANIT = {
  schema_version: 2,
  posting: {
    job_title: 'Örnek İlan',
    mandatory_skills: ['Python'],
    preferred_skills: ['Tableau'],
    soft_skills: [],
    language_requirements: [],
    other_requirements: [],
    minimum_years_of_experience: null,
    skill_alternatives: [],
    field_of_study: null,
    not_counted: [],
  },
  score: 72,
  band: 'yellow',
  job: {
    title: 'Örnek Veri A.Ş. - Veri Analisti',
  },
  requirements: [
    {
      requirement: 'Python',
      kind: 'mandatory',
      type: 'skill',
      status: 'matched',
      closest: null,
      similarity: 1.0,
      evidence: 'Python ile rapor otomasyonu geliştirdim.',
      loss: 0,
    },
    {
      requirement: 'Tableau',
      kind: 'preferred',
      type: 'skill',
      status: 'near_miss',
      closest: 'Power BI',
      similarity: 0.74,
      evidence: null,
      loss: 8,
    },
  ],
  experience: {
    required_years: 2,
    found_years: 1.5,
    verified: true,
    multiplier: 0.9,
    loss: 5,
  },
  evidence_version: '3f9a0c1d2e4b5a6f',
  cache_hit: false,
  unscored_requirements: [],
  not_counted: [],
  unscored_more_count: 0,
  not_counted_more_count: 0,
};

function createSessionChromeMock(initialToken?: {
  access_token: string;
  expires_at: number;
}) {
  const store = new Map<string, unknown>();
  if (initialToken) {
    store.set('hirelign_session', initialToken);
  }

  return {
    store,
    chrome: {
      storage: {
        session: {
          get: vi.fn(async (key: string) =>
            store.has(key) ? { [key]: store.get(key) } : {},
          ),
          set: vi.fn(async (items: Record<string, unknown>) => {
            for (const [k, v] of Object.entries(items)) {
              store.set(k, v);
            }
          }),
          remove: vi.fn(async (key: string) => {
            store.delete(key);
          }),
        },
      },
    },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('API istemcisi (analyzeMine)', () => {
  let chromeMock: ReturnType<typeof createSessionChromeMock>;

  beforeEach(() => {
    chromeMock = createSessionChromeMock({
      access_token: 'test-token',
      expires_at: Date.now() + 15 * 60 * 1000,
    });
    vi.stubGlobal('chrome', chromeMock.chrome);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('geçerli yanıtta yalnızca job_text, source_domain ve language gönderir ve veriyi döner', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(ORNEK_BASARILI_YANIT, 200));
    vi.stubGlobal('fetch', fetchMock);

    const result = await analyzeMine({
      jobText: 'Örnek Veri A.Ş. için en az 300 karakterlik ilan metni.',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({ ok: true, data: ORNEK_BASARILI_YANIT });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe('http://localhost:8000/api/v1/match/analyze-mine');
    expect(init.method).toBe('POST');

    const headers = new Headers(init.headers);
    expect(headers.get('Authorization')).toBe('Bearer test-token');
    expect(headers.get('Content-Type')).toBe('application/json');

    const sentBody = JSON.parse(String(init.body)) as Record<string, unknown>;
    expect(sentBody).toEqual({
      job_text: 'Örnek Veri A.Ş. için en az 300 karakterlik ilan metni.',
      source_domain: 'ornekveri.com.tr',
      language: 'tr',
    });
  });

  it('AC-22: şemaya uymayan yanıtta Türkçe mesaj döner ve istisna fırlatmaz', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ ...ORNEK_BASARILI_YANIT, bilinmeyen_alan: true }, 200),
      ),
    );

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'invalid_response',
      message: HATA_MESAJI.invalid_response,
    });
  });

  it('AC-22: HTTP 500 yanıtında Türkçe mesaj döner ve istisna fırlatmaz', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          { error: 'Internal server error', code: 'internal_server_error' },
          500,
        ),
      ),
    );

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'unknown',
      message: HATA_MESAJI.unknown_error,
    });
  });

  it('AC-22: ağ hatasında Türkçe mesaj döner ve istisna fırlatmaz', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
  });

  it('AC-22: 60 saniye zaman aşımında isteği iptal eder ve ağ hatası mesajı döner', async () => {
    vi.useFakeTimers();

    const fetchMock = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            reject(new DOMException('The operation was aborted.', 'AbortError'));
          });
        }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const promise = analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    await vi.advanceTimersByTimeAsync(60_000);
    const result = await promise;

    expect(result).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
  });

  it.each([
    ['consent_required', 403, 'consent_required', HATA_MESAJI.consent_required],
    ['saved_cv_not_found', 404, 'saved_cv_not_found', HATA_MESAJI.saved_cv_not_found],
    ['rate_limited', 429, 'rate_limited', HATA_MESAJI.rate_limited],
    ['quota_exceeded', 429, 'quota_exceeded', HATA_MESAJI.quota_exceeded],
    [
      'job_posting_not_a_job_posting',
      422,
      'job_posting_not_a_job_posting',
      HATA_MESAJI.job_posting_not_a_job_posting,
    ],
    [
      'job_posting_no_requirements',
      422,
      'job_posting_no_requirements',
      HATA_MESAJI.job_posting_no_requirements,
    ],
    [
      'scoring_no_requirements',
      422,
      'scoring_no_requirements',
      HATA_MESAJI.scoring_no_requirements,
    ],
    [
      'job_posting_extraction_failed',
      502,
      'job_posting_extraction_failed',
      HATA_MESAJI.job_posting_extraction_failed,
    ],
    ['llm_unavailable', 503, 'llm_unavailable', HATA_MESAJI.llm_unavailable],
    [
      'request_validation_error',
      422,
      'request_validation_error',
      HATA_MESAJI.request_validation_error,
    ],
    ['taninmayan_hata_kodu', 400, 'unknown', HATA_MESAJI.unknown_error],
  ])(
    'hata kodu %s için doğru kod ve Türkçe mesajı döner',
    async (code, status, expectedCode, expectedMessage) => {
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse({ error: 'Hata', code }, status)),
      );

      const result = await analyzeMine({
        jobText: 'İlan metni',
        sourceDomain: 'ornekveri.com.tr',
        language: 'tr',
      });

      expect(result).toEqual({
        ok: false,
        code: expectedCode,
        message: expectedMessage,
      });
    },
  );

  it.each([
    ['30', 'Çok sık denedin. 30 saniye sonra tekrar dene.'],
    ['3600', 'Çok sık denedin. 3600 saniye sonra tekrar dene.'],
    [null, HATA_MESAJI.rate_limited],
    ['0', HATA_MESAJI.rate_limited],
    ['abc', HATA_MESAJI.rate_limited],
    ['99999', HATA_MESAJI.rate_limited],
    ['1.5', HATA_MESAJI.rate_limited],
  ])('AC-35: 429 rate_limited + Retry-After %s -> %s', async (retryAfter, beklenen) => {
    const basliklar: Record<string, string> = { 'Content-Type': 'application/json' };
    if (retryAfter !== null) basliklar['Retry-After'] = retryAfter;
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(JSON.stringify({ error: 'Hata', code: 'rate_limited' }), {
            status: 429,
            headers: basliklar,
          }),
      ),
    );

    const result = await analyzeMine({ jobText: 'İlan metni', sourceDomain: 'ornekveri.com.tr' });

    expect(result).toEqual({ ok: false, code: 'rate_limited', message: beklenen });
  });

  it('AC-35: quota_exceeded Retry-After ile değişmez', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(JSON.stringify({ code: 'quota_exceeded' }), {
            status: 429,
            headers: { 'Retry-After': '30' },
          }),
      ),
    );
    const result = await analyzeMine({ jobText: 'İlan metni', sourceDomain: 'ornekveri.com.tr' });
    expect(result).toEqual({
      ok: false,
      code: 'quota_exceeded',
      message: HATA_MESAJI.quota_exceeded,
    });
  });

  it('HTTP 413 yanıtında payload_too_large kodunu ve uygun uzunlukta değil mesajını döner', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ error: 'Too large', code: 'payload_too_large' }, 413),
      ),
    );

    const result = await analyzeMine({
      jobText: 'Çok uzun metin',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'payload_too_large',
      message: HATA_MESAJI.payload_too_large,
    });
  });

  it('oturum yoksa session_expired kodu ve requiresLogin=true döner', async () => {
    chromeMock = createSessionChromeMock();
    vi.stubGlobal('chrome', chromeMock.chrome);

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'session_expired',
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    });
  });

  it('AC-24: 5 dakikadan az kalan anahtarı analiz isteğinden önce yeniler', async () => {
    chromeMock = createSessionChromeMock({
      access_token: 'eski-test-token',
      expires_at: Date.now() + 2 * 60 * 1000,
    });
    vi.stubGlobal('chrome', chromeMock.chrome);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'taze-test-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      )
      .mockResolvedValueOnce(jsonResponse(ORNEK_BASARILI_YANIT, 200));
    vi.stubGlobal('fetch', fetchMock);

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({ ok: true, data: ORNEK_BASARILI_YANIT });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    const [refreshUrl, refreshInit] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(refreshUrl).toBe('http://localhost:8000/api/v1/auth/refresh');
    expect(new Headers(refreshInit.headers).get('Authorization')).toBe(
      'Bearer eski-test-token',
    );

    const [analyzeUrl, analyzeInit] = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(analyzeUrl).toBe('http://localhost:8000/api/v1/match/analyze-mine');
    expect(new Headers(analyzeInit.headers).get('Authorization')).toBe(
      'Bearer taze-test-token',
    );
  });

  it("AC-24: 401 yanıtında bir kez yenileme dener ve isteği bir kez tekrarlar", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'yenilenen-test-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      )
      .mockResolvedValueOnce(jsonResponse(ORNEK_BASARILI_YANIT, 200));
    vi.stubGlobal('fetch', fetchMock);

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({ ok: true, data: ORNEK_BASARILI_YANIT });
    expect(fetchMock).toHaveBeenCalledTimes(3);

    const [, retryInit] = fetchMock.mock.calls[2] as unknown as [
      string,
      RequestInit,
    ];
    expect(new Headers(retryInit.headers).get('Authorization')).toBe(
      'Bearer yenilenen-test-token',
    );
  });

  it('AC-24: 401 sonrası yenileme de başarısız olursa giriş ekranına dönüş durumu döner', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      )
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      );
    vi.stubGlobal('fetch', fetchMock);

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'session_expired',
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(chromeMock.store.size).toBe(0);
  });

  it('AC-24: 401 sonrası yenileme başarılı olup tekrar da 401 dönerse ikinci kez yenilemez ve giriş ekranı döner', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'yenilenen-test-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      );
    vi.stubGlobal('fetch', fetchMock);

    const result = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(result).toEqual({
      ok: false,
      code: 'session_expired',
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(chromeMock.store.size).toBe(0);
  });

  it('yenileme sırasında 5xx veya ağ hatası olursa oturumu silmez ve uygun hata mesajı döner', async () => {
    // 401 sonrası yenilemede 500
    const fetch500 = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      )
      .mockResolvedValueOnce(jsonResponse({ error: 'Server error' }, 500));
    vi.stubGlobal('fetch', fetch500);

    const res500 = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(res500).toEqual({
      ok: false,
      code: 'unknown',
      message: HATA_MESAJI.unknown_error,
    });
    expect(chromeMock.store.size).toBe(1);

    // 401 sonrası yenilemede ağ hatası
    const fetchNet = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      )
      .mockRejectedValueOnce(new TypeError('Failed to fetch'));
    vi.stubGlobal('fetch', fetchNet);

    const resNet = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(resNet).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
    expect(chromeMock.store.size).toBe(1);
  });

  it('ön yenileme sırasında ağ hatası veya 5xx olursa oturumu silmez ve uygun mesajı döner', async () => {
    chromeMock = createSessionChromeMock({
      access_token: 'eski-test-token',
      expires_at: Date.now() + 2 * 60 * 1000,
    });
    vi.stubGlobal('chrome', chromeMock.chrome);

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );

    const netResult = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(netResult).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
    expect(chromeMock.store.size).toBe(1);

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ error: 'Server error' }, 503)),
    );

    const serverResult = await analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    expect(serverResult).toEqual({
      ok: false,
      code: 'unknown',
      message: HATA_MESAJI.unknown_error,
    });
    expect(chromeMock.store.size).toBe(1);
  });

  it('60 saniye zaman aşımı yanıt gövdesi okunmasını da kapsar ve clearTimeout gövde okunduktan sonra çağrılır', async () => {
    vi.useFakeTimers();
    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');

    let jsonStarted!: () => void;
    const jsonStartedPromise = new Promise<void>((resolve) => {
      jsonStarted = resolve;
    });

    // Başlıklar hemen gelir, gövde okuma askıda kalır ve 60 sn sonra abort ile iptal edilir
    const fetchMock = vi.fn(
      (_url: string, init?: RequestInit) =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => {
            jsonStarted();
            return new Promise((_resolve, reject) => {
              init?.signal?.addEventListener('abort', () => {
                reject(new DOMException('The operation was aborted.', 'AbortError'));
              });
            });
          },
        } as unknown as Response),
    );
    vi.stubGlobal('fetch', fetchMock);

    const promise = analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    // fetch başlığı alınıp gövde okumaya geçildiğinde clearTimeout henüz çağrılmamış olmalıdır
    await jsonStartedPromise;
    expect(clearTimeoutSpy).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(60_000);
    const result = await promise;

    expect(result).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
    expect(clearTimeoutSpy).toHaveBeenCalledTimes(1);
  });

  it('gövde okuma sinyale bağlı olmasa bile 60 saniye zaman aşımında iptal edilir', async () => {
    vi.useFakeTimers();

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: () => new Promise(() => {}),
      }) as unknown as Response),
    );

    const promise = analyzeMine({
      jobText: 'İlan metni',
      sourceDomain: 'ornekveri.com.tr',
      language: 'tr',
    });

    await vi.advanceTimersByTimeAsync(60_000);
    const result = await promise;

    expect(result).toEqual({
      ok: false,
      code: 'network_error',
      message: HATA_MESAJI.network_error,
    });
  });
});
