const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE']);

type StyleProps = Partial<
  Pick<
    CSSStyleDeclaration,
    | 'display'
    | 'visibility'
    | 'opacity'
    | 'fontSize'
    | 'position'
    | 'clip'
    | 'clipPath'
    | 'left'
    | 'top'
    | 'right'
    | 'bottom'
    | 'transform'
    | 'textIndent'
    | 'height'
    | 'maxHeight'
    | 'width'
    | 'maxWidth'
    | 'overflow'
    | 'overflowX'
    | 'overflowY'
    | 'color'
  >
>;

/** Ekran dışına itme eşiği (px): bu değerden daha negatif konum, kaydırma ya da girinti gizli sayılır. */
const EKRAN_DISI_ESIK_PX = -999;

function readElementStyle(el: Element): StyleProps | null {
  try {
    const view = el.ownerDocument?.defaultView;
    if (view && typeof view.getComputedStyle === 'function') {
      return view.getComputedStyle(el);
    }
    if (typeof globalThis.getComputedStyle === 'function') {
      return globalThis.getComputedStyle(el);
    }
  } catch {
    return null;
  }

  return (el as Partial<HTMLElement>).style ?? null;
}

function deger(v: string | undefined): string {
  return (v ?? '').trim().toLowerCase();
}

function pxDegeri(v: string | undefined): number | null {
  const m = /^(-?\d*\.?\d+)(px)?$/.exec(deger(v));
  if (!m) {
    return null;
  }
  const n = Number.parseFloat(m[1]);
  return Number.isNaN(n) ? null : n;
}

function konumluMu(style: StyleProps): boolean {
  const pozisyon = deger(style.position);
  return pozisyon === 'absolute' || pozisyon === 'fixed';
}

function tasmaGizliMi(style: StyleProps): boolean {
  return [style.overflow, style.overflowX, style.overflowY].some((o) =>
    deger(o)
      .split(/\s+/)
      .some((p) => p === 'hidden' || p === 'clip'),
  );
}

function seffafRenkMi(v: string | undefined): boolean {
  const d = deger(v);
  if (d === 'transparent') {
    return true;
  }
  const m = /^(?:rgba?|hsla?)\((.+)\)$/.exec(d);
  if (!m) {
    return false;
  }
  // "rgba(0, 0, 0, 0)" ve "rgb(0 0 0 / 0)" biçimlerinin ikisi de.
  const parcalar = m[1].split(/[\s,/]+/).filter((p) => p.length > 0);
  if (parcalar.length < 4) {
    return false;
  }
  const alfa = parcalar[parcalar.length - 1];
  const n = alfa.endsWith('%') ? Number.parseFloat(alfa) / 100 : Number.parseFloat(alfa);
  return !Number.isNaN(n) && n <= 0;
}

function yuzdeVeyaPx(p: string): { deger: number; yuzde: boolean } | null {
  const m = /^(-?\d*\.?\d+)(%|px)?$/.exec(p);
  if (!m) {
    return null;
  }
  return { deger: Number.parseFloat(m[1]), yuzde: m[2] === '%' };
}

/** clip-path: inset(...) tüm kutuyu kesiyor mu? (üst+alt ya da sol+sağ ≥ %100) */
function insetTamKirpiyorMu(ic: string): boolean {
  const govde = ic.split(/\s+round\s+/)[0];
  const ham = govde.split(/\s+/).filter((p) => p.length > 0);
  const degerler = ham.map(yuzdeVeyaPx);
  if (degerler.length === 0 || degerler.length > 4 || degerler.some((d) => d === null)) {
    return false;
  }
  const d = degerler as { deger: number; yuzde: boolean }[];
  const [ust, sag = ust, alt = ust, sol = sag] = d;
  const toplamYuzde = (a: typeof ust, b: typeof ust) => a.yuzde && b.yuzde && a.deger + b.deger >= 100;
  return toplamYuzde(ust, alt) || toplamYuzde(sol, sag);
}

function kirpilmisMi(style: StyleProps): boolean {
  const clip = deger(style.clip).replace(/\s+/g, '');
  if (konumluMu(style) && clip.startsWith('rect(')) {
    const sayilar = clip
      .slice(5, -1)
      .split(',')
      .map((p) => Number.parseFloat(p));
    if (sayilar.length === 4 && sayilar.every((n) => !Number.isNaN(n))) {
      const [ust, sag, alt, sol] = sayilar;
      if (alt - ust <= 1 || sag - sol <= 1) {
        return true;
      }
    }
  }

  const clipPath = deger(style.clipPath).replace(/\s+/g, ' ');
  const inset = /^inset\((.*)\)$/.exec(clipPath);
  if (inset && insetTamKirpiyorMu(inset[1].trim())) {
    return true;
  }
  if (/^circle\(\s*0(?:px|%)?(?:\s|\))/.test(clipPath)) {
    return true;
  }
  if (/^ellipse\(\s*0(?:px|%)?\s/.test(clipPath) || /^ellipse\(\s*\S+\s+0(?:px|%)?(?:\s|\))/.test(clipPath)) {
    return true;
  }
  return false;
}

/** transform: hesaplanmış "matrix(a, b, c, d, tx, ty)" ya da translate/scale biçimleri. */
function donusumGizliyorMu(v: string | undefined): boolean {
  const d = deger(v).replace(/\s+/g, '');
  if (!d || d === 'none') {
    return false;
  }
  const matris = /^matrix\(([^)]+)\)$/.exec(d);
  if (matris) {
    const s = matris[1].split(',').map((p) => Number.parseFloat(p));
    if (s.length === 6 && s.every((n) => !Number.isNaN(n))) {
      const [a, b, c, dd, tx, ty] = s;
      if ((a === 0 && b === 0) || (c === 0 && dd === 0)) {
        return true;
      }
      return tx <= EKRAN_DISI_ESIK_PX || ty <= EKRAN_DISI_ESIK_PX;
    }
  }
  if (/scale[xy]?\(0(?:[,)])/.test(d)) {
    return true;
  }
  for (const m of d.matchAll(/translate[xy]?\((-?\d*\.?\d+)px(?:,(-?\d*\.?\d+)px)?\)/g)) {
    for (const parca of [m[1], m[2]]) {
      if (parca !== undefined && Number.parseFloat(parca) <= EKRAN_DISI_ESIK_PX) {
        return true;
      }
    }
  }
  return false;
}

function ekranDisindaMi(style: StyleProps): boolean {
  if (konumluMu(style)) {
    for (const v of [style.left, style.top, style.right, style.bottom]) {
      const n = pxDegeri(v);
      if (n !== null && n <= EKRAN_DISI_ESIK_PX) {
        return true;
      }
    }
  }
  if (donusumGizliyorMu(style.transform)) {
    return true;
  }
  const girinti = pxDegeri(style.textIndent);
  return girinti !== null && girinti <= EKRAN_DISI_ESIK_PX;
}

function sifirBoyutluMu(style: StyleProps): boolean {
  if (!tasmaGizliMi(style)) {
    return false;
  }
  const boyutlar = [style.height, style.maxHeight, style.width, style.maxWidth];
  if (boyutlar.some((v) => {
    const n = pxDegeri(v);
    return n !== null && n <= 0;
  })) {
    return true;
  }
  // "sr-only" kalıbı: konumlu, 1px × 1px, taşma gizli.
  const en = pxDegeri(style.width);
  const boy = pxDegeri(style.height);
  return konumluMu(style) && en !== null && boy !== null && en <= 1 && boy <= 1;
}

/**
 * Kalıtsal olmayan, bütün alt ağacı görünmez yapan stil kuralları. Alt öğe bunları geri alamaz.
 */
function altAgaciGizliyorMu(style: StyleProps | null): boolean {
  if (!style) {
    return false;
  }
  if (deger(style.display) === 'none') {
    return true;
  }
  const opacity = Number.parseFloat(deger(style.opacity));
  if (!Number.isNaN(opacity) && opacity <= 0) {
    return true;
  }
  return kirpilmisMi(style) || ekranDisindaMi(style) || sifirBoyutluMu(style);
}

/**
 * Checks whether an element itself (ignoring ancestors) hides its whole subtree:
 * non-rendered tags, hidden / aria-hidden, and non-inherited hiding styles.
 * Inherited styles (visibility, color, font-size) are NOT checked here because a child
 * can override them; use {@link isTextHidden} for those.
 */
export function isOwnElementHidden(el: Element): boolean {
  const tag = el.tagName.toUpperCase();
  if (SKIP_TAGS.has(tag)) {
    return true;
  }

  if (el.hasAttribute('hidden')) {
    return true;
  }

  const ariaHidden = el.getAttribute('aria-hidden');
  if (ariaHidden !== null && ariaHidden.trim().toLowerCase() === 'true') {
    return true;
  }

  return altAgaciGizliyorMu(readElementStyle(el));
}

type KalitsalOzellik = 'visibility' | 'color' | 'fontSize';

/**
 * Kalıtsal bir özelliğin etkin değeri: öğeden yukarı doğru ilk boş olmayan hesaplanmış değer.
 * Tarayıcı kalıtımı zaten çözer (ilk adımda döner); jsdom bildirilmemiş değeri boş verebilir.
 */
function etkinDeger(el: Element, ozellik: KalitsalOzellik): string {
  let current: Element | null = el;
  while (current) {
    const v = deger(readElementStyle(current)?.[ozellik]);
    if (v && v !== 'inherit' && v !== 'initial' && v !== 'unset') {
      return v;
    }
    current = current.parentElement;
  }
  return '';
}

const KANAL_FARKI_ESIK = 8;
const BEYAZ: Rgb = [255, 255, 255];

type Rgb = [number, number, number];

const sayi = (x: string): number => (x === 'none' ? 0 : Number.parseFloat(x));

function alfaCoz(x: string | undefined): number | null {
  if (x === undefined) {
    return 1;
  }
  const a = x.endsWith('%') ? Number.parseFloat(x) / 100 : sayi(x);
  return Number.isNaN(a) ? null : Math.min(1, Math.max(0, a));
}

const kisitla = (n: number): number => Math.min(255, Math.max(0, n));
const gamaKodla = (c: number): number => {
  const k = Math.min(1, Math.max(0, c));
  return 255 * (k <= 0.0031308 ? 12.92 * k : 1.055 * k ** (1 / 2.4) - 0.055);
};

function oklabRgb(L: number, a: number, b: number): Rgb {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    gamaKodla(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    gamaKodla(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    gamaKodla(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
  ];
}

function hslRgb(h: number, s: number, l: number): Rgb {
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1));
  };
  return [f(0) * 255, f(8) * 255, f(4) * 255];
}

/**
 * rgb()/rgba(), hsl()/hsla(), oklab(), oklch() ve color(srgb ...) biçimlerini çözer; alfa ile birlikte.
 * Tanınmayan ya da çözülemeyen biçim (display-p3, color-mix, var() vb.) null.
 */
function rgbCoz(v: string | undefined): { rgb: Rgb; alfa: number } | null {
  const m = /^(rgba?|hsla?|oklab|oklch|color)\((.+)\)$/.exec(deger(v));
  if (!m) {
    return null;
  }
  const islev = m[1];
  const p = m[2].split(/[\s,/]+/).filter((x) => x.length > 0);
  const yuzde = (x: string, tam: number) => (x.endsWith('%') ? (Number.parseFloat(x) * tam) / 100 : sayi(x));
  let rgb: Rgb;
  let alfaParca: string | undefined;
  if (islev === 'rgb' || islev === 'rgba') {
    if (p.length < 3 || p.length > 4) return null;
    rgb = [yuzde(p[0], 255), yuzde(p[1], 255), yuzde(p[2], 255)];
    alfaParca = p[3];
  } else if (islev === 'hsl' || islev === 'hsla') {
    if (p.length < 3 || p.length > 4) return null;
    const h = (((sayi(p[0]) % 360) + 360) % 360);
    rgb = hslRgb(h, yuzde(p[1], 1), yuzde(p[2], 1));
    alfaParca = p[3];
  } else if (islev === 'oklab' || islev === 'oklch') {
    if (p.length < 3 || p.length > 4) return null;
    const L = yuzde(p[0], 1);
    if (islev === 'oklab') {
      rgb = oklabRgb(L, yuzde(p[1], 0.4), yuzde(p[2], 0.4));
    } else {
      const c = yuzde(p[1], 0.4);
      const h = (sayi(p[2].replace(/deg$/, '')) * Math.PI) / 180;
      rgb = oklabRgb(L, c * Math.cos(h), c * Math.sin(h));
    }
    alfaParca = p[3];
  } else {
    if (p[0] !== 'srgb' || p.length < 4 || p.length > 5) return null;
    rgb = [yuzde(p[1], 1) * 255, yuzde(p[2], 1) * 255, yuzde(p[3], 1) * 255];
    alfaParca = p[4];
  }
  if (rgb.some((n) => Number.isNaN(n))) {
    return null;
  }
  const alfa = alfaCoz(alfaParca);
  if (alfa === null) {
    return null;
  }
  return { rgb: [kisitla(rgb[0]), kisitla(rgb[1]), kisitla(rgb[2])], alfa };
}

/**
 * Metin rengi, ata zincirindeki katmanların alfa karışımıyla elde edilen zeminle (ilk opak zemine ya da beyaza kadar)
 * her kanalda en çok 8 farklıysa gizlidir. Çözülemeyen zemin rengi ya da background-image varsa kural uygulanmaz
 * (şüphede gizli denmez, E103).
 */
function zeminleAyniRenkMi(el: Element): boolean {
  const metin = rgbCoz(etkinDeger(el, 'color'));
  if (!metin) {
    return false;
  }
  const katmanlar: Array<{ rgb: Rgb; alfa: number }> = [];
  let taban: Rgb = BEYAZ;
  let current: Element | null = el;
  while (current) {
    const stil = readElementStyle(current) as (StyleProps & {
      backgroundColor?: string;
      backgroundImage?: string;
    }) | null;
    const resim = deger(stil?.backgroundImage);
    if (resim !== '' && resim !== 'none') {
      return false;
    }
    const hamBg = deger(stil?.backgroundColor);
    if (hamBg !== '' && hamBg !== 'transparent' && hamBg !== 'initial' && hamBg !== 'inherit' && hamBg !== 'unset') {
      const bg = rgbCoz(hamBg);
      if (!bg) {
        return false;
      }
      if (bg.alfa >= 1) {
        taban = bg.rgb;
        break;
      }
      if (bg.alfa > 0) {
        katmanlar.push(bg);
      }
    }
    current = current.parentElement;
  }
  let zemin: Rgb = taban;
  for (let i = katmanlar.length - 1; i >= 0; i--) {
    const { rgb, alfa } = katmanlar[i];
    zemin = [0, 1, 2].map((k) => rgb[k] * alfa + zemin[k] * (1 - alfa)) as Rgb;
  }
  return metin.rgb.every((k, i) => Math.abs(k - zemin[i]) <= KANAL_FARKI_ESIK);
}

/**
 * Bu öğenin doğrudan metni kalıtsal stil yüzünden görünmez mi (visibility, şeffaf renk, sıfır yazı boyutu)?
 * Alt öğe bu değerleri kendisi ezebildiği için yalnızca metin düzeyinde değerlendirilir.
 */
export function isTextHidden(el: Element): boolean {
  const visibility = etkinDeger(el, 'visibility');
  if (visibility === 'hidden' || visibility === 'collapse') {
    return true;
  }
  if (seffafRenkMi(etkinDeger(el, 'color'))) {
    return true;
  }
  const fontSize = Number.parseFloat(etkinDeger(el, 'fontSize'));
  if (!Number.isNaN(fontSize) && fontSize <= 0) {
    return true;
  }
  return zeminleAyniRenkMi(el);
}

/**
 * Öğe ya da atalarından biri bütün alt ağacı gizliyor mu (yalnız kalıtsal olmayan kurallar)?
 * Kapsayıcı için kullanılır: içindeki metin kalıtsal stili ezip görünür olabilir.
 */
export function isSubtreeHidden(el: Element): boolean {
  let current: Element | null = el;
  while (current) {
    if (isOwnElementHidden(current)) {
      return true;
    }
    current = current.parentElement;
  }
  return false;
}

/**
 * Determines whether an element is hidden from the user: an ancestor hides the subtree,
 * or its own text is hidden by inherited styles.
 */
export function isElementHidden(el: Element): boolean {
  return isSubtreeHidden(el) || isTextHidden(el);
}
