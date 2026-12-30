import { describe, expect, it } from 'vitest';
import { extractDomain, isReadableUrl } from '../../../src/lib/reading/domain';

describe('domain', () => {
  it('kök alan adını çıkarır ve IP/localhost için unknown döner (AC-29)', () => {
    expect(extractDomain('tr.linkedin.com')).toBe('linkedin.com');
    expect(extractDomain('www.kariyer.net')).toBe('kariyer.net');
    expect(extractDomain('isyeri.com.tr')).toBe('isyeri.com.tr');
    expect(extractDomain('127.0.0.1')).toBe('unknown');
    expect(extractDomain('10.0.0.1')).toBe('unknown');
    expect(extractDomain('http://10.0.0.1/ilan')).toBe('unknown');
    expect(extractDomain('[::1]')).toBe('unknown');
    expect(extractDomain('http://[::1]:8080/ilan')).toBe('unknown');
    expect(extractDomain('::1')).toBe('unknown');
    expect(extractDomain('intranet')).toBe('unknown');
    expect(extractDomain('http://intranet/ilan')).toBe('unknown');
    expect(extractDomain('xn--rnek-zoa.com.tr')).toBe('xn--rnek-zoa.com.tr');
    expect(extractDomain('https://sub.xn--rnek-zoa.com.tr/ilan/1')).toBe('xn--rnek-zoa.com.tr');
    expect(extractDomain(`${'a'.repeat(64)}.com`)).toBe('unknown');
    expect(
      extractDomain(
        `${'a'.repeat(60)}.${'b'.repeat(60)}.${'c'.repeat(60)}.${'d'.repeat(60)}.${'e'.repeat(10)}.com.tr`,
      ),
    ).toBe('unknown');
    expect(extractDomain('bad_host.com')).toBe('unknown');
    expect(extractDomain('localhost')).toBe('unknown');
    expect(extractDomain('sub.localhost')).toBe('unknown');
    expect(extractDomain('https://tr.linkedin.com/jobs/view/123')).toBe('linkedin.com');
    expect(extractDomain('http://127.0.0.1:8080/ilan')).toBe('unknown');
    expect(extractDomain('http://localhost:3000/ilan')).toBe('unknown');
    expect(extractDomain('')).toBe('unknown');
  });

  it('yalnızca http(s) ve Web Mağazası dışındaki sayfaları okunabilir sayar (AC-29)', () => {
    expect(isReadableUrl('https://tr.linkedin.com/jobs/view/123')).toBe(true);
    expect(isReadableUrl('http://localhost:3000/ilan')).toBe(true);
    expect(isReadableUrl('http://127.0.0.1:5173/ilan')).toBe(true);

    expect(isReadableUrl('chrome://extensions')).toBe(false);
    expect(isReadableUrl('chrome-extension://abcdef/sidepanel.html')).toBe(false);
    expect(isReadableUrl('file:///C:/ornek/ilan.html')).toBe(false);
    expect(isReadableUrl('about:blank')).toBe(false);
    expect(isReadableUrl('https://chromewebstore.google.com/detail/ornek/abc')).toBe(false);
    expect(isReadableUrl('https://chrome.google.com/webstore/detail/ornek/abc')).toBe(false);
    expect(isReadableUrl('not-a-valid-url')).toBe(false);
  });
});
