import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const IZINLI_CUMLE = 'Başvurup başvurmamak senin kararın.';
// Adayın kendi etiketi: yalnız tam kelime "Başvurdum" (F3-AC-38, E69).
const IZINLI_KELIME = /(?<!\p{L})başvurdum(?!\p{L})/gu;
const YASAK_KOKLER = [
  'başvur',
  'kesinlikle',
  'mükemmel',
  'devrim',
  'garanti',
  'belirsiz',
];
const KLASOR_UZANTILARI = new Map([
  ['src', new Set(['.ts', '.tsx'])],
  ['entrypoints', new Set(['.ts', '.tsx', '.html'])],
  ['components', new Set(['.ts', '.tsx'])],
]);

function kucukHarfVaryantlari(metin) {
  // Türkçe ve varsayılan küçültme birlikte denenir: ASCII "I" ile yazılan KESINLIKLE, GARANTI
  // ve BELIRSIZ Türkçe kuralda "ı" olur. Birleşen nokta (U+0307) atılır; NFC onu birleştirmez.
  return [metin.toLocaleLowerCase('tr-TR'), metin.toLowerCase()].map((k) =>
    k.replaceAll('\u0307', ''),
  );
}

export function satirdaYasakIfadeBul(satir) {
  const nfcSatir = satir.normalize('NFC');
  const temizSatir = nfcSatir.replaceAll(IZINLI_CUMLE, '');
  for (const kucuk of kucukHarfVaryantlari(temizSatir).map((k) =>
    k.replace(IZINLI_KELIME, ''),
  )) {
    for (const kok of YASAK_KOKLER) {
      if (kucuk.includes(kok)) {
        return kok;
      }
    }
  }
  return null;
}

const IZINLI_CUMLE_COKSATIRLI = new RegExp(
  IZINLI_CUMLE.split(' ')
    .map((kelime) => kelime.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('\\s+'),
  'gu',
);

/** Dosya içeriğini tarar; satıra bölünmüş izinli cümle de izinli sayılır (satır numaraları korunur). */
export function metindeYasakIfadeBul(icerik) {
  const maskeli = icerik.replace(IZINLI_CUMLE_COKSATIRLI, (eslesen) =>
    eslesen.replace(/[^\r\n]/g, ' '),
  );
  const ihlaller = [];
  maskeli.split(/\r?\n/).forEach((satir, indeks) => {
    const bulunan = satirdaYasakIfadeBul(satir);
    if (bulunan) {
      ihlaller.push({ satir: indeks + 1, ifade: bulunan });
    }
  });
  return ihlaller;
}

function dosyalariTopla(klasor, uzantilar, sonuc = []) {
  if (!fs.existsSync(klasor)) {
    return sonuc;
  }

  const girdiler = fs.readdirSync(klasor, { withFileTypes: true });
  for (const girdi of girdiler) {
    const tamYol = path.join(klasor, girdi.name);
    if (girdi.isDirectory()) {
      dosyalariTopla(tamYol, uzantilar, sonuc);
    } else if (
      girdi.isFile() &&
      uzantilar.has(path.extname(girdi.name).toLowerCase())
    ) {
      sonuc.push(tamYol);
    }
  }
  return sonuc;
}

export function yasakIfadeTara(kokDizin) {
  const ihlaller = [];

  for (const [klasorAdi, uzantilar] of KLASOR_UZANTILARI) {
    const klasorYolu = path.join(kokDizin, klasorAdi);
    const dosyalar = dosyalariTopla(klasorYolu, uzantilar).sort();

    for (const dosyaYolu of dosyalar) {
      const icerik = fs.readFileSync(dosyaYolu, 'utf-8');
      const goreliYol = path
        .relative(kokDizin, dosyaYolu)
        .split(path.sep)
        .join('/');

      for (const bulunan of metindeYasakIfadeBul(icerik)) {
        ihlaller.push({
          dosya: goreliYol,
          satir: bulunan.satir,
          ifade: bulunan.ifade,
        });
      }
    }
  }

  return ihlaller;
}

export function cliCalistir(kokDizin, yazdir = console.log) {
  const ihlaller = yasakIfadeTara(kokDizin);
  for (const ihlal of ihlaller) {
    yazdir(`${ihlal.dosya}:${ihlal.satir}`);
  }
  return ihlaller.length > 0 ? 1 : 0;
}

const calisanDosya = process.argv[1]
  ? pathToFileURL(path.resolve(process.argv[1])).href
  : '';

if (calisanDosya === import.meta.url) {
  const betikKlasoru = path.dirname(fileURLToPath(import.meta.url));
  const kokDizin = process.argv[2]
    ? path.resolve(process.argv[2])
    : path.resolve(betikKlasoru, '..');
  process.exitCode = cliCalistir(kokDizin);
}
