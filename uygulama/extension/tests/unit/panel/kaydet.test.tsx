import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SidepanelApp from '../../../entrypoints/sidepanel/App';
import type { OkumaKaydi } from '../../../src/lib/mesajlar';
import { HATA_MESAJI, KAYIT_METNI, SONUC_METNI, OKUNAN_METIN_EKRANI, GIRIS_METNI } from '../../../src/lib/ui/copy';

// F3-T6: AC-33 (İlanı kaydet), AC-34 (tanım ve karar cümlesi yerinde), AC-73 (panel başlığı),
// K2-05 (çoklu sekme, panel yarısı). Kurgusal veri.

const ORNEK = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, '../../../../contracts/examples/analyze-mine.ok.json'),
    'utf-8',
  ),
) as Record<string, unknown>;

const METIN = [
  'Örnek Teknoloji A.Ş. - Veri Analisti Stajyeri',
  'Aranan Nitelikler:',
  '- Üniversitelerin ilgili bölümlerinden mezun veya son sınıf öğrencisi',
  '- Python ve SQL ile veri analizi ve haftalık raporlama deneyimi',
  '- Power BI veya Tableau ile görselleştirme panelleri oluşturma bilgisi',
  '- İyi düzeyde İngilizce (B2) okuma ve yazma becerisi',
  '- Takım çalışmasına yatkın ve analitik düşünebilen adaylar',
].join('\n');

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

function kurChrome() {
  const depo = new Map<string, unknown>([
    ['hirelign_session', { access_token: 'ornek-token', expires_at: Date.now() + 1_200_000 }],
  ]);
  const dinleyiciler: Array<(m: unknown, s: unknown, r: () => void) => void> = [];
  const port = {
    postMessage: vi.fn(),
    disconnect: vi.fn(),
    onMessage: { addListener: vi.fn(), removeListener: vi.fn() },
  };
  vi.stubGlobal('chrome', {
    runtime: {
      connect: vi.fn(() => port),
      onMessage: {
        addListener: vi.fn((cb: (m: unknown, s: unknown, r: () => void) => void) => {
          dinleyiciler.push(cb);
        }),
        removeListener: vi.fn(),
      },
    },
    storage: {
      session: {
        get: vi.fn(async (k: string) => (depo.has(k) ? { [k]: depo.get(k) } : {})),
        set: vi.fn(async () => undefined),
        remove: vi.fn(async () => undefined),
      },
    },
  });
  return {
    yayinla(kayit: OkumaKaydi) {
      for (const cb of dinleyiciler) cb({ tur: 'yeni_okuma', kayit }, {}, vi.fn());
    },
  };
}

function kayit(o?: {
  sekmeId?: number;
  source?: 'selection' | 'adapter' | 'readability';
  title?: string | null;
  baglanti?: string | null;
}): OkumaKaydi {
  return {
    durum: 'hazir',
    sekmeId: o?.sekmeId ?? 42,
    baglanti: o?.baglanti === undefined ? 'https://ornekilan.com.tr/ilan/1?id=7' : o.baglanti,
    sonuc: {
      source: o?.source ?? 'adapter',
      title: o?.title === undefined ? 'Veri Analisti Stajyeri' : o.title,
      company: 'Örnek Teknoloji A.Ş.',
      text: METIN,
      domain: 'ornekilan.com.tr',
    },
  };
}

function putSayisi(f: ReturnType<typeof vi.fn>): number {
  return f.mock.calls.filter((c) => (c[1] as RequestInit | undefined)?.method === 'PUT').length;
}

async function sonucaGel(k: OkumaKaydi, mock = kurChrome()) {
  render(<SidepanelApp />);
  await act(async () => {
    mock.yayinla(k);
  });
  await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
  return mock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('AC-33 / AC-34: İlanı kaydet', () => {
  it('sonuçta düğme, tanım ve karar cümlesi görünür; tıklama tek PUT, çift tıklama da tek', async () => {
    let bitir: (r: Response) => void = () => undefined;
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) => {
      if (init?.method === 'PUT') return new Promise<Response>((r) => (bitir = r));
      return json(ORNEK);
    });
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());

    expect(screen.getByText('Başvurup başvurmamak senin kararın.')).toBeTruthy();
    expect(document.body.textContent).toContain('İşe alınma şansı değildir.');
    const dugme = screen.getByRole('button', { name: 'İlanı kaydet' });
    fireEvent.click(dugme);
    fireEvent.click(dugme);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Kaydediliyor…' })).toBeTruthy());
    expect((screen.getByRole('button', { name: 'Kaydediliyor…' }) as HTMLButtonElement).disabled).toBe(true);
    expect(putSayisi(fetchMock)).toBe(1);

    const put = fetchMock.mock.calls.find((c) => c[1]?.method === 'PUT');
    expect(put?.[0]).toBe('http://localhost:8000/api/v1/vault/jobs');
    const govde = JSON.parse(String(put?.[1]?.body)) as { url: string; title: string };
    expect(govde.url).toBe('https://ornekilan.com.tr/ilan/1?id=7');
    expect(govde.title).toBe('Veri Analisti Stajyeri');

    await act(async () => {
      bitir(json({ ok: true }));
    });
    await waitFor(() => expect(screen.getByText('Kaydedildi')).toBeTruthy());
    const baglanti = screen.getByRole('link', { name: KAYIT_METNI.listeBaglantisi });
    expect(baglanti.getAttribute('href')).toBe('http://localhost:8000/panel/#kayitli');
    expect(baglanti.getAttribute('target')).toBe('_blank');
    expect(
      screen.getByText('Skor, kaydettiğin anki analizle saklanır. İlanın gereksinimleri saklanır, tam metni saklanmaz.'),
    ).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'İlanı kaydet' })).toBeNull();
    expect(screen.getByText('Başvurup başvurmamak senin kararın.')).toBeTruthy();
    expect(putSayisi(fetchMock)).toBe(1);
  });

  it('hatada mesaj görünür ve düğme yeniden etkin olur', async () => {
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === 'PUT' ? json({ code: 'vault_not_configured' }, 503) : json(ORNEK),
    );
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByText(KAYIT_METNI.kasaKapali)).toBeTruthy());
    const dugme = screen.getByRole('button', { name: 'İlanı kaydet' }) as HTMLButtonElement;
    expect(dugme.disabled).toBe(false);
  });

  it('bağlantı yoksa düğme pasif, mesaj görünür, PUT atılmaz', async () => {
    const fetchMock = vi.fn(async () => json(ORNEK));
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit({ baglanti: null }));
    const dugme = screen.getByRole('button', { name: 'İlanı kaydet' }) as HTMLButtonElement;
    expect(dugme.disabled).toBe(true);
    expect(screen.getByText('Bu sayfa kaydedilemiyor: bağlantısı güvenli değil.')).toBeTruthy();
    fireEvent.click(dugme);
    expect(putSayisi(fetchMock)).toBe(0);
  });

  it('yeni analiz kayıt durumunu Hazır\'a döndürür', async () => {
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === 'PUT' ? json({ ok: true }) : json(ORNEK),
    );
    vi.stubGlobal('fetch', fetchMock);
    const mock = await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByText('Kaydedildi')).toBeTruthy());
    await act(async () => {
      mock.yayinla(kayit());
    });
    await waitFor(() => expect(screen.getByRole('button', { name: 'İlanı kaydet' })).toBeTruthy());
    expect(screen.queryByText('Kaydedildi')).toBeNull();
  });

  it('ağ hatasında kayıt hata mesajı gösterir (istisna yok)', async () => {
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) => {
      if (init?.method === 'PUT') throw new TypeError('Failed to fetch');
      return json(ORNEK);
    });
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByText(HATA_MESAJI.network_error)).toBeTruthy());
  });
});

describe('§4.3: oturum bitince giriş ekranı', () => {
  it('kayıtta 401 + yenileme reddi: panel giriş ekranına geçer, oturum mesajı görünür', async () => {
    const fetchMock = vi.fn(async (u: string, init?: RequestInit) => {
      if (init?.method === 'PUT' || String(u).includes('/auth/refresh')) {
        return json({ code: 'not_authenticated' }, 401);
      }
      return json(ORNEK);
    });
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: GIRIS_METNI.baslik })).toBeTruthy());
    expect(screen.getByText(HATA_MESAJI.session_expired)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'İlanı kaydet' })).toBeNull();
  });
});

describe('AC-33: Kaydedildi durumu okunan metin ekranından dönüşte korunur', () => {
  it('"Okunan metni gör" → "Sonuca dön" sonrası Kaydedildi görünür, ikinci PUT gitmez', async () => {
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === 'PUT' ? json({ ok: true }) : json(ORNEK),
    );
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByText('Kaydedildi')).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: SONUC_METNI.okunanMetniGor }));
    fireEvent.click(await screen.findByRole('button', { name: OKUNAN_METIN_EKRANI.geriDon }));
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
    expect(screen.getByText('Kaydedildi')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'İlanı kaydet' })).toBeNull();
    expect(putSayisi(fetchMock)).toBe(1);
  });

  it('kayıt sürerken metne gidip dönmek ikinci PUT göndermez; biten kayıt Kaydedildi gösterir', async () => {
    let bitir: (r: Response) => void = () => undefined;
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) => {
      if (init?.method === 'PUT') return new Promise<Response>((r) => (bitir = r));
      return json(ORNEK);
    });
    vi.stubGlobal('fetch', fetchMock);
    await sonucaGel(kayit());
    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Kaydediliyor…' })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: SONUC_METNI.okunanMetniGor }));
    fireEvent.click(await screen.findByRole('button', { name: OKUNAN_METIN_EKRANI.geriDon }));
    const dugme = await screen.findByRole('button', { name: 'Kaydediliyor…' });
    fireEvent.click(dugme);
    expect(putSayisi(fetchMock)).toBe(1);
    await act(async () => {
      bitir(json({ ok: true }));
    });
    await waitFor(() => expect(screen.getByText('Kaydedildi')).toBeTruthy());
    expect(putSayisi(fetchMock)).toBe(1);
  });
});

describe('AC-73: panel başlığı', () => {
  it('başlıksız seçim okumasında motorun başlığı, readability başlığı kullanılmaz', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(ORNEK)));
    await sonucaGel(kayit({ source: 'readability', title: 'Kariyer Sitesi | Binlerce ilan' }));
    expect(screen.queryByText('Kariyer Sitesi | Binlerce ilan')).toBeNull();
    expect(screen.queryByRole('heading', { name: 'İlan' })).toBeNull();
  });

  it('S7: başlıksız okuma ve motor başlığı yoksa "Başlık okunamadı"', async () => {
    const yanit = { ...ORNEK, job: { title: null } };
    vi.stubGlobal('fetch', vi.fn(async () => json(yanit)));
    await sonucaGel(kayit({ source: 'selection', title: null }));
    expect(screen.getByRole('heading', { name: 'Başlık okunamadı' })).toBeTruthy();
  });
});

describe('K2-05: çoklu sekme (panel yarısı)', () => {
  it('başka sekmenin yeni_okuma\'sı yok sayılır; Kaydet kendi okumasının bağlantısını kullanır', async () => {
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === 'PUT' ? json({ ok: true }) : json(ORNEK),
    );
    vi.stubGlobal('fetch', fetchMock);
    const mock = await sonucaGel(kayit({ sekmeId: 42 }));
    const analizSayisi = fetchMock.mock.calls.length;

    await act(async () => {
      mock.yayinla(kayit({ sekmeId: 99, baglanti: 'https://baska.example/ilan/9' }));
    });
    expect(fetchMock.mock.calls.length).toBe(analizSayisi);
    expect(screen.getByText('%45')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'İlanı kaydet' }));
    await waitFor(() => expect(screen.getByText('Kaydedildi')).toBeTruthy());
    const put = fetchMock.mock.calls.find((c) => c[1]?.method === 'PUT');
    expect((JSON.parse(String(put?.[1]?.body)) as { url: string }).url).toBe(
      'https://ornekilan.com.tr/ilan/1?id=7',
    );
  });
});
