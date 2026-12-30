import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  cliCalistir,
  satirdaYasakIfadeBul,
  yasakIfadeTara,
} from '../../scripts/yasak-ifade.mjs';

const BETIK_YOLU = path.resolve(__dirname, '../../scripts/yasak-ifade.mjs');
const EKLENTI_KOKU = path.resolve(__dirname, '../..');

const geciciDizinler: string[] = [];

function geciciProjeOlustur(dosyalar: Record<string, string>): string {
  const kok = fs.mkdtempSync(path.join(os.tmpdir(), 'yasak-ifade-'));
  geciciDizinler.push(kok);

  for (const [goreliYol, icerik] of Object.entries(dosyalar)) {
    const tamYol = path.join(kok, goreliYol);
    fs.mkdirSync(path.dirname(tamYol), { recursive: true });
    fs.writeFileSync(tamYol, icerik, 'utf-8');
  }

  return kok;
}

afterEach(() => {
  while (geciciDizinler.length > 0) {
    const dizin = geciciDizinler.pop();
    if (dizin && fs.existsSync(dizin)) {
      fs.rmSync(dizin, { recursive: true, force: true });
    }
  }
});

describe('yasak-ifade tarayıcısı', () => {
  it('mevcut eklenti kaynaklarında yasak ifade bulmaz ve 0 döner', () => {
    const loglar: string[] = [];
    const cikisKodu = cliCalistir(EKLENTI_KOKU, (satir) => loglar.push(satir));

    expect(loglar).toEqual([]);
    expect(cikisKodu).toBe(0);
  });

  it('yalnızca tam "Başvurup başvurmamak senin kararın." cümlesine izin verir', () => {
    expect(
      satirdaYasakIfadeBul(
        'export const NOT = "Başvurup başvurmamak senin kararın.";',
      ),
    ).toBeNull();

    expect(satirdaYasakIfadeBul('export const X = "Başvur";')).toBe('başvur');
    expect(
      satirdaYasakIfadeBul(
        'const s = "Başvurup başvurmamak senin kararın. Şimdi Başvur";',
      ),
    ).toBe('başvur');
    expect(
      satirdaYasakIfadeBul(
        'const s = "Başvurup başvurmamak senin kararın. Başvurun!";',
      ),
    ).toBe('başvur');
    expect(
      satirdaYasakIfadeBul(
        'const s = "Başvurup başvurmamak senin kararın. KESI\u0307NLI\u0307KLE!";',
      ),
    ).toBe('kesinlikle');
  });

  it('tüm yasak kökleri ve Türkçe/NFD biçimleri yakalar', () => {
    const beklenenEslesmeler: Array<[string, string]> = [
      ['BAŞVUR', 'başvur'],
      ['Başvur', 'başvur'],
      ['Başvurun', 'başvur'],
      ['başvurmak', 'başvur'],
      ['Başvurma', 'başvur'],
      ['BAS\u0327VUR', 'başvur'],
      ['kesinlikle', 'kesinlikle'],
      ['KESİNLİKLE', 'kesinlikle'],
      ['KESI\u0307NLI\u0307KLE', 'kesinlikle'],
      ['mükemmel', 'mükemmel'],
      ['MÜKEMMEL', 'mükemmel'],
      ['MU\u0308KEMMEL', 'mükemmel'],
      ['devrim', 'devrim'],
      ['DEVRİM', 'devrim'],
      ['DEVRI\u0307M', 'devrim'],
      ['garanti', 'garanti'],
      ['GARANTİ', 'garanti'],
      ['GARANTI\u0307', 'garanti'],
      ['Belirsiz', 'belirsiz'],
      ['BELİRSİZ', 'belirsiz'],
      ['BELI\u0307RSI\u0307Z', 'belirsiz'],
    ];

    for (const [ornek, beklenenKok] of beklenenEslesmeler) {
      expect(satirdaYasakIfadeBul(`const a = "${ornek}";`)).toBe(beklenenKok);
    }
  });

  it('NFD İ (I + U+0307) ve satır içi / çok satırlı JSX metinlerini yakalar', () => {
    const kok = geciciProjeOlustur({
      'components/Kart.tsx': [
        'export function Kart() {',
        '  return (',
        '    <div>',
        '      <p>Bu rol KES\u0130NL\u0130KLE değil, KESI\u0307NLI\u0307KLE uyumlu</p>',
        '      <span>',
        '        Hemen Başvurun!',
        '      </span>',
        '    </div>',
        '  );',
        '}',
      ].join('\n'),
    });

    expect(yasakIfadeTara(kok)).toEqual([
      { dosya: 'components/Kart.tsx', satir: 4, ifade: 'kesinlikle' },
      { dosya: 'components/Kart.tsx', satir: 6, ifade: 'başvur' },
    ]);
  });

  it('src/, entrypoints/, components/ altındaki .ts/.tsx ve entrypoints/**.html dosyalarını tarar ve dosya:satır yazar', () => {
    const kok = geciciProjeOlustur({
      'src/ornek.ts': 'const a = "temiz";\nconst b = "kesinlikle olmaz";\n',
      'entrypoints/panel.tsx': 'export const A = "Başvurma";\n',
      'entrypoints/sidepanel/index.html':
        '<!doctype html>\n<html><head><title>MÜKEMMEL</title></head></html>\n',
      'components/Kart.tsx':
        'export const K = "Başvurup başvurmamak senin kararın.";\n',
      'tests/yoksay.ts': 'const c = "mükemmel";\n',
      'src/yoksay.js': 'const d = "garanti";\n',
      'src/yoksay.html': '<p>garanti</p>\n',
    });

    const ihlaller = yasakIfadeTara(kok);
    expect(ihlaller).toHaveLength(3);
    expect(ihlaller).toEqual([
      { dosya: 'src/ornek.ts', satir: 2, ifade: 'kesinlikle' },
      { dosya: 'entrypoints/panel.tsx', satir: 1, ifade: 'başvur' },
      { dosya: 'entrypoints/sidepanel/index.html', satir: 2, ifade: 'mükemmel' },
    ]);

    const ciktilar: string[] = [];
    const kod = cliCalistir(kok, (s) => ciktilar.push(s));
    expect(kod).toBe(1);
    expect(ciktilar).toEqual([
      'src/ornek.ts:2',
      'entrypoints/panel.tsx:1',
      'entrypoints/sidepanel/index.html:2',
    ]);
  });

  it('CLI komutu ihlalde 1, temiz projede 0 çıkış kodu verir', () => {
    const hataliKok = geciciProjeOlustur({
      'components/Uyari.tsx': 'export const U = "Belirsiz";\n',
    });
    const hataliSonuc = spawnSync(process.execPath, [BETIK_YOLU, hataliKok], {
      encoding: 'utf-8',
    });
    expect(hataliSonuc.status).toBe(1);
    expect(hataliSonuc.stdout.trim()).toBe('components/Uyari.tsx:1');

    const temizKok = geciciProjeOlustur({
      'src/temiz.ts': 'export const T = "Başvurup başvurmamak senin kararın.";\n',
    });
    const temizSonuc = spawnSync(process.execPath, [BETIK_YOLU, temizKok], {
      encoding: 'utf-8',
    });
    expect(temizSonuc.status).toBe(0);
    expect(temizSonuc.stdout.trim()).toBe('');
  });
});
