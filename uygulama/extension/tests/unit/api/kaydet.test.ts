import fs from 'node:fs';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { kaydetIlan } from '../../../src/lib/api/kaydet';
import { HATA_MESAJI } from '../../../src/lib/ui/copy';

// F3 (kırmızı iskelet): F3-AC-30 (F3-SPEC §4.3). Kurgusal veri: "Örnek Veri A.Ş.".
const GOVDE = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, '../../../../contracts/examples/saved-job-write.ok.json'),
    'utf-8',
  ),
);
const KASA_KAPALI = 'Kaydetme şu an yapılamıyor. Biraz sonra tekrar dene.';
const KAYDEDILEMEDI = 'İlan kaydedilemedi. Tekrar dene.';

function oturumChrome(token = 'test-token') {
  const store = new Map<string, unknown>([
    ['hirelign_session', { access_token: token, expires_at: Date.now() + 15 * 60 * 1000 }],
  ]);
  return {
    storage: {
      session: {
        get: vi.fn(async (key: string) => (store.has(key) ? { [key]: store.get(key) } : {})),
        set: vi.fn(async (items: Record<string, unknown>) => {
          for (const [k, v] of Object.entries(items)) store.set(k, v);
        }),
        remove: vi.fn(async (key: string) => {
          store.delete(key);
        }),
      },
    },
  };
}

function jsonYanit(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('kaydetIlan', () => {
  beforeEach(() => {
    vi.stubGlobal('chrome', oturumChrome());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('PUT /api/v1/vault/jobs, Bearer ve JSON gövdeyle gönderir', async () => {
    const fetchMock = vi.fn(async () => jsonYanit({ jobs: [], counts: {} }));
    vi.stubGlobal('fetch', fetchMock);

    const sonuc = await kaydetIlan(GOVDE);

    expect(sonuc).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('http://localhost:8000/api/v1/vault/jobs');
    expect(init.method).toBe('PUT');
    const basliklar = new Headers(init.headers);
    expect(basliklar.get('Authorization')).toBe('Bearer test-token');
    expect(basliklar.get('Content-Type')).toBe('application/json');
    expect(JSON.parse(String(init.body))).toEqual(GOVDE);
  });

  it('401 yanıtında bir kez yeniler ve isteği bir kez tekrarlar', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401))
      .mockResolvedValueOnce(
        jsonYanit({ access_token: 'yeni-token', token_type: 'bearer', expires_in: 3600 }),
      )
      .mockResolvedValueOnce(jsonYanit({ jobs: [], counts: {} }));
    vi.stubGlobal('fetch', fetchMock);

    expect(await kaydetIlan(GOVDE)).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const [, tekrar] = fetchMock.mock.calls[2] as unknown as [string, RequestInit];
    expect(new Headers(tekrar.headers).get('Authorization')).toBe('Bearer yeni-token');
  });

  it.each([
    [403, 'consent_required', HATA_MESAJI.consent_required],
    [503, 'vault_not_configured', KASA_KAPALI],
    [422, 'request_validation_error', KAYDEDILEMEDI],
    [500, 'beklenmeyen_bir_kod', KAYDEDILEMEDI],
  ])('%i %s hatası Türkçe mesaja döner', async (durum, kod, mesaj) => {
    vi.stubGlobal('fetch', vi.fn(async () => jsonYanit({ code: kod }, durum)));
    const sonuc = await kaydetIlan(GOVDE);
    expect(sonuc.ok).toBe(false);
    expect(sonuc).toMatchObject({ ok: false, message: mesaj });
  });

  it('ağ hatasında istisna fırlatmaz, bağlantı mesajı döner', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );
    const sonuc = await kaydetIlan(GOVDE);
    expect(sonuc).toMatchObject({ ok: false, message: HATA_MESAJI.network_error });
  });

  it('15 saniyede yanıt gelmezse bağlantı mesajı döner', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init.signal?.addEventListener('abort', () =>
              reject(new DOMException('The operation was aborted.', 'AbortError')),
            );
          }),
      ),
    );
    const bekleyen = kaydetIlan(GOVDE);
    await vi.advanceTimersByTimeAsync(15_001);
    expect(await bekleyen).toMatchObject({ ok: false, message: HATA_MESAJI.network_error });
  });

  it('yenileme ağ hatasıyla biterse bağlantı mesajı döner, istek tekrarlanmaz', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401))
      .mockRejectedValueOnce(new TypeError('Failed to fetch'));
    vi.stubGlobal('fetch', fetchMock);
    const sonuc = await kaydetIlan(GOVDE);
    expect(sonuc).toMatchObject({ ok: false, message: HATA_MESAJI.network_error });
    expect(sonuc).not.toHaveProperty('requiresLogin', true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('yenileme 401 ile reddedilirse oturum bitti (giriş gerekir) döner', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401))
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401));
    vi.stubGlobal('fetch', fetchMock);
    const sonuc = await kaydetIlan(GOVDE);
    expect(sonuc).toMatchObject({ ok: false, requiresLogin: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('yenilemeden sonra da 401 gelirse oturum kapatılır, giriş gerekir ve tek yenileme yapılır', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401))
      .mockResolvedValueOnce(
        jsonYanit({ access_token: 'yeni-token', token_type: 'bearer', expires_in: 3600 }),
      )
      .mockResolvedValueOnce(jsonYanit({ code: 'not_authenticated' }, 401));
    vi.stubGlobal('fetch', fetchMock);
    const sonuc = await kaydetIlan(GOVDE);
    expect(sonuc).toMatchObject({
      ok: false,
      code: 'session_expired',
      requiresLogin: true,
      message: HATA_MESAJI.session_expired,
    });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
