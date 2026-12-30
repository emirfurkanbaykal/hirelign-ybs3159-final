import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  arkaPlanDurumuOlustur,
  dinleyicileriKur,
  icerikIletisiniIsle,
  type ArkaPlanDurumu,
} from '../../../entrypoints/background';
import { bosalt, sahteChromeKur } from '../siteler/sahte-chrome';

// F4-AC-26 / E98: içerik betiği iletisi yalnız adayın SEÇTİĞİ (izin verdiği) siteden kabul edilir.
// Tanınan ama izni olmayan site (ör. izni sonradan kaldırılmış) reddedilir.

const EKLENTI_ID = 'eklenti-kimligi';
const ILAN_URL = 'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567';
const KARIYER_IZNI = 'https://*.kariyer.net/*';

function gonderen(): chrome.runtime.MessageSender {
  return {
    id: EKLENTI_ID,
    tab: { id: 5, url: ILAN_URL } as chrome.tabs.Tab,
    frameId: 0,
    url: ILAN_URL,
  };
}

function kur(izinler: string[]) {
  const s = sahteChromeKur({ izinler });
  Object.assign(s.chrome, {
    action: {
      setBadgeText: vi.fn().mockResolvedValue(undefined),
      setTitle: vi.fn().mockResolvedValue(undefined),
      setBadgeBackgroundColor: vi.fn().mockResolvedValue(undefined),
      onClicked: { addListener: vi.fn() },
    },
    sidePanel: { open: vi.fn().mockResolvedValue(undefined) },
    tabs: {
      onRemoved: { addListener: vi.fn() },
      onUpdated: { addListener: vi.fn() },
      get: vi.fn(),
    },
  });
  return s as typeof s & { chrome: any };
}

let durum: ArkaPlanDurumu;
beforeEach(() => {
  durum = arkaPlanDurumuOlustur();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('seçili site denetimi (AC-26, E98)', () => {
  it('tanınan ama izni olmayan site reddedilir: rozet ve okuma yok; ılık önbellekte panel de açılmaz', async () => {
    const s = kur([]);
    for (const mesaj of [{ tur: 'ilan_sayfasi', ilan: true }, { tur: 'uyumu_gor' }]) {
      await expect(icerikIletisiniIsle(mesaj, gonderen(), EKLENTI_ID, durum)).resolves.toBeNull();
    }
    await bosalt();
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
    expect(s.chrome.scripting.executeScript).not.toHaveBeenCalled();
    s.chrome.sidePanel.open.mockClear();
    await expect(icerikIletisiniIsle({ tur: 'uyumu_gor' }, gonderen(), EKLENTI_ID, durum)).resolves.toBeNull();
    expect(s.chrome.sidePanel.open).not.toHaveBeenCalled();
  });

  it('soğuk önbellekte "Uyumu gör": panel ilk await\'ten önce açılır (kullanıcı hareketi, AC-25)', async () => {
    const s = kur([KARIYER_IZNI]);
    const sonuc = icerikIletisiniIsle({ tur: 'uyumu_gor' }, gonderen(), EKLENTI_ID, durum);
    expect(s.chrome.sidePanel.open).toHaveBeenCalledWith({ tabId: 5 });
    await expect(sonuc).resolves.toEqual({ ok: true });
  });

  it('başka sitenin izni bu siteyi seçili yapmaz', async () => {
    const s = kur(['https://*.indeed.com/*']);
    await expect(
      icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, gonderen(), EKLENTI_ID, durum),
    ).resolves.toBeNull();
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
  });

  it('seçili site kabul edilir', async () => {
    const s = kur([KARIYER_IZNI]);
    await expect(
      icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, gonderen(), EKLENTI_ID, durum),
    ).resolves.toEqual({ ok: true });
    expect(s.chrome.action.setBadgeText).toHaveBeenCalled();
  });

  it('izin kaldırılınca (onRemoved) önbellek geçersizleşir ve ileti reddedilir', async () => {
    const s = kur([KARIYER_IZNI]);
    dinleyicileriKur(durum);
    await expect(
      icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, gonderen(), EKLENTI_ID, durum),
    ).resolves.toEqual({ ok: true });
    s.izniDisaridanKaldir(KARIYER_IZNI);
    for (const f of s.chrome.permissions.onRemoved.dinleyiciler) f({ origins: [KARIYER_IZNI] });
    s.chrome.action.setBadgeText.mockClear();
    await expect(
      icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, gonderen(), EKLENTI_ID, durum),
    ).resolves.toBeNull();
    expect(s.chrome.action.setBadgeText).not.toHaveBeenCalled();
  });

  it('önbellek ılıkken "Uyumu gör" yan paneli yine çağrı anında açar (kullanıcı hareketi)', async () => {
    const s = kur([KARIYER_IZNI]);
    await icerikIletisiniIsle({ tur: 'ilan_sayfasi', ilan: true }, gonderen(), EKLENTI_ID, durum);
    const soz = icerikIletisiniIsle({ tur: 'uyumu_gor' }, gonderen(), EKLENTI_ID, durum);
    expect(s.chrome.sidePanel.open).toHaveBeenCalledWith({ tabId: 5 });
    await soz;
  });
});
