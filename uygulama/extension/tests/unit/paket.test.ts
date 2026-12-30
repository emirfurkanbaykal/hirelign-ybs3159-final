import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

const CIKTI_DIZINI = path.resolve(__dirname, '../../.output/chrome-mv3');
const METIN_UZANTILARI = new Set([
  '.js',
  '.mjs',
  '.cjs',
  '.html',
  '.json',
  '.css',
  '.txt',
  '.map',
]);

function ciktiDosyalariniTopla(dizin: string, sonuc: string[] = []): string[] {
  const girdiler = fs.readdirSync(dizin, { withFileTypes: true });
  for (const girdi of girdiler) {
    const tamYol = path.join(dizin, girdi.name);
    if (girdi.isDirectory()) {
      ciktiDosyalariniTopla(tamYol, sonuc);
    } else if (
      girdi.isFile() &&
      METIN_UZANTILARI.has(path.extname(girdi.name).toLowerCase())
    ) {
      sonuc.push(tamYol);
    }
  }
  return sonuc;
}

function uretimCiktisiniDogrula(): void {
  const manifestYolu = path.join(CIKTI_DIZINI, 'manifest.json');
  if (!fs.existsSync(CIKTI_DIZINI) || !fs.existsSync(manifestYolu)) {
    throw new Error('Üretim paketi bulunamadı: once npm run build');
  }
}

describe('Üretim paketi güvenlik ve içerik taraması (AC-31)', () => {
  it('çıktı paketinde gizli anahtar ve yasak değişken adı bulunmaz', () => {
    uretimCiktisiniDogrula();

    const dosyalar = ciktiDosyalariniTopla(CIKTI_DIZINI);
    expect(dosyalar.length).toBeGreaterThan(0);

    for (const dosya of dosyalar) {
      const icerik = fs.readFileSync(dosya, 'utf-8');
      expect(icerik, `${dosya} içinde ENGINE_KEY geçmemeli`).not.toContain(
        'ENGINE_KEY',
      );
      expect(icerik, `${dosya} içinde OPENAI_API_KEY geçmemeli`).not.toContain(
        'OPENAI_API_KEY',
      );
      expect(icerik, `${dosya} içinde sk- anahtarı geçmemeli`).not.toMatch(
        /sk-[A-Za-z0-9]{20,}/,
      );
    }
  });

  it('reader.js içinde chrome.storage, Authorization ve fetch geçmez', () => {
    uretimCiktisiniDogrula();

    const readerYolu = path.join(CIKTI_DIZINI, 'reader.js');
    expect(fs.existsSync(readerYolu)).toBe(true);

    const readerIcerik = fs.readFileSync(readerYolu, 'utf-8');
    expect(readerIcerik).not.toContain('chrome.storage');
    expect(readerIcerik).not.toContain('Authorization');
    expect(readerIcerik).not.toContain('fetch');
  });

  it('üretim manifestinde side_panel ve action başlığı doğru tanımlıdır', () => {
    uretimCiktisiniDogrula();

    const manifest = JSON.parse(
      fs.readFileSync(path.join(CIKTI_DIZINI, 'manifest.json'), 'utf-8'),
    ) as {
      side_panel?: { default_path?: string };
      action?: { default_title?: string };
    };

    expect(manifest.side_panel?.default_path).toBe('sidepanel.html');
    expect(manifest.action?.default_title).toBe('Hirelign: uyumu gör');
  });

  it('üretim background.js dosyasında e2e_tikla yolu bulunmaz', () => {
    uretimCiktisiniDogrula();

    const backgroundYolu = path.join(CIKTI_DIZINI, 'background.js');
    expect(fs.existsSync(backgroundYolu)).toBe(true);

    const backgroundIcerik = fs.readFileSync(backgroundYolu, 'utf-8');
    expect(backgroundIcerik).not.toContain('e2e_tikla');
    // guvenilirGonderen'in E2E gevşetmesi (sekmedeki eklenti sayfası) üretimde yok.
    expect(backgroundIcerik).not.toContain('chrome-extension://');
    for (const dosya of fs.readdirSync(CIKTI_DIZINI, { recursive: true }) as string[]) {
      const tam = path.join(CIKTI_DIZINI, dosya);
      if (!fs.statSync(tam).isFile() || !/\.(js|json|html)$/.test(tam)) continue;
      expect(fs.readFileSync(tam, 'utf-8'), dosya).not.toContain('127.0.0.1');
    }
  });
});
