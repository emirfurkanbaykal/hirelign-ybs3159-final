import { describe, expect, it } from 'vitest';
import { readSelection } from '../../../src/lib/reading/selection';

function createDocWithSelection(selectedText: string | null): Document {
  const doc = new DOMParser().parseFromString('<html><body><p>Test</p></body></html>', 'text/html');
  Object.defineProperty(doc, 'getSelection', {
    value: () =>
      selectedText === null
        ? null
        : ({
            toString: () => selectedText,
          } as Selection),
    configurable: true,
  });
  return doc;
}

describe('selection', () => {
  it('kırpılmış seçim >= 50 karakterse metni döner (AC-26)', () => {
    const exact50 = 'a'.repeat(50);
    const padded50 = `   \n\t${exact50}   \n`;
    expect(readSelection(createDocWithSelection(exact50))).toBe(exact50);
    expect(readSelection(createDocWithSelection(padded50))).toBe(exact50);
  });

  it('49 karakter veya boş seçimi yok sayar (AC-26)', () => {
    const exact49 = 'a'.repeat(49);
    const padded49 = `   ${exact49}   `;
    expect(readSelection(createDocWithSelection(exact49))).toBeNull();
    expect(readSelection(createDocWithSelection(padded49))).toBeNull();
    expect(readSelection(createDocWithSelection('   \n\t  '))).toBeNull();
    expect(readSelection(createDocWithSelection(null))).toBeNull();
  });
});
