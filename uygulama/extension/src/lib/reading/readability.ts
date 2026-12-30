import { Readability } from '@mozilla/readability';
import { extractElementText } from './adapters';
import { gorunmezKarakterleriAt, sadelestirMetin } from './quality';
import { isElementHidden, isOwnElementHidden, isTextHidden } from './visibility';

export interface ReadabilityResult {
  title: string | null;
  body: string;
}

function pruneHiddenClones(liveEl: Element, cloneEl: Element): void {
  const liveNodes = Array.from(liveEl.childNodes);
  const cloneNodes = Array.from(cloneEl.childNodes);
  const count = Math.min(liveNodes.length, cloneNodes.length);
  // Kalıtsal stil (renk, yazı boyutu, visibility) metin düzeyinde: alt öğe ezebileceği için öğe silinmez.
  let metinGizli: boolean | null = null;

  for (let i = 0; i < count; i++) {
    const liveNode = liveNodes[i];
    const cloneNode = cloneNodes[i];
    if (liveNode.nodeType === 3) {
      if ((liveNode.nodeValue ?? '').trim()) {
        metinGizli ??= isTextHidden(liveEl);
        if (metinGizli) {
          cloneNode.remove();
        }
      }
      continue;
    }
    if (liveNode.nodeType !== 1 || cloneNode.nodeType !== 1) {
      continue;
    }
    if (isOwnElementHidden(liveNode as Element)) {
      cloneNode.remove();
    } else {
      pruneHiddenClones(liveNode as Element, cloneNode as Element);
    }
  }
}

/**
 * Parses a cloned copy of the document with Mozilla Readability without mutating the page DOM.
 */
export function readWithReadability(doc: Document): ReadabilityResult | null {
  try {
    const clonedDoc = doc.cloneNode(true) as Document;
    if (doc.documentElement && clonedDoc.documentElement) {
      if (isOwnElementHidden(doc.documentElement)) {
        return null;
      }
      pruneHiddenClones(doc.documentElement, clonedDoc.documentElement);
    }

    const parsed = new Readability(clonedDoc).parse();
    if (!parsed) {
      return null;
    }

    // textContent liste maddelerini ve başlıkları birbirine yapıştırır ("NiteliklerKurum ...") ve
    // motor bölüm başlıklarını göremez: satırlar, temizlenmiş içerikten blok blok okunur.
    const icerik = new DOMParser().parseFromString(parsed.content ?? '', 'text/html').body;
    const body = sadelestirMetin(
      gorunmezKarakterleriAt(extractElementText(icerik) || (parsed.textContent ?? '')),
    );
    if (!body) {
      return null;
    }

    // Sayfada tek görünür h1 varsa ilan başlığı odur; <title> çoğunlukla "Başlık - Şirket" biçimindedir.
    const visibleH1s = Array.from(doc.querySelectorAll('h1')).filter(
      (h1) => !isElementHidden(h1),
    );
    const h1Title = visibleH1s.length === 1 ? extractElementText(visibleH1s[0]) : '';
    const rawTitle =
      h1Title ||
      sadelestirMetin(gorunmezKarakterleriAt(parsed.title ?? '')) ||
      sadelestirMetin(gorunmezKarakterleriAt(doc.title ?? ''));
    return {
      title: rawTitle || null,
      body,
    };
  } catch {
    return null;
  }
}
