import type { IcerikIletisi } from './iletiler';
import { OTOMATIK_METNI } from './metin';

export const DUGME_KOK_KIMLIGI = 'hirelign-uyumu-gor';

/** Çift halka: koyu dış halka açık sayfaya, beyaz iç halka mavi düğmeye karşı ≥ 3:1 (WCAG 2.4.11). */
export const ODAK_CSS =
  'button:focus-visible{outline:3px solid #111111 !important;outline-offset:2px;box-shadow:0 0 0 2px #ffffff !important}';

export interface DugmeTutamagi {
  dugme: HTMLButtonElement;
  kaldir: () => void;
}

const KAYIT = new WeakMap<Element, HTMLButtonElement>();

export function tiklamaIsle(olay: Event, gonder: (ileti: IcerikIletisi) => void): void {
  if (olay.isTrusted !== true) return;
  gonder({ tur: 'uyumu_gor' });
}

const DUGME_STILI: Record<string, string> = {
  background: '#1f4fd8',
  color: '#ffffff',
  border: '2px solid #ffffff',
  'border-radius': '999px',
  padding: '10px 18px',
  font: '600 14px system-ui, sans-serif',
  cursor: 'pointer',
  'box-shadow': '0 2px 8px rgba(0,0,0,0.35)',
};

/**
 * K3-06: sayfa CSS'i kökü gizleyemesin, büyütüp başka öğenin üstüne taşıyamasın (sahte tıklama yüzeyi).
 * Satır içi !important, yazar stil sayfasındaki !important kuralını da yener.
 */
const KOK_STILI: Record<string, string> = {
  position: 'fixed',
  right: '24px',
  bottom: '24px',
  top: 'auto',
  left: 'auto',
  'z-index': '2147483647',
  display: 'block',
  visibility: 'visible',
  opacity: '1',
  transform: 'none',
  width: 'auto',
  height: 'auto',
  'max-width': 'none',
  'max-height': 'none',
  margin: '0',
  padding: '0',
  border: '0',
  filter: 'none',
  'clip-path': 'none',
  overflow: 'visible',
  'pointer-events': 'auto',
};

export function dugmeyiKur(doc: Document, gonder: (ileti: IcerikIletisi) => void): DugmeTutamagi {
  const var_ = doc.getElementById(DUGME_KOK_KIMLIGI);
  const kayitli = var_ ? KAYIT.get(var_) : undefined;
  if (var_ && kayitli) return { dugme: kayitli, kaldir: () => var_.remove() };
  var_?.remove();

  const kok = doc.createElement('div');
  kok.id = DUGME_KOK_KIMLIGI;
  for (const [k, d] of Object.entries(KOK_STILI)) kok.style.setProperty(k, d, 'important');
  const golge = kok.attachShadow({ mode: 'closed' });
  const dugme = doc.createElement('button');
  dugme.type = 'button';
  dugme.textContent = OTOMATIK_METNI.dugme;
  dugme.setAttribute('aria-label', OTOMATIK_METNI.dugmeEtiketi);
  for (const [k, d] of Object.entries(DUGME_STILI)) dugme.style.setProperty(k, d);
  try {
    const sayfa = new CSSStyleSheet();
    sayfa.replaceSync(ODAK_CSS);
    golge.adoptedStyleSheets = [sayfa];
  } catch {
    // Kurulamayan ortamda odak çerçevesi tarayıcı varsayılanında kalır.
  }
  dugme.addEventListener('click', (olay) => tiklamaIsle(olay, gonder));
  golge.appendChild(dugme);
  (doc.body ?? doc.documentElement).appendChild(kok);
  KAYIT.set(kok, dugme);
  return { dugme, kaldir: () => kok.remove() };
}
