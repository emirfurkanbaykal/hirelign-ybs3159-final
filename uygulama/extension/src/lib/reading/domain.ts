import { getDomain } from 'tldts';

export type PageSupportStatus =
  | { supported: true; parsed: URL }
  | { supported: false; reason: 'non_http' | 'web_store' | 'invalid_url' };

function parseHostname(input: string): string {
  const trimmed = input.trim();
  if (!trimmed) {
    return '';
  }

  try {
    const url = trimmed.includes('://') ? new URL(trimmed) : new URL(`http://${trimmed}`);
    return url.hostname.toLowerCase().replace(/\.$/, '');
  } catch {
    return '';
  }
}

const DOMAIN_PATTERN = /^[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$/;
const IPV4_PATTERN = /^\d{1,3}(\.\d{1,3}){3}$/;
const MAX_DOMAIN_LENGTH = 253;

function isValidDomainHost(host: string): boolean {
  if (
    !host ||
    host === 'localhost' ||
    host.endsWith('.localhost') ||
    host.startsWith('[') ||
    IPV4_PATTERN.test(host) ||
    host.length > MAX_DOMAIN_LENGTH
  ) {
    return false;
  }

  return DOMAIN_PATTERN.test(host);
}

/**
 * Extracts the registrable domain (eTLD+1) from a URL or hostname.
 * Returns "unknown" for IP addresses, localhost, and invalid inputs.
 */
export function extractDomain(urlOrHostname: string): string {
  const hostname = parseHostname(urlOrHostname);
  if (!isValidDomainHost(hostname)) {
    return 'unknown';
  }

  const domain = getDomain(hostname);
  if (!domain || !isValidDomainHost(domain)) {
    return 'unknown';
  }

  return domain;
}

/**
 * Checks whether a page URL can be read (http/https and outside Chrome Web Store).
 */
export function getPageSupportStatus(rawUrl: string): PageSupportStatus {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return { supported: false, reason: 'invalid_url' };
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return { supported: false, reason: 'non_http' };
  }

  const host = parsed.hostname.toLowerCase();
  const path = parsed.pathname.toLowerCase();
  if (
    host === 'chromewebstore.google.com' ||
    (host === 'chrome.google.com' && path.startsWith('/webstore'))
  ) {
    return { supported: false, reason: 'web_store' };
  }

  return { supported: true, parsed };
}

export function isReadableUrl(rawUrl: string): boolean {
  return getPageSupportStatus(rawUrl).supported;
}
