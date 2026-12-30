import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { HATA_MESAJI } from '../../../src/lib/ui/copy';
import {
  getValidToken,
  login,
  logout,
  refreshSession,
  refreshSessionWithStatus,
} from '../../../src/lib/auth/session';

function createChromeMock() {
  const sessionStore = new Map<string, unknown>();
  const setAccessLevel = vi.fn(async () => undefined);
  const localGet = vi.fn(async () => ({}));
  const localSet = vi.fn(async () => undefined);
  const localRemove = vi.fn(async () => undefined);

  const sessionGet = vi.fn(async (keys?: string | string[] | null) => {
    if (typeof keys === 'string') {
      return keys in Object.fromEntries(sessionStore)
        ? { [keys]: sessionStore.get(keys) }
        : {};
    }
    if (Array.isArray(keys)) {
      const out: Record<string, unknown> = {};
      for (const k of keys) {
        if (sessionStore.has(k)) {
          out[k] = sessionStore.get(k);
        }
      }
      return out;
    }
    return Object.fromEntries(sessionStore);
  });

  const sessionSet = vi.fn(async (items: Record<string, unknown>) => {
    for (const [k, v] of Object.entries(items)) {
      sessionStore.set(k, v);
    }
  });

  const sessionRemove = vi.fn(async (keys: string | string[]) => {
    const list = Array.isArray(keys) ? keys : [keys];
    for (const k of list) {
      sessionStore.delete(k);
    }
  });

  return {
    sessionStore,
    setAccessLevel,
    localGet,
    localSet,
    localRemove,
    sessionGet,
    sessionSet,
    sessionRemove,
    chrome: {
      storage: {
        session: {
          get: sessionGet,
          set: sessionSet,
          remove: sessionRemove,
          setAccessLevel,
        },
        local: {
          get: localGet,
          set: localSet,
          remove: localRemove,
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

describe('oturum yönetimi (session)', () => {
  let chromeMock: ReturnType<typeof createChromeMock>;
  let localStorageSetSpy: ReturnType<typeof vi.fn>;
  let sessionStorageSetSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    chromeMock = createChromeMock();
    vi.stubGlobal('chrome', chromeMock.chrome);

    localStorageSetSpy = vi.fn();
    sessionStorageSetSpy = vi.fn();
    vi.stubGlobal('localStorage', {
      getItem: vi.fn(() => null),
      setItem: localStorageSetSpy,
      removeItem: vi.fn(),
      clear: vi.fn(),
    });
    vi.stubGlobal('sessionStorage', {
      getItem: vi.fn(() => null),
      setItem: sessionStorageSetSpy,
      removeItem: vi.fn(),
      clear: vi.fn(),
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('AC-23: giriş isteğinde consent_policy_version gönderilmez ve oturum yalnız chrome.storage.session içine yazılır', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        access_token: 'test-token',
        token_type: 'bearer',
        expires_in: 3600,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const logSpy = vi.spyOn(console, 'log');
    const warnSpy = vi.spyOn(console, 'warn');
    const errorSpy = vi.spyOn(console, 'error');

    const nowBefore = Date.now();
    const result = await login('Can Yalın', 'ornek-sifre-1234');
    const nowAfter = Date.now();

    expect(result).toEqual({ ok: true });
    expect(JSON.stringify(result)).not.toContain('test-token');
    expect(JSON.stringify(result)).not.toContain('ornek-sifre-1234');

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe('http://localhost:8000/api/v1/auth/login');
    expect(init.method).toBe('POST');

    const headers = new Headers(init.headers);
    expect(headers.get('Content-Type')).toBe('application/x-www-form-urlencoded');

    const params = new URLSearchParams(String(init.body));
    expect(params.get('username')).toBe('Can Yalın');
    expect(params.get('password')).toBe('ornek-sifre-1234');
    expect(params.has('consent_policy_version')).toBe(false);
    expect(Array.from(params.keys()).sort()).toEqual(['password', 'username']);

    expect(chromeMock.sessionSet).toHaveBeenCalledTimes(1);
    const storedValues = Array.from(chromeMock.sessionStore.values());
    expect(storedValues).toHaveLength(1);
    const stored = storedValues[0] as {
      access_token: string;
      expires_at: number;
    };
    expect(stored.access_token).toBe('test-token');
    expect(stored.expires_at).toBeGreaterThanOrEqual(nowBefore + 3600 * 1000);
    expect(stored.expires_at).toBeLessThanOrEqual(nowAfter + 3600 * 1000);

    expect(chromeMock.localSet).not.toHaveBeenCalled();
    expect(chromeMock.localGet).not.toHaveBeenCalled();
    expect(localStorageSetSpy).not.toHaveBeenCalled();
    expect(sessionStorageSetSpy).not.toHaveBeenCalled();
    expect(chromeMock.setAccessLevel).not.toHaveBeenCalled();
    expect(logSpy).not.toHaveBeenCalled();
    expect(warnSpy).not.toHaveBeenCalled();
    expect(errorSpy).not.toHaveBeenCalled();
  });

  it('AC-23: çıkışta anahtar chrome.storage.session içinden silinir ve başka depoya dokunulmaz', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        access_token: 'test-token',
        token_type: 'bearer',
        expires_in: 3600,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await login('Can Yalın', 'ornek-sifre-1234');
    expect(chromeMock.sessionStore.size).toBe(1);

    await logout();

    expect(chromeMock.sessionRemove).toHaveBeenCalledTimes(1);
    expect(chromeMock.sessionStore.size).toBe(0);
    expect(chromeMock.localRemove).not.toHaveBeenCalled();
    expect(chromeMock.setAccessLevel).not.toHaveBeenCalled();
    expect(await getValidToken()).toBeNull();
  });

  it('AC-23: hatalı giriş veya ağ hatasında istisna fırlatmaz ve şifreyi sızdırmaz', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          { error: 'Incorrect username or password', code: 'invalid_credentials' },
          401,
        ),
      ),
    );

    const wrongCreds = await login('Can Yalın', 'yanlis-sifre-1234');
    expect(wrongCreds.ok).toBe(false);
    if (!wrongCreds.ok) {
      expect(wrongCreds.message).not.toContain('yanlis-sifre-1234');
      expect(wrongCreds.message).not.toContain('Can Yalın');
    }

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );

    const networkErr = await login('Can Yalın', 'yanlis-sifre-1234');
    expect(networkErr).toEqual({
      ok: false,
      message: HATA_MESAJI.network_error,
    });
  });

  it('AC-24: süresi 5 dakikadan az kalan anahtar istekten önce yenilenir', async () => {
    await chromeMock.chrome.storage.session.set({
      hirelign_session: {
        access_token: 'eski-test-token',
        expires_at: Date.now() + 4 * 60 * 1000,
      },
    });

    const fetchMock = vi.fn(async () =>
      jsonResponse({
        access_token: 'yenilenmis-test-token',
        token_type: 'bearer',
        expires_in: 3600,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const token = await getValidToken();

    expect(token).toBe('yenilenmis-test-token');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe('http://localhost:8000/api/v1/auth/refresh');
    expect(init.method).toBe('POST');
    const headers = new Headers(init.headers);
    expect(headers.get('Authorization')).toBe('Bearer eski-test-token');
  });

  it('AC-24: süresi 5 dakika veya daha fazla kalan anahtar için yenileme çağrısı yapılmaz', async () => {
    await chromeMock.chrome.storage.session.set({
      hirelign_session: {
        access_token: 'gecerli-test-token',
        expires_at: Date.now() + 10 * 60 * 1000,
      },
    });

    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const token = await getValidToken();

    expect(token).toBe('gecerli-test-token');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('AC-24: ön yenileme başarısız olursa oturum temizlenir ve null döner', async () => {
    await chromeMock.chrome.storage.session.set({
      hirelign_session: {
        access_token: 'suresi-dolmus-token',
        expires_at: Date.now() + 60 * 1000,
      },
    });

    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ error: 'Not authenticated', code: 'not_authenticated' }, 401),
      ),
    );

    const token = await getValidToken();

    expect(token).toBeNull();
    expect(chromeMock.sessionStore.size).toBe(0);
  });

  it('WXT_ENGINE_URL tanımlıysa motor adresi olarak onu kullanır', async () => {
    vi.stubEnv('WXT_ENGINE_URL', 'https://motor.ornek.test/');
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        access_token: 'test-token',
        token_type: 'bearer',
        expires_in: 3600,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await login('Can Yalın', 'ornek-sifre-1234');

    const [url] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('https://motor.ornek.test/api/v1/auth/login');
  });

  describe('SPEC 3.4 giriş hata mesajları', () => {
    it.each([
      [401, { error: 'Unauthorized' }, HATA_MESAJI.invalid_credentials, 'E-posta ya da şifre yanlış.'],
      [
        400,
        { error: 'Invalid', code: 'invalid_credentials' },
        HATA_MESAJI.invalid_credentials,
        'E-posta ya da şifre yanlış.',
      ],
      [
        403,
        { error: 'Not verified', code: 'email_not_verified' },
        HATA_MESAJI.email_not_verified,
        'Önce e-posta adresini doğrula.',
      ],
      [
        429,
        { error: 'Too many' },
        HATA_MESAJI.too_many_attempts,
        'Çok fazla deneme oldu. Birkaç dakika sonra tekrar dene.',
      ],
      [
        400,
        { error: 'Too many', code: 'too_many_attempts' },
        HATA_MESAJI.too_many_attempts,
        'Çok fazla deneme oldu. Birkaç dakika sonra tekrar dene.',
      ],
      [
        400,
        { error: 'Rate limited', code: 'rate_limited' },
        HATA_MESAJI.too_many_attempts,
        'Çok fazla deneme oldu. Birkaç dakika sonra tekrar dene.',
      ],
      [
        422,
        { error: 'Too short', code: 'job_posting_text_too_short' },
        HATA_MESAJI.unknown_error,
        HATA_MESAJI.unknown_error,
      ],
    ])(
      'durum %s ve gövde %j için beklenen HATA_MESAJI döner',
      async (status, body, expectedKey, expectedText) => {
        vi.stubGlobal(
          'fetch',
          vi.fn(async () => jsonResponse(body, status)),
        );

        const result = await login('ornek@ornek.test', 'ornek-sifre-1234');

        expect(result).toEqual({ ok: false, message: expectedKey });
        if (!result.ok) {
          expect(result.message).toBe(expectedText);
        }
      },
    );
  });

  describe('TokenPayloadSchema doğrulaması', () => {
    it('token_type alanı olmadan da geçerli TokenResponse kabul edilir', async () => {
      vi.stubGlobal(
        'fetch',
        vi.fn(async () =>
          jsonResponse({
            access_token: 'gecerli-token',
            expires_in: 3600,
          }),
        ),
      );

      const result = await login('ornek@ornek.test', 'ornek-sifre-1234');
      expect(result).toEqual({ ok: true });
      expect(chromeMock.sessionStore.size).toBe(1);
    });

    it.each([
      ['eksik access_token', { token_type: 'bearer', expires_in: 3600 }],
      ['boş access_token', { access_token: '', token_type: 'bearer', expires_in: 3600 }],
      ['sayı access_token', { access_token: 123, token_type: 'bearer', expires_in: 3600 }],
      ['sayı olmayan expires_in', { access_token: 'tok', token_type: 'bearer', expires_in: '3600' }],
      ['ondalıklı expires_in', { access_token: 'tok', token_type: 'bearer', expires_in: 3600.5 }],
      ['sıfır expires_in', { access_token: 'tok', token_type: 'bearer', expires_in: 0 }],
      ['negatif expires_in', { access_token: 'tok', token_type: 'bearer', expires_in: -60 }],
      ['geçersiz token_type değeri', { access_token: 'tok', token_type: 'basic', expires_in: 3600 }],
      ['geçersiz token_type türü', { access_token: 'tok', token_type: 42, expires_in: 3600 }],
      ['nesne olmayan gövde', 'gecersiz-govde'],
    ])('bozuk TokenResponse (%s) için invalid_response döner ve oturum yazmaz', async (_label, payload) => {
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse(payload, 200)),
      );

      const result = await login('ornek@ornek.test', 'ornek-sifre-1234');

      expect(result).toEqual({ ok: false, message: HATA_MESAJI.invalid_response });
      expect(chromeMock.sessionStore.size).toBe(0);
    });
  });

  describe('yenileme hata davranışı, tek uçuş ve oturum epoch yarışı', () => {
    it('yalnız 401 yanıtı oturumu siler; 5xx, ağ hatası ve zaman aşımında oturum korunur', async () => {
      const initialSession = {
        access_token: 'mevcut-token',
        expires_at: Date.now() + 60 * 1000,
      };

      // 5xx yanıtı: oturum silinmez, unknown_error döner
      await chromeMock.chrome.storage.session.set({ hirelign_session: initialSession });
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse({ error: 'Server error' }, 500)),
      );
      const res500 = await refreshSessionWithStatus();
      expect(res500).toEqual({
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.unknown_error,
      });
      expect(chromeMock.sessionStore.get('hirelign_session')).toEqual(initialSession);

      // Ağ hatası: oturum silinmez, network_error döner
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => {
          throw new TypeError('Failed to fetch');
        }),
      );
      const resNet = await refreshSessionWithStatus();
      expect(resNet).toEqual({
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.network_error,
      });
      expect(chromeMock.sessionStore.get('hirelign_session')).toEqual(initialSession);

      // Zaman aşımı: oturum silinmez, unknown_error döner
      vi.useFakeTimers();
      vi.stubGlobal(
        'fetch',
        vi.fn(
          (_url: string, init?: RequestInit) =>
            new Promise<Response>((_resolve, reject) => {
              init?.signal?.addEventListener('abort', () => {
                reject(new DOMException('The operation was aborted.', 'AbortError'));
              });
            }),
        ),
      );
      const timeoutPromise = refreshSessionWithStatus();
      await vi.advanceTimersByTimeAsync(30_000);
      const resTimeout = await timeoutPromise;
      expect(resTimeout).toEqual({
        ok: false,
        requiresLogin: false,
        message: HATA_MESAJI.unknown_error,
      });
      expect(chromeMock.sessionStore.get('hirelign_session')).toEqual(initialSession);
      vi.useRealTimers();

      // 401 yanıtı: oturumu siler
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse({ error: 'Unauthorized' }, 401)),
      );
      const res401 = await refreshSessionWithStatus();
      expect(res401).toEqual({
        ok: false,
        requiresLogin: true,
        message: HATA_MESAJI.session_expired,
      });
      expect(chromeMock.sessionStore.size).toBe(0);
    });

    it('eşzamanlı iki yenileme tek fetch çağrısı yapar (refreshInFlight)', async () => {
      await chromeMock.chrome.storage.session.set({
        hirelign_session: {
          access_token: 'eski-token',
          expires_at: Date.now() + 60 * 1000,
        },
      });

      let resolveFetch!: (res: Response) => void;
      let fetchStarted!: () => void;
      const fetchStartedPromise = new Promise<void>((resolve) => {
        fetchStarted = resolve;
      });
      const fetchMock = vi.fn(() => {
        fetchStarted();
        return new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        });
      });
      vi.stubGlobal('fetch', fetchMock);

      const first = refreshSession();
      const second = refreshSession();

      await fetchStartedPromise;
      expect(fetchMock).toHaveBeenCalledTimes(1);

      resolveFetch(
        jsonResponse({
          access_token: 'taze-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      );

      const [t1, t2] = await Promise.all([first, second]);
      expect(t1).toBe('taze-token');
      expect(t2).toBe('taze-token');
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    it('yarış: çıkış ve yeniden giriş sırasında biten eski yenileme yeni oturumu ezmez', async () => {
      await chromeMock.chrome.storage.session.set({
        hirelign_session: {
          access_token: 'oturum-1-eski',
          expires_at: Date.now() + 60 * 1000,
        },
      });

      let resolveStaleRefresh!: (res: Response) => void;
      let refreshStarted!: () => void;
      const refreshStartedPromise = new Promise<void>((resolve) => {
        refreshStarted = resolve;
      });
      const fetchMock = vi.fn((url: string) => {
        if (url.endsWith('/api/v1/auth/refresh')) {
          refreshStarted();
          return new Promise<Response>((resolve) => {
            resolveStaleRefresh = resolve;
          });
        }
        return Promise.resolve(
          jsonResponse({
            access_token: 'oturum-2-yeni',
            token_type: 'bearer',
            expires_in: 3600,
          }),
        );
      });
      vi.stubGlobal('fetch', fetchMock);

      // Eski oturum için yenileme başlar (epoch = E0)
      const staleRefreshPromise = refreshSession();
      await refreshStartedPromise;

      // Yenileme bitmeden kullanıcı çıkış yapar ve yeni hesapla giriş yapar (epoch artar)
      await logout();
      const loginResult = await login('yeni@ornek.test', 'ornek-sifre-1234');
      expect(loginResult).toEqual({ ok: true });

      // Eski yenileme yanıtı geç gelir; yeni oturumu ezmemelidir
      resolveStaleRefresh(
        jsonResponse({
          access_token: 'oturum-1-yenilenmis-eski',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      );

      const staleResult = await staleRefreshPromise;
      expect(staleResult).toBeNull();

      const stored = chromeMock.sessionStore.get('hirelign_session') as {
        access_token: string;
      };
      expect(stored.access_token).toBe('oturum-2-yeni');
    });

    it('yarış: çıkış sonrası biten eski 200 yenilemesi temizlenen oturumu geri yazmaz', async () => {
      await chromeMock.chrome.storage.session.set({
        hirelign_session: {
          access_token: 'oturum-1-eski',
          expires_at: Date.now() + 60 * 1000,
        },
      });

      let resolveStaleRefresh!: (res: Response) => void;
      let refreshStarted!: () => void;
      const refreshStartedPromise = new Promise<void>((resolve) => {
        refreshStarted = resolve;
      });
      vi.stubGlobal(
        'fetch',
        vi.fn(() => {
          refreshStarted();
          return new Promise<Response>((resolve) => {
            resolveStaleRefresh = resolve;
          });
        }),
      );

      const staleRefreshPromise = refreshSession();
      await refreshStartedPromise;

      await logout();
      expect(chromeMock.sessionStore.size).toBe(0);

      resolveStaleRefresh(
        jsonResponse({
          access_token: 'hortlayan-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      );

      expect(await staleRefreshPromise).toBeNull();
      expect(chromeMock.sessionStore.size).toBe(0);
    });

    it('yarış: doğrudan yeni giriş sonrası biten eski 401 yenilemesi yeni oturumu silmez', async () => {
      await chromeMock.chrome.storage.session.set({
        hirelign_session: {
          access_token: 'oturum-1-eski',
          expires_at: Date.now() + 60 * 1000,
        },
      });

      let resolveStaleRefresh!: (res: Response) => void;
      let refreshStarted!: () => void;
      const refreshStartedPromise = new Promise<void>((resolve) => {
        refreshStarted = resolve;
      });
      const fetchMock = vi.fn((url: string) => {
        if (url.endsWith('/api/v1/auth/refresh')) {
          refreshStarted();
          return new Promise<Response>((resolve) => {
            resolveStaleRefresh = resolve;
          });
        }
        return Promise.resolve(
          jsonResponse({
            access_token: 'oturum-2-yeni',
            token_type: 'bearer',
            expires_in: 3600,
          }),
        );
      });
      vi.stubGlobal('fetch', fetchMock);

      const staleRefreshPromise = refreshSession();
      await refreshStartedPromise;

      // Çıkış olmadan doğrudan yeni giriş yapılır (epoch artar)
      const loginResult = await login('yeni@ornek.test', 'ornek-sifre-1234');
      expect(loginResult).toEqual({ ok: true });

      // Eski yenileme 401 ile dönse bile yeni oturumu silmemelidir
      resolveStaleRefresh(jsonResponse({ error: 'Unauthorized' }, 401));
      expect(await staleRefreshPromise).toBeNull();

      const stored = chromeMock.sessionStore.get('hirelign_session') as {
        access_token: string;
      };
      expect(stored.access_token).toBe('oturum-2-yeni');
    });
  });
});
