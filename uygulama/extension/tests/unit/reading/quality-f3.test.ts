import { describe, expect, it } from 'vitest';
import { kaliteKapisi } from '../../../src/lib/reading/quality';

// F3 (kırmızı iskelet): F3-AC-36 (K2-08) ve F3-AC-37 ("You have" satırı).
const BASLIK = 'Aranan nitelikler\n';

function kodNoktasiUzunlugunda(hedef: number, emojiSayisi: number): string {
  const emoji = '😀'.repeat(emojiSayisi);
  const dolgu = 'a'.repeat(hedef - [...BASLIK].length - emojiSayisi);
  return `${BASLIK}${emoji}${dolgu}`;
}

describe('kalite kapısı kod noktası sayar (AC-36, K2-08)', () => {
  it('299 kod noktası (UTF-16 uzunluğu 300 üstünde) çok kısa sayılır', () => {
    const metin = kodNoktasiUzunlugunda(299, 50);
    expect([...metin].length).toBe(299);
    expect(metin.length).toBeGreaterThanOrEqual(300);
    const sonuc = kaliteKapisi(metin);
    expect(sonuc.ok).toBe(false);
    if (!sonuc.ok) expect(sonuc.kod).toBe('too_short');
  });

  it('300 kod noktası geçer', () => {
    const metin = kodNoktasiUzunlugunda(300, 50);
    expect([...metin].length).toBe(300);
    expect(kaliteKapisi(metin).ok).toBe(true);
  });
});

describe('"You have" yalnız başlık satırıysa sayılır (AC-37)', () => {
  const dolgu = 'Örnek Veri A.Ş. ekibine katılacak çalışma arkadaşı arıyoruz. '.repeat(8);

  it('sıradan cümle başlık sayılmaz', () => {
    const metin = `${dolgu}\nYou have any questions about the role, write to us.\n${dolgu}`;
    const sonuc = kaliteKapisi(metin);
    expect(sonuc.ok).toBe(false);
    if (!sonuc.ok) expect(sonuc.kod).toBe('no_requirements');
  });

  it('"You have:" ve tek başına "You have" satırı başlık sayılır', () => {
    expect(kaliteKapisi(`${dolgu}\nYou have:\n- SQL\n- Python\n${dolgu}`).ok).toBe(true);
    expect(kaliteKapisi(`${dolgu}\nYou have\n- SQL\n- Python\n${dolgu}`).ok).toBe(true);
  });

  it('"You haven\'t ... :" gibi satır başlık sayılmaz (kelime sınırı)', () => {
    const metin = `${dolgu}\nYou haven't received any update about the role yet:\n${dolgu}`;
    const sonuc = kaliteKapisi(metin);
    expect(sonuc.ok).toBe(false);
    if (!sonuc.ok) expect(sonuc.kod).toBe('no_requirements');
  });
});
