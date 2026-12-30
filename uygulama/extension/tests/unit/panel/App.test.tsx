import fs from 'node:fs';
import path from 'node:path';
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ErrorView } from '../../../components/ErrorView';
import { LoginForm } from '../../../components/LoginForm';
import { LossTable } from '../../../components/LossTable';
import { ScoreRing } from '../../../components/ScoreRing';
import {
  arkaPlanDurumuOlustur,
  panelBaglantisiniIsle,
  simgeTiklandi,
} from '../../../entrypoints/background';
import SidepanelApp from '../../../entrypoints/sidepanel/App';
import { getWebUrl } from '../../../src/lib/auth/session';
import type { OkumaKaydi } from '../../../src/lib/mesajlar';
import {
  DESTEKLENMEYEN_SAYFA_MESAJI,
  HATA_MESAJI,
  KALITE_KAPISI_MESAJI,
  OKUNAN_METIN_EKRANI,
  PANEL_METNI,
} from '../../../src/lib/ui/copy';
import { SKOR_NOTU } from '../../../src/lib/uyari';

const EXAMPLE_PATH = path.resolve(
  __dirname,
  '../../../../contracts/examples/analyze-mine.ok.json',
);
const EXAMPLE_RESPONSE = JSON.parse(
  fs.readFileSync(EXAMPLE_PATH, 'utf-8'),
) as Record<string, unknown>;

const GECERLI_ILAN_METNI = [
  'Örnek Teknoloji A.Ş. - Veri Analisti Stajyeri',
  'Aranan Nitelikler:',
  '- Üniversitelerin ilgili bölümlerinden mezun veya son sınıf öğrencisi',
  '- Python ve SQL ile veri analizi ve haftalık raporlama deneyimi',
  '- Power BI veya Tableau ile görselleştirme panelleri oluşturma bilgisi',
  '- İyi düzeyde İngilizce (B2) okuma ve yazma becerisi',
  '- Takım çalışmasına yatkın ve analitik düşünebilen adaylar',
].join('\n');

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createPanelChromeMock(options?: {
  hasToken?: boolean;
  portReplyKayit?: OkumaKaydi | null;
  clonePortReply?: boolean;
}) {
  const sessionStore = new Map<string, unknown>();
  if (options?.hasToken !== false) {
    sessionStore.set('hirelign_session', {
      access_token: 'ornek-token-can-yalin',
      expires_at: Date.now() + 20 * 60 * 1000,
    });
  }

  const localSet = vi.fn(async () => undefined);
  const localGet = vi.fn(async () => ({}));
  const portListeners: Array<(msg: unknown) => void> = [];
  const disconnectListeners: Array<() => void> = [];
  const bgPortListeners: Array<(msg: unknown) => void> = [];
  const bgDisconnectListeners: Array<() => void> = [];
  const runtimeListeners: Array<
    (msg: unknown, sender: unknown, sendResponse: (res?: unknown) => void) => void
  > = [];
  let sonOkunanKayit: OkumaKaydi | null = null;

  const port = {
    name: 'hirelign-panel',
    sender: { id: 'ornek-eklenti-id' } as chrome.runtime.MessageSender,
    postMessage: vi.fn((msg: unknown) => {
      const serialized = JSON.parse(JSON.stringify(msg)) as unknown;
      for (const listener of [...bgPortListeners]) {
        listener(serialized);
      }

      if (
        typeof msg === 'object' &&
        msg !== null &&
        (msg as { tur?: unknown }).tur === 'okuma_sonucunu_al'
      ) {
        const hamKayit =
          options?.portReplyKayit ??
          (options?.clonePortReply ? sonOkunanKayit : null);
        if (hamKayit) {
          const kayit = options?.clonePortReply
            ? (JSON.parse(JSON.stringify(hamKayit)) as OkumaKaydi)
            : hamKayit;
          const reply = { ok: true, kayit };
          for (const listener of [...portListeners]) {
            listener(reply);
          }
        }
      }
    }),
    disconnect: vi.fn(() => {
      for (const listener of [...disconnectListeners]) {
        listener();
      }
      for (const listener of [...bgDisconnectListeners]) {
        listener();
      }
    }),
    onMessage: {
      addListener: vi.fn((cb: (msg: unknown) => void) => {
        portListeners.push(cb);
      }),
      removeListener: vi.fn((cb: (msg: unknown) => void) => {
        const idx = portListeners.indexOf(cb);
        if (idx >= 0) portListeners.splice(idx, 1);
      }),
    },
    onDisconnect: {
      addListener: vi.fn((cb: () => void) => {
        disconnectListeners.push(cb);
      }),
      removeListener: vi.fn((cb: () => void) => {
        const idx = disconnectListeners.indexOf(cb);
        if (idx >= 0) disconnectListeners.splice(idx, 1);
      }),
    },
  };

  const bgPort = {
    name: 'hirelign-panel',
    sender: { id: 'ornek-eklenti-id' } as chrome.runtime.MessageSender,
    postMessage: vi.fn((msg: unknown) => {
      const serialized = JSON.parse(JSON.stringify(msg)) as unknown;
      for (const listener of [...portListeners]) {
        listener(serialized);
      }
    }),
    disconnect: vi.fn(() => {
      for (const listener of [...bgDisconnectListeners]) {
        listener();
      }
    }),
    onMessage: {
      addListener: vi.fn((cb: (msg: unknown) => void) => {
        bgPortListeners.push(cb);
      }),
      removeListener: vi.fn((cb: (msg: unknown) => void) => {
        const idx = bgPortListeners.indexOf(cb);
        if (idx >= 0) bgPortListeners.splice(idx, 1);
      }),
    },
    onDisconnect: {
      addListener: vi.fn((cb: () => void) => {
        bgDisconnectListeners.push(cb);
      }),
      removeListener: vi.fn((cb: () => void) => {
        const idx = bgDisconnectListeners.indexOf(cb);
        if (idx >= 0) bgDisconnectListeners.splice(idx, 1);
      }),
    },
  };

  const chromeMock = {
    runtime: {
      connect: vi.fn(() => port),
      sendMessage: vi.fn(async () => undefined),
      onMessage: {
        addListener: vi.fn(
          (
            cb: (
              msg: unknown,
              sender: unknown,
              sendResponse: (res?: unknown) => void,
            ) => void,
          ) => {
            runtimeListeners.push(cb);
          },
        ),
        removeListener: vi.fn(),
      },
    },
    storage: {
      session: {
        get: vi.fn(async (key: string) =>
          sessionStore.has(key) ? { [key]: sessionStore.get(key) } : {},
        ),
        set: vi.fn(async (items: Record<string, unknown>) => {
          for (const [k, v] of Object.entries(items)) {
            sessionStore.set(k, v);
          }
        }),
        remove: vi.fn(async (key: string) => {
          sessionStore.delete(key);
        }),
      },
      local: {
        get: localGet,
        set: localSet,
      },
    },
  };

  return {
    chromeMock,
    port,
    bgPort,
    sessionStore,
    localSet,
    emitYeniOkuma(kayit: OkumaKaydi) {
      sonOkunanKayit = kayit;
      for (const cb of runtimeListeners) {
        cb({ tur: 'yeni_okuma', kayit }, {}, vi.fn());
      }
    },
  };
}

function makeKayit(overrides?: {
  sekmeId?: number;
  source?: 'selection' | 'adapter' | 'readability';
  title?: string | null;
  company?: string | null;
  text?: string;
  domain?: string;
}): OkumaKaydi {
  return {
    durum: 'hazir',
    sekmeId: overrides?.sekmeId ?? 42,
    sonuc: {
      source: overrides?.source ?? 'adapter',
      title: overrides?.title === undefined ? 'Veri Analisti Stajyeri' : overrides.title,
      company:
        overrides?.company === undefined ? 'Örnek Teknoloji A.Ş.' : overrides.company,
      text: overrides?.text ?? GECERLI_ILAN_METNI,
      domain: overrides?.domain ?? 'ornekilan.com.tr',
    },
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe('Yan panel App akışı ve kabul ölçütleri', () => {
  it('chrome API olmadan boş durumda SKOR_NOTU tek kez gösterilir', () => {
    render(<SidepanelApp />);
    expect(screen.getByRole('heading', { name: 'Hirelign' })).toBeTruthy();
    expect(screen.getAllByText(SKOR_NOTU)).toHaveLength(1);
  });

  it('AC-33, AC-34, AC-35, AC-37, AC-39, AC-41: analiz akışı, etiketler, sıra, metin ekranı ve depolama sınırı', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);
    const fetchMock = vi.fn(async () => jsonResponse(EXAMPLE_RESPONSE, 200));
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(<SidepanelApp />);
    expect(mock.chromeMock.runtime.connect).toHaveBeenCalledWith({
      name: 'hirelign-panel',
    });

    await act(async () => {
      mock.emitYeniOkuma(makeKayit());
    });

    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });

    expect(mock.port.postMessage).toHaveBeenCalledWith({
      tur: 'okuma_sonucunu_al',
      sekmeId: 42,
    });
    expect(mock.port.postMessage).toHaveBeenCalledWith({
      tur: 'analiz_bitti',
      sekmeId: 42,
    });

    // AC-33 & AC-39: skor ve tanım cümlesi aynı ekranda
    const tanimCumlesi =
      "Uyum skoru, ilandaki zorunlu ve tercih edilen kriterlerin CV'nde ne kadar kanıtlandığına göre hesaplanır. İşe alınma şansı değildir.";
    expect(screen.getByText(tanimCumlesi)).toBeTruthy();
    expect(container.textContent).toContain('%45');
    expect(container.textContent).toContain('İşe alınma şansı değildir.');
    expect(container.textContent).not.toContain('kanıtlanan oranı');

    // Adaptör başlığı ve şirketi
    expect(screen.getByRole('heading', { name: 'Veri Analisti Stajyeri' })).toBeTruthy();
    expect(screen.getByText('Örnek Teknoloji A.Ş.')).toBeTruthy();

    // AC-35: API sırası korunur, −loss, Zorunlu/Tercih, kayıp notu, karar cümlesi, İlanı kaydet yok
    const lossRows = Array.from(container.querySelectorAll('[data-loss-row]'));
    expect(lossRows.map((r) => r.textContent)).toEqual([
      expect.stringContaining('Power BI'),
      expect.stringContaining('İngilizce (B2)'),
      expect.stringContaining('Tableau'),
    ]);
    expect(lossRows[0].textContent).toContain('−37');
    expect(lossRows[0].textContent).toContain('Zorunlu');
    expect(lossRows[1].textContent).toContain('−10');
    expect(lossRows[1].textContent).toContain('Tercih');
    expect(lossRows[2].textContent).toContain('−8');
    expect(lossRows[2].textContent).toContain('Tercih');

    // AC-41: level_unknown asla near_miss olmaz
    expect(lossRows[1].textContent).toContain('Dil var, seviye yazmıyor');
    expect(lossRows[1].textContent).not.toContain('Benzer beceri var');

    // AC-34: dört etiket görünür (Karşıladığın kriterler açılınca Kanıt var dahil), Belirsiz yok
    fireEvent.click(
      screen.getByRole('button', { name: /Karşıladığın kriterler \(2\)/ }),
    );
    expect(screen.getAllByText('Kanıt var').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Kanıt yok')).toBeTruthy();
    expect(screen.getByText('Dil var, seviye yazmıyor')).toBeTruthy();
    expect(
      screen.getByText('Benzer beceri var · en yakın: Power Query'),
    ).toBeTruthy();
    expect(container.textContent).not.toContain('Belirsiz');

    expect(
      screen.getByText(
        'Her kayıp tek başına hesaplanır: yalnızca o kriter karşılansaydı skorun ne kadar artacağını gösterir. Kayıpların toplamı aradaki farka eşit olmayabilir. Çok sayıda zorunlu kriter eksikse her birinin payı küçük görünür; bu, önemsiz oldukları anlamına gelmez.',
      ),
    ).toBeTruthy();
    expect(
      screen.getByText('Eksik bir kriteri CV\'ne yazmayı değil, kazanmayı öneririz.'),
    ).toBeTruthy();
    expect(
      screen.getByText('Başvurup başvurmamak senin kararın.'),
    ).toBeTruthy();
    expect(screen.getByRole('button', { name: 'İlanı kaydet' })).toBeTruthy();

    // Sonuç ekranı yapısal anlık görüntüsü
    expect({
      appHeading: screen.getByRole('heading', { name: 'Hirelign' }).textContent,
      jobHeading: screen.getByRole('heading', { name: 'Veri Analisti Stajyeri' })
        .textContent,
      company: screen.getByText('Örnek Teknoloji A.Ş.').textContent,
      score: screen.getByText('%45').textContent,
      definition: screen.getByText(tanimCumlesi).textContent,
      lossCount: lossRows.length,
      decision: screen.getByText('Başvurup başvurmamak senin kararın.').textContent,
    }).toEqual({
      appHeading: 'Hirelign',
      jobHeading: 'Veri Analisti Stajyeri',
      company: 'Örnek Teknoloji A.Ş.',
      score: '%45',
      definition: tanimCumlesi,
      lossCount: 3,
      decision: 'Başvurup başvurmamak senin kararın.',
    });

    // AC-37: Okunan metni gör ekranı ve storage kontrolü
    fireEvent.click(screen.getByRole('button', { name: 'Okunan metni gör' }));
    expect(screen.getByText('Site okuyucusu')).toBeTruthy();
    expect(
      screen.getByText((_content, node) => node?.textContent === GECERLI_ILAN_METNI),
    ).toBeTruthy();

    expect(mock.localSet).not.toHaveBeenCalled();
    expect(Array.from(mock.sessionStore.keys())).toEqual(['hirelign_session']);
    expect(JSON.stringify(Array.from(mock.sessionStore.values()))).not.toContain(
      'Power BI',
    );
  });

  it('AC-40: tüm kriterler karşılanmış, 3 yıl vs 0,5 yıl vakasında Deneyim süresi görünür; tam deneyimde görünmez', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);

    const deneyimEksikYaniti = {
      ...EXAMPLE_RESPONSE,
      score: 88,
      band: 'green',
      requirements: [
        {
          requirement: 'Python',
          kind: 'mandatory',
          type: 'skill',
          status: 'matched',
          closest: null,
          similarity: 1,
          evidence: 'Python ile veri boru hattı kurdum.',
          loss: 0,
        },
      ],
      experience: {
        required_years: 3,
        found_years: 0.5,
        verified: true,
        multiplier: 0.88,
        loss: 12,
      },
    };

    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse(deneyimEksikYaniti, 200)),
    );

    const { container } = render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit());
    });

    await waitFor(() => {
      expect(screen.getByText('%88')).toBeTruthy();
    });

    const rows = Array.from(container.querySelectorAll('[data-loss-row]'));
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain('Deneyim süresi');
    expect(rows[0].textContent).toContain('−12');
    expect(rows[0].textContent).toContain(
      "İlan 3 yıl deneyim istiyor, CV'nde 0,5 yıl bulundu.",
    );

    // Tam deneyim vakası: experience.loss = 0
    cleanup();
    const mockTam = createPanelChromeMock();
    vi.stubGlobal('chrome', mockTam.chromeMock);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            ...deneyimEksikYaniti,
            score: 100,
            experience: {
              required_years: 3,
              found_years: 3,
              verified: true,
              multiplier: 1,
              loss: 0,
            },
          },
          200,
        ),
      ),
    );

    const tamRender = render(<SidepanelApp />);
    await act(async () => {
      mockTam.emitYeniOkuma(makeKayit());
    });

    await waitFor(() => {
      expect(screen.getByText('%100')).toBeTruthy();
    });

    expect(
      tamRender.container.querySelectorAll('[data-loss-row]'),
    ).toHaveLength(0);
    expect(tamRender.container.textContent).not.toContain('Deneyim süresi');
  });

  it('F4-AC-33: yanıttaki fazla sayıları panelde "ve N koşul daha" / "ve N ifade daha" olarak görünür', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            ...EXAMPLE_RESPONSE,
            unscored_requirements: ['Örnek koşul 1', 'Örnek koşul 2'],
            not_counted: ['Psikoloji', 'Excel'],
            unscored_more_count: 5,
            not_counted_more_count: 2,
          },
          200,
        ),
      ),
    );

    const { container } = render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit());
    });
    await waitFor(() => {
      expect(container.querySelector('.kosul-listesi')).toBeTruthy();
    });

    const maddeler = Array.from(
      container.querySelectorAll('.kosul-listesi li'),
    ).map((li) => li.textContent);
    expect(maddeler).toEqual(['Örnek koşul 1', 'Örnek koşul 2', 've 5 koşul daha']);
    expect(container.querySelector('.kosul-sayilmayanlar')?.textContent).toContain(
      'Psikoloji, Excel ve 2 ifade daha',
    );
  });

  it('kalite kapısı reddinde KALITE_KAPISI_MESAJI gösterilir ve fetch çağrılmaz', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ text: 'Çok kısa metin' }));
    });

    await waitFor(() => {
      expect(screen.getByText(KALITE_KAPISI_MESAJI.too_short)).toBeTruthy();
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('analiz sürerken yeni okuma ikinci fetch başlatmaz', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);

    let resolveFetch!: (res: Response) => void;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        }),
    );
    vi.stubGlobal('fetch', fetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ sekmeId: 10 }));
    });

    await waitFor(() => {
      expect(screen.getByText('Uyum hesaplanıyor…')).toBeTruthy();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ sekmeId: 11 }));
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveFetch(jsonResponse(EXAMPLE_RESPONSE, 200));
    });

    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });
    expect(mock.port.postMessage).toHaveBeenCalledWith({
      tur: 'analiz_bitti',
      sekmeId: 10,
    });
  });

  it('AC-22: zod hatası, HTTP 500 ve ağ hatası panelde Türkçe mesaja dönüşür ve analiz_bitti gönderir', async () => {
    const cases: Array<{
      name: string;
      fetchImpl: () => Promise<Response>;
      expected: string;
    }> = [
      {
        name: 'zod',
        fetchImpl: async () => jsonResponse({ bozuk: true }, 200),
        expected: HATA_MESAJI.invalid_response,
      },
      {
        name: '500',
        fetchImpl: async () =>
          jsonResponse({ code: 'internal_server_error' }, 500),
        expected: HATA_MESAJI.unknown_error,
      },
      {
        name: 'network',
        fetchImpl: async () => {
          throw new TypeError('Failed to fetch');
        },
        expected: HATA_MESAJI.network_error,
      },
    ];

    for (const c of cases) {
      cleanup();
      const mock = createPanelChromeMock();
      vi.stubGlobal('chrome', mock.chromeMock);
      vi.stubGlobal('fetch', vi.fn(c.fetchImpl));

      render(<SidepanelApp />);
      await act(async () => {
        mock.emitYeniOkuma(makeKayit({ sekmeId: 77 }));
      });

      await waitFor(() => {
        expect(screen.getByText(c.expected)).toBeTruthy();
      });
      expect(mock.port.postMessage).toHaveBeenCalledWith({
        tur: 'analiz_bitti',
        sekmeId: 77,
      });
    }
  });

  it('desteklenmeyen sayfada DESTEKLENMEYEN_SAYFA_MESAJI gösterir ve fetch çağırmaz', async () => {
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma({
        durum: 'desteklenmeyen_sayfa',
        sekmeId: 5,
        neden: 'non_http',
        sonuc: {
          source: 'unsupported',
          title: null,
          company: null,
          text: '',
          domain: 'unknown',
          reason: 'non_http',
        },
      });
    });

    await waitFor(() => {
      expect(screen.getByText(DESTEKLENMEYEN_SAYFA_MESAJI)).toBeTruthy();
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('token yoksa giriş ekranını gösterir, girişten sonra analizi tamamlar', async () => {
    const mock = createPanelChromeMock({ hasToken: false });
    vi.stubGlobal('chrome', mock.chromeMock);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'yeni-oturum-tokeni',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      )
      .mockResolvedValueOnce(jsonResponse(EXAMPLE_RESPONSE, 200));
    vi.stubGlobal('fetch', fetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ source: 'readability', title: null, company: null }));
    });

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Giriş yap' })).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText('E-posta ya da kullanıcı adı'), {
      target: { value: 'can.yalin@ornek.test' },
    });
    fireEvent.change(screen.getByLabelText('Şifre'), {
      target: { value: 'ornek-sifre-1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Giriş yap' }));

    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });
    // Adaptör dışı kaynakta şirket görünmez, job.title görünür
    expect(screen.queryByText('Örnek Teknoloji A.Ş.')).toBeNull();
    expect(
      screen.getByRole('heading', { name: 'Veri Analisti Stajyeri' }),
    ).toBeTruthy();
  });

  it('AC-36: components/, entrypoints/sidepanel/ ve copy.ts içinde yasak ifade yoktur (yasak-ifade.mjs kuralları)', () => {
    const extDir = path.resolve(__dirname, '../../..');
    const dirs = [
      path.join(extDir, 'components'),
      path.join(extDir, 'entrypoints', 'sidepanel'),
    ];
    const files: string[] = [path.join(extDir, 'src', 'lib', 'ui', 'copy.ts')];

    for (const dir of dirs) {
      for (const entry of fs.readdirSync(dir)) {
        if (/\.(ts|tsx|css|html)$/.test(entry)) {
          files.push(path.join(dir, entry));
        }
      }
    }

    const izinliKararCumlesi = 'Başvurup başvurmamak senin kararın.';
    const yasakDesenler = [
      /\bbaşvur(?!up başvurmamak senin kararın\.)/iu,
      /başvurma\b/iu,
      /kesinlikle/iu,
      /mükemmel/iu,
      /devrim/iu,
      /garanti/iu,
      /belirsiz/iu,
      /kanıtlanan oranı/iu,
    ];

    for (const filePath of files) {
      const content = fs
        .readFileSync(filePath, 'utf-8')
        .replaceAll(izinliKararCumlesi, '');
      for (const desen of yasakDesenler) {
        expect(desen.test(content)).toBe(false);
      }
    }
  });

  it('Bulgu 1: consent_required ve saved_cv_not_found hatalarında ErrorView ortak getWebUrl bağlantısını gösterir; diğer hatalarda göstermez', async () => {
    vi.stubEnv('WXT_WEB_URL', 'https://web.ornek.test/');
    expect(getWebUrl()).toBe('https://web.ornek.test');

    for (const code of ['consent_required', 'saved_cv_not_found'] as const) {
      cleanup();
      const mock = createPanelChromeMock();
      vi.stubGlobal('chrome', mock.chromeMock);
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse({ error: 'Hata', code }, 403)),
      );

      render(<SidepanelApp />);
      await act(async () => {
        mock.emitYeniOkuma(makeKayit({ sekmeId: 81 }));
      });

      await waitFor(() => {
        expect(screen.getByText(HATA_MESAJI[code])).toBeTruthy();
      });
      const link = screen.getByRole('link', { name: PANEL_METNI.webdeAc });
      expect(link.getAttribute('href')).toBe('https://web.ornek.test');
      expect(link.getAttribute('target')).toBe('_blank');
      expect(link.getAttribute('rel')).toBe('noopener noreferrer');
    }

    cleanup();
    render(<ErrorView code="rate_limited" message={HATA_MESAJI.rate_limited} />);
    expect(screen.getByText(HATA_MESAJI.rate_limited)).toBeTruthy();
    expect(screen.queryByRole('link', { name: PANEL_METNI.webdeAc })).toBeNull();
  });

  it('Bulgu 2: kalite reddi ve analiz hatasında okuma kaydı varsa Okunan metni gör açılır ve geri dönüş düğmesi çalışır; okuma kaydı yoksa gösterilmez', async () => {
    // 1. Kalite reddi
    const kisaMetin = 'Çok kısa ilan metni';
    const mockKalite = createPanelChromeMock();
    vi.stubGlobal('chrome', mockKalite.chromeMock);
    vi.stubGlobal('fetch', vi.fn());

    render(<SidepanelApp />);
    await act(async () => {
      mockKalite.emitYeniOkuma(makeKayit({ source: 'selection', text: kisaMetin }));
    });

    await waitFor(() => {
      expect(screen.getByText(KALITE_KAPISI_MESAJI.too_short)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Okunan metni gör' }));
    expect(screen.getByText(OKUNAN_METIN_EKRANI.kaynaklar.selection)).toBeTruthy();
    expect(screen.getByText(kisaMetin)).toBeTruthy();

    fireEvent.click(
      screen.getByRole('button', { name: OKUNAN_METIN_EKRANI.hatayaDon }),
    );
    expect(screen.getByText(KALITE_KAPISI_MESAJI.too_short)).toBeTruthy();

    // 2. Analiz hatası (sunucu hatası)
    cleanup();
    const mockAnalizHata = createPanelChromeMock();
    vi.stubGlobal('chrome', mockAnalizHata.chromeMock);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ error: 'Consent', code: 'consent_required' }, 403),
      ),
    );

    render(<SidepanelApp />);
    await act(async () => {
      mockAnalizHata.emitYeniOkuma(makeKayit({ source: 'readability' }));
    });

    await waitFor(() => {
      expect(screen.getByText(HATA_MESAJI.consent_required)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Okunan metni gör' }));
    expect(screen.getByText(OKUNAN_METIN_EKRANI.kaynaklar.readability)).toBeTruthy();
    fireEvent.click(
      screen.getByRole('button', { name: OKUNAN_METIN_EKRANI.hatayaDon }),
    );
    expect(screen.getByText(HATA_MESAJI.consent_required)).toBeTruthy();
    expect(screen.getByRole('link', { name: PANEL_METNI.webdeAc })).toBeTruthy();

    // 3. Sonuç ekranında geri dönüş
    cleanup();
    const mockSonuc = createPanelChromeMock();
    vi.stubGlobal('chrome', mockSonuc.chromeMock);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse(EXAMPLE_RESPONSE, 200)),
    );

    render(<SidepanelApp />);
    await act(async () => {
      mockSonuc.emitYeniOkuma(makeKayit());
    });
    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Okunan metni gör' }));
    fireEvent.click(
      screen.getByRole('button', { name: OKUNAN_METIN_EKRANI.geriDon }),
    );
    expect(screen.getByText('%45')).toBeTruthy();

    // 4. Okuma hatasında (okuma kaydı metni yok) düğme gösterilmez
    cleanup();
    const mockOkumaHatasi = createPanelChromeMock();
    vi.stubGlobal('chrome', mockOkumaHatasi.chromeMock);
    render(<SidepanelApp />);
    await act(async () => {
      mockOkumaHatasi.emitYeniOkuma({
        durum: 'okuma_hatasi',
        sekmeId: 19,
        kod: 'okuma_basarisiz',
      });
    });
    await waitFor(() => {
      expect(screen.getByText(PANEL_METNI.okumaHatasi)).toBeTruthy();
    });
    expect(
      screen.queryByRole('button', { name: 'Okunan metni gör' }),
    ).toBeNull();
  });

  it('Bulgu 3: token yokken giriş ekranında analiz_bitti gönderilir, giriş sonrası bekleyen okuma bir kez analiz edilir ve panel kapanınca background kilidi düşer', async () => {
    const durum = arkaPlanDurumuOlustur();
    const executeScriptMock = vi.fn(async () => [
      {
        result: {
          source: 'adapter',
          title: 'Veri Analisti Stajyeri',
          company: 'Örnek Teknoloji A.Ş.',
          text: GECERLI_ILAN_METNI,
          domain: 'ornekilan.com.tr',
        },
      },
    ]);

    const mock = createPanelChromeMock({ hasToken: false });
    const runtimeWithBg = {
      ...mock.chromeMock,
      scripting: { executeScript: executeScriptMock },
      sidePanel: { open: vi.fn(async () => undefined) },
    };
    vi.stubGlobal('chrome', runtimeWithBg);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: 'yeni-oturum-tokeni',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      )
      .mockResolvedValueOnce(jsonResponse(EXAMPLE_RESPONSE, 200));
    vi.stubGlobal('fetch', fetchMock);

    // Arka plan port bağlantısını bağla ve simgeye tıkla (kilit kurulur)
    const baglandi = panelBaglantisiniIsle(
      mock.bgPort as unknown as chrome.runtime.Port,
      'ornek-eklenti-id',
      durum,
    );
    expect(baglandi).toBe(true);

    await simgeTiklandi(
      { id: 55, url: 'https://ornekilan.com.tr/ilan/55' } as chrome.tabs.Tab,
      durum,
    );
    expect(durum.mesgulSekmeler.has(55)).toBe(true);

    const { unmount } = render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ sekmeId: 55 }));
    });

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Giriş yap' })).toBeTruthy();
    });
    // getValidToken null dönünce analiz_bitti gönderilmiş ve kilit açılmış olmalı
    expect(mock.port.postMessage).toHaveBeenCalledWith({
      tur: 'analiz_bitti',
      sekmeId: 55,
    });
    expect(durum.mesgulSekmeler.has(55)).toBe(false);

    // Tekrar simgeye tıklandığında kilit açık olduğu için okuma yeniden tetiklenebilir
    await simgeTiklandi(
      { id: 55, url: 'https://ornekilan.com.tr/ilan/55' } as chrome.tabs.Tab,
      durum,
    );
    expect(executeScriptMock).toHaveBeenCalledTimes(2);
    expect(durum.mesgulSekmeler.has(55)).toBe(true);

    // Giriş yapılınca bekleyen okuma bir kez analiz edilir
    fireEvent.change(screen.getByLabelText('E-posta ya da kullanıcı adı'), {
      target: { value: 'can.yalin@ornek.test' },
    });
    fireEvent.change(screen.getByLabelText('Şifre'), {
      target: { value: 'ornek-sifre-1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Giriş yap' }));

    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });
    expect(fetchMock).toHaveBeenCalledTimes(2); // 1 login + 1 analyze-mine

    // Simgeyle yeni kilit kurup paneli unmount edince port kopar ve background kilidi düşürür
    await simgeTiklandi(
      { id: 55, url: 'https://ornekilan.com.tr/ilan/55' } as chrome.tabs.Tab,
      durum,
    );
    expect(durum.mesgulSekmeler.has(55)).toBe(true);

    unmount();
    expect(mock.port.disconnect).toHaveBeenCalledTimes(1);
    expect(durum.mesgulSekmeler.has(55)).toBe(false);
  });

  it('Bulgu 4: port yanıtında farklı nesne referansında aynı kayıt dönünce ikinci analiz başlatılmaz', async () => {
    const mock = createPanelChromeMock({ clonePortReply: true });
    vi.stubGlobal('chrome', mock.chromeMock);
    const fetchMock = vi.fn(async () => jsonResponse(EXAMPLE_RESPONSE, 200));
    vi.stubGlobal('fetch', fetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit({ sekmeId: 63 }));
    });

    await waitFor(() => {
      expect(screen.getByText('%45')).toBeTruthy();
    });

    // Klonlanmış yanıt yoksayıldığı için fetch yalnızca 1 kez çağrılmalı
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('Bulgu 5: LoginForm unmount olduktan sonra geciken giriş yanıtı onSuccess tetiklemez ve ikinci analiz başlatmaz', async () => {
    const mock = createPanelChromeMock({ hasToken: false });
    vi.stubGlobal('chrome', mock.chromeMock);

    let resolveLogin!: (res: Response) => void;
    const fetchMock = vi.fn((url: string) => {
      if (url.endsWith('/api/v1/auth/login')) {
        return new Promise<Response>((resolve) => {
          resolveLogin = resolve;
        });
      }
      return Promise.resolve(jsonResponse(EXAMPLE_RESPONSE, 200));
    });
    vi.stubGlobal('fetch', fetchMock);

    const onSuccessSpy = vi.fn();
    const { unmount } = render(<LoginForm onSuccess={onSuccessSpy} />);

    fireEvent.change(screen.getByLabelText('E-posta ya da kullanıcı adı'), {
      target: { value: 'can.yalin@ornek.test' },
    });
    fireEvent.change(screen.getByLabelText('Şifre'), {
      target: { value: 'ornek-sifre-1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Giriş yap' }));

    unmount();

    await act(async () => {
      resolveLogin(
        jsonResponse({
          access_token: 'geciken-token',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      );
    });

    expect(onSuccessSpy).not.toHaveBeenCalled();

    // App içinde eski giriş ekranı kapanıp yeni akışa geçilince eski yanıt analiz başlatmaz
    cleanup();
    const mockApp = createPanelChromeMock({ hasToken: false });
    vi.stubGlobal('chrome', mockApp.chromeMock);

    let resolveAppLogin!: (res: Response) => void;
    const appFetchMock = vi.fn((url: string) => {
      if (url.endsWith('/api/v1/auth/login')) {
        return new Promise<Response>((resolve) => {
          resolveAppLogin = resolve;
        });
      }
      return Promise.resolve(jsonResponse(EXAMPLE_RESPONSE, 200));
    });
    vi.stubGlobal('fetch', appFetchMock);

    render(<SidepanelApp />);
    await act(async () => {
      mockApp.emitYeniOkuma(makeKayit({ sekmeId: 71 }));
    });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Giriş yap' })).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText('E-posta ya da kullanıcı adı'), {
      target: { value: 'can.yalin@ornek.test' },
    });
    fireEvent.change(screen.getByLabelText('Şifre'), {
      target: { value: 'ornek-sifre-1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Giriş yap' }));

    // Giriş beklenirken yeni bir okuma (kalite reddi) gelip giriş ekranını kapatır
    await act(async () => {
      mockApp.emitYeniOkuma(makeKayit({ sekmeId: 71, text: 'Kısa' }));
    });
    await waitFor(() => {
      expect(screen.getByText(KALITE_KAPISI_MESAJI.too_short)).toBeTruthy();
    });

    await act(async () => {
      resolveAppLogin(
        jsonResponse({
          access_token: 'eski-giris-tokeni',
          token_type: 'bearer',
          expires_in: 3600,
        }),
      );
    });

    expect(
      appFetchMock.mock.calls.filter(([u]) =>
        String(u).endsWith('/api/v1/match/analyze-mine'),
      ),
    ).toHaveLength(0);
    expect(screen.getByText(KALITE_KAPISI_MESAJI.too_short)).toBeTruthy();
  });

  it('Bulgu 6: status≠matched olan tüm gereksinimler (loss=0 dahil) Skoru düşürenler listesinde API sırasıyla −0 olarak görünür; matched olanlar yalnız karşılanan kriterlerdedir', async () => {
    const requirements = [
      {
        requirement: 'Docker',
        kind: 'mandatory' as const,
        type: 'skill' as const,
        status: 'missing' as const,
        closest: null,
        similarity: 0,
        evidence: null,
        loss: 15,
      },
      {
        requirement: 'TypeScript',
        kind: 'preferred' as const,
        type: 'skill' as const,
        status: 'missing' as const,
        closest: null,
        similarity: 0,
        evidence: null,
        loss: 0,
      },
      {
        requirement: 'Python',
        kind: 'mandatory' as const,
        type: 'skill' as const,
        status: 'matched' as const,
        closest: null,
        similarity: 1,
        evidence: 'Python ile veri işledim.',
        loss: 0,
      },
      {
        requirement: 'İngilizce (B2)',
        kind: 'preferred' as const,
        type: 'language' as const,
        status: 'level_unknown' as const,
        closest: 'İngilizce',
        similarity: 0,
        evidence: null,
        loss: 0,
      },
    ];

    const { container } = render(
      <LossTable
        requirements={requirements}
        experience={{
          required_years: null,
          found_years: null,
          verified: true,
          multiplier: 1,
          loss: 0,
        }}
      />,
    );

    const rows = Array.from(container.querySelectorAll('[data-loss-row]'));
    expect(rows).toHaveLength(3);
    expect(rows[0].textContent).toContain('Docker');
    expect(rows[0].textContent).toContain('−15');
    expect(rows[1].textContent).toContain('TypeScript');
    expect(rows[1].textContent).toContain('−0');
    expect(rows[2].textContent).toContain('İngilizce (B2)');
    expect(rows[2].textContent).toContain('−0');
    expect(container.textContent).not.toContain('Python');

    // App akışında da matched olan yalnız Karşıladığın kriterlerde görünür
    cleanup();
    const mock = createPanelChromeMock();
    vi.stubGlobal('chrome', mock.chromeMock);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            ...EXAMPLE_RESPONSE,
            score: 85,
            band: 'green',
            requirements,
          },
          200,
        ),
      ),
    );

    const appRender = render(<SidepanelApp />);
    await act(async () => {
      mock.emitYeniOkuma(makeKayit());
    });
    await waitFor(() => {
      expect(screen.getByText('%85')).toBeTruthy();
    });

    const appRows = Array.from(
      appRender.container.querySelectorAll('[data-loss-row]'),
    );
    expect(appRows.map((r) => r.textContent)).toEqual([
      expect.stringContaining('Docker'),
      expect.stringContaining('TypeScript'),
      expect.stringContaining('İngilizce (B2)'),
    ]);
    expect(
      screen.getByRole('button', { name: /Karşıladığın kriterler \(1\)/ }),
    ).toBeTruthy();
  });

  it('Bulgu 7: ScoreRing halka renkleri korunur, bant etiketi metin taşır ve style.css metinlerde WCAG AA koyu tonları kullanır', () => {
    const cases: Array<{
      band: 'red' | 'yellow' | 'green';
      ringColor: string;
    }> = [
      { band: 'red', ringColor: '#B95050' },
      { band: 'yellow', ringColor: '#C68D2A' },
      { band: 'green', ringColor: '#248A64' },
    ];

    for (const c of cases) {
      cleanup();
      const { container } = render(<ScoreRing score={65} band={c.band} />);
      const ringCircle = container.querySelector(
        `circle[data-band="${c.band}"]`,
      );
      expect(ringCircle?.getAttribute('stroke')).toBe(c.ringColor);
      // Renk tek başına anlam taşımaz: skor sayısı metin olarak görünür; SPEC'te olmayan bant etiketi yok (E59).
      expect(screen.getByText('%65')).toBeTruthy();
      expect(container.textContent).not.toMatch(/Düşük uyum|Orta uyum|Yüksek uyum/);
    }

    const cssPath = path.resolve(
      __dirname,
      '../../../entrypoints/sidepanel/style.css',
    );
    const css = fs.readFileSync(cssPath, 'utf-8');
    expect(css).toMatch(/--band-yellow-text:\s*#7a5410/i);
    expect(css).toMatch(/--band-green-text:\s*#1b6b4d/i);
    expect(css).toMatch(/--band-red-text:\s*#9a3b3b/i);
    expect(css).toContain('color: var(--band-yellow-text)');
    expect(css).toContain('color: var(--band-green-text)');
    expect(css).toContain('color: var(--band-red-text)');
  });
});
