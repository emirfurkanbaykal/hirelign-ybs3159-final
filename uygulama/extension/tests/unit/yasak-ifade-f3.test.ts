import { describe, expect, it } from 'vitest';
import { metindeYasakIfadeBul, satirdaYasakIfadeBul } from '../../scripts/yasak-ifade.mjs';

// F3 (kırmızı iskelet): F3-AC-38. "Başvurdum" adayın kendi etiketi (izinli, tam kelime);
// "Başvur"/"Başvurma" yönlendirmesi ve diğer çekimler yasak kalır.
describe('yasak-ifade: "Başvurdum" izin listesi', () => {
  it.each([
    'export const ETIKET = "Başvurdum";',
    'export const ETIKET = "BAŞVURDUM";',
    'const s = `Başvurdum · 12.12.2026`;',
    'const s = "Başvurup başvurmamak senin kararın. Başvurdum";',
  ])('izinli: %s', (satir) => {
    expect(satirdaYasakIfadeBul(satir)).toBeNull();
  });

  it.each([
    'const a = "Başvur";',
    'const a = "Hemen Başvurun!";',
    'const a = "Başvurma";',
    'const a = "başvurmak";',
    'const a = "Başvurduklarım";',
    'const a = "Başvurdumuz";',
    'const a = "Başvurdum. Şimdi Başvur";',
  ])('yasak: %s', (satir) => {
    expect(satirdaYasakIfadeBul(satir)).toBe('başvur');
  });
});

describe('yasak-ifade: büyük harf ve birleşik nokta kaçakları (AC-38)', () => {
  it.each([
    ['KESINLIKLE', 'kesinlikle'],
    ['GARANTI', 'garanti'],
    ['BELIRSIZ', 'belirsiz'],
    ['MÜKEMMEL', 'mükemmel'],
    ['KESİNLİKLE', 'kesinlikle'],
    ['kesi\u0307nlikle', 'kesinlikle'],
    ['BELI\u0307RSI\u0307Z', 'belirsiz'],
  ])('yakalanır: %s', (kelime, kok) => {
    expect(satirdaYasakIfadeBul(`const a = "${kelime}";`)).toBe(kok);
  });
});

describe('yasak-ifade: satır bölünen izinli cümle (AC-38)', () => {
  it('izinli cümle iki satıra bölünse de ihlal sayılmaz', () => {
    const icerik = 'const a = (\n  <p>Başvurup başvurmamak\n  senin kararın.</p>\n);\n';
    expect(metindeYasakIfadeBul(icerik)).toEqual([]);
  });

  it('cümle dışındaki yasak ifade doğru satır numarasıyla bulunur', () => {
    const icerik = 'a\nBaşvurup başvurmamak\nsenin kararın. Hemen başvur\nz\n';
    expect(metindeYasakIfadeBul(icerik)).toEqual([{ satir: 3, ifade: 'başvur' }]);
  });
});
