import { vi } from 'vitest';

// F4 test yardımcısı (architect): izin ve içerik betiği kaydı durumunu tutan sahte chrome.
// Gerçek Chrome davranışı: aynı kimlikle ikinci kayıt "Duplicate script ID" hatası,
// olmayan kimliği silmek hata verir. Hiçbir ağ çağrısı yok; fetch yalnız gözlemlenir.

export interface SahteKayit {
  id: string;
  matches?: string[];
  js?: string[];
  runAt?: string;
  allFrames?: boolean;
  persistAcrossSessions?: boolean;
}

export interface SahteChromeSecenek {
  /** Başlangıçta verilmiş köken izinleri. */
  izinler?: string[];
  /** Başlangıçta kayıtlı içerik betikleri. */
  kayitlar?: SahteKayit[];
  /** permissions.request cevabı (varsayılan true: izin verildi). */
  izinCevabi?: boolean;
  /** registerContentScripts her çağrıda hata versin mi. */
  kayitHatasi?: boolean;
}

export function sahteChromeKur(secenek: SahteChromeSecenek = {}) {
  const izinler = new Set<string>(secenek.izinler ?? []);
  const kayitlar = new Map<string, SahteKayit>();
  for (const k of secenek.kayitlar ?? []) kayitlar.set(k.id, { ...k });
  const durum = { izinCevabi: secenek.izinCevabi ?? true, kayitHatasi: secenek.kayitHatasi ?? false };
  /** Çağrı sırası: ['permissions.request', 'scripting.registerContentScripts', …] */
  const cagrilar: string[] = [];

  const dinleyiciKumesi = () => {
    const dinleyiciler: Array<(...a: any[]) => unknown> = [];
    return {
      dinleyiciler,
      addListener: vi.fn((f: (...a: any[]) => unknown) => {
        dinleyiciler.push(f);
      }),
      removeListener: vi.fn(),
      hasListener: vi.fn(() => false),
    };
  };

  const permissions = {
    request: vi.fn((istek: { origins?: string[] }) => {
      cagrilar.push('permissions.request');
      if (durum.izinCevabi) for (const o of istek.origins ?? []) izinler.add(o);
      return Promise.resolve(durum.izinCevabi);
    }),
    remove: vi.fn((istek: { origins?: string[] }) => {
      cagrilar.push('permissions.remove');
      let vardi = false;
      for (const o of istek.origins ?? []) vardi = izinler.delete(o) || vardi;
      return Promise.resolve(vardi);
    }),
    contains: vi.fn((istek: { origins?: string[] }) => {
      cagrilar.push('permissions.contains');
      return Promise.resolve((istek.origins ?? []).every((o) => izinler.has(o)));
    }),
    getAll: vi.fn(() => {
      cagrilar.push('permissions.getAll');
      return Promise.resolve({ origins: [...izinler], permissions: [] });
    }),
    onAdded: dinleyiciKumesi(),
    onRemoved: dinleyiciKumesi(),
  };

  const scripting = {
    registerContentScripts: vi.fn(async (liste: SahteKayit[]) => {
      cagrilar.push('scripting.registerContentScripts');
      await Promise.resolve();
      if (durum.kayitHatasi) throw new Error('Kayıt hatası (sahte)');
      for (const k of liste) {
        if (kayitlar.has(k.id)) throw new Error(`Duplicate script ID '${k.id}'`);
      }
      for (const k of liste) kayitlar.set(k.id, { ...k });
    }),
    unregisterContentScripts: vi.fn(async (filtre?: { ids?: string[] }) => {
      cagrilar.push('scripting.unregisterContentScripts');
      await Promise.resolve();
      const ids = filtre?.ids ?? [...kayitlar.keys()];
      for (const id of ids) {
        if (!kayitlar.has(id)) throw new Error(`Nonexistent script ID '${id}'`);
      }
      for (const id of ids) kayitlar.delete(id);
    }),
    getRegisteredContentScripts: vi.fn(async (filtre?: { ids?: string[] }) => {
      cagrilar.push('scripting.getRegisteredContentScripts');
      await Promise.resolve();
      const hepsi = [...kayitlar.values()].map((k) => ({ ...k }));
      return filtre?.ids ? hepsi.filter((k) => filtre.ids!.includes(k.id)) : hepsi;
    }),
    executeScript: vi.fn().mockResolvedValue([]),
  };

  const storageAlani = () => ({
    get: vi.fn().mockResolvedValue({}),
    set: vi.fn().mockResolvedValue(undefined),
    remove: vi.fn().mockResolvedValue(undefined),
    clear: vi.fn().mockResolvedValue(undefined),
  });

  const chromeSahte = {
    permissions,
    scripting,
    storage: { local: storageAlani(), session: storageAlani(), sync: storageAlani() },
    runtime: {
      id: 'eklenti-kimligi',
      openOptionsPage: vi.fn().mockResolvedValue(undefined),
      sendMessage: vi.fn().mockResolvedValue(undefined),
      onInstalled: dinleyiciKumesi(),
      onStartup: dinleyiciKumesi(),
      onMessage: dinleyiciKumesi(),
      onConnect: dinleyiciKumesi(),
    },
  };
  const fetchSahte = vi.fn(() => Promise.reject(new Error('F4 testinde ağ yok')));

  vi.stubGlobal('chrome', chromeSahte);
  vi.stubGlobal('fetch', fetchSahte);

  return {
    chrome: chromeSahte,
    fetch: fetchSahte,
    izinler,
    kayitlar,
    cagrilar,
    durum,
    /** Dışarıdan (ör. chrome://extensions) izin kaldırma. */
    izniDisaridanKaldir(origin: string) {
      izinler.delete(origin);
    },
  };
}

export type SahteChrome = ReturnType<typeof sahteChromeKur>;

/** Bekleyen tüm mikro görevleri boşaltır. */
export async function bosalt(tur = 10): Promise<void> {
  for (let i = 0; i < tur; i += 1) await Promise.resolve();
}
