import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

describe('Üretim manifesti', () => {
  it('üretim manifesti yalnızca dört izin taşır', () => {
    const manifestPath = path.resolve(
      __dirname,
      '../../.output/chrome-mv3/manifest.json',
    );

    if (!fs.existsSync(manifestPath)) {
      throw new Error('Üretim manifesti bulunamadı: once npm run build');
    }

    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8')) as Record<
      string,
      unknown
    >;

    expect(Array.isArray(manifest.permissions)).toBe(true);
    expect([...(manifest.permissions as string[])].sort()).toEqual(
      ['activeTab', 'storage', 'sidePanel', 'scripting'].sort(),
    );
    expect(manifest).not.toHaveProperty('host_permissions');
    expect(manifest).not.toHaveProperty('content_scripts');
  });
});
