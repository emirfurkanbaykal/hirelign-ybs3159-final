import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

describe('ayarlar sayfası gövde yazısı (G6-2)', () => {
  it('index.html gövde yazısı ≥ 14px', () => {
    const html = fs.readFileSync(path.resolve(__dirname, '../../../entrypoints/options/index.html'), 'utf-8');
    const m = /body\s*\{[^}]*font-size:\s*(\d+)px/i.exec(html);
    expect(m).not.toBeNull();
    expect(Number(m![1])).toBeGreaterThanOrEqual(14);
  });
});
