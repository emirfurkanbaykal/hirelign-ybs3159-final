import { KALITE_KAPISI_MESAJI } from '../ui/copy';

export type KaliteKapisiHataKodu = 'too_short' | 'too_long' | 'no_requirements';

export type KaliteKapisiSonucu =
  | { ok: true; metin: string }
  | { ok: false; kod: KaliteKapisiHataKodu; mesaj: string };

const MIN_KARAKTER = 300;
const MAX_KARAKTER = 15000;

/** Türkçe başlıklar: ek alabilir ("gereksinimlerimiz"), yalnız başta kelime sınırı istenir. */
const GEREKSINIM_BASLIKLARI = [
  'aranan nitelikler',
  'genel nitelikler',
  'nitelikler',
  'gereksinimler',
  'beklentiler',
  'aradigimiz',
  'is tanimi ve nitelikler',
  'aradiklarimiz',
  'yetkinlikler',
  'beceriler',
  'tercih sebebi',
] as const;

/** İngilizce başlıklar: iki yanda kelime sınırı ("skillset" sayılmaz). */
const INGILIZCE_BASLIKLAR = ['requirements', 'qualifications', "what you'll need", 'skills'] as const;

/** Cümle içinde de geçen kalıplar: yalnız satır başında (madde işaretiyle olabilir) başlık sayılır. */
const SATIR_BASI_BASLIKLAR = ['must have'] as const;

/** "you have" yalnız satırın geri kalanı boşsa ya da ":" ile bitiyorsa başlıktır (F3-AC-37). */
const YOU_HAVE_BASLIGI = /^[ \t]*(?:[-*\u2022\u00b7][ \t]*)?you have(?![\p{L}\p{N}'\u2019])(?:[^\n]*:)?[ \t]*$/mu;

/**
 * Cümle içinde de geçen İngilizce başlıklar ("What we're looking for:", "About you"): yalnız satırın
 * tamamı buysa sayılır. Motorun başlık listesi: app/services/job_posting/sections.py.
 */
const TAM_SATIR_BASLIGI =
  /^[ \t]*(?:[-*\u2022\u00b7][ \t]*)?(?:(?:what|who) we(?:'re| are) looking for|who you are|about you|what you(?:'ll| will)? (?:bring|need)|your profile)[ \t]*[:?]?[ \t]*$/m;

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function turkceKatla(metin: string): string {
  return metin
    .toLocaleLowerCase('tr')
    .replace(/[\u2018\u2019]/g, "'")
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/ı/g, 'i')
    .replace(/ğ/g, 'g')
    .replace(/ü/g, 'u')
    .replace(/ş/g, 's')
    .replace(/ö/g, 'o')
    .replace(/ç/g, 'c');
}

const PYTHON_INLINE_WS_CLASS =
  '\\t\\v\\f\\x1c-\\x1f\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const PYTHON_INLINE_WS_REGEX = new RegExp(`[${PYTHON_INLINE_WS_CLASS}]+`, 'g');
const PYTHON_EDGE_WS_REGEX = new RegExp(
  `^[${PYTHON_INLINE_WS_CLASS}]+|[${PYTHON_INLINE_WS_CLASS}]+$`,
  'g',
);

/**
 * Matches any run of whitespace recognized by Python's str.split().
 */
export const PYTHON_WHITESPACE_REGEX = new RegExp(`[\\n\\r${PYTHON_INLINE_WS_CLASS}]+`, 'g');

const GEREKSINIM_DESENLERI: readonly RegExp[] = [
  ...GEREKSINIM_BASLIKLARI.map((baslik) => new RegExp(`(?:^|[^a-z0-9])${escapeRegExp(baslik)}`)),
  ...INGILIZCE_BASLIKLAR.map(
    (baslik) => new RegExp(`(?:^|[^a-z0-9])${escapeRegExp(baslik)}(?![a-z0-9])`),
  ),
  ...SATIR_BASI_BASLIKLAR.map(
    (baslik) => new RegExp(`^[ \\t]*(?:[-*\u2022\u00b7][ \\t]*)?${escapeRegExp(baslik)}(?![a-z0-9])`, 'm'),
  ),
  YOU_HAVE_BASLIGI,
  TAM_SATIR_BASLIGI,
];

/**
 * Görünmeyen biçim karakterleri: yumuşak tire, sıfır genişlikli boşluk/birleştirici, yön işaretleri
 * (LRM/RLM, gömme/geçersiz kılma, yalıtım), kelime birleştirici ve görünmez işleçler, BOM,
 * Unicode etiket karakterleri (U+E0000–E007F, görünmez ASCII kaçırma).
 */
const GORUNMEZ_KARAKTERLER =
  /[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]|[\u{e0000}-\u{e007f}]/gu;

/**
 * Sayfadan okunan metindeki görünmeyen biçim karakterlerini atar (K2-01). Okuma katmanında
 * uygulanır; sadelestirMetin bunları korur (C-11: sunucunun str.split() sayımıyla aynı uzunluk).
 */
export function gorunmezKarakterleriAt(metin: string): string {
  return metin.replace(GORUNMEZ_KARAKTERLER, '');
}

/** En kısa geçerli ilan uzunluğu (okuma katmanı yedek kararında da kullanılır). */
export const KALITE_MIN_KARAKTER = MIN_KARAKTER;

/**
 * Normalizes line breaks and collapses redundant whitespace while keeping paragraph boundaries.
 */
export function sadelestirMetin(metin: string): string {
  return metin
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((satir) => satir.replace(PYTHON_INLINE_WS_REGEX, ' ').replace(PYTHON_EDGE_WS_REGEX, ''))
    .filter((satir) => satir.length > 0)
    .join('\n');
}

function gereksinimBolumuVarMi(metin: string): boolean {
  const katlanmis = turkceKatla(metin);
  return GEREKSINIM_DESENLERI.some((desen) => desen.test(katlanmis));
}

/**
 * Validates extracted job text against length bounds and requirements section keywords.
 */
export function kaliteKapisi(metin: string): KaliteKapisiSonucu {
  const temiz = sadelestirMetin(metin);

  if ([...temiz].length < MIN_KARAKTER) {
    return {
      ok: false,
      kod: 'too_short',
      mesaj: KALITE_KAPISI_MESAJI.too_short,
    };
  }

  if ([...temiz].length > MAX_KARAKTER) {
    return {
      ok: false,
      kod: 'too_long',
      mesaj: KALITE_KAPISI_MESAJI.too_long,
    };
  }

  if (!gereksinimBolumuVarMi(temiz)) {
    return {
      ok: false,
      kod: 'no_requirements',
      mesaj: KALITE_KAPISI_MESAJI.no_requirements,
    };
  }

  return { ok: true, metin: temiz };
}
