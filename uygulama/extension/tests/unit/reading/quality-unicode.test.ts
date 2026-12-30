import { describe, expect, it } from 'vitest';
import { kaliteKapisi, sadelestirMetin } from '../../../src/lib/reading/quality';

function metinUret(hedefUzunluk: number, baslik = 'Aranan Nitelikler\n'): string {
  if (hedefUzunluk <= baslik.length) {
    return baslik.slice(0, hedefUzunluk);
  }

  const kalan = hedefUzunluk - baslik.length;
  const parca = 'kurgusal ';
  const tekrar = Math.ceil(kalan / parca.length);
  let dolgu = parca.repeat(tekrar).slice(0, kalan);

  if (dolgu.endsWith(' ')) {
    dolgu = `${dolgu.slice(0, -1)}x`;
  }

  return `${baslik}${dolgu}`;
}

describe('quality C-11 ve gereksinim sözlüğü', () => {
  it('sadelestirMetin Python str.split() boşluk tanımıyla aynı uzunluğu üretir (C-11)', () => {
    const karma =
      '\t\v\f\x1c\x1d\x1e\x1f\x20\x85\xa0\u1680' +
      'Aranan' +
      '\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a' +
      'Nitelikler' +
      '\r\n\u2028\u2029\u202f' +
      '\ufeffdeneyim\u200b' +
      '\u205f\u3000\x85\x1f' +
      'bilgisi' +
      '\r\n\t\x1c\x85\xa0\u3000';

    const temiz = sadelestirMetin(karma);
    // ' '.join(karma.split()) -> 'Aranan Nitelikler \ufeffdeneyim\u200b bilgisi' (35 karakter)
    expect(temiz).toBe('Aranan Nitelikler\n\ufeffdeneyim\u200b bilgisi');
    expect(temiz.length).toBe(35);

    const sinir300 =
      'Aranan Nitelikler\r\n\x85\x1c\u3000\ufeff' +
      'a'.repeat(280) +
      '\u200b\x1f\u2028\u2005';
    const gecen = kaliteKapisi(sinir300);
    expect(gecen.ok).toBe(true);
    if (gecen.ok) {
      expect(gecen.metin.length).toBe(300);
    }

    const sinir299 =
      'Aranan Nitelikler\r\n\x85\x1c\u3000\ufeff' +
      'a'.repeat(279) +
      '\u200b\x1f\u2028\u2005';
    const kalan = kaliteKapisi(sinir299);
    expect(kalan.ok).toBe(false);
    if (!kalan.ok) {
      expect(kalan.kod).toBe('too_short');
    }
  });

  it('SPEC §3.3 gereksinim başlığı sözlüğünü ve Türkçe ekli biçimleri tanır', () => {
    const basliklar = [
      'Aranan Nitelikler',
      'Genel Nitelikler',
      'Nitelikler',
      'Gereksinimler',
      'Beklentiler',
      'Aradığımız',
      'İş Tanımı ve Nitelikler',
      'Requirements',
      'Qualifications',
      "What you'll need",
      'Must have',
      'You have',
      'Skills',
      'Gereksinimlerimiz',
      'Aranan Niteliklerimiz',
      'Genel Niteliklerimiz',
      'Beklentilerimiz',
      'Nitelikleriniz',
    ];

    for (const baslik of basliklar) {
      const sonuc = kaliteKapisi(metinUret(400, `${baslik}\n`));
      expect(sonuc.ok).toBe(true);
    }

    const gecersiz = kaliteKapisi(metinUret(400, 'Genel Tanıtım\nunskilled '));
    expect(gecersiz.ok).toBe(false);
    if (!gecersiz.ok) {
      expect(gecersiz.kod).toBe('no_requirements');
    }
  });
});
