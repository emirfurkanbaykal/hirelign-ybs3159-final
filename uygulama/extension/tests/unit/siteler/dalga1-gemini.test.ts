import { afterEach, describe, expect, it, vi } from 'vitest';
import { kayitlariEsitle, siteEkle, siteKaldir } from '../../../src/lib/siteler/siteler';
import { bosalt, sahteChromeKur } from './sahte-chrome';

// F4 dalga 1 Gemini bulguları (A1, A2, A3). Ağ yok.

const KARIYER = 'https://*.kariyer.net/*';
const YOUTHALL = 'https://*.youthall.com/*';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('A1: siteKaldir sıraya girer', () => {
  it.each([0, 1, 2, 3, 4, 5, 6, 8])('süren eşitleme varken kaldırma yetim betik bırakmaz (%i tur sonra)', async (tur) => {
    const s = sahteChromeKur({ izinler: [KARIYER] });
    const esitle = kayitlariEsitle();
    await bosalt(tur);
    const kaldir = siteKaldir('kariyernet');
    await Promise.allSettled([esitle, kaldir]);
    expect(s.izinler.has(KARIYER)).toBe(false);
    expect([...s.kayitlar.keys()]).toEqual([]);
  });
});

describe('A2: eşitleme site başına hatayı yalıtır', () => {
  it('bir sitenin kaydı patlasa diğer site yine kaydedilir', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER, YOUTHALL] });
    const gercek = s.chrome.scripting.registerContentScripts.getMockImplementation()!;
    s.chrome.scripting.registerContentScripts.mockImplementation(async (liste) => {
      if (liste.some((k) => k.id === 'hirelign-dugme-kariyernet')) throw new Error('bozuk');
      return gercek(liste);
    });
    await expect(kayitlariEsitle()).rejects.toThrow();
    expect(s.kayitlar.has('hirelign-dugme-youthall')).toBe(true);
  });

  it('başka sitenin hatası bu sitenin eklenmesini geri aldırmaz', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER] });
    const gercek = s.chrome.scripting.registerContentScripts.getMockImplementation()!;
    s.chrome.scripting.registerContentScripts.mockImplementation(async (liste) => {
      if (liste.some((k) => k.id === 'hirelign-dugme-kariyernet')) throw new Error('bozuk');
      return gercek(liste);
    });
    const sonuc = await siteEkle('youthall');
    expect(sonuc).toEqual({ ok: true });
    expect(s.izinler.has(YOUTHALL)).toBe(true);
  });
});

describe('A3: permissions.request fırlatırsa', () => {
  it('reddedildi sonucu döner, kayıt yapılmaz', async () => {
    const s = sahteChromeKur();
    s.chrome.permissions.request.mockImplementation(() => Promise.reject(new Error('hareket yok')));
    await expect(siteEkle('kariyernet')).resolves.toEqual({ ok: false, neden: 'reddedildi' });
    expect(s.chrome.scripting.registerContentScripts).not.toHaveBeenCalled();
  });

  it('eşzamanlı fırlatırsa da reddedildi döner', async () => {
    const s = sahteChromeKur();
    s.chrome.permissions.request.mockImplementation(() => {
      throw new Error('eşzamanlı');
    });
    await expect(siteEkle('kariyernet')).resolves.toEqual({ ok: false, neden: 'reddedildi' });
  });
});
