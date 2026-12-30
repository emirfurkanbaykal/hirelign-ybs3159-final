import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  arkaPlanDurumuOlustur,
  mesajiIsle,
  panelBaglantisiniIsle,
  PANEL_PORT_ADI,
  simgeTiklandi,
  type ArkaPlanDurumu,
} from '../../entrypoints/background';
import { OkumaKaydiSemasi } from '../../src/lib/mesajlar';

// F3-AC-31, AC-32 (F3-SPEC §4.1, §4.5). Kurgusal veri.
const EKLENTI_ID = 'eklenti-kimligi';
const OKUMA = {
  source: 'adapter' as const,
  title: 'Veri Analisti Stajyeri',
  company: 'Örnek Veri A.Ş.',
  text: 'Aranan nitelikler: Power BI, Python, SQL …',
  domain: 'kariyer.net',
};
const URL_1 = 'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-1?jk=1#bolum';
const URL_1_TEMIZ = 'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-1?jk=1';

function kur() {
  const c = {
    sidePanel: { open: vi.fn().mockResolvedValue(undefined) },
    scripting: { executeScript: vi.fn().mockResolvedValue([{ result: OKUMA }]) },
    runtime: { id: EKLENTI_ID, sendMessage: vi.fn().mockResolvedValue(undefined) },
    storage: {
      local: { get: vi.fn(), set: vi.fn(), remove: vi.fn() },
      session: { get: vi.fn(), set: vi.fn(), remove: vi.fn() },
    },
  };
  vi.stubGlobal('chrome', c);
  return c;
}

function sahtePort() {
  let mesaj: ((m: unknown) => void) | undefined;
  let kopma: (() => void) | undefined;
  const port = {
    name: PANEL_PORT_ADI,
    sender: { id: EKLENTI_ID },
    disconnect: vi.fn(),
    postMessage: vi.fn(),
    onMessage: { addListener: vi.fn((f: (m: unknown) => void) => (mesaj = f)) },
    onDisconnect: { addListener: vi.fn((f: () => void) => (kopma = f)) },
  } as unknown as chrome.runtime.Port;
  return { port, gonder: (m: unknown) => mesaj?.(m), kopar: () => kopma?.() };
}

describe('okuma kaydında bağlantı (AC-31, AC-32)', () => {
  let c: ReturnType<typeof kur>;
  let durum: ArkaPlanDurumu;
  beforeEach(() => {
    c = kur();
    durum = arkaPlanDurumuOlustur();
  });
  afterEach(() => vi.unstubAllGlobals());

  it('AC-31: bağlantı parçasız yalnız bellekteki kayıtta; chrome.storage kullanılmaz', async () => {
    await simgeTiklandi({ id: 1, url: URL_1 } as chrome.tabs.Tab, durum);
    const yanit = mesajiIsle({ tur: 'okuma_sonucunu_al', sekmeId: 1 }, { id: EKLENTI_ID }, EKLENTI_ID, durum);
    expect(yanit).toMatchObject({ ok: true, kayit: { durum: 'hazir', baglanti: URL_1_TEMIZ } });
    expect(OkumaKaydiSemasi.safeParse((yanit as { kayit: unknown }).kayit).success).toBe(true);
    for (const alan of [c.storage.local, c.storage.session]) {
      expect(alan.set).not.toHaveBeenCalled();
      expect(alan.get).not.toHaveBeenCalled();
    }
  });

  it('AC-31: çok uzun https bağlantıda baglanti null olur, kayıt yine hazırdır', async () => {
    const uzun = `https://www.ornek-veri.com.tr/ilan/${'a'.repeat(2001)}`;
    await simgeTiklandi({ id: 2, url: uzun } as chrome.tabs.Tab, durum);
    const yanit = mesajiIsle({ tur: 'okuma_sonucunu_al', sekmeId: 2 }, { id: EKLENTI_ID }, EKLENTI_ID, durum);
    expect(yanit).toMatchObject({ ok: true, kayit: { durum: 'hazir', baglanti: null } });
  });

  it('AC-32: her sekmenin kaydı kendi bağlantısını taşır; sekme 2 paneli kopunca sekme 1 kaydı ve kilidi durur', async () => {
    await simgeTiklandi({ id: 1, url: URL_1 } as chrome.tabs.Tab, durum);
    await simgeTiklandi({ id: 2, url: 'https://tr.indeed.com/viewjob?jk=abc123' } as chrome.tabs.Tab, durum);
    const p1 = sahtePort();
    const p2 = sahtePort();
    panelBaglantisiniIsle(p1.port, EKLENTI_ID, durum);
    panelBaglantisiniIsle(p2.port, EKLENTI_ID, durum);
    p1.gonder({ tur: 'okuma_sonucunu_al', sekmeId: 1 });
    p2.gonder({ tur: 'okuma_sonucunu_al', sekmeId: 2 });
    expect(p1.port.postMessage).toHaveBeenCalledWith(
      expect.objectContaining({ kayit: expect.objectContaining({ sekmeId: 1, baglanti: URL_1_TEMIZ }) }),
    );
    expect(p2.port.postMessage).toHaveBeenCalledWith(
      expect.objectContaining({
        kayit: expect.objectContaining({ sekmeId: 2, baglanti: 'https://tr.indeed.com/viewjob?jk=abc123' }),
      }),
    );

    // Okunmamış kayıt: sekme 1 için yeniden oku, paneli sekme 1'e bağla; sekme 2 kopunca sekme 1 durur.
    durum.okumaSonuclari.clear();
    durum.mesgulSekmeler.clear();
    await simgeTiklandi({ id: 1, url: URL_1 } as chrome.tabs.Tab, durum);
    p2.kopar();
    expect(durum.okumaSonuclari.get(1)).toBeDefined();
    expect(durum.mesgulSekmeler.has(1)).toBe(true);
  });

  it('AC-32: sekmeye bağlanmamış panel kopunca, başka canlı panelin sekmesinin kilidi ve okuma kaydı silinmez', async () => {
    await simgeTiklandi({ id: 7, url: URL_1 } as chrome.tabs.Tab, durum);
    const bagli = sahtePort();
    const bos = sahtePort();
    panelBaglantisiniIsle(bagli.port, EKLENTI_ID, durum);
    panelBaglantisiniIsle(bos.port, EKLENTI_ID, durum);
    bagli.gonder({ tur: 'analiz_bitti', sekmeId: 7 });
    durum.okumaSonuclari.clear();
    durum.mesgulSekmeler.clear();
    await simgeTiklandi({ id: 7, url: URL_1 } as chrome.tabs.Tab, durum);
    bos.kopar();
    expect(durum.okumaSonuclari.has(7)).toBe(true);
    expect(durum.mesgulSekmeler.has(7)).toBe(true);
  });
});
