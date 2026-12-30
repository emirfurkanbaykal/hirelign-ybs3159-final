import { describe, expect, it } from 'vitest';
import { read } from '../../../src/lib/reading/read';

// techcareer.net ilanının yapısı: adaptörü yok, maddeler <li> ve aralarında boşluk yok.
const madde = (i: number) =>
  `<li>Kurum içindeki ${i}. iş sürecini analiz etmek, verimlilik alanlarını belirlemek ve raporlamak,</li>`;
const HTML = `<html><body><main><article><h1>İş Analisti</h1><p><strong>Genel Nitelikler</strong></p><ul>${[1, 2, 3, 4, 5, 6].map(madde).join('')}</ul><p><strong>Görev ve Sorumluluklar</strong></p><ul><li>İleri düzey Excel bilgisine sahip,</li><li>Power BI araçlarını kullanabilen,</li></ul></article></main></body></html>`;

describe('adaptörsüz sitede satırlar', () => {
  it('başlıklar ve maddeler ayrı satırlarda kalır', () => {
    const doc = new DOMParser().parseFromString(HTML, 'text/html');
    const sonuc = read(doc, 'https://www.techcareer.net/jobs/detail/x-1');
    const satirlar = sonuc.text.split('\n').map((s) => s.trim());
    expect(sonuc.source).toBe('readability');
    expect(satirlar).toContain('Genel Nitelikler');
    expect(satirlar).toContain('Görev ve Sorumluluklar');
    expect(satirlar.some((s) => s.endsWith('İleri düzey Excel bilgisine sahip,'))).toBe(true);
  });
});
