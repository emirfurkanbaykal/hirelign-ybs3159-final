import fs from 'node:fs';
import path from 'node:path';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { KosulKutusu } from '../../../components/KosulKutusu';
import { LossTable } from '../../../components/LossTable';
import { AnalyzeMineResponse } from '../../../src/lib/api/schema';
import {
  azKosulUyarisi,
  karsilastirilabilenKosulSayisi,
} from '../../../src/lib/sonuc/kosullar';
import { HATA_MESAJI, KOSUL_METNI } from '../../../src/lib/ui/copy';

// F3 (kırmızı iskelet): ET-2 (E76) ve S6 kenar durumları, panel tarafı.
// F3-AC-58, F3-AC-61, F3-AC-62, F3-AC-63, F3-AC-64, F3-AC-65. Kurgusal veri: "Örnek … A.Ş.".

const ORNEKLER = path.resolve(__dirname, '../../../../contracts/examples');
const oku = (ad: string): any =>
  JSON.parse(fs.readFileSync(path.join(ORNEKLER, ad), 'utf-8'));

const OK = oku('analyze-mine.ok.json');
const KOSULLAR = oku('analyze-mine.ok-kosullar.json');

afterEach(() => {
  cleanup();
});

describe('AnalyzeMineResponse ek alanları (AC-61)', () => {
  it('yeni örneği kabul eder, iki listeyi taşır', () => {
    const sonuc = AnalyzeMineResponse.safeParse(KOSULLAR);
    expect(sonuc.success).toBe(true);
    if (sonuc.success) {
      expect(sonuc.data.unscored_requirements).toEqual([
        'Öğrenci veya mezun olmak',
        'Haftada en az 3 gün çalışabilecek olmak',
      ]);
      expect(sonuc.data.not_counted).toEqual(['Psikoloji', 'Mimarlık', 'Yazılım', 'Excel']);
    }
  });

  it('eski yanıtta alanlar yoksa boş liste sayar', () => {
    const sonuc = AnalyzeMineResponse.safeParse(OK);
    expect(sonuc.success).toBe(true);
    if (sonuc.success) {
      expect(sonuc.data.unscored_requirements).toEqual([]);
      expect(sonuc.data.not_counted).toEqual([]);
    }
  });

  it('bilinmeyen alanı ve metin olmayan öğeyi yine reddeder', () => {
    expect(AnalyzeMineResponse.safeParse({ ...KOSULLAR, fazla: 1 }).success).toBe(false);
    expect(
      AnalyzeMineResponse.safeParse({ ...KOSULLAR, unscored_requirements: [3] }).success,
    ).toBe(false);
    expect(
      AnalyzeMineResponse.safeParse({ ...KOSULLAR, not_counted: ['   '] }).success,
    ).toBe(false);
  });
});

describe('karşılaştırılabilen koşul sayısı ve uyarı (AC-63, E76)', () => {
  it('gereksinim satırlarını ve istenen deneyim yılını sayar', () => {
    expect(karsilastirilabilenKosulSayisi(KOSULLAR)).toBe(1);
    expect(karsilastirilabilenKosulSayisi(OK)).toBe(5);

    const ikiSatirArtiYil = {
      ...KOSULLAR,
      requirements: [...KOSULLAR.requirements, ...OK.requirements.slice(0, 1)],
      experience: { ...KOSULLAR.experience, required_years: 2 },
    };
    expect(karsilastirilabilenKosulSayisi(ikiSatirArtiYil)).toBe(3);

    const sifirYil = {
      ...KOSULLAR,
      experience: { ...KOSULLAR.experience, required_years: 0 },
    };
    expect(karsilastirilabilenKosulSayisi(sifirYil)).toBe(1);
  });

  it('3ten az koşulda E76 cümlesini verir, 3 ve üstünde vermez', () => {
    expect(azKosulUyarisi(KOSULLAR)).toBe(
      'Bu ilanda karşılaştırılabilen koşul az (1). Skoru buna göre değerlendir.',
    );
    const iki = {
      ...KOSULLAR,
      requirements: [...KOSULLAR.requirements, ...OK.requirements.slice(0, 1)],
    };
    expect(azKosulUyarisi(iki)).toBe(
      'Bu ilanda karşılaştırılabilen koşul az (2). Skoru buna göre değerlendir.',
    );
    expect(azKosulUyarisi(OK)).toBeNull();
  });
});

describe('KosulKutusu (AC-58, AC-62, E76)', () => {
  it('başlık, açıklama ve her koşul ayrı satırda', () => {
    render(
      <KosulKutusu
        kosullar={KOSULLAR.unscored_requirements}
        sayilmayanlar={[]}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Skora girmeyen koşullar' })).toBeTruthy();
    expect(
      screen.getByText('Bunları kendin kontrol et; skor bu koşulları ölçmez.'),
    ).toBeTruthy();
    const satirlar = screen.getAllByRole('listitem').map((li) => li.textContent);
    expect(satirlar).toEqual([
      'Öğrenci veya mezun olmak',
      'Haftada en az 3 gün çalışabilecek olmak',
    ]);
  });

  it('koşul sayılmayanları tek satırda, ön ekiyle gösterir', () => {
    const { container } = render(
      <KosulKutusu
        kosullar={KOSULLAR.unscored_requirements}
        sayilmayanlar={KOSULLAR.not_counted}
      />,
    );

    const metin = container.textContent ?? '';
    expect(metin).toContain(
      `${KOSUL_METNI.sayilmayanlarOnEki} Psikoloji, Mimarlık, Yazılım, Excel`,
    );
    expect(metin).not.toContain('Belirsiz');
  });

  it('yalnız koşul sayılmayanlar varsa kutu başlığı çıkmaz, satır görünür', () => {
    const { container } = render(<KosulKutusu kosullar={[]} sayilmayanlar={['Psikoloji']} />);

    expect(screen.queryByRole('heading', { name: 'Skora girmeyen koşullar' })).toBeNull();
    expect(container.textContent ?? '').toContain('Psikoloji');
  });

  it('iki liste de boşsa hiçbir şey çizmez', () => {
    const { container } = render(<KosulKutusu kosullar={[]} sayilmayanlar={[]} />);
    expect(container.textContent).toBe('');
  });

  it('metinler tek yerde (copy.ts) ve E76 ile birebir', () => {
    expect(KOSUL_METNI.kutuBasligi).toBe('Skora girmeyen koşullar');
    expect(KOSUL_METNI.kutuAciklamasi).toBe(
      'Bunları kendin kontrol et; skor bu koşulları ölçmez.',
    );
  });
});

describe('kenar durumlar (S6)', () => {
  it('skorlanabilir koşul yoksa ayrı mesaj: yeniden seçmeyi değil, ilanı kontrol etmeyi söyler (AC-64)', () => {
    expect(HATA_MESAJI.scoring_no_requirements).toBe(
      "Bu ilanda CV'nle karşılaştırılabilen bir koşul bulamadım. İlandaki koşulları kendin kontrol et.",
    );
    expect(HATA_MESAJI.job_posting_no_requirements).toBe(
      'Bu metinde karşılaştırılacak kriter bulamadım. İlan metnini seçip tekrar dene.',
    );
  });

  it('tek koşulun kaybı −100 olarak gizlenmeden görünür (AC-65, koruma)', () => {
    const { container } = render(
      <LossTable requirements={KOSULLAR.requirements} experience={KOSULLAR.experience} />,
    );
    const kayip = container.querySelector('[data-loss-row="requirement"] .kayip-puani');
    expect(kayip?.textContent).toBe('−100');
  });
});
