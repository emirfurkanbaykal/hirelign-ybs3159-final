import { afterEach, describe, expect, it } from 'vitest';
import {
  betikKimligi,
  kayitlariEsitle,
  secilenSiteler,
  siteEkle,
  siteKaldir,
  SITELER,
} from '../../../src/lib/siteler/siteler';
import { sahteChromeKur } from './sahte-chrome';
import { vi } from 'vitest';

// F4 (kırmızı iskelet, architect): site listesi, isteğe bağlı izinler, içerik betiği kaydı.
// F4-AC-2 … F4-AC-8 (spec/F4-SPEC.md §3.1). Gerçek site yok, ağ yok.

const KARIYER_KOKEN = 'https://*.kariyer.net/*';
const LINKEDIN_KOKEN = 'https://*.linkedin.com/*';
const KARIYER_KAYDI = {
  id: 'hirelign-dugme-kariyernet',
  matches: ['https://*.kariyer.net/is-ilani/*'],
  js: ['dugme.js'],
  runAt: 'document_idle',
  allFrames: false,
  persistAcrossSessions: true,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('SITELER (AC-2)', () => {
  it('sıra, adlar, kökenler, betik adresleri ve uyarı birebir', () => {
    expect(SITELER.map((s) => s.kimlik)).toEqual(['linkedin', 'kariyernet', 'youthall', 'indeed']);
    expect(SITELER.map((s) => s.ad)).toEqual(['LinkedIn', 'Kariyer.net', 'Youthall', 'Indeed']);
    expect(Object.fromEntries(SITELER.map((s) => [s.kimlik, [...s.izinKokenleri]]))).toEqual({
      linkedin: [LINKEDIN_KOKEN],
      kariyernet: [KARIYER_KOKEN],
      youthall: ['https://*.youthall.com/*'],
      indeed: ['https://*.indeed.com/*'],
    });
    expect(Object.fromEntries(SITELER.map((s) => [s.kimlik, [...s.betikAdresleri]]))).toEqual({
      linkedin: ['https://*.linkedin.com/jobs/*'],
      kariyernet: ['https://*.kariyer.net/is-ilani/*'],
      youthall: ['https://*.youthall.com/*'],
      indeed: ['https://*.indeed.com/viewjob*'],
    });
    expect(SITELER.filter((s) => s.uyari).map((s) => s.kimlik)).toEqual(['linkedin']);
    expect(betikKimligi('kariyernet')).toBe('hirelign-dugme-kariyernet');
    expect(betikKimligi('linkedin')).toBe('hirelign-dugme-linkedin');
  });
});

describe('siteEkle (AC-3)', () => {
  it('ilk chrome çağrısı izin isteği ve fonksiyon döndüğü anda yapılmış (kullanıcı hareketi korunur)', async () => {
    const s = sahteChromeKur();
    const soz = siteEkle('kariyernet');
    // Hiçbir await beklenmeden: izin isteği senkron olarak gitmiş olmalı.
    expect(s.chrome.permissions.request).toHaveBeenCalledTimes(1);
    expect(s.chrome.permissions.request).toHaveBeenCalledWith({ origins: [KARIYER_KOKEN] });
    expect(s.cagrilar[0]).toBe('permissions.request');
    await expect(soz).resolves.toEqual({ ok: true });
  });

  it('izin verilince betik birebir bu kayıtla kaydedilir', async () => {
    const s = sahteChromeKur();
    await siteEkle('kariyernet');
    expect(s.kayitlar.get('hirelign-dugme-kariyernet')).toEqual(KARIYER_KAYDI);
    expect(s.kayitlar.size).toBe(1);
  });

  it('zaten izinli ve kayıtlı sitede yeniden ekleme hata vermez, ikinci kayıt yok', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN], kayitlar: [KARIYER_KAYDI] });
    await expect(siteEkle('kariyernet')).resolves.toEqual({ ok: true });
    expect(s.kayitlar.size).toBe(1);
    expect(s.chrome.scripting.registerContentScripts).not.toHaveBeenCalled();
  });
});

describe('siteEkle ret ve hata (AC-4)', () => {
  it('izin reddedilince reddedildi döner, betik kaydı yapılmaz', async () => {
    const s = sahteChromeKur({ izinCevabi: false });
    await expect(siteEkle('kariyernet')).resolves.toEqual({ ok: false, neden: 'reddedildi' });
    expect(s.chrome.scripting.registerContentScripts).not.toHaveBeenCalled();
    expect(s.kayitlar.size).toBe(0);
  });

  it('kayıt hata verince kayit_hatasi döner ve izin geri alınır', async () => {
    const s = sahteChromeKur({ kayitHatasi: true });
    await expect(siteEkle('kariyernet')).resolves.toEqual({ ok: false, neden: 'kayit_hatasi' });
    expect(s.chrome.permissions.remove).toHaveBeenCalledWith({ origins: [KARIYER_KOKEN] });
    expect(s.izinler.has(KARIYER_KOKEN)).toBe(false);
  });
});

describe('LinkedIn uyarı kabulü (AC-5)', () => {
  it('kabul yoksa izin istenmez', async () => {
    const s = sahteChromeKur();
    await expect(siteEkle('linkedin')).resolves.toEqual({
      ok: false,
      neden: 'uyari_kabul_edilmedi',
    });
    await expect(siteEkle('linkedin', { uyariKabul: false })).resolves.toEqual({
      ok: false,
      neden: 'uyari_kabul_edilmedi',
    });
    expect(s.chrome.permissions.request).not.toHaveBeenCalled();
    expect(s.cagrilar).toEqual([]);
  });

  it('kabulle LinkedIn kökeniyle senkron izin ister', async () => {
    const s = sahteChromeKur();
    const soz = siteEkle('linkedin', { uyariKabul: true });
    expect(s.chrome.permissions.request).toHaveBeenCalledWith({ origins: [LINKEDIN_KOKEN] });
    await expect(soz).resolves.toEqual({ ok: true });
    expect(s.kayitlar.get('hirelign-dugme-linkedin')?.matches).toEqual([
      'https://*.linkedin.com/jobs/*',
    ]);
  });
});

describe('siteKaldir (AC-6)', () => {
  it('betik kaydını ve izni kaldırır', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN], kayitlar: [KARIYER_KAYDI] });
    await siteKaldir('kariyernet');
    expect(s.chrome.scripting.unregisterContentScripts).toHaveBeenCalledWith({
      ids: ['hirelign-dugme-kariyernet'],
    });
    expect(s.chrome.permissions.remove).toHaveBeenCalledWith({ origins: [KARIYER_KOKEN] });
    expect(s.kayitlar.size).toBe(0);
    expect(s.izinler.size).toBe(0);
  });

  it('kayıtlı betik yokken de hata vermez', async () => {
    sahteChromeKur({ izinler: [KARIYER_KOKEN] });
    await expect(siteKaldir('kariyernet')).resolves.toBeUndefined();
  });
});

describe('kayitlariEsitle ve secilenSiteler (AC-7)', () => {
  it('izinli-kayıtsızı kaydeder, izinsiz-kayıtlıyı siler, izinsizi kaydetmez', async () => {
    const indeedKaydi = { ...KARIYER_KAYDI, id: 'hirelign-dugme-indeed', matches: ['https://*.indeed.com/viewjob*'] };
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN], kayitlar: [indeedKaydi] });
    await kayitlariEsitle();
    expect([...s.kayitlar.keys()]).toEqual(['hirelign-dugme-kariyernet']);
    expect(s.kayitlar.get('hirelign-dugme-kariyernet')).toEqual(KARIYER_KAYDI);
  });

  it('ikinci çağrı yeni kayıt yapmaz (idempotent)', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN] });
    await kayitlariEsitle();
    await kayitlariEsitle();
    expect(s.chrome.scripting.registerContentScripts).toHaveBeenCalledTimes(1);
    expect(s.kayitlar.size).toBe(1);
  });

  it('iki eşzamanlı çağrı hata vermez ve tek kayıt bırakır', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN, 'https://*.indeed.com/*'] });
    await expect(Promise.all([kayitlariEsitle(), kayitlariEsitle()])).resolves.toBeDefined();
    expect([...s.kayitlar.keys()].sort()).toEqual([
      'hirelign-dugme-indeed',
      'hirelign-dugme-kariyernet',
    ]);
  });

  it('dışarıdan kaldırılan izinde kayıt silinir', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN], kayitlar: [KARIYER_KAYDI] });
    s.izniDisaridanKaldir(KARIYER_KOKEN);
    await kayitlariEsitle();
    expect(s.kayitlar.size).toBe(0);
  });

  it('secilenSiteler izinli siteleri SITELER sırasıyla döner', async () => {
    sahteChromeKur({ izinler: ['https://*.indeed.com/*', LINKEDIN_KOKEN] });
    await expect(secilenSiteler()).resolves.toEqual(['linkedin', 'indeed']);
  });
});

describe('depolama ve ağ yok (AC-8)', () => {
  it('hiçbir işlem chrome.storage ya da fetch çağırmaz', async () => {
    const s = sahteChromeKur({ izinler: [LINKEDIN_KOKEN] });
    await siteEkle('kariyernet');
    await siteEkle('linkedin', { uyariKabul: true });
    await secilenSiteler();
    await kayitlariEsitle();
    await siteKaldir('kariyernet');
    for (const alan of [s.chrome.storage.local, s.chrome.storage.session, s.chrome.storage.sync]) {
      expect(alan.get).not.toHaveBeenCalled();
      expect(alan.set).not.toHaveBeenCalled();
      expect(alan.remove).not.toHaveBeenCalled();
    }
    expect(s.fetch).not.toHaveBeenCalled();
  });
});
