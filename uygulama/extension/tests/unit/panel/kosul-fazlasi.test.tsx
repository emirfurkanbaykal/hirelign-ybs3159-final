import fs from 'node:fs';
import path from 'node:path';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { KosulKutusu } from '../../../components/KosulKutusu';
import SidepanelApp from '../../../entrypoints/sidepanel/App';
import { AnalyzeMineResponse } from '../../../src/lib/api/schema';
import { kayitGovdesi } from '../../../src/lib/kayit/govde';
import { KOSUL_METNI, PANEL_METNI } from '../../../src/lib/ui/copy';
import { satirdaYasakIfadeBul } from '../../../scripts/yasak-ifade.mjs';

// F4 (kırmızı iskelet, architect): 40 üstü liste sayısı ve panel boş durumundan ayarlara bağlantı.
// F4-AC-32, F4-AC-33, F4-AC-34 (spec/F4-SPEC.md §4.5, §5.1). Kurgusal veri: "Örnek … A.Ş.".

const ORNEKLER = path.resolve(__dirname, '../../../../contracts/examples');
const oku = (ad: string): any => JSON.parse(fs.readFileSync(path.join(ORNEKLER, ad), 'utf-8'));
const OK = oku('analyze-mine.ok.json');
const KOSULLAR = oku('analyze-mine.ok-kosullar.json');
const BAGLANTI = 'https://www.kariyer.net/is-ilani/ornek-danismanlik-a-s-ik-stajyeri-7654321';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('zod: fazla sayıları (AC-32)', () => {
  it('alanlar yoksa 0 sayılır', () => {
    const sonuc = AnalyzeMineResponse.safeParse(OK);
    expect(sonuc.success).toBe(true);
    if (sonuc.success) {
      expect(sonuc.data.unscored_more_count).toBe(0);
      expect(sonuc.data.not_counted_more_count).toBe(0);
    }
  });

  it('5 ve 2 kabul edilir', () => {
    const sonuc = AnalyzeMineResponse.safeParse({
      ...KOSULLAR,
      unscored_more_count: 5,
      not_counted_more_count: 2,
    });
    expect(sonuc.success).toBe(true);
    if (sonuc.success) {
      expect(sonuc.data.unscored_more_count).toBe(5);
      expect(sonuc.data.not_counted_more_count).toBe(2);
    }
  });

  it.each([-1, 1.5, '3', null])('geçersiz değer reddedilir: %s', (deger) => {
    expect(AnalyzeMineResponse.safeParse({ ...KOSULLAR, unscored_more_count: deger }).success).toBe(false);
    expect(AnalyzeMineResponse.safeParse({ ...KOSULLAR, not_counted_more_count: deger }).success).toBe(
      false,
    );
  });

  it('kayıt gövdesi sayıları taşımaz (koruma, F3-AC-28)', () => {
    const govde = kayitGovdesi(
      { ...KOSULLAR, unscored_more_count: 5, not_counted_more_count: 2 },
      {
        source: 'adapter' as const,
        title: 'İnsan Kaynakları Stajyeri',
        company: 'Örnek Danışmanlık A.Ş.',
        text: 'Aranan Nitelikler: öğrenci veya mezun olmak …',
        domain: 'kariyer.net',
      },
      BAGLANTI,
    );
    const metin = JSON.stringify(govde);
    expect(Object.keys(govde).sort()).toEqual(['analysis', 'company', 'posting', 'title', 'url']);
    expect(metin).not.toContain('more_count');
  });
});

describe('KosulKutusu fazlası (AC-33)', () => {
  it('kosullarFazlasi > 0 ise son liste öğesi "ve N koşul daha"', () => {
    render(
      <KosulKutusu
        kosullar={KOSULLAR.unscored_requirements}
        sayilmayanlar={[]}
        kosullarFazlasi={5}
        sayilmayanlarFazlasi={0}
      />,
    );
    const satirlar = screen.getAllByRole('listitem').map((li) => li.textContent);
    expect(satirlar).toEqual([
      'Öğrenci veya mezun olmak',
      'Haftada en az 3 gün çalışabilecek olmak',
      KOSUL_METNI.fazlaKosul(5),
    ]);
  });

  it('sayilmayanlarFazlasi > 0 ise satırın sonunda "ve N ifade daha"', () => {
    const { container } = render(
      <KosulKutusu
        kosullar={[]}
        sayilmayanlar={['Psikoloji', 'Excel']}
        kosullarFazlasi={0}
        sayilmayanlarFazlasi={2}
      />,
    );
    expect(container.textContent).toContain(
      `${KOSUL_METNI.sayilmayanlarOnEki} Psikoloji, Excel ${KOSUL_METNI.fazlaSayilmayan(2)}`,
    );
  });

  it('sayılar 0 iken ek metin yok', () => {
    const { container } = render(
      <KosulKutusu
        kosullar={['Öğrenci veya mezun olmak']}
        sayilmayanlar={['Psikoloji']}
        kosullarFazlasi={0}
        sayilmayanlarFazlasi={0}
      />,
    );
    expect(screen.getAllByRole('listitem')).toHaveLength(1);
    expect(container.textContent).not.toContain(KOSUL_METNI.fazlaKosul(0));
    expect(container.textContent).not.toContain(KOSUL_METNI.fazlaSayilmayan(0));
  });

  it('metinler sayıyı içerir, taslakla aynı ve yasak ifadesiz', () => {
    expect(KOSUL_METNI.fazlaKosul(5)).toBe('ve 5 koşul daha');
    expect(KOSUL_METNI.fazlaSayilmayan(2)).toBe('ve 2 ifade daha');
    expect(KOSUL_METNI.fazlaKosul(17)).toContain('17');
    for (const m of [KOSUL_METNI.fazlaKosul(5), KOSUL_METNI.fazlaSayilmayan(2), PANEL_METNI.siteleriSec]) {
      expect(satirdaYasakIfadeBul(`const a = ${JSON.stringify(m)};`)).toBeNull();
    }
  });
});

describe('panel boş durumunda ayarlar bağlantısı (AC-34)', () => {
  it('"Okuma sitelerini seç" ayarlar sayfasını bir kez açar', () => {
    const openOptionsPage = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('chrome', { runtime: { id: 'eklenti-kimligi', openOptionsPage } });
    render(<SidepanelApp />);
    expect(PANEL_METNI.siteleriSec).toBe('Okuma sitelerini seç');
    const dugme = screen.getByRole('button', { name: PANEL_METNI.siteleriSec });
    fireEvent.click(dugme);
    expect(openOptionsPage).toHaveBeenCalledTimes(1);
  });
});
