import { afterEach, describe, expect, it, vi } from 'vitest';

// F4 dalga 1 A5: sendMessage eşzamanlı fırlatırsa (eklenti yeniden yüklendi) betik çökmez.

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  vi.doUnmock('../../../src/lib/otomatik/izleyici');
});

describe('A5: dugme.ts gönderimi', () => {
  it('sendMessage eşzamanlı fırlatsa da hata sızmaz', async () => {
    let gonder: ((i: unknown) => void) | undefined;
    vi.doMock('../../../src/lib/otomatik/izleyici', () => ({
      sayfaIzleyicisi: (g: { gonder: (i: unknown) => void }) => {
        gonder = g.gonder;
        return { baslat: () => undefined };
      },
    }));
    vi.stubGlobal('chrome', {
      runtime: {
        sendMessage: () => {
          throw new Error('Extension context invalidated.');
        },
      },
    });
    const modul = await import('../../../entrypoints/dugme');
    (modul.default as unknown as { main: () => void }).main();
    expect(gonder).toBeDefined();
    expect(() => gonder!({ tur: 'x' })).not.toThrow();
  });
});
