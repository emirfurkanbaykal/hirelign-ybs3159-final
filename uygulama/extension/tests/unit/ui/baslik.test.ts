import { describe, expect, it } from 'vitest';
import { panelBasligi } from '../../../src/lib/ui/baslik';
import { SONUC_METNI } from '../../../src/lib/ui/copy';

// F3 (kırmızı iskelet): ET-5 + F3-T6 başlık kuralı, F3-AC-73. Panel başlığı: adaptör ya da
// seçim yolunda okunan başlık, yoksa motorun job.title'ı, o da yoksa "Başlık okunamadı".
// Readability başlığı kullanılmaz (K2-04). Kayıt gövdesinin kuralı (AC-28, "İlan") değişmez.

describe('panelBasligi (AC-73)', () => {
  it('adaptör ve seçim yolunda okunan başlık önce gelir, temizlenir', () => {
    expect(panelBasligi({ source: 'adapter', title: '  Veri\u200b Analisti ' }, 'Motor')).toBe(
      'Veri Analisti',
    );
    expect(
      panelBasligi({ source: 'selection', title: 'Tedarik Zinciri Planlama Uzmanı' }, null),
    ).toBe('Tedarik Zinciri Planlama Uzmanı');
  });

  it('okunan başlık yoksa motorun başlığı, o da yoksa "Başlık okunamadı"', () => {
    expect(panelBasligi({ source: 'selection', title: null }, 'Veri Analisti Stajyeri')).toBe(
      'Veri Analisti Stajyeri',
    );
    expect(panelBasligi({ source: 'selection', title: '  \u200b ' }, null)).toBe(
      'Başlık okunamadı',
    );
    expect(panelBasligi({ source: 'adapter', title: null }, '   ')).toBe('Başlık okunamadı');
  });

  it('Readability başlığı kullanılmaz', () => {
    expect(
      panelBasligi({ source: 'readability', title: 'Kariyer Sitesi | Binlerce ilan' }, null),
    ).toBe('Başlık okunamadı');
    expect(panelBasligi({ source: 'readability', title: 'Menü' }, 'Veri Analisti')).toBe(
      'Veri Analisti',
    );
  });

  it('en çok 120 kod noktası', () => {
    expect(panelBasligi({ source: 'selection', title: 'A'.repeat(300) }, null)).toBe(
      'A'.repeat(120),
    );
  });

  it('metin copy.ts içinde', () => {
    expect(SONUC_METNI.baslikOkunamadi).toBe('Başlık okunamadı');
  });
});
