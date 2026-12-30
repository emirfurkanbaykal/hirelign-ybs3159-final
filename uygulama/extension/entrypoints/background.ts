import { z } from 'zod';
import {
  AnalizBittiMesajiSemasi,
  PANEL_PORT_ADI,
  e2eTiklaMesajiSemasi,
  OkumaSonucunuAlMesajiSemasi,
  ReadResultSemasi,
  YeniOkumaAlindiMesajiSemasi,
  type OkumaKaydi,
} from '../src/lib/mesajlar';
import { kayitBaglantisi } from '../src/lib/kayit/baglanti';
import { getPageSupportStatus } from '../src/lib/reading/domain';
import { IcerikIletisiSemasi } from '../src/lib/otomatik/iletiler';
import { OTOMATIK_METNI, ROZET_METNI } from '../src/lib/otomatik/metin';
import { adresinSitesi } from '../src/lib/otomatik/tanima';
import { kayitlariEsitle, secilenSiteler } from '../src/lib/siteler/siteler';

export { PANEL_PORT_ADI };

export const MESGUL_ZAMAN_ASIMI_MS = 90_000;

const BosMesajSemasi = z.object({
  tur: z.string().min(1),
});

export interface ArkaPlanDurumu {
  okumaSonuclari: Map<number, OkumaKaydi>;
  mesgulSekmeler: Map<number, ReturnType<typeof setTimeout>>;
  panelSekmeleri: Map<chrome.runtime.Port, Set<number>>;
  /** Adayın seçtiği (izin verdiği) siteler; null = bilinmiyor. İzin olayında sıfırlanır. */
  seciliSiteler: Set<string> | null;
}

export type ArkaPlanYaniti =
  | { ok: false; kod: string }
  | { ok: true; kayit?: OkumaKaydi | null };

export function arkaPlanDurumuOlustur(): ArkaPlanDurumu {
  return {
    okumaSonuclari: new Map(),
    mesgulSekmeler: new Map(),
    panelSekmeleri: new Map(),
    seciliSiteler: null,
  };
}

const varsayilanDurum = arkaPlanDurumuOlustur();

function mesgulTemizle(sekmeId: number, durum: ArkaPlanDurumu): void {
  const zamanlayici = durum.mesgulSekmeler.get(sekmeId);
  if (zamanlayici !== undefined) {
    clearTimeout(zamanlayici);
    durum.mesgulSekmeler.delete(sekmeId);
  }
}

function mesgulYap(sekmeId: number, durum: ArkaPlanDurumu): void {
  mesgulTemizle(sekmeId, durum);
  const zamanlayici = setTimeout(() => {
    durum.mesgulSekmeler.delete(sekmeId);
    durum.okumaSonuclari.delete(sekmeId);
  }, MESGUL_ZAMAN_ASIMI_MS);
  durum.mesgulSekmeler.set(sekmeId, zamanlayici);
}

function sekmeDurumunuTemizle(sekmeId: number, durum: ArkaPlanDurumu): void {
  mesgulTemizle(sekmeId, durum);
  durum.okumaSonuclari.delete(sekmeId);
}

function yeniOkumaOnaylandiMi(yanit: unknown): boolean {
  if (yanit === true) return true;
  if (typeof yanit !== 'object' || yanit === null) return false;
  const nesne = yanit as { ok?: unknown; alindi?: unknown };
  return nesne.ok === true || nesne.alindi === true;
}

function yeniOkumaYayinla(kayit: OkumaKaydi, durum: ArkaPlanDurumu): void {
  try {
    const sonuc = chrome.runtime?.sendMessage?.({
      tur: 'yeni_okuma',
      kayit,
    });
    void Promise.resolve(sonuc)
      .then((yanit) => {
        if (
          yeniOkumaOnaylandiMi(yanit) &&
          durum.okumaSonuclari.get(kayit.sekmeId) === kayit
        ) {
          durum.okumaSonuclari.delete(kayit.sekmeId);
        }
      })
      .catch(() => {
        // Panel henüz dinlemiyorsa hata yutulur; panel açılınca okuma_sonucunu_al ile ister.
      });
  } catch {
    // sendMessage senkron hata verirse sessizce yoksayılır.
  }
}

export async function simgeTiklandi(
  sekme: chrome.tabs.Tab,
  durum: ArkaPlanDurumu = varsayilanDurum,
): Promise<void> {
  const sekmeId = sekme.id;
  if (typeof sekmeId !== 'number') return;

  // Kullanıcı hareketini korumak için sidePanel.open hiçbir await'ten önce çağrılır.
  try {
    void chrome.sidePanel?.open?.({ tabId: sekmeId })?.catch?.(() => {
      // Desteklenmeyen ortamlarda ya da kapanmış sekmede sessizce yoksayılır.
    });
  } catch {
    // sidePanel.open senkron hata fırlatırsa akış kilitlenmez.
  }

  if (durum.mesgulSekmeler.has(sekmeId)) {
    return;
  }

  const destek = getPageSupportStatus(sekme.url ?? '');
  if (!destek.supported) {
    const kayit: OkumaKaydi = {
      durum: 'desteklenmeyen_sayfa',
      sekmeId,
      neden: destek.reason,
      sonuc: {
        source: 'unsupported',
        title: null,
        company: null,
        text: '',
        domain: 'unknown',
        reason: destek.reason,
      },
    };
    durum.okumaSonuclari.set(sekmeId, kayit);
    yeniOkumaYayinla(kayit, durum);
    return;
  }

  mesgulYap(sekmeId, durum);

  try {
    const sonuclar = await chrome.scripting.executeScript({
      target: { tabId: sekmeId },
      files: ['reader.js'],
    });

    if (!durum.mesgulSekmeler.has(sekmeId)) {
      return;
    }

    const hamSonuc = sonuclar?.[0]?.result;
    const dogrulanan = ReadResultSemasi.safeParse(hamSonuc);
    if (!dogrulanan.success) {
      mesgulTemizle(sekmeId, durum);
      const hataKaydi: OkumaKaydi = {
        durum: 'okuma_hatasi',
        sekmeId,
        kod: 'okuma_basarisiz',
      };
      durum.okumaSonuclari.set(sekmeId, hataKaydi);
      yeniOkumaYayinla(hataKaydi, durum);
      return;
    }

    const sonuc = dogrulanan.data;
    if (sonuc.source === 'unsupported') {
      mesgulTemizle(sekmeId, durum);
      const kayit: OkumaKaydi = {
        durum: 'desteklenmeyen_sayfa',
        sekmeId,
        neden: sonuc.reason,
        sonuc,
      };
      durum.okumaSonuclari.set(sekmeId, kayit);
      yeniOkumaYayinla(kayit, durum);
      return;
    }

    if (sonuc.source === 'empty') {
      mesgulTemizle(sekmeId, durum);
    }

    const kayit: OkumaKaydi = {
      durum: 'hazir',
      sekmeId,
      baglanti: kayitBaglantisi(sekme.url),
      sonuc,
    };
    durum.okumaSonuclari.set(sekmeId, kayit);
    yeniOkumaYayinla(kayit, durum);
  } catch {
    if (!durum.mesgulSekmeler.has(sekmeId)) {
      return;
    }
    mesgulTemizle(sekmeId, durum);
    const hataKaydi: OkumaKaydi = {
      durum: 'okuma_hatasi',
      sekmeId,
      kod: 'okuma_basarisiz',
    };
    durum.okumaSonuclari.set(sekmeId, hataKaydi);
    yeniOkumaYayinla(hataKaydi, durum);
  }
}

async function e2eSekmeTikla(
  sekmeId: number,
  durum: ArkaPlanDurumu,
): Promise<ArkaPlanYaniti> {
  try {
    const sekme = await chrome.tabs.get(sekmeId);
    await simgeTiklandi(sekme, durum);
    return { ok: true };
  } catch {
    return { ok: false, kod: 'sekme_bulunamadi' };
  }
}

/** Yalnızca bu eklentinin kendi sayfalarından (yan panel, ayarlar) gelen mesajlar kabul edilir. */
export function guvenilirGonderen(
  gonderen: chrome.runtime.MessageSender,
  eklentiId: string,
): boolean {
  if (gonderen.id !== eklentiId) return false;
  if (gonderen.tab === undefined) return true;
  if (import.meta.env.WXT_E2E === '1') {
    return (
      typeof gonderen.url === 'string' &&
      gonderen.url.startsWith(`chrome-extension://${eklentiId}/`)
    );
  }
  return false;
}

export function mesajiIsle(
  mesaj: unknown,
  gonderen: chrome.runtime.MessageSender,
  eklentiId: string,
  durum: ArkaPlanDurumu = varsayilanDurum,
): ArkaPlanYaniti | null {
  if (!guvenilirGonderen(gonderen, eklentiId)) return null;
  const taban = BosMesajSemasi.safeParse(mesaj);
  if (!taban.success) return null;

  if (taban.data.tur === 'okuma_sonucunu_al') {
    const parsed = OkumaSonucunuAlMesajiSemasi.safeParse(mesaj);
    if (!parsed.success) return null;
    const kayit = durum.okumaSonuclari.get(parsed.data.sekmeId) ?? null;
    if (kayit !== null) {
      durum.okumaSonuclari.delete(parsed.data.sekmeId);
    }
    return { ok: true, kayit };
  }

  if (taban.data.tur === 'yeni_okuma_alindi') {
    const parsed = YeniOkumaAlindiMesajiSemasi.safeParse(mesaj);
    if (!parsed.success) return null;
    durum.okumaSonuclari.delete(parsed.data.sekmeId);
    return { ok: true };
  }

  if (taban.data.tur === 'analiz_bitti') {
    const parsed = AnalizBittiMesajiSemasi.safeParse(mesaj);
    if (!parsed.success) return null;
    sekmeDurumunuTemizle(parsed.data.sekmeId, durum);
    return { ok: true };
  }

  if (import.meta.env.WXT_E2E === '1' && taban.data.tur === 'e2e_tikla') {
    const parsed = e2eTiklaMesajiSemasi().safeParse(mesaj);
    if (!parsed.success) return null;
    void e2eSekmeTikla(parsed.data.sekmeId, durum);
    return { ok: true };
  }

  return { ok: false, kod: 'desteklenmeyen_mesaj' };
}

function panelKoptuTemizle(
  bagliSekmeler: Set<number> | undefined,
  durum: ArkaPlanDurumu,
): void {
  const digerPanelSekmeleri = new Set<number>();
  for (const sekmeler of durum.panelSekmeleri.values()) {
    for (const id of sekmeler) {
      digerPanelSekmeleri.add(id);
    }
  }

  const adaySekmeler =
    bagliSekmeler && bagliSekmeler.size > 0
      ? bagliSekmeler
      : new Set<number>([
          ...durum.mesgulSekmeler.keys(),
          ...durum.okumaSonuclari.keys(),
        ]);

  for (const sekmeId of adaySekmeler) {
    if (!digerPanelSekmeleri.has(sekmeId)) {
      sekmeDurumunuTemizle(sekmeId, durum);
    }
  }
}

export function panelBaglantisiniIsle(
  port: chrome.runtime.Port,
  eklentiId: string,
  durum: ArkaPlanDurumu = varsayilanDurum,
): boolean {
  if (port.name !== PANEL_PORT_ADI) {
    return false;
  }
  if (!port.sender || !guvenilirGonderen(port.sender, eklentiId)) {
    port.disconnect?.();
    return false;
  }

  durum.panelSekmeleri.set(port, new Set<number>());

  port.onMessage?.addListener((mesaj: unknown) => {
    const taban = BosMesajSemasi.safeParse(mesaj);
    if (!taban.success) return;

    if (
      taban.data.tur === 'okuma_sonucunu_al' ||
      taban.data.tur === 'analiz_bitti' ||
      taban.data.tur === 'yeni_okuma_alindi'
    ) {
      const hamSekmeId = (mesaj as { sekmeId?: unknown }).sekmeId;
      if (
        typeof hamSekmeId === 'number' &&
        Number.isInteger(hamSekmeId) &&
        hamSekmeId >= 0
      ) {
        durum.panelSekmeleri.get(port)?.add(hamSekmeId);
      }
    }

    const yanit = mesajiIsle(
      mesaj,
      port.sender as chrome.runtime.MessageSender,
      eklentiId,
      durum,
    );
    if (yanit) {
      try {
        port.postMessage?.(yanit);
      } catch {
        // Port kopmuşsa sessizce yoksayılır.
      }
    }
  });

  port.onDisconnect?.addListener(() => {
    const bagliSekmeler = durum.panelSekmeleri.get(port);
    durum.panelSekmeleri.delete(port);
    panelKoptuTemizle(bagliSekmeler, durum);
  });

  return true;
}

function rozetYaz(sekmeId: number, ilan: boolean): void {
  try {
    void Promise.resolve(
      chrome.action.setBadgeText({ tabId: sekmeId, text: ilan ? ROZET_METNI : '' }),
    ).catch(() => undefined);
    void Promise.resolve(
      chrome.action.setTitle({
        tabId: sekmeId,
        title: ilan ? OTOMATIK_METNI.rozetIpucu : OTOMATIK_METNI.varsayilanBaslik,
      }),
    ).catch(() => undefined);
  } catch {
    // Kapanmış sekmede rozet yazılamazsa yoksayılır.
  }
}

function icerikGonderenGecerli(gonderen: chrome.runtime.MessageSender, eklentiId: string): boolean {
  if (gonderen.id !== eklentiId) return false;
  if (typeof gonderen.tab?.id !== 'number') return false;
  if (gonderen.frameId !== 0) return false;
  const adres = gonderen.url;
  if (typeof adres !== 'string' || !adres.startsWith('https:')) return false;
  return adresinSitesi(adres) !== null;
}

/** Tanınan site aynı zamanda adayın seçtiği site mi (E98, AC-26)? Önbellek ılıksa eşzamanlıdır. */
function seciliSiteMi(site: string, durum: ArkaPlanDurumu): boolean | Promise<boolean> {
  if (durum.seciliSiteler) return durum.seciliSiteler.has(site);
  return secilenSiteler()
    .then((liste) => {
      durum.seciliSiteler = new Set(liste);
      return durum.seciliSiteler.has(site);
    })
    .catch(() => false);
}

/** İçerik betiğinden gelen iletiler (E98): yalnız seçili sitedeki üst çerçeve, yalnız iki ileti. */
export async function icerikIletisiniIsle(
  mesaj: unknown,
  gonderen: chrome.runtime.MessageSender,
  eklentiId: string,
  durum: ArkaPlanDurumu = varsayilanDurum,
): Promise<{ ok: true } | null> {
  if (!icerikGonderenGecerli(gonderen, eklentiId)) return null;
  const sekme = gonderen.tab as chrome.tabs.Tab & { id: number };
  const adres = gonderen.url as string;
  const parsed = IcerikIletisiSemasi.safeParse(mesaj);
  if (!parsed.success) return null;

  // Önbellek ılıksa await yok: "Uyumu gör" için sidePanel.open kullanıcı hareketi içinde kalır.
  const site = adresinSitesi(adres) as string;
  const secili = seciliSiteMi(site, durum);
  if (typeof secili !== 'boolean' && parsed.data.tur === 'uyumu_gor' && typeof sekme.id === 'number') {
    // Soğuk önbellek (MV3 service worker yeni uyandı): denetim await ister, kullanıcı hareketi
    // kaybolmasın diye panel önce açılır. İçerik betiği yalnız kayıtlı (seçili) sitede çalıştığından
    // bu yol pratikte seçili sitedir; seçili değilse panel boş kalır, okuma ve rozet yapılmaz.
    try {
      void chrome.sidePanel?.open?.({ tabId: sekme.id })?.catch?.(() => undefined);
    } catch {
      // senkron hata akışı kilitlemez
    }
  }
  if (!(typeof secili === 'boolean' ? secili : await secili)) return null;

  if (parsed.data.tur === 'ilan_sayfasi') {
    rozetYaz(sekme.id, parsed.data.ilan);
    return { ok: true };
  }

  await simgeTiklandi({ ...sekme, url: sekme.url || adres }, durum);
  return { ok: true };
}

export function sekmeGuncellendi(
  sekmeId: number,
  degisiklik: { status?: string; title?: string },
): void {
  if (degisiklik.status === 'loading') rozetYaz(sekmeId, false);
}

export function dinleyicileriKur(durum: ArkaPlanDurumu = varsayilanDurum): void {
  const esitle = () => {
    durum.seciliSiteler = null;
    void kayitlariEsitle().catch(() => undefined);
  };
  chrome.runtime?.onInstalled?.addListener(esitle);
  chrome.runtime?.onStartup?.addListener(esitle);
  chrome.permissions?.onAdded?.addListener(esitle);
  chrome.permissions?.onRemoved?.addListener(esitle);
  void Promise.resolve(chrome.action?.setBadgeBackgroundColor?.({ color: '#1a62ec' })).catch(
    () => undefined,
  );

  chrome.action.onClicked.addListener((sekme) => {
    void simgeTiklandi(sekme, durum);
  });

  chrome.tabs?.onRemoved?.addListener((sekmeId) => {
    sekmeDurumunuTemizle(sekmeId, durum);
  });

  chrome.tabs?.onUpdated?.addListener((sekmeId, degisiklik) => {
    sekmeGuncellendi(sekmeId, degisiklik);
  });

  chrome.runtime?.onConnect?.addListener((port) => {
    panelBaglantisiniIsle(port, chrome.runtime.id, durum);
  });

  chrome.runtime.onMessage.addListener((mesaj: unknown, gonderen, yanitla) => {
    if (import.meta.env.WXT_E2E === '1') {
      if (guvenilirGonderen(gonderen, chrome.runtime.id)) {
        const e2eSonuc = e2eTiklaMesajiSemasi().safeParse(mesaj);
        if (e2eSonuc.success) {
          void e2eSekmeTikla(e2eSonuc.data.sekmeId, durum).then(yanitla);
          return true;
        }
      }
    }

    const yanit = mesajiIsle(mesaj, gonderen, chrome.runtime.id, durum);
    if (yanit) {
      yanitla(yanit);
      return false;
    }
    if (!icerikGonderenGecerli(gonderen, chrome.runtime.id)) return false;
    void icerikIletisiniIsle(mesaj, gonderen, chrome.runtime.id, durum)
      .then((y) => {
        // Reddedilen iletide de kanal kapatılır (açık bırakılmaz).
        yanitla(y ?? undefined);
      })
      .catch(() => {
        yanitla(undefined);
      });
    return true;
  });
}

export default defineBackground(() => {
  dinleyicileriKur(varsayilanDurum);
});
