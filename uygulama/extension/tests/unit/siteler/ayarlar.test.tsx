import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SiteSecimi } from '../../../components/SiteSecimi';
import App from '../../../entrypoints/options/App';
import { LINKEDIN_UYARISI, SITE_METNI } from '../../../src/lib/siteler/metin';
import { satirdaYasakIfadeBul } from '../../../scripts/yasak-ifade.mjs';
import { sahteChromeKur } from './sahte-chrome';

// F4 (kırmızı iskelet, architect): ayarlar sayfası, site seçimi, LinkedIn uyarısı.
// F4-AC-9, F4-AC-10, F4-AC-13 (spec/F4-SPEC.md §3.3). AC-11/12 metinleri K-F4-1/2 kararından sonra.

const KARIYER_KOKEN = 'https://*.kariyer.net/*';
const LINKEDIN_KOKEN = 'https://*.linkedin.com/*';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function satir(kimlik: string): HTMLElement {
  const el = document.querySelector<HTMLElement>(`li[data-site="${kimlik}"]`);
  if (!el) throw new Error(`satır yok: ${kimlik}`);
  return el;
}

describe('ayarlar sayfası yapısı (AC-9)', () => {
  it('başlık, açıklama, diğer siteler cümlesi ve sırayla dört satır', async () => {
    sahteChromeKur();
    render(<App />);
    expect(screen.getByRole('heading', { name: SITE_METNI.baslik })).toBeTruthy();
    expect(SITE_METNI.baslik).toBe('Okuma siteleri');
    expect(screen.getByText(SITE_METNI.aciklama)).toBeTruthy();
    expect(screen.getByText(SITE_METNI.digerSiteler)).toBeTruthy();
    const satirlar = [...document.querySelectorAll<HTMLElement>('li[data-site]')];
    expect(satirlar.map((s) => s.dataset.site)).toEqual([
      'linkedin',
      'kariyernet',
      'youthall',
      'indeed',
    ]);
    await waitFor(() => {
      expect(within(satir('kariyernet')).getByRole('button').textContent).toContain(SITE_METNI.ekle);
    });
  });

  it('izinli satırda "Eklendi" ve "Kaldır"', async () => {
    sahteChromeKur({ izinler: [KARIYER_KOKEN] });
    render(<SiteSecimi />);
    await waitFor(() => {
      expect(satir('kariyernet').textContent).toContain(SITE_METNI.eklendi);
    });
    expect(within(satir('kariyernet')).getByRole('button').textContent).toContain(SITE_METNI.kaldir);
    expect(within(satir('indeed')).getByRole('button').textContent).toContain(SITE_METNI.ekle);
  });

  it('"Ekle" tıklaması aynı olay döngüsünde izin ister; başarıda satır "Eklendi"', async () => {
    const s = sahteChromeKur();
    render(<SiteSecimi />);
    const dugme = await within(satir('kariyernet')).findByRole('button');
    fireEvent.click(dugme);
    expect(s.chrome.permissions.request).toHaveBeenCalledWith({ origins: [KARIYER_KOKEN] });
    await waitFor(() => {
      expect(satir('kariyernet').textContent).toContain(SITE_METNI.eklendi);
    });
  });

  it('ret: role="alert" içinde ret metni, satır "Ekle" kalır', async () => {
    sahteChromeKur({ izinCevabi: false });
    render(<SiteSecimi />);
    fireEvent.click(await within(satir('kariyernet')).findByRole('button'));
    const uyari = await screen.findByRole('alert');
    expect(uyari.textContent).toContain(SITE_METNI.reddedildi);
    expect(within(satir('kariyernet')).getByRole('button').textContent).toContain(SITE_METNI.ekle);
    expect(satir('kariyernet').textContent).not.toContain(SITE_METNI.eklendi);
  });

  it('"Kaldır" sonrası satır "Ekle"ye döner', async () => {
    const s = sahteChromeKur({ izinler: [KARIYER_KOKEN] });
    render(<SiteSecimi />);
    await waitFor(() => {
      expect(within(satir('kariyernet')).getByRole('button').textContent).toContain(SITE_METNI.kaldir);
    });
    fireEvent.click(within(satir('kariyernet')).getByRole('button'));
    await waitFor(() => {
      expect(within(satir('kariyernet')).getByRole('button').textContent).toContain(SITE_METNI.ekle);
    });
    expect(s.izinler.has(KARIYER_KOKEN)).toBe(false);
  });

  it('yeni metinlerde yasak ifade yok', () => {
    const metinler = [...Object.values(SITE_METNI), LINKEDIN_UYARISI];
    for (const m of metinler) {
      expect(typeof m).toBe('string');
      expect(satirdaYasakIfadeBul(`const a = ${JSON.stringify(m)};`)).toBeNull();
    }
  });
});

describe('LinkedIn uyarısı (AC-10)', () => {
  it('"Ekle" önce uyarıyı açar, izin istemez; onay kutusu işaretlenince eklenir', async () => {
    const s = sahteChromeKur();
    render(<SiteSecimi />);
    fireEvent.click(await within(satir('linkedin')).findByRole('button'));
    expect(s.chrome.permissions.request).not.toHaveBeenCalled();
    expect(screen.getByText(LINKEDIN_UYARISI)).toBeTruthy();
    expect(screen.getByRole('heading', { name: SITE_METNI.linkedinBaslik })).toBeTruthy();

    const ekle = screen.getByRole('button', { name: SITE_METNI.linkedinEkle }) as HTMLButtonElement;
    expect(ekle.disabled).toBe(true);
    const kutu = screen.getByLabelText(SITE_METNI.linkedinOnayKutusu) as HTMLInputElement;
    expect(kutu.type).toBe('checkbox');
    fireEvent.click(kutu);
    expect(ekle.disabled).toBe(false);

    fireEvent.click(ekle);
    expect(s.chrome.permissions.request).toHaveBeenCalledWith({ origins: [LINKEDIN_KOKEN] });
    await waitFor(() => {
      expect(satir('linkedin').textContent).toContain(SITE_METNI.eklendi);
    });
  });

  it('"Vazgeç" uyarıyı kapatır, izin istenmez', async () => {
    const s = sahteChromeKur();
    render(<SiteSecimi />);
    fireEvent.click(await within(satir('linkedin')).findByRole('button'));
    fireEvent.click(screen.getByRole('button', { name: SITE_METNI.vazgec }));
    expect(screen.queryByText(LINKEDIN_UYARISI)).toBeNull();
    expect(s.chrome.permissions.request).not.toHaveBeenCalled();
  });

  it('kabul saklanmaz: ikinci eklemede uyarı yeniden çıkar', async () => {
    const s = sahteChromeKur();
    render(<SiteSecimi />);
    fireEvent.click(await within(satir('linkedin')).findByRole('button'));
    fireEvent.click(screen.getByLabelText(SITE_METNI.linkedinOnayKutusu));
    fireEvent.click(screen.getByRole('button', { name: SITE_METNI.linkedinEkle }));
    await waitFor(() => expect(satir('linkedin').textContent).toContain(SITE_METNI.eklendi));
    fireEvent.click(within(satir('linkedin')).getByRole('button'));
    await waitFor(() =>
      expect(within(satir('linkedin')).getByRole('button').textContent).toContain(SITE_METNI.ekle),
    );
    fireEvent.click(within(satir('linkedin')).getByRole('button'));
    expect(screen.getByText(LINKEDIN_UYARISI)).toBeTruthy();
    expect(s.chrome.permissions.request).toHaveBeenCalledTimes(1);
    expect(s.chrome.storage.local.set).not.toHaveBeenCalled();
  });
});

describe('erişilebilirlik (AC-13)', () => {
  it('her site düğmesinin erişilebilir adı site adını içerir', async () => {
    sahteChromeKur();
    render(<SiteSecimi />);
    for (const ad of ['LinkedIn', 'Kariyer.net', 'Youthall', 'Indeed']) {
      expect(await screen.findByRole('button', { name: new RegExp(ad.replace('.', '\\.')) })).toBeTruthy();
    }
    for (const el of document.querySelectorAll('li[data-site] button')) {
      expect(el.tagName).toBe('BUTTON');
    }
  });
});
