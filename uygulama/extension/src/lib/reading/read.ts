import { extractElementText, findAdapter } from './adapters';
import { extractDomain, getPageSupportStatus } from './domain';
import { gorunmezKarakterleriAt, KALITE_MIN_KARAKTER, sadelestirMetin } from './quality';
import { readWithReadability } from './readability';
import { readSelection } from './selection';
import { isElementHidden } from './visibility';

export type ReadSource = 'selection' | 'adapter' | 'readability';

export type ReadResult =
  | {
      source: ReadSource;
      title: string | null;
      company: string | null;
      text: string;
      domain: string;
    }
  | {
      source: 'unsupported';
      title: null;
      company: null;
      text: '';
      domain: 'unknown';
      reason: 'non_http' | 'web_store' | 'invalid_url';
    }
  | {
      source: 'empty';
      title: null;
      company: null;
      text: '';
      domain: string;
    };

// ET-5 (AC-72): seçim yolunda başlık yalnız tek görünür h1'den; <title> kullanılmaz (K2-04).
function secimBasligi(doc: Document): string | null {
  const gorunur = Array.from(doc.querySelectorAll('h1')).filter((h1) => !isElementHidden(h1));
  if (gorunur.length !== 1) {
    return null;
  }
  return sadelestirMetin(gorunmezKarakterleriAt(extractElementText(gorunur[0]))) || null;
}

/**
 * Executes the 3-layer reading pipeline (selection -> site adapter -> Readability) for a page.
 */
export function read(doc: Document, url: string): ReadResult {
  const support = getPageSupportStatus(url);
  if (!support.supported) {
    return {
      source: 'unsupported',
      title: null,
      company: null,
      text: '',
      domain: 'unknown',
      reason: support.reason,
    };
  }

  const domain = extractDomain(support.parsed.hostname);

  const selectedText = readSelection(doc);
  if (selectedText !== null) {
    return {
      source: 'selection',
      title: secimBasligi(doc),
      company: null,
      text: gorunmezKarakterleriAt(selectedText),
      domain,
    };
  }

  const adapter = findAdapter(support.parsed.hostname);
  if (adapter) {
    const adapterOutput = adapter.read(doc);
    if (adapterOutput && adapterOutput.body.length < KALITE_MIN_KARAKTER) {
      // K2-10: adaptör gövdesi kalite kapısının altında kaldıysa (seçici yanlış öğeyi buldu)
      // Readability yedeği denenir; daha uzun metin bulursa o kullanılır, başlık ve şirket adaptörden.
      const yedek = readWithReadability(doc);
      if (yedek && yedek.body.length > adapterOutput.body.length) {
        return {
          source: 'readability',
          title: adapterOutput.title || yedek.title,
          company: adapterOutput.company,
          text: yedek.body,
          domain,
        };
      }
    }
    if (adapterOutput) {
      return {
        source: 'adapter',
        title: adapterOutput.title,
        company: adapterOutput.company,
        text: adapterOutput.body,
        domain,
      };
    }
  }

  const readabilityOutput = readWithReadability(doc);
  if (readabilityOutput) {
    return {
      source: 'readability',
      title: readabilityOutput.title,
      company: null,
      text: readabilityOutput.body,
      domain,
    };
  }

  return {
    source: 'empty',
    title: null,
    company: null,
    text: '',
    domain,
  };
}
