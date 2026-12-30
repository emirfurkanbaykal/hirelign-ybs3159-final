import { dugmeyiKur, DUGME_KOK_KIMLIGI } from './dugme';
import type { IcerikIletisi } from './iletiler';
import { ilanSayfasiMi } from './tanima';

export interface IzleyiciSecenekleri {
  belge: Document;
  konumAl: () => string;
  gonder: (ileti: IcerikIletisi) => void;
  ustCerceve?: boolean;
}

const KISMA_MS = 200;

export function sayfaIzleyicisi(s: IzleyiciSecenekleri) {
  const ust = s.ustCerceve ?? true;
  let ilanDurumu = false;
  let gozlemci: MutationObserver | null = null;
  let zamanlayici: ReturnType<typeof setTimeout> | null = null;
  let calisiyor = false;

  const pencere = s.belge.defaultView;

  function denetle(): void {
    if (!ust) return;
    if (ilanSayfasiMi(s.belge, s.konumAl())) {
      dugmeyiKur(s.belge, s.gonder);
      if (!ilanDurumu) {
        ilanDurumu = true;
        s.gonder({ tur: 'ilan_sayfasi', ilan: true });
      }
    } else {
      s.belge.getElementById(DUGME_KOK_KIMLIGI)?.remove();
      if (ilanDurumu) {
        ilanDurumu = false;
        s.gonder({ tur: 'ilan_sayfasi', ilan: false });
      }
    }
  }

  function zamanla(): void {
    if (!calisiyor || zamanlayici !== null) return;
    zamanlayici = setTimeout(() => {
      zamanlayici = null;
      if (calisiyor) denetle();
    }, KISMA_MS);
  }

  function baslat(): void {
    if (!ust || calisiyor) return;
    calisiyor = true;
    denetle();
    gozlemci = new MutationObserver(zamanla);
    gozlemci.observe(s.belge.documentElement, { childList: true, subtree: true });
    pencere?.addEventListener('popstate', zamanla);
    pencere?.addEventListener('hashchange', zamanla);
  }

  function durdur(): void {
    calisiyor = false;
    gozlemci?.disconnect();
    gozlemci = null;
    if (zamanlayici !== null) clearTimeout(zamanlayici);
    zamanlayici = null;
    pencere?.removeEventListener('popstate', zamanla);
    pencere?.removeEventListener('hashchange', zamanla);
  }

  return { denetle, baslat, durdur };
}
