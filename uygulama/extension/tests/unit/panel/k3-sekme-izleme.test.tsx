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

function kur(tabsQuery: (cb: (tabs: Array<{ id?: number; url?: string; windowId?: number }>) => void) => void) {
  let sekmeDegisti: (b: { tabId: number; windowId?: number }) => void = () => undefined;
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
    tabs: {
      query: vi.fn((_q: unknown, cb: Parameters<typeof tabsQuery>[0]) => tabsQuery(cb)),
      get: vi.fn((id: number, cb: (t: { url?: string }) => void) =>
        cb({ url: id === 7 ? 'chrome-extension://eklenti-kimligi/sidepanel.html' : `https://ornekilan.com.tr/ilan/${id}` }),
      ),
      onActivated: {
        addListener: vi.fn((f: typeof sekmeDegisti) => {
          sekmeDegisti = f;
        }),
        removeListener: vi.fn(),
      },
    },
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
    etkinlestir: (tabId: number, windowId?: number) => sekmeDegisti({ tabId, windowId }),
    gonderilen: () => port.postMessage.mock.calls.map((c) => c[0] as { tur: string; sekmeId: number }),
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


describe('K3-17: etkin sekme değişince panel o sekmeyi izler', () => {
  it('sekme değişince eski analiz bitti sayılır, yeni sekmenin okuması gösterilir', async () => {
    const m = kur((cb) => cb([{ id: 42, url: 'https://ornekilan.com.tr/ilan/42', windowId: 1 }]));
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(ORNEK)));
    vi.stubGlobal('fetch', fetchMock);
    render(<SidepanelApp />);
    await act(async () => undefined);
    await act(async () => {
      m.portaYanit(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());

    await act(async () => {
      m.etkinlestir(99, 1);
    });
    expect(screen.queryByText('%45')).toBeNull();
    expect(m.gonderilen()).toContainEqual({ tur: 'analiz_bitti', sekmeId: 42 });
    expect(m.sorgulananSekmeler()).toContain(99);

    // Yeni sekmenin okuması artık yok sayılmaz; eski sekmeninki yok sayılır.
    const once = fetchMock.mock.calls.length;
    await act(async () => {
      m.yayinla(kayit(42));
    });
    expect(fetchMock.mock.calls.length).toBe(once);
    await act(async () => {
      m.yayinla(kayit(99));
    });
    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(once + 1));
  });

  it('başka pencerede etkinleşen sekme bu paneli etkilemez', async () => {
    const m = kur((cb) => cb([{ id: 42, url: 'https://ornekilan.com.tr/ilan/42', windowId: 1 }]));
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(ORNEK))));
    render(<SidepanelApp />);
    await act(async () => undefined);
    await act(async () => {
      m.portaYanit(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
    await act(async () => {
      m.etkinlestir(99, 2);
    });
    expect(screen.getByText('%45')).toBeTruthy();
    expect(m.sorgulananSekmeler()).not.toContain(99);
  });

  it('eklentinin kendi sayfası etkinleşirse bağlı sekme değişmez', async () => {
    const m = kur((cb) => cb([{ id: 42, url: 'https://ornekilan.com.tr/ilan/42', windowId: 1 }]));
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(ORNEK))));
    render(<SidepanelApp />);
    await act(async () => undefined);
    await act(async () => {
      m.portaYanit(kayit(42));
    });
    await waitFor(() => expect(screen.getByText('%45')).toBeTruthy());
    await act(async () => {
      m.etkinlestir(7, 1);
    });
    expect(screen.getByText('%45')).toBeTruthy();
    expect(m.sorgulananSekmeler()).not.toContain(7);
  });
});
