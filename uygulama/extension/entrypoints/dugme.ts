import { sayfaIzleyicisi } from '../src/lib/otomatik/izleyici';

export default defineUnlistedScript(() => {
  if (window.top !== window) return;
  sayfaIzleyicisi({
    belge: document,
    konumAl: () => location.href,
    gonder: (ileti) => {
      try {
        void chrome.runtime.sendMessage(ileti).catch(() => undefined);
      } catch {
        // Eklenti yeniden yüklendiyse bağlam geçersizdir; sayfa bozulmaz.
      }
    },
    ustCerceve: true,
  }).baslat();
});
