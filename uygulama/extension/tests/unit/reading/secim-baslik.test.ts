import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { read } from '../../../src/lib/reading/read';

// F3 (kırmızı iskelet): ET-5, F3-AC-72. Seçim yolunda başlık tek görünür h1'den okunur;
// sayfanın <title>'ı kullanılmaz (K2-04). Seçimde adaptör ve Readability gövdesi okunmaz
// (F2-AC-26 korunur). Kurgusal sayfalar.

const fixturesDir = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  '../../fixtures/pages',
);
const SECIM = 'Aranan Nitelikler: ' + 'kurgusal deneyim '.repeat(3);

function sayfa(html: string): Document {
  return new DOMParser().parseFromString(html, 'text/html');
}

function setSelection(doc: Document, value: string) {
  Object.defineProperty(doc, 'getSelection', {
    value: () => ({ toString: () => value }) as Selection,
    configurable: true,
  });
}

function govde(h1ler: string): string {
  return `<!DOCTYPE html><html><head><title>Ana Sayfa | Örnek Kariyer Sitesi</title></head><body>${h1ler}<p>${'İlan açıklaması. '.repeat(10)}</p></body></html>`;
}

describe('seçim yolunda başlık (AC-72)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('Kariyer.net sayfasında seçimle okununca başlık h1 metnidir, <title> değil', () => {
    const html = readFileSync(path.join(fixturesDir, 'kariyernet.html'), 'utf-8');
    const doc = sayfa(html);
    setSelection(doc, SECIM);

    const sonuc = read(doc, 'https://www.kariyer.net/is-ilani/200');

    expect(sonuc.source).toBe('selection');
    expect(sonuc.title).toBe('Tedarik Zinciri Planlama Uzmanı');
    expect(sonuc.company).toBeNull();
  });

  it('h1 yoksa ya da birden çok görünür h1 varsa başlık null; <title> kullanılmaz', () => {
    for (const h1ler of ['', '<h1>Birinci İlan</h1><h1>İkinci İlan</h1>']) {
      const doc = sayfa(govde(h1ler));
      setSelection(doc, SECIM);
      const sonuc = read(doc, 'https://kariyer.isyeri.com.tr/ilan/1');
      expect(sonuc.source).toBe('selection');
      expect(sonuc.title).toBeNull();
    }
  });

  it('gizli h1 sayılmaz; başlıktaki görünmez karakterler atılır', () => {
    const doc = sayfa(
      govde('<h1 style="display:none">Gizli Başlık</h1><h1>Veri\u200b  Analisti</h1>'),
    );
    setSelection(doc, SECIM);

    const sonuc = read(doc, 'https://kariyer.isyeri.com.tr/ilan/2');

    expect(sonuc.title).toBe('Veri Analisti');
  });

  it('seçimde adaptör ve Readability gövdesi yine okunmaz (F2-AC-26 korunur)', () => {
    const html = readFileSync(path.join(fixturesDir, 'kariyernet.html'), 'utf-8');
    const doc = sayfa(html);
    setSelection(doc, SECIM);
    const cloneSpy = vi.spyOn(doc, 'cloneNode');
    const querySpy = vi.spyOn(doc, 'querySelector');

    const sonuc = read(doc, 'https://www.kariyer.net/is-ilani/200');

    expect(sonuc.text).toBe(SECIM.trim());
    expect(cloneSpy).not.toHaveBeenCalled();
    expect(querySpy).not.toHaveBeenCalled();
  });
});
