import { describe, expect, it } from 'vitest';
import { kaliteKapisi } from '../../../src/lib/reading/quality';

function metinUret(
  hedefUzunluk: number,
  baslik = 'Aranan Nitelikler\n',
): string {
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

describe('kaliteKapisi', () => {
  it('kalite kapısı sınırları ve gereksinim bölümü', () => {
    const kisa = kaliteKapisi(metinUret(299));
    expect(kisa).toEqual({
      ok: false,
      kod: 'too_short',
      mesaj: 'Bu sayfada ilan metni bulamadım. İlan metnini seçip tekrar dene.',
    });

    const altSinir = kaliteKapisi(metinUret(300));
    expect(altSinir.ok).toBe(true);
    if (altSinir.ok) {
      expect(altSinir.metin.length).toBe(300);
    }

    const ustSinir = kaliteKapisi(metinUret(15000));
    expect(ustSinir.ok).toBe(true);
    if (ustSinir.ok) {
      expect(ustSinir.metin.length).toBe(15000);
    }

    const uzun = kaliteKapisi(metinUret(15001));
    expect(uzun.ok).toBe(false);
    if (!uzun.ok) {
      expect(uzun.kod).toBe('too_long');
      expect(uzun.mesaj.length).toBeGreaterThan(0);
    }

    const basliksiz = kaliteKapisi(metinUret(2000, 'Genel Tanıtım\n'));
    expect(basliksiz.ok).toBe(false);
    if (!basliksiz.ok) {
      expect(basliksiz.kod).toBe('no_requirements');
      expect(basliksiz.mesaj.length).toBeGreaterThan(0);
    }

    const buyukTr = kaliteKapisi(metinUret(500, 'ARANAN NİTELİKLER\n'));
    expect(buyukTr.ok).toBe(true);

    const ingilizce = kaliteKapisi(metinUret(500, 'Requirements\n'));
    expect(ingilizce.ok).toBe(true);
  });
});
