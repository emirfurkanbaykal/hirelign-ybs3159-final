import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { kayitGovdesi, temizBaslik } from '../../../src/lib/kayit/govde';

// F3 (kırmızı iskelet): F3-AC-28, F3-AC-29 (F3-SPEC §4.2). Kurgusal veri: "Örnek Veri A.Ş.".
const ORNEKLER = path.resolve(__dirname, '../../../../contracts/examples');
const oku = (ad: string): any =>
  JSON.parse(fs.readFileSync(path.join(ORNEKLER, ad), 'utf-8'));

const YANIT = oku('analyze-mine.ok.json');
const BEKLENEN = oku('saved-job-write.ok.json');
const BAGLANTI =
  'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567';

const adaptorOkumasi = {
  source: 'adapter' as const,
  title: 'Veri Analisti Stajyeri',
  company: 'Örnek Veri A.Ş.',
  text: 'Aranan nitelikler: Power BI, Python, SQL …',
  domain: 'kariyer.net',
};

describe('kayitGovdesi', () => {
  it('sözleşme örneğiyle birebir aynı gövdeyi kurar (AC-28)', () => {
    expect(kayitGovdesi(YANIT, adaptorOkumasi, BAGLANTI)).toEqual(BEKLENEN);
  });

  it('gövdede ilan metni, kanıt cümlesi ve analiz iç alanları yok (AC-28)', () => {
    const govde = kayitGovdesi(YANIT, adaptorOkumasi, BAGLANTI);
    const metin = JSON.stringify(govde);
    for (const alan of [
      'evidence',
      'similarity',
      'band',
      'cache_hit',
      'evidence_version',
      'job_text',
      '"text"',
      '"status":"liked"',
    ]) {
      expect(metin).not.toContain(alan);
    }
    expect(metin).not.toContain('Python ile haftalık satış raporları hazırladım.');
    expect(metin).not.toContain('Aranan nitelikler');
    expect(Object.keys(govde).sort()).toEqual(['analysis', 'company', 'posting', 'title', 'url']);
  });

  it('Readability ve seçimde başlık motordan, şirket boş; ikisi de yoksa "İlan" (AC-28, K2-04)', () => {
    const genel = {
      ...adaptorOkumasi,
      source: 'readability' as const,
      title: 'Kariyer Sitesi | Binlerce ilan | Hemen bak',
      company: 'Menüdeki Şirket',
    };
    const g1 = kayitGovdesi(YANIT, genel, BAGLANTI);
    expect(g1.title).toBe('Veri Analisti Stajyeri');
    expect(g1.company).toBeNull();

    const secim = { ...genel, source: 'selection' as const };
    const basliksiz = { ...YANIT, job: { title: null } };
    const g2 = kayitGovdesi(basliksiz, secim, BAGLANTI);
    expect(g2.title).toBe('İlan');
    expect(g2.company).toBeNull();
  });
});

describe('temizBaslik (AC-29, K2-14)', () => {
  it('görünmez ve kontrol karakterlerini atar, boşluğu sadeleştirir', () => {
    expect(temizBaslik('  Veri\u200b Analisti\u0007\n\n Stajyeri\ufeff ')).toBe(
      'Veri Analisti Stajyeri',
    );
  });

  it('en çok 120 kod noktası bırakır ve emojiyi bölmez', () => {
    const uzun = '😀'.repeat(150) + 'Veri Analisti';
    const sonuc = temizBaslik(uzun);
    expect(sonuc).not.toBeNull();
    expect([...(sonuc as string)].length).toBe(120);
    expect(sonuc).toBe('😀'.repeat(120));
    expect(temizBaslik('A'.repeat(300))).toBe('A'.repeat(120));
  });

  it('boş ya da yalnız boşluk olan başlıkta null döner', () => {
    expect(temizBaslik('   \u200b ')).toBeNull();
    expect(temizBaslik(null)).toBeNull();
  });
});
