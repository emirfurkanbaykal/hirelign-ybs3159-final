import { gorunmezKarakterleriAt, PYTHON_WHITESPACE_REGEX, sadelestirMetin } from '../quality';
import { isOwnElementHidden, isSubtreeHidden, isTextHidden } from '../visibility';
import { indeedAdapter } from './indeed';
import { kariyernetAdapter } from './kariyernet';
import { linkedinAdapter } from './linkedin';
import { youthallAdapter } from './youthall';

export interface AdapterReadOutput {
  title: string;
  company: string | null;
  body: string;
}

export interface JobAdapter {
  name: string;
  domains: readonly string[];
  read: (doc: Document) => AdapterReadOutput | null;
}

export interface AdapterSelectors {
  title: string | readonly string[];
  company: string | readonly string[];
  body: string | readonly string[];
}

const BLOCK_TAGS = new Set([
  'P',
  'DIV',
  'SECTION',
  'ARTICLE',
  'HEADER',
  'FOOTER',
  'ASIDE',
  'MAIN',
  'NAV',
  'H1',
  'H2',
  'H3',
  'H4',
  'H5',
  'H6',
  'LI',
  'UL',
  'OL',
  'BLOCKQUOTE',
  'PRE',
  'TR',
  'DT',
  'DD',
  'TABLE',
  'THEAD',
  'TBODY',
  'TFOOT',
]);

function collectElementChunks(node: Node, chunks: string[]): void {
  if (node.nodeType === 3) {
    const value = node.nodeValue ?? '';
    const parent = node.parentElement;
    if (value && !(parent && value.trim() && isTextHidden(parent))) {
      chunks.push(value.replace(PYTHON_WHITESPACE_REGEX, ' '));
    }
    return;
  }

  if (node.nodeType !== 1) {
    return;
  }

  const el = node as Element;
  if (isOwnElementHidden(el)) {
    return;
  }

  const tag = el.tagName.toUpperCase();
  if (tag === 'BR' || tag === 'HR') {
    chunks.push('\n');
    return;
  }

  const isBlock = BLOCK_TAGS.has(tag);
  if (isBlock) {
    chunks.push('\n');
  }

  for (const child of Array.from(el.childNodes)) {
    collectElementChunks(child, chunks);
  }

  if (isBlock) {
    chunks.push('\n');
  } else if (tag === 'TD' || tag === 'TH') {
    chunks.push(' ');
  }
}

/**
 * Extracts normalized, newline-separated block text from a DOM element without mutating it.
 */
export function extractElementText(element: Element): string {
  if (isSubtreeHidden(element)) {
    return '';
  }

  const chunks: string[] = [];
  collectElementChunks(element, chunks);
  return sadelestirMetin(gorunmezKarakterleriAt(chunks.join('')));
}

function queryMatches(doc: Document, selector: string): Element[] {
  if (typeof doc.querySelectorAll === 'function') {
    return Array.from(doc.querySelectorAll(selector));
  }
  const single = doc.querySelector(selector);
  return single ? [single] : [];
}

function queryFirstText(
  doc: Document,
  selectorOrList: string | readonly string[],
): string {
  const selectors = typeof selectorOrList === 'string' ? [selectorOrList] : selectorOrList;
  for (const selector of selectors) {
    for (const match of queryMatches(doc, selector)) {
      const text = extractElementText(match);
      if (text) {
        return text;
      }
    }
  }
  return '';
}

/**
 * Gövde için: bütün seçicilerin bütün eşleşmeleri arasından en uzun görünür metni alır
 * (ilk eşleşme "Paylaş" gibi kısa bir öğe olabilir, K2-10).
 */
function queryLongestText(
  doc: Document,
  selectorOrList: string | readonly string[],
): string {
  const selectors = typeof selectorOrList === 'string' ? [selectorOrList] : selectorOrList;
  let enUzun = '';
  for (const selector of selectors) {
    for (const match of queryMatches(doc, selector)) {
      const text = extractElementText(match);
      if (text.length > enUzun.length) {
        enUzun = text;
      }
    }
  }
  return enUzun;
}

/**
 * Shared selector-based job reader for site adapters. Returns null if title or body is missing.
 */
export function readAdapterSelectors(
  doc: Document,
  selectors: AdapterSelectors,
): AdapterReadOutput | null {
  try {
    const title = queryFirstText(doc, selectors.title);
    const body = queryLongestText(doc, selectors.body);
    if (!title || !body) {
      return null;
    }

    const companyText = queryFirstText(doc, selectors.company);

    return {
      title,
      company: companyText || null,
      body,
    };
  } catch {
    return null;
  }
}

export const ADAPTERS: readonly JobAdapter[] = [
  linkedinAdapter,
  kariyernetAdapter,
  youthallAdapter,
  indeedAdapter,
];

function matchesHost(hostname: string, domain: string): boolean {
  return hostname === domain || hostname.endsWith(`.${domain}`);
}

/**
 * Finds the matching site adapter for a hostname (including subdomains).
 */
export function findAdapter(hostname: string): JobAdapter | null {
  const normalized = hostname.trim().toLowerCase().replace(/\.$/, '');
  if (!normalized) {
    return null;
  }

  return ADAPTERS.find((adapter) => adapter.domains.some((d) => matchesHost(normalized, d))) ?? null;
}
