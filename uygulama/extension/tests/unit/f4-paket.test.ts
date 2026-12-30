import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

// F4 (kırmızı iskelet, architect): üretim manifesti ve içerik betiği paketi.
// F4-AC-1, F4-AC-23 (spec/F4-SPEC.md §3.2, §4.3). Önce `npm run build` gerekir.

const CIKTI_DIZINI = path.resolve(__dirname, '../../.output/chrome-mv3');

function manifestOku(): Record<string, unknown> {
  const yol = path.join(CIKTI_DIZINI, 'manifest.json');
  if (!fs.existsSync(yol)) throw new Error('Üretim manifesti bulunamadı: once npm run build');
  return JSON.parse(fs.readFileSync(yol, 'utf-8')) as Record<string, unknown>;
}

describe('üretim manifesti (AC-1)', () => {
  it('zorunlu izinler dört, host_permissions ve statik content_scripts yok', () => {
    const m = manifestOku();
    expect([...(m.permissions as string[])].sort()).toEqual(
      ['activeTab', 'scripting', 'sidePanel', 'storage'],
    );
    expect(m).not.toHaveProperty('host_permissions');
    expect(m).not.toHaveProperty('content_scripts');
  });

  it('optional_host_permissions tam olarak dört site kökeni', () => {
    const m = manifestOku();
    expect(Array.isArray(m.optional_host_permissions)).toBe(true);
    expect([...(m.optional_host_permissions as string[])].sort()).toEqual([
      'https://*.indeed.com/*',
      'https://*.kariyer.net/*',
      'https://*.linkedin.com/*',
      'https://*.youthall.com/*',
    ]);
  });
});

describe('içerik betiği paketi (AC-23)', () => {
  const YASAK = [
    'fetch',
    'XMLHttpRequest',
    'sendBeacon',
    'WebSocket',
    'chrome.storage',
    'Authorization',
    'executeScript',
  ];

  it('dugme.js var, 20 000 baytı aşmaz, ağ/depolama/okuma çağrısı içermez', () => {
    manifestOku();
    const yol = path.join(CIKTI_DIZINI, 'dugme.js');
    expect(fs.existsSync(yol)).toBe(true);
    const bayt = fs.statSync(yol).size;
    expect(bayt).toBeLessThanOrEqual(20_000);
    const icerik = fs.readFileSync(yol, 'utf-8');
    for (const ifade of YASAK) {
      expect(icerik.includes(ifade), `dugme.js içinde "${ifade}" geçmemeli`).toBe(false);
    }
  });
});
