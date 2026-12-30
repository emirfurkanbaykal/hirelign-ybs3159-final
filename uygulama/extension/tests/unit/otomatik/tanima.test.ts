import { readFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  adresinSitesi,
  ilanAdresiSitesi,
  ilanSayfasiMi,
  SITE_KIMLIKLERI,
} from '../../../src/lib/otomatik/tanima';

// F4 (kırmızı iskelet, architect): ilan sayfası tanıma. Metin okunmaz, yalnız adres + öğe varlığı.
// F4-AC-14, F4-AC-15, F4-AC-16 (spec/F4-SPEC.md §4.1). Kurgusal adresler ve sayfalar.

const SAYFALAR = path.resolve(__dirname, '../../fixtures/pages');
const sayfa = (ad: string): Document =>
  new DOMParser().parseFromString(readFileSync(path.join(SAYFALAR, `${ad}.html`), 'utf-8'), 'text/html');

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ilanAdresiSitesi (AC-14)', () => {
  it('site kimlikleri E14 sırasıyla', () => {
    expect([...SITE_KIMLIKLERI]).toEqual(['linkedin', 'kariyernet', 'youthall', 'indeed']);
  });

  it.each([
    ['https://www.linkedin.com/jobs/view/3912345678/', 'linkedin'],
    ['https://tr.linkedin.com/jobs/view/100', 'linkedin'],
    ['https://www.linkedin.com/jobs/view/veri-analisti-at-ornek-veri-a-s-3912345678', 'linkedin'],
    ['https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567', 'kariyernet'],
    ['https://www.youthall.com/tr/ilan/300', 'youthall'],
    ['https://tr.indeed.com/viewjob?jk=abc123', 'indeed'],
  ])('ilan: %s → %s', (url, site) => {
    expect(ilanAdresiSitesi(url)).toBe(site);
  });

  it.each([
    'https://www.linkedin.com/jobs/search/?currentJobId=3912345678&keywords=veri',
    'https://www.linkedin.com/feed/',
    'https://www.linkedin.com/jobs/collections/recommended/?currentJobId=3912345678',
    'https://www.linkedin.com/jobs/',
    'https://www.kariyer.net/is-ilanlari',
    'https://www.kariyer.net/',
    'https://tr.indeed.com/jobs?q=veri+analisti',
    'https://tr.indeed.com/viewjob',
    'https://tr.indeed.com/viewjob?jk=',
    'https://www.youthall.com/',
    'https://www.youthall.com/tr',
    'http://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567',
    'https://kariyer.net.ornek-veri.com.tr/is-ilani/1',
    'https://ornekkariyer.net/is-ilani/1',
    'https://www.ornek-veri.com.tr/ilan/1',
    'chrome://extensions',
    'bozuk adres',
    '',
  ])('ilan değil: %s', (url) => {
    expect(ilanAdresiSitesi(url)).toBeNull();
  });

  it('adresinSitesi yalnız ana bilgisayara bakar', () => {
    expect(adresinSitesi('https://www.linkedin.com/feed/')).toBe('linkedin');
    expect(adresinSitesi('https://tr.indeed.com/jobs?q=veri')).toBe('indeed');
    expect(adresinSitesi('https://www.kariyer.net/')).toBe('kariyernet');
    expect(adresinSitesi('https://youthall.com/tr')).toBe('youthall');
    expect(adresinSitesi('http://www.kariyer.net/')).toBeNull();
    expect(adresinSitesi('https://ornekkariyer.net/')).toBeNull();
    expect(adresinSitesi('https://kariyer.net.ornek-veri.com.tr/')).toBeNull();
    expect(adresinSitesi('chrome://extensions')).toBeNull();
    expect(adresinSitesi('bozuk adres')).toBeNull();
  });
});

describe('ilanSayfasiMi (AC-15)', () => {
  it.each([
    ['linkedin', 'https://tr.linkedin.com/jobs/view/100'],
    ['kariyernet', 'https://www.kariyer.net/is-ilani/200'],
    ['youthall', 'https://www.youthall.com/tr/ilan/300'],
    ['indeed', 'https://tr.indeed.com/viewjob?jk=400'],
  ])('%s adaptör sayfası kendi ilan adresinde ilan', (ad, url) => {
    expect(ilanSayfasiMi(sayfa(ad), url)).toBe(true);
  });

  it('Kariyer.net sayfası liste adresinde ilan değil', () => {
    expect(ilanSayfasiMi(sayfa('kariyernet'), 'https://www.kariyer.net/is-ilanlari')).toBe(false);
  });

  it('ilan adresinde ama işaretsiz sayfa ilan değil', () => {
    const doc = new DOMParser().parseFromString(
      '<html><body><h1>İlan yayından kaldırıldı</h1><p>Örnek Veri A.Ş.</p></body></html>',
      'text/html',
    );
    expect(ilanSayfasiMi(doc, 'https://www.kariyer.net/is-ilani/200')).toBe(false);
  });

  it('seçili olmayan sitedeki genel ilan sayfası ilan değil', () => {
    expect(ilanSayfasiMi(sayfa('genel-kariyer-1'), 'https://kariyer.ornek-veri.com.tr/ilan/1')).toBe(false);
  });

  it('yalnız gövde işareti olan sayfa da ilan (başlık değişse de)', () => {
    const doc = new DOMParser().parseFromString(
      '<html><body><div id="jobDescriptionText"></div></body></html>',
      'text/html',
    );
    expect(ilanSayfasiMi(doc, 'https://tr.indeed.com/viewjob?jk=400')).toBe(true);
  });
});

describe('metin okunmaz (AC-16)', () => {
  it('ilanSayfasiMi Node.textContent, innerText ve innerHTML okumaz', () => {
    const okumalar: string[] = [];
    const izle = (proto: object, ad: string) => {
      const tanim = Object.getOwnPropertyDescriptor(proto, ad);
      if (!tanim?.get) return;
      vi.spyOn(proto as any, ad, 'get').mockImplementation(function (this: unknown) {
        okumalar.push(ad);
        return tanim.get!.call(this);
      });
    };
    const doc = sayfa('kariyernet');
    izle(Node.prototype, 'textContent');
    izle(HTMLElement.prototype, 'innerText');
    izle(Element.prototype, 'innerHTML');
    izle(Element.prototype, 'outerHTML');
    expect(ilanSayfasiMi(doc, 'https://www.kariyer.net/is-ilani/200')).toBe(true);
    expect(ilanSayfasiMi(doc, 'https://www.kariyer.net/is-ilanlari')).toBe(false);
    expect(okumalar).toEqual([]);
  });
});
