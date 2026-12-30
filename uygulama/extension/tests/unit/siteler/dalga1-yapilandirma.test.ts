// @vitest-environment node
import { describe, expect, it } from 'vitest';
import config from '../../../wxt.config';

// F4 dalga 1 A6: AC-1 sıralı liste.
describe('A6: optional_host_permissions sırası (AC-1)', () => {
  it('indeed, kariyer.net, linkedin, youthall', async () => {
    const m = await (config.manifest as () => { optional_host_permissions?: string[] })();
    expect(m.optional_host_permissions).toEqual([
      'https://*.indeed.com/*',
      'https://*.kariyer.net/*',
      'https://*.linkedin.com/*',
      'https://*.youthall.com/*',
    ]);
  });
});
