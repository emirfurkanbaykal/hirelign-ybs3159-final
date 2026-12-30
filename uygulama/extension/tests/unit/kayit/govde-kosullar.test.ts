import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { kayitGovdesi } from '../../../src/lib/kayit/govde';

// F3 (kırmızı iskelet): F3-AC-60. Skora girmeyen koşullar ve koşul sayılmayanlar yalnız panelde
// gösterilir; kayıtlı ilan gövdesine girmez (F3-AC-28 aynen geçerli). Kurgusal veri.
const ORNEKLER = path.resolve(__dirname, '../../../../contracts/examples');
const oku = (ad: string): any =>
  JSON.parse(fs.readFileSync(path.join(ORNEKLER, ad), 'utf-8'));

const YANIT = oku('analyze-mine.ok-kosullar.json');
const BAGLANTI = 'https://www.kariyer.net/is-ilani/ornek-danismanlik-a-s-ik-stajyeri-7654321';

const adaptorOkumasi = {
  source: 'adapter' as const,
  title: 'İnsan Kaynakları Stajyeri',
  company: 'Örnek Danışmanlık A.Ş.',
  text: 'Aranan Nitelikler: öğrenci veya mezun olmak …',
  domain: 'kariyer.net',
};

describe('kayitGovdesi ve ek alanlar (AC-60)', () => {
  it('skora girmeyen ve sayılmayan koşullar analize girmez, yalnız posting içinde gider', () => {
    const govde = kayitGovdesi(YANIT, adaptorOkumasi, BAGLANTI);
    const metin = JSON.stringify(govde.analysis);

    expect(Object.keys(govde).sort()).toEqual(['analysis', 'company', 'posting', 'title', 'url']);
    expect(Object.keys(govde.analysis).sort()).toEqual([
      'analysis_version',
      'experience',
      'requirements',
      'score',
    ]);
    for (const parca of [
      'unscored_requirements',
      'not_counted',
      'Öğrenci veya mezun olmak',
      'Psikoloji',
    ]) {
      expect(metin).not.toContain(parca);
    }
    expect(govde.posting).toEqual(YANIT.posting);
    expect(govde.analysis.requirements.map((r: { loss: number }) => r.loss)).toEqual([100]);
  });
});
