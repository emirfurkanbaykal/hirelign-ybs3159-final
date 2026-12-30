import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DUGME_KOK_KIMLIGI, dugmeyiKur, tiklamaIsle } from '../../../src/lib/otomatik/dugme';
import { IcerikIletisiSemasi } from '../../../src/lib/otomatik/iletiler';
import { sayfaIzleyicisi } from '../../../src/lib/otomatik/izleyici';
import { OTOMATIK_METNI, ROZET_METNI } from '../../../src/lib/otomatik/metin';
import { satirdaYasakIfadeBul } from '../../../scripts/yasak-ifade.mjs';

// F4 (kırmızı iskelet, architect): "Uyumu gör" düğmesi, sayfa izleyicisi, içerik iletileri.
// F4-AC-17 … F4-AC-22 (spec/F4-SPEC.md §4.2, §4.3). Kurgusal sayfa: "Örnek Veri A.Ş.".

const ILAN_URL = 'https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567';
const LISTE_URL = 'https://www.kariyer.net/is-ilanlari';
const ILAN_GOVDESI =
  '<h1 class="job-title">Veri Analisti Stajyeri</h1>' +
  '<div class="company-name">Örnek Veri A.Ş.</div>' +
  '<div class="job-detail-content"><p>Aranan nitelikler: Python, SQL.</p></div>';

function kok(): HTMLElement | null {
  return document.getElementById(DUGME_KOK_KIMLIGI);
}

beforeEach(() => {
  document.body.innerHTML = '';
});

afterEach(() => {
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

describe('dugmeyiKur (AC-17)', () => {
  it('kök kimliği sabit', () => {
    expect(DUGME_KOK_KIMLIGI).toBe('hirelign-uyumu-gor');
  });

  it('tek kök, kapalı Shadow DOM, erişilebilir düğme', () => {
    const gonder = vi.fn();
    const { dugme } = dugmeyiKur(document, gonder);
    const k = kok();
    expect(k).not.toBeNull();
    expect(document.querySelectorAll(`#${DUGME_KOK_KIMLIGI}`).length).toBe(1);
    expect(k!.shadowRoot).toBeNull();
    expect(dugme.tagName).toBe('BUTTON');
    expect(dugme.getAttribute('type')).toBe('button');
    expect(dugme.textContent).toBe('Uyumu gör');
    expect(dugme.getAttribute('aria-label')).toBe('Hirelign: uyumu gör');
    expect(dugme.getRootNode()).not.toBe(document);
    expect(dugme.getRootNode() instanceof ShadowRoot).toBe(true);
    expect(document.querySelector('button')).toBeNull();
  });

  it('ikinci çağrı ikinci kök kurmaz; kaldir() kökü siler', () => {
    const gonder = vi.fn();
    const ilk = dugmeyiKur(document, gonder);
    dugmeyiKur(document, gonder);
    expect(document.querySelectorAll(`#${DUGME_KOK_KIMLIGI}`).length).toBe(1);
    ilk.kaldir();
    expect(kok()).toBeNull();
  });
});

describe('güvenilir tıklama (AC-18)', () => {
  it('isTrusted true → tek uyumu_gor iletisi; false → ileti yok', () => {
    const gonder = vi.fn();
    tiklamaIsle({ isTrusted: true } as Event, gonder);
    expect(gonder).toHaveBeenCalledTimes(1);
    expect(gonder).toHaveBeenCalledWith({ tur: 'uyumu_gor' });
    gonder.mockClear();
    tiklamaIsle({ isTrusted: false } as Event, gonder);
    expect(gonder).not.toHaveBeenCalled();
  });

  it('sayfa betiğinin ürettiği tıklama (isTrusted false) ileti göndermez', () => {
    const gonder = vi.fn();
    const { dugme } = dugmeyiKur(document, gonder);
    dugme.click();
    dugme.dispatchEvent(new MouseEvent('click', { bubbles: true, composed: true }));
    kok()!.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    expect(gonder).not.toHaveBeenCalled();
  });
});

describe('sayfa izleyicisi (AC-19)', () => {
  it('ilan sayfasında düğme ve tek ilan_sayfasi iletisi; SPA geçişlerinde bir kez değişir', () => {
    document.body.innerHTML = ILAN_GOVDESI;
    let konum = ILAN_URL;
    const gonder = vi.fn();
    const iz = sayfaIzleyicisi({ belge: document, konumAl: () => konum, gonder });

    iz.denetle();
    expect(kok()).not.toBeNull();
    expect(gonder.mock.calls).toEqual([[{ tur: 'ilan_sayfasi', ilan: true }]]);

    iz.denetle();
    expect(gonder).toHaveBeenCalledTimes(1);

    konum = LISTE_URL;
    iz.denetle();
    expect(kok()).toBeNull();
    expect(gonder.mock.calls[1]).toEqual([{ tur: 'ilan_sayfasi', ilan: false }]);
    iz.denetle();
    expect(gonder).toHaveBeenCalledTimes(2);

    konum = ILAN_URL;
    iz.denetle();
    expect(gonder.mock.calls[2]).toEqual([{ tur: 'ilan_sayfasi', ilan: true }]);

    for (const [ileti] of gonder.mock.calls) {
      expect(Object.keys(ileti).sort()).toEqual(['ilan', 'tur']);
    }
    iz.durdur();
  });

  it('ilan olmayan sayfada başlangıçta hiç ileti yok', () => {
    document.body.innerHTML = '<h1>Örnek Veri A.Ş. ilanları</h1>';
    const gonder = vi.fn();
    const iz = sayfaIzleyicisi({ belge: document, konumAl: () => LISTE_URL, gonder });
    iz.denetle();
    iz.denetle();
    expect(gonder).not.toHaveBeenCalled();
    expect(kok()).toBeNull();
    iz.durdur();
  });
});

describe('üst çerçeve (AC-20)', () => {
  it('ustCerceve false iken ilan sayfasında bile düğme ve ileti yok', () => {
    document.body.innerHTML = ILAN_GOVDESI;
    const gonder = vi.fn();
    const iz = sayfaIzleyicisi({ belge: document, konumAl: () => ILAN_URL, gonder, ustCerceve: false });
    iz.denetle();
    iz.baslat();
    expect(kok()).toBeNull();
    expect(gonder).not.toHaveBeenCalled();
    iz.durdur();
  });
});

describe('MutationObserver (AC-21)', () => {
  it('işaret sonradan eklenince en geç 500 ms içinde düğme gelir; durdur sonrası kurulmaz', async () => {
    document.body.innerHTML = '<main id="kok"></main>';
    const gonder = vi.fn();
    const iz = sayfaIzleyicisi({ belge: document, konumAl: () => ILAN_URL, gonder });
    iz.baslat();
    expect(kok()).toBeNull();

    const main = document.getElementById('kok')!;
    main.insertAdjacentHTML('beforeend', ILAN_GOVDESI);
    await new Promise((r) => setTimeout(r, 550));
    expect(kok()).not.toBeNull();
    expect(gonder).toHaveBeenCalledWith({ tur: 'ilan_sayfasi', ilan: true });

    iz.durdur();
    document.body.innerHTML = '<main></main>';
    await new Promise((r) => setTimeout(r, 50));
    document.body.insertAdjacentHTML('beforeend', ILAN_GOVDESI);
    await new Promise((r) => setTimeout(r, 550));
    expect(kok()).toBeNull();
  });
});

describe('ileti şeması ve metinler (AC-22)', () => {
  it('yalnız iki ileti biçimi kabul edilir', () => {
    expect(IcerikIletisiSemasi.safeParse({ tur: 'ilan_sayfasi', ilan: true }).success).toBe(true);
    expect(IcerikIletisiSemasi.safeParse({ tur: 'ilan_sayfasi', ilan: false }).success).toBe(true);
    expect(IcerikIletisiSemasi.safeParse({ tur: 'uyumu_gor' }).success).toBe(true);
    for (const kotu of [
      { tur: 'ilan_sayfasi', ilan: true, url: ILAN_URL },
      { tur: 'ilan_sayfasi', ilan: 'evet' },
      { tur: 'ilan_sayfasi' },
      { tur: 'uyumu_gor', metin: 'Python' },
      { tur: 'okuma_sonucunu_al', sekmeId: 1 },
      { tur: 'e2e_tikla' },
      null,
      'uyumu_gor',
    ]) {
      expect(IcerikIletisiSemasi.safeParse(kotu).success).toBe(false);
    }
  });

  it('metinler birebir ve yasak ifadesiz', () => {
    expect(OTOMATIK_METNI.dugme).toBe('Uyumu gör');
    expect(OTOMATIK_METNI.dugmeEtiketi).toBe('Hirelign: uyumu gör');
    expect(OTOMATIK_METNI.dugmeEtiketi.toLocaleLowerCase('tr')).toContain(
      OTOMATIK_METNI.dugme.toLocaleLowerCase('tr'),
    );
    expect(OTOMATIK_METNI.varsayilanBaslik).toBe('Hirelign: uyumu gör');
    expect(ROZET_METNI.length).toBeGreaterThanOrEqual(1);
    expect(ROZET_METNI.length).toBeLessThanOrEqual(4);
    for (const m of [...Object.values(OTOMATIK_METNI), ROZET_METNI]) {
      expect(satirdaYasakIfadeBul(`const a = ${JSON.stringify(m)};`)).toBeNull();
      expect(m).not.toMatch(/%|skor/i);
    }
  });
});
