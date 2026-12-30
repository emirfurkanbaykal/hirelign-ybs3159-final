import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SiteSecimi } from '../../../components/SiteSecimi';
import { SITE_METNI } from '../../../src/lib/siteler/metin';
import { sahteChromeKur } from './sahte-chrome';

// F4 dalga 1 Gemini bulguları (A4).

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('A4: SiteSecimi', () => {
  it('çift tıklamada tek izin isteği', async () => {
    const s = sahteChromeKur();
    render(<SiteSecimi />);
    const dugme = screen.getByRole('button', { name: `Kariyer.net: ${SITE_METNI.ekle}` });
    fireEvent.click(dugme);
    fireEvent.click(dugme);
    await waitFor(() => {
      expect(document.querySelector('li[data-site="kariyernet"]')!.textContent).toContain(
        SITE_METNI.eklendi,
      );
    });
    expect(s.chrome.permissions.request).toHaveBeenCalledTimes(1);
  });

  it('geç gelen açılış yanıtı kullanıcının eklediğini ezmez', async () => {
    const s = sahteChromeKur();
    let birak: (v: boolean) => void = () => undefined;
    const gercek = s.chrome.permissions.contains.getMockImplementation()!;
    s.chrome.permissions.contains.mockImplementationOnce(
      () => new Promise<boolean>((coz) => (birak = coz)),
    );
    void gercek;
    render(<SiteSecimi />);
    fireEvent.click(screen.getByRole('button', { name: `Kariyer.net: ${SITE_METNI.ekle}` }));
    await waitFor(() => {
      expect(document.querySelector('li[data-site="kariyernet"]')!.textContent).toContain(
        SITE_METNI.eklendi,
      );
    });
    birak(false);
    await new Promise((r) => setTimeout(r, 20));
    expect(document.querySelector('li[data-site="kariyernet"]')!.textContent).toContain(
      SITE_METNI.eklendi,
    );
  });
});
