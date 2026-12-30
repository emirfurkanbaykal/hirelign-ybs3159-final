import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SidepanelApp from '../../../entrypoints/sidepanel/App';
import type { OkumaKaydi } from '../../../src/lib/mesajlar';

// F3-T6 (Gemini bulgu 3): bağlı sekme tespiti ve port yanıtında sekme denetimi. Kurgusal veri.
const ORNEK = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, '../../../../contracts/examples/analyze-mine.ok.json'),
    'utf-8',
  ),
) as Record<string, unknown>;

const METIN = [
  'Örnek Teknoloji A.Ş. - Veri Analisti Stajyeri',
  'Aranan Nitelikler:',
  '- Python ve SQL ile veri analizi ve haftalık raporlama deneyimi',
  '- Power BI veya Tableau ile görselleştirme panelleri oluşturma bilgisi',
  '- İyi düzeyde İngilizce (B2) okuma ve yazma becerisi',
  '- Takım çalışmasına yatkın ve analitik düşünebilen adaylar, ekip içinde düzenli iletişim',
  '- Üniversitelerin ilgili bölümlerinden mezun veya son sınıf öğrencisi',
].join('\n');

function kayit(sekmeId: number): OkumaKaydi {
  return {
    durum: 'hazir',
    sekmeId,
    baglanti: `https://ornekilan.com.tr/ilan/${sekmeId}`,
    sonuc: {
      source: 'adapter',
      title: 'Veri Analisti Stajyeri',
      company: 'Örnek Teknoloji A.Ş.',
      text: METIN,
      domain: 'ornekilan.com.tr',
    },
  };
}

function kur(tabsQuery: (cb: (tabs: Array<{ id?: number; url?: string }>) => void) => void) {
  let portDinleyici: (m: unknown) => void = () => undefined;
  const dinleyiciler: Array<(m: unknown, s: unknown, r: () => void) => void> = [];
  const port = {
    postMessage: vi.fn(),
    disconnect: vi.fn(),
    onMessage: {
      addListener: vi.fn((f: (m: unknown) => void) => {
        portDinleyici = f;
      }),
      removeListener: vi.fn(),
    },
  };
  vi.stubGlobal('chrome', {
    runtime: {
      id: 'eklenti-kimligi',
      connect: vi.fn(() => port),
      onMessage: {
        addListener: vi.fn((cb: (m: unknown, s: unknown, r: () => void) => void) => {
          dinleyiciler.push(cb);
        }),
        removeListener: vi.fn(),
      },
    },
    tabs: { query: vi.fn((_q: unknown, cb: Parameters<typeof tabsQuery>[0]) => tabsQuery(cb)) },
    storage: {
      session: {
        get: vi.fn(async () => ({
          hirelign_session: { access_token: 'ornek-token', expires_at: Date.now() + 1_200_000 },
        })),
        set: vi.fn(async () => undefined),
        remove: vi.fn(async () => undefined),
      },
    },
  });
  return {
    port,
    yayinla(k: OkumaKaydi) {
      for (const cb of dinleyiciler) cb({ tur: 'yeni_okuma', kayit: k }, {}, vi.fn());
    },
    portaYanit(k: OkumaKaydi) {
      portDinleyici({ ok: true, kayit: k });
    },
    sorgulananSekmeler: () =>
      port.postMessage.mock.calls
        .map((c) => c[0] as { tur: string; sekmeId: number })
        .filter((m) => m.tur === 'okuma_sonucunu_al')
        .map((m) => m.sekmeId),
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('bağlı sekme tespiti', () => {
  it('etkin sekme eklentinin kendi sayfasıysa ona bağlanılmaz, okuma sorgusu gitmez', async () => {
    const m = kur((cb) => cb([{ id: 5, url: 'chrome-extension://eklenti-kimligi/sidepanel.html' }]));
    render(<SidepanelApp />);
    await act(async () => undefined);
    expect(m.sorgulananSekmeler()).toEqual([]);
    // Bağlanmadığı için ilk yeni_okuma'nın sekmesine bağlanır.
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(ORNEK))));
    await act(async () => {
      m.yayinla(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
  });

  it('tabs.query gecikirse ve panel başka sekmeye bağlanmışsa eski etkin sekme sorgulanmaz', async () => {
    let gec: () => void = () => undefined;
    const m = kur((cb) => {
      gec = () => cb([{ id: 99, url: 'https://baska.example/ilan' }]);
    });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(ORNEK))));
    render(<SidepanelApp />);
    await act(async () => {
      m.yayinla(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
    await act(async () => {
      gec();
    });
    expect(m.sorgulananSekmeler()).not.toContain(99);
  });
});

describe('port yanıtında sekme denetimi', () => {
  it('bağlı olmayan sekmenin kaydı port yanıtıyla gelirse yok sayılır', async () => {
    const m = kur((cb) => cb([{ id: 42, url: 'https://ornekilan.com.tr/ilan/42' }]));
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(ORNEK)));
    vi.stubGlobal('fetch', fetchMock);
    render(<SidepanelApp />);
    await act(async () => undefined);
    await act(async () => {
      m.portaYanit(kayit(99));
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.queryByText('%45')).toBeNull();
    await act(async () => {
      m.portaYanit(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
  });
});
