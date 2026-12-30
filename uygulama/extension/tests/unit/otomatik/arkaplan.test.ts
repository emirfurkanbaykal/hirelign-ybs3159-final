import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  arkaPlanDurumuOlustur,
  dinleyicileriKur,
  icerikIletisiniIsle,
  mesajiIsle,
  sekmeGuncellendi,
  type ArkaPlanDurumu,
} from '../../../entrypoints/background';
import { OTOMATIK_METNI, ROZET_METNI } from '../../../src/lib/otomatik/metin';
import { bosalt, sahteChromeKur, type SahteChrome } from '../siteler/sahte-chrome';

// F4 (kırmızı iskelet, architect): arka plan, içerik betiği iletileri, rozet, eşitleme olayları.
// F4-AC-24 … F4-AC-30 (spec/F4-SPEC.md §4.4). Kurgusal ilan; ağ yok, gerçek model yok.

const EKLENTI_ID = 'eklenti-kimligi';
const ILAN_URL = 'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567';
const OKUMA = {
  source: 'adapter' as const,
  title: 'Veri Analisti Stajyeri',
  company: 'Örnek Veri A.Ş.',
  text: 'Aranan nitelikler: Python, SQL, Power BI. Bilgisayar Mühendisliği bölümlerinden mezun.',
  domain: 'kariyer.net',
};

function icerikGondereni(ek: Partial<chrome.runtime.MessageSender> = {}): chrome.runtime.MessageSender {
  return {
    id: EKLENTI_ID,
    tab: { id: 5, url: ILAN_URL } as chrome.tabs.Tab,
    frameId: 0,
    url: ILAN_URL,
    ...ek,
  };
}

function dinleyici() {
  const dinleyiciler: Array<(...a: any[]) => unknown> = [];
  return {
    dinleyiciler,
    addListener: vi.fn((f: (...a: any[]) => unknown) => {
      dinleyiciler.push(f);
    }),
  };
}

function kur(secenek: Parameters<typeof sahteChromeKur>[0] = {}) {
  const s = sahteChromeKur({ izinler: ['https://*.kariyer.net/*'], ...secenek });
  const ek = {
    action: {
      setBadgeText: vi.fn().mockResolvedValue(undefined),
      setTitle: vi.fn().mockResolvedValue(undefined),
      setBadgeBackgroundColor: vi.fn().mockResolvedValue(undefined),
      onClicked: dinleyici(),
    },
    sidePanel: { open: vi.fn().mockResolvedValue(undefined) },
    tabs: {
      onRemoved: dinleyici(),
      onUpdated: dinleyici(),
      get: vi.fn(),
    },
  };
  Object.assign(s.chrome, ek);
  s.chrome.scripting.executeScript.mockResolvedValue([{ result: OKUMA }]);
  return s as SahteChrome & { chrome: SahteChrome['chrome'] & typeof ek };
}

type Kurulu = ReturnType<typeof kur>;

let s: Kurulu;
let durum: ArkaPlanDurumu;

beforeEach(() => {
  durum = arkaPlanDurumuOlustur();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('rozet (AC-24)', () => {
  it('ilan:true → o sekmeye rozet ve ipucu; okuma, ağ, depolama yok', async () => {
    s = kur();
    const yanit = await icerikIletisiniIsle(
      { tur: 'ilan_sayfasi', ilan: true },
      icerikGondereni(),
      EKLENTI_ID,
      durum,
    );
    expect(yanit).toEqual({ ok: true });
    expect(s.chrome.action.setBadgeText).toHaveBeenCalledWith({ tabId: 5, text: ROZET_METNI });
    expect(s.chrome.action.setTitle).toHaveBeenCalledWith({
      tabId: 5,
      title: OTOMATIK_METNI.rozetIpucu,
    });
    expect(s.chrome.scripting.executeScript).not.toHaveBeenCalled();
    expect(s.chrome.sidePanel.open).not.toHaveBeenCalled();
    expect(s.fetch).not.toHaveBeenCalled();
    expect(s.chrome.storage.local.set).not.toHaveBeenCalled();
    expect(s.chrome.storage.session.set).not.toHaveBeenCalled();
  });

  it('ilan:false → rozet silinir, başlık varsayılana döner', async () => {
    s = kur();
    await icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: false }, icerikGondereni(), EKLENTI_ID, durum);
    expect(s.chrome.action.setBadgeText).toHaveBeenCalledWith({ tabId: 5, text: '' });
    expect(s.chrome.action.setTitle).toHaveBeenCalledWith({
      tabId: 5,
      title: OTOMATIK_METNI.varsayilanBaslik,
    });
  });
});

describe('"Uyumu gör" → okuma (AC-25)', () => {
  it('yan panel çağrı anında açılır, reader.js bir kez, kayıt hazır ve parçasız bağlantılı', async () => {
    s = kur();
    // Seçili site önbelleği ılık (rozet iletisi önce gelir): sidePanel.open çağrı anında açılır.
    await icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, icerikGondereni(), EKLENTI_ID, durum);
    const soz = icerikIletisiniIsle(
      { tur: 'uyumu_gor' },
      icerikGondereni({ tab: { id: 5, url: `${ILAN_URL}#aciklama` } as chrome.tabs.Tab }),
      EKLENTI_ID,
      durum,
    );
    expect(s.chrome.sidePanel.open).toHaveBeenCalledWith({ tabId: 5 });
    await soz;
    await bosalt();
    expect(s.chrome.scripting.executeScript).toHaveBeenCalledTimes(1);
    expect(s.chrome.scripting.executeScript).toHaveBeenCalledWith({
      target: { tabId: 5 },
      files: ['reader.js'],
    });
    const yanit = mesajiIsle({ tur: 'okuma_sonucunu_al', sekmeId: 5 }, { id: EKLENTI_ID }, EKLENTI_ID, durum);
    expect(yanit).toMatchObject({ ok: true, kayit: { durum: 'hazir', baglanti: ILAN_URL } });
    expect(s.fetch).not.toHaveBeenCalled();
  });

  it('art arda iki tıklama tek okuma yapar', async () => {
    s = kur();
    const a = icerikIletisiniIsle({ tur: 'uyumu_gor' }, icerikGondereni(), EKLENTI_ID, durum);
    const b = icerikIletisiniIsle({ tur: 'uyumu_gor' }, icerikGondereni(), EKLENTI_ID, durum);
    await Promise.all([a, b]);
    await bosalt();
    expect(s.chrome.scripting.executeScript).toHaveBeenCalledTimes(1);
  });
});

describe('gönderen doğrulaması (AC-26)', () => {
  it.each([
    ['başka eklenti', icerikGondereni({ id: 'baska-eklenti' })],
    ['sekmesiz', icerikGondereni({ tab: undefined })],
    ['alt çerçeve', icerikGondereni({ frameId: 3 })],
    [
      'seçili olmayan site',
      icerikGondereni({
        url: 'https://www.ornek-veri.com.tr/ilan/1',
        tab: { id: 5, url: 'https://www.ornek-veri.com.tr/ilan/1' } as chrome.tabs.Tab,
      }),
    ],
    [
      'http sayfa',
      icerikGondereni({
        url: 'http://www.kariyer.net/is-ilani/1',
        tab: { id: 5, url: 'http://www.kariyer.net/is-ilani/1' } as chrome.tabs.Tab,
      }),
    ],
  ])('%s reddedilir', async (_ad, gonderen) => {
    s = kur();
    for (const mesaj of [{ tur: 'ilan_sayfasi', ilan: true }, { tur: 'uyumu_gor' }]) {
      await expect(icerikIletisiniIsle(mesaj, gonderen, EKLENTI_ID, durum)).resolves.toBeNull();
    }
    await bosalt();
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
    expect(s.chrome.sidePanel.open).not.toHaveBeenCalled();
    expect(s.chrome.scripting.executeScript).not.toHaveBeenCalled();
  });

  it('içerik betiğinden panel iletileri reddedilir, okuma kaydı yerinde kalır', async () => {
    s = kur();
    const kayit = {
      durum: 'hazir' as const,
      sekmeId: 5,
      baglanti: ILAN_URL,
      sonuc: OKUMA,
    };
    durum.okumaSonuclari.set(5, kayit);
    for (const mesaj of [
      { tur: 'okuma_sonucunu_al', sekmeId: 5 },
      { tur: 'analiz_bitti', sekmeId: 5 },
      { tur: 'e2e_tikla', sekmeId: 5 },
    ]) {
      await expect(icerikIletisiniIsle(mesaj, icerikGondereni(), EKLENTI_ID, durum)).resolves.toBeNull();
      expect(mesajiIsle(mesaj, icerikGondereni(), EKLENTI_ID, durum)).toBeNull();
    }
    expect(durum.okumaSonuclari.get(5)).toBe(kayit);
  });
});

describe('ileti şeması (AC-27)', () => {
  it('fazla alanlı ve metin ilanlı ileti reddedilir', async () => {
    s = kur();
    for (const mesaj of [
      { tur: 'ilan_sayfasi', ilan: true, url: ILAN_URL },
      { tur: 'ilan_sayfasi', ilan: 'evet' },
      { tur: 'uyumu_gor', metin: 'Python' },
    ]) {
      await expect(icerikIletisiniIsle(mesaj, icerikGondereni(), EKLENTI_ID, durum)).resolves.toBeNull();
    }
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
  });
});

describe('sayfa yüklenirken rozet silinir (AC-28)', () => {
  it('status loading → rozet boş; başka değişiklikte çağrı yok', () => {
    s = kur();
    sekmeGuncellendi(5, { status: 'loading' });
    expect(s.chrome.action.setBadgeText).toHaveBeenCalledWith({ tabId: 5, text: '' });
    s.chrome.action.setBadgeText.mockClear();
    sekmeGuncellendi(5, { title: 'Veri Analisti Stajyeri' });
    sekmeGuncellendi(5, { status: 'complete' });
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
  });
});

describe('dinleyiciler ve eşitleme (AC-29)', () => {
  it('her dinleyici bir kez, rozet rengi bir kez', () => {
    s = kur();
    dinleyicileriKur(durum);
    const c = s.chrome;
    for (const olay of [
      c.runtime.onInstalled,
      c.runtime.onStartup,
      c.permissions.onAdded,
      c.permissions.onRemoved,
      c.action.onClicked,
      c.tabs.onRemoved,
      c.tabs.onUpdated,
      c.runtime.onConnect,
      c.runtime.onMessage,
    ]) {
      expect(olay.addListener).toHaveBeenCalledTimes(1);
    }
    expect(c.action.setBadgeBackgroundColor).toHaveBeenCalledTimes(1);
  });

  it('onInstalled izinli siteyi kaydeder; izin kaldırılınca onRemoved kaydı siler', async () => {
    s = kur({ izinler: ['https://*.kariyer.net/*'] });
    dinleyicileriKur(durum);
    s.chrome.runtime.onInstalled.dinleyiciler[0]!({ reason: 'install' });
    await bosalt(30);
    expect([...s.kayitlar.keys()]).toEqual(['hirelign-dugme-kariyernet']);

    s.izniDisaridanKaldir('https://*.kariyer.net/*');
    s.chrome.permissions.onRemoved.dinleyiciler[0]!({ origins: ['https://*.kariyer.net/*'] });
    await bosalt(30);
    expect(s.kayitlar.size).toBe(0);
  });

  it('runtime.onMessage içerik iletisiyle rozet koyar', async () => {
    s = kur();
    dinleyicileriKur(durum);
    const yanitla = vi.fn();
    s.chrome.runtime.onMessage.dinleyiciler[0]!(
      { tur: 'ilan_sayfasi', ilan: true },
      icerikGondereni(),
      yanitla,
    );
    await bosalt();
    expect(s.chrome.action.setBadgeText).toHaveBeenCalledWith({ tabId: 5, text: ROZET_METNI });
  });

  it('tabs.onUpdated loading olayında rozeti siler', () => {
    s = kur();
    dinleyicileriKur(durum);
    s.chrome.tabs.onUpdated.dinleyiciler[0]!(5, { status: 'loading' }, { id: 5 });
    expect(s.chrome.action.setBadgeText).toHaveBeenCalledWith({ tabId: 5, text: '' });
  });
});

describe('gezinme kaydı yok (AC-30)', () => {
  it('ilan_sayfasi iletileri arka plan belleğini değiştirmez', async () => {
    s = kur();
    await icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, icerikGondereni(), EKLENTI_ID, durum);
    await icerikIletisiniIsle(
      { tur: 'ilan_sayfasi', ilan: true },
      icerikGondereni({
        tab: { id: 6, url: 'https://tr.indeed.com/viewjob?jk=400' } as chrome.tabs.Tab,
        url: 'https://tr.indeed.com/viewjob?jk=400',
      }),
      EKLENTI_ID,
      durum,
    );
    await icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: false }, icerikGondereni(), EKLENTI_ID, durum);
    expect(durum.okumaSonuclari.size).toBe(0);
    expect(durum.mesgulSekmeler.size).toBe(0);
    expect(durum.panelSekmeleri.size).toBe(0);
  });
});
