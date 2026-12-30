// F4-T1: okuma siteleri, isteğe bağlı izinler, içerik betiği kaydı (E94).
// chrome.storage ve fetch kullanılmaz (AC-8): kaynak doğruluk Chrome'un izinleridir.

export type Kimlik = 'linkedin' | 'kariyernet' | 'youthall' | 'indeed';

export interface Site {
  kimlik: Kimlik;
  ad: string;
  izinKokenleri: readonly string[];
  betikAdresleri: readonly string[];
  uyari: boolean;
}

export const SITELER: readonly Site[] = [
  {
    kimlik: 'linkedin',
    ad: 'LinkedIn',
    izinKokenleri: ['https://*.linkedin.com/*'],
    betikAdresleri: ['https://*.linkedin.com/jobs/*'],
    uyari: true,
  },
  {
    kimlik: 'kariyernet',
    ad: 'Kariyer.net',
    izinKokenleri: ['https://*.kariyer.net/*'],
    betikAdresleri: ['https://*.kariyer.net/is-ilani/*'],
    uyari: false,
  },
  {
    kimlik: 'youthall',
    ad: 'Youthall',
    izinKokenleri: ['https://*.youthall.com/*'],
    betikAdresleri: ['https://*.youthall.com/*'],
    uyari: false,
  },
  {
    kimlik: 'indeed',
    ad: 'Indeed',
    izinKokenleri: ['https://*.indeed.com/*'],
    betikAdresleri: ['https://*.indeed.com/viewjob*'],
    uyari: false,
  },
];

export type EkleSonucu =
  | { ok: true }
  | { ok: false; neden: 'reddedildi' | 'kayit_hatasi' | 'uyari_kabul_edilmedi' };

export function betikKimligi(k: Kimlik): string {
  return `hirelign-dugme-${k}`;
}

function siteBul(k: Kimlik): Site {
  const s = SITELER.find((x) => x.kimlik === k);
  if (!s) throw new Error(`Bilinmeyen site: ${k}`);
  return s;
}

async function kayitliMi(k: Kimlik): Promise<boolean> {
  const liste = await chrome.scripting.getRegisteredContentScripts({ ids: [betikKimligi(k)] });
  return liste.length > 0;
}

async function bireyEsitle(s: Site): Promise<void> {
  const izinli = await chrome.permissions.contains({ origins: [...s.izinKokenleri] });
  const kayitli = await kayitliMi(s.kimlik);
  const id = betikKimligi(s.kimlik);
  if (izinli && !kayitli) {
    try {
      await chrome.scripting.registerContentScripts([
        {
          id,
          matches: [...s.betikAdresleri],
          js: ['dugme.js'],
          runAt: 'document_idle',
          allFrames: false,
          persistAcrossSessions: true,
        },
      ]);
    } catch (hata) {
      // Eşzamanlı çağrı kaydetmiş olabilir: kayıtlıysa hata yutulur.
      if (!(await kayitliMi(s.kimlik))) throw hata;
    }
  } else if (!izinli && kayitli) {
    try {
      await chrome.scripting.unregisterContentScripts({ ids: [id] });
    } catch (hata) {
      if (await kayitliMi(s.kimlik)) throw hata;
    }
  }
}

let sira: Promise<unknown> = Promise.resolve();

function siraya<T>(is: () => Promise<T>): Promise<T> {
  const sonuc = sira.then(is);
  sira = sonuc.catch(() => undefined);
  return sonuc;
}

export function kayitlariEsitle(): Promise<void> {
  return siraya(async () => {
    // Bir sitenin hatası diğerlerini durdurmaz; ilk hata sonda iletilir.
    let ilkHata: unknown;
    let hataVar = false;
    for (const s of SITELER) {
      try {
        await bireyEsitle(s);
      } catch (hata) {
        if (!hataVar) ilkHata = hata;
        hataVar = true;
      }
    }
    if (hataVar) throw ilkHata;
  });
}

export function siteEkle(k: Kimlik, secenek?: { uyariKabul?: boolean }): Promise<EkleSonucu> {
  const s = siteBul(k);
  if (s.uyari && secenek?.uyariKabul !== true) {
    return Promise.resolve({ ok: false, neden: 'uyari_kabul_edilmedi' });
  }
  // İlk iş, hiçbir await'ten önce: kullanıcı hareketi korunur.
  let istek: Promise<boolean>;
  try {
    istek = chrome.permissions.request({ origins: [...s.izinKokenleri] }).catch(() => false);
  } catch {
    istek = Promise.resolve(false);
  }
  return (async (): Promise<EkleSonucu> => {
    if (!(await istek)) return { ok: false, neden: 'reddedildi' };
    let kayitli = false;
    try {
      // Başka sitenin eşitleme hatası bu sitenin sonucunu bozmaz: yalnız bu sitenin kaydına bakılır.
      await kayitlariEsitle().catch(() => undefined);
      kayitli = await kayitliMi(k);
    } catch {
      kayitli = false;
    }
    if (!kayitli) {
      await chrome.permissions.remove({ origins: [...s.izinKokenleri] }).catch(() => false);
      return { ok: false, neden: 'kayit_hatasi' };
    }
    return { ok: true };
  })();
}

export function siteKaldir(k: Kimlik): Promise<void> {
  const s = siteBul(k);
  return siraya(async () => {
    try {
      await chrome.scripting.unregisterContentScripts({ ids: [betikKimligi(k)] });
    } catch {
      // Kayıtlı betik yoksa sorun değil.
    }
    await chrome.permissions.remove({ origins: [...s.izinKokenleri] });
  });
}

export async function secilenSiteler(): Promise<Kimlik[]> {
  const sonuc: Kimlik[] = [];
  for (const s of SITELER) {
    if (await chrome.permissions.contains({ origins: [...s.izinKokenleri] })) sonuc.push(s.kimlik);
  }
  return sonuc;
}
