import { useCallback, useEffect, useRef, useState } from 'react';
import { ErrorView } from '../../components/ErrorView';
import { HataSiniri } from '../../components/HataSiniri';
import { KosulKutusu } from '../../components/KosulKutusu';
import { KaydetDugmesi, type KayitDurumu } from '../../components/KaydetDugmesi';
import { LoginForm } from '../../components/LoginForm';
import { LossTable } from '../../components/LossTable';
import { MatchedList } from '../../components/MatchedList';
import { ReadTextView } from '../../components/ReadTextView';
import { ScoreRing } from '../../components/ScoreRing';
import { analyzeMine } from '../../src/lib/api/client';
import type { AnalyzeMineData } from '../../src/lib/api/schema';
import { getValidToken } from '../../src/lib/auth/session';
import {
  OkumaKaydiSemasi,
  PANEL_PORT_ADI,
  YeniOkumaMesajiSemasi,
  type OkumaKaydi,
} from '../../src/lib/mesajlar';
import { azKosulUyarisi } from '../../src/lib/sonuc/kosullar';
import { kaliteKapisi } from '../../src/lib/reading/quality';
import type { ReadSource } from '../../src/lib/reading/read';
import {
  DESTEKLENMEYEN_SAYFA_MESAJI,
  HATA_MESAJI,
  OKUNAN_METIN_EKRANI,
  PANEL_METNI,
  SONUC_METNI,
} from '../../src/lib/ui/copy';
import { panelBasligi } from '../../src/lib/ui/baslik';
import { SKOR_NOTU } from '../../src/lib/uyari';

interface OkunanMetinBilgisi {
  source: ReadSource;
  rawText: string;
}

interface OkumaOzeti {
  durum: OkumaKaydi['durum'];
  sekmeId: number;
}

interface HazirOkumaBilgisi extends OkunanMetinBilgisi {
  sekmeId: number;
  title: string | null;
  company: string | null;
  cleanText: string;
  domain: string;
  baglanti: string | null;
}

type SonucDurumu = {
  tur: 'sonuc';
  data: AnalyzeMineData;
  okuma: HazirOkumaBilgisi;
  /** Kayıt durumu panel düzeyinde tutulur: "Okunan metni gör" dönüşünde kaybolmaz (AC-33). */
  kayit?: KayitDurumu;
};

type HataDurumu = {
  tur: 'hata';
  kod?: string | null;
  mesaj?: string | null;
  okuma?: OkunanMetinBilgisi | null;
};

type PanelDurumu =
  | { tur: 'bos' }
  | { tur: 'okunuyor' }
  | { tur: 'analiz_ediliyor' }
  | {
      tur: 'giris';
      bekleyenOkuma: HazirOkumaBilgisi | null;
      hataMesaji: string | null;
      girisAnahtari: number;
    }
  | SonucDurumu
  | {
      tur: 'okunan_metin';
      oncekiDurum: SonucDurumu | HataDurumu;
      okuma: OkunanMetinBilgisi;
    }
  | { tur: 'desteklenmeyen' }
  | HataDurumu;

function trimOrNull(value: string | null | undefined): string | null {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

function PanelIcerigi() {
  const [durum, setDurum] = useState<PanelDurumu>({ tur: 'bos' });
  const portRef = useRef<chrome.runtime.Port | null>(null);
  const analizSuruyorRef = useRef(false);
  const sonYeniOkumaOzetRef = useRef<OkumaOzeti | null>(null);
  const unmountedRef = useRef(false);
  const islemNoRef = useRef(0);
  const girisOturumNoRef = useRef(0);
  const bagliSekmeRef = useRef<number | null>(null);
  const kendiPencereRef = useRef<number | null>(null);

  const analizBittiGonder = useCallback((sekmeId: number) => {
    const mesaj = { tur: 'analiz_bitti' as const, sekmeId };
    try {
      portRef.current?.postMessage?.(mesaj);
    } catch {
      // Port disconnected; ignore cleanup failure.
    }
  }, []);

  const analiziBaslat = useCallback(
    async (okuma: HazirOkumaBilgisi) => {
      if (analizSuruyorRef.current || unmountedRef.current) return;
      analizSuruyorRef.current = true;
      const islemNo = ++islemNoRef.current;
      setDurum({ tur: 'analiz_ediliyor' });

      const okunanMetin: OkunanMetinBilgisi = {
        source: okuma.source,
        rawText: okuma.rawText,
      };

      try {
        const result = await analyzeMine({
          jobText: okuma.cleanText,
          sourceDomain: okuma.domain,
          language: 'tr',
        });

        if (unmountedRef.current || islemNoRef.current !== islemNo) return;

        if (result.ok) {
          setDurum({ tur: 'sonuc', data: result.data, okuma });
          return;
        }

        if (result.requiresLogin) {
          setDurum({
            tur: 'giris',
            bekleyenOkuma: okuma,
            hataMesaji: result.message,
            girisAnahtari: ++girisOturumNoRef.current,
          });
          return;
        }

        setDurum({
          tur: 'hata',
          // Retry-After'lı bekleme mesajı koddan değil, istemcinin mesajından gelir.
          kod: result.code === 'rate_limited' ? null : result.code,
          mesaj: result.message,
          okuma: okunanMetin,
        });
      } catch {
        if (!unmountedRef.current && islemNoRef.current === islemNo) {
          setDurum({
            tur: 'hata',
            kod: 'unknown',
            mesaj: HATA_MESAJI.unknown_error,
            okuma: okunanMetin,
          });
        }
      } finally {
        // K3-17: sekme değişiminde iptal edilen analiz, sonradan başlayan yenisinin bayrağını silmesin.
        if (islemNoRef.current === islemNo) analizSuruyorRef.current = false;
        analizBittiGonder(okuma.sekmeId);
      }
    },
    [analizBittiGonder],
  );

  const kaydiIsle = useCallback(
    async (kayit: OkumaKaydi) => {
      if (analizSuruyorRef.current || unmountedRef.current) return;

      if (
        kayit.durum === 'desteklenmeyen_sayfa' ||
        (kayit.durum === 'hazir' && kayit.sonuc.source === 'unsupported')
      ) {
        islemNoRef.current += 1;
        girisOturumNoRef.current += 1;
        setDurum({ tur: 'desteklenmeyen' });
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      if (kayit.durum === 'okuma_hatasi') {
        islemNoRef.current += 1;
        girisOturumNoRef.current += 1;
        setDurum({ tur: 'hata', mesaj: PANEL_METNI.okumaHatasi, okuma: null });
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      const sonuc = kayit.sonuc;
      const okunanMetin: OkunanMetinBilgisi | null =
        sonuc.source === 'unsupported' || sonuc.source === 'empty'
          ? null
          : { source: sonuc.source, rawText: sonuc.text };

      const kapi = kaliteKapisi(sonuc.text);
      if (!kapi.ok) {
        islemNoRef.current += 1;
        girisOturumNoRef.current += 1;
        setDurum({ tur: 'hata', mesaj: kapi.mesaj, okuma: okunanMetin });
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      if (sonuc.source === 'unsupported') {
        islemNoRef.current += 1;
        girisOturumNoRef.current += 1;
        setDurum({ tur: 'desteklenmeyen' });
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      if (sonuc.source === 'empty') {
        islemNoRef.current += 1;
        girisOturumNoRef.current += 1;
        setDurum({
          tur: 'hata',
          mesaj: HATA_MESAJI.unknown_error,
          okuma: null,
        });
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      const okumaBilgisi: HazirOkumaBilgisi = {
        sekmeId: kayit.sekmeId,
        source: sonuc.source,
        title: trimOrNull(sonuc.title),
        company:
          sonuc.source === 'adapter' ? trimOrNull(sonuc.company) : null,
        rawText: sonuc.text,
        cleanText: kapi.metin,
        domain: sonuc.domain,
        baglanti: kayit.durum === 'hazir' ? (kayit.baglanti ?? null) : null,
      };

      analizSuruyorRef.current = true;
      const islemNo = ++islemNoRef.current;
      setDurum({ tur: 'okunuyor' });

      try {
        const token = await getValidToken();
        if (unmountedRef.current || islemNoRef.current !== islemNo) {
          analizSuruyorRef.current = false;
          return;
        }

        if (!token) {
          analizSuruyorRef.current = false;
          setDurum({
            tur: 'giris',
            bekleyenOkuma: okumaBilgisi,
            hataMesaji: null,
            girisAnahtari: ++girisOturumNoRef.current,
          });
          analizBittiGonder(kayit.sekmeId);
          return;
        }
      } catch {
        analizSuruyorRef.current = false;
        if (!unmountedRef.current && islemNoRef.current === islemNo) {
          setDurum({
            tur: 'hata',
            kod: 'unknown',
            mesaj: HATA_MESAJI.unknown_error,
            okuma: okunanMetin,
          });
        }
        analizBittiGonder(kayit.sekmeId);
        return;
      }

      analizSuruyorRef.current = false;
      await analiziBaslat(okumaBilgisi);
    },
    [analizBittiGonder, analiziBaslat],
  );

  useEffect(() => {
    unmountedRef.current = false;

    if (typeof chrome === 'undefined' || !chrome.runtime?.connect) {
      return () => {
        unmountedRef.current = true;
        islemNoRef.current += 1;
      };
    }

    let port: chrome.runtime.Port;
    try {
      port = chrome.runtime.connect({ name: PANEL_PORT_ADI });
    } catch {
      // Bağlantı kurulamazsa (test ortamı, eklenti yeniden yüklendi) panel boş durumda kalır.
      return () => {
        unmountedRef.current = true;
        islemNoRef.current += 1;
      };
    }
    portRef.current = port;

    const handleYeniOkuma = (kayit: OkumaKaydi) => {
      if (analizSuruyorRef.current || unmountedRef.current) return;
      // K2-05: panel açıldığı sekmeye bağlıdır; başka sekmenin okuması yok sayılır.
      if (bagliSekmeRef.current === null) bagliSekmeRef.current = kayit.sekmeId;
      else if (bagliSekmeRef.current !== kayit.sekmeId) return;
      sonYeniOkumaOzetRef.current = {
        durum: kayit.durum,
        sekmeId: kayit.sekmeId,
      };
      try {
        port.postMessage?.({
          tur: 'okuma_sonucunu_al',
          sekmeId: kayit.sekmeId,
        });
      } catch {
        // Ignore if port closed.
      }
      void kaydiIsle(kayit);
    };

    const onPortMessage = (mesaj: unknown) => {
      const yeni = YeniOkumaMesajiSemasi.safeParse(mesaj);
      if (yeni.success) {
        handleYeniOkuma(yeni.data.kayit);
        return;
      }

      if (
        typeof mesaj === 'object' &&
        mesaj !== null &&
        'ok' in mesaj &&
        (mesaj as { ok?: unknown }).ok === true &&
        'kayit' in mesaj
      ) {
        const hamKayit = (mesaj as { kayit?: unknown }).kayit;
        if (hamKayit === null || hamKayit === undefined) return;
        const parsedKayit = OkumaKaydiSemasi.safeParse(hamKayit);
        if (!parsedKayit.success) return;
        // Panel açıldığı sekmeye bağlıdır; başka sekmenin kaydı port yanıtıyla da gelse yok sayılır.
        if (
          bagliSekmeRef.current !== null &&
          parsedKayit.data.sekmeId !== bagliSekmeRef.current
        ) {
          return;
        }

        const sonOzet = sonYeniOkumaOzetRef.current;
        if (
          sonOzet !== null &&
          parsedKayit.data.durum === sonOzet.durum &&
          parsedKayit.data.sekmeId === sonOzet.sekmeId
        ) {
          sonYeniOkumaOzetRef.current = null;
          return;
        }
        void kaydiIsle(parsedKayit.data);
      }
    };

    const onRuntimeMessage = (mesaj: unknown) => {
      const yeni = YeniOkumaMesajiSemasi.safeParse(mesaj);
      if (yeni.success) {
        handleYeniOkuma(yeni.data.kayit);
      }
    };

    // K3-17: etkin sekme değişince panel o sekmeyi izler; eski sekmenin analizi bitmiş sayılıp kilidi bırakılır.
    const sekmeyeGec = (bilgi: { tabId: number; windowId?: number }) => {
      if (unmountedRef.current) return;
      const pencere = kendiPencereRef.current;
      if (pencere !== null && typeof bilgi.windowId === 'number' && bilgi.windowId !== pencere) return;
      const eski = bagliSekmeRef.current;
      if (eski === bilgi.tabId) return;
      if (eski !== null) analizBittiGonder(eski);
      islemNoRef.current += 1;
      girisOturumNoRef.current += 1;
      analizSuruyorRef.current = false;
      sonYeniOkumaOzetRef.current = null;
      bagliSekmeRef.current = bilgi.tabId;
      setDurum({ tur: 'bos' });
      try {
        port.postMessage?.({ tur: 'okuma_sonucunu_al', sekmeId: bilgi.tabId });
      } catch {
        // Port kapandıysa yoksayılır.
      }
    };

    const onSekmeEtkin = (bilgi: { tabId: number; windowId?: number }) => {
      // Yan panel ayrı sekme olarak açıldıysa o sekmenin etkinleşmesi bağlı sekmeyi değiştirmez.
      try {
        if (typeof chrome.tabs?.get === 'function') {
          chrome.tabs.get(bilgi.tabId, (sekme) => {
            const adres = sekme?.url ?? sekme?.pendingUrl;
            if (typeof adres === 'string' && adres.startsWith(`chrome-extension://${chrome.runtime.id}/`)) return;
            sekmeyeGec(bilgi);
          });
          return;
        }
      } catch {
        // tabs.get kullanılamıyorsa doğrudan geçilir.
      }
      sekmeyeGec(bilgi);
    };

    port.onMessage?.addListener?.(onPortMessage);
    chrome.runtime.onMessage?.addListener?.(onRuntimeMessage);
    chrome.tabs?.onActivated?.addListener?.(onSekmeEtkin);

    try {
      chrome.tabs?.query?.({ active: true, currentWindow: true }, (tabs) => {
        if (unmountedRef.current || analizSuruyorRef.current) return;
        const aktifSekmeId = tabs?.[0]?.id;
        const aktifUrl = tabs?.[0]?.url;
        const aktifPencere = tabs?.[0]?.windowId;
        if (typeof aktifPencere === 'number') kendiPencereRef.current = aktifPencere;
        // Yan panel ayrı sekme olarak açıldıysa etkin sekme panelin kendisidir: ona bağlanılmaz.
        const kendiSayfasi =
          typeof aktifUrl === 'string' &&
          typeof chrome.runtime.id === 'string' &&
          aktifUrl.startsWith(`chrome-extension://${chrome.runtime.id}/`);
        if (typeof aktifSekmeId === 'number' && aktifSekmeId >= 0 && !kendiSayfasi) {
          bagliSekmeRef.current ??= aktifSekmeId;
          // Sorgu dönene kadar panel başka sekmeye bağlandıysa eski etkin sekme sorgulanmaz.
          if (bagliSekmeRef.current !== aktifSekmeId) return;
          try {
            port.postMessage?.({
              tur: 'okuma_sonucunu_al',
              sekmeId: aktifSekmeId,
            });
          } catch {
            // Ignore if port closed.
          }
        }
      });
    } catch {
      // tabs API unavailable; ignore.
    }

    return () => {
      unmountedRef.current = true;
      islemNoRef.current += 1;
      girisOturumNoRef.current += 1;
      port.onMessage?.removeListener?.(onPortMessage);
      chrome.runtime.onMessage?.removeListener?.(onRuntimeMessage);
      chrome.tabs?.onActivated?.removeListener?.(onSekmeEtkin);
      try {
        port.disconnect?.();
      } catch {
        // Ignore disconnect error.
      }
      if (portRef.current === port) {
        portRef.current = null;
      }
    };
  }, [kaydiIsle]);

  /** Kayıt durumunu, hâlâ aynı okumanın sonucu gösteriliyorsa (okunan metin ekranı dahil) işler. */
  function kayitDurumunuGuncelle(okuma: HazirOkumaBilgisi, kayit: KayitDurumu) {
    if (unmountedRef.current) return;
    setDurum((onceki) => {
      if (onceki.tur === 'sonuc' && onceki.okuma === okuma) return { ...onceki, kayit };
      if (
        onceki.tur === 'okunan_metin' &&
        onceki.oncekiDurum.tur === 'sonuc' &&
        onceki.oncekiDurum.okuma === okuma
      ) {
        return { ...onceki, oncekiDurum: { ...onceki.oncekiDurum, kayit } };
      }
      return onceki;
    });
  }

  /** Kayıt sırasında oturum bitti (§4.3): giriş ekranı; girişten sonra aynı okuma yeniden analiz edilir. */
  function oturumBitti(okuma: HazirOkumaBilgisi, mesaj: string) {
    if (unmountedRef.current) return;
    setDurum((onceki) => {
      const gosterilen =
        onceki.tur === 'okunan_metin' && onceki.oncekiDurum.tur === 'sonuc'
          ? onceki.oncekiDurum
          : onceki;
      if (gosterilen.tur !== 'sonuc' || gosterilen.okuma !== okuma) return onceki;
      return {
        tur: 'giris',
        bekleyenOkuma: okuma,
        hataMesaji: mesaj,
        girisAnahtari: ++girisOturumNoRef.current,
      };
    });
  }

  function handleLoginSuccess(girisAnahtari: number) {
    if (unmountedRef.current || analizSuruyorRef.current) return;
    if (durum.tur !== 'giris' || durum.girisAnahtari !== girisAnahtari) return;
    girisOturumNoRef.current += 1;
    if (durum.bekleyenOkuma) {
      void analiziBaslat(durum.bekleyenOkuma);
      return;
    }
    setDurum({ tur: 'bos' });
  }

  if (durum.tur === 'sonuc') {
    const ilanBasligi = panelBasligi(durum.okuma, durum.data.job.title);
    const sirketAdi =
      durum.okuma.source === 'adapter' ? durum.okuma.company : null;
    const matchedItems = durum.data.requirements.filter(
      (req) => req.status === 'matched',
    );

    const azKosul = azKosulUyarisi(durum.data);

    return (
      <>
        <div className="icerik-yigini">
          <section className="kart ilan-ozet" aria-labelledby="ilan-baslik">
            <h2 id="ilan-baslik" className="alt-baslik">
              {ilanBasligi}
            </h2>
            {sirketAdi ? <p className="sirket-adi">{sirketAdi}</p> : null}
          </section>

          <ScoreRing score={durum.data.score} band={durum.data.band} />

          {azKosul ? (
            <p className="kosul-uyarisi" role="note">
              {azKosul}
            </p>
          ) : null}

          <LossTable
            requirements={durum.data.requirements}
            experience={durum.data.experience}
          />

          <MatchedList items={matchedItems} />

          <KosulKutusu
            kosullar={durum.data.unscored_requirements}
            sayilmayanlar={durum.data.not_counted}
            kosullarFazlasi={durum.data.unscored_more_count}
            sayilmayanlarFazlasi={durum.data.not_counted_more_count}
          />

          <p className="kazanma-onerisi">{SONUC_METNI.kazanmaOnerisi}</p>

          <div className="islem-satiri">
            <button
              type="button"
              className="ikincil-dugme"
              onClick={() =>
                setDurum({
                  tur: 'okunan_metin',
                  oncekiDurum: durum,
                  okuma: {
                    source: durum.okuma.source,
                    rawText: durum.okuma.rawText,
                  },
                })
              }
            >
              {SONUC_METNI.okunanMetniGor}
            </button>
          </div>

          <KaydetDugmesi
            durum={durum.kayit}
            onDurum={(yeni) => kayitDurumunuGuncelle(durum.okuma, yeni)}
            onOturumBitti={(mesaj) => oturumBitti(durum.okuma, mesaj)}
            yanit={durum.data}
            okuma={{
              source: durum.okuma.source,
              title: durum.okuma.title,
              company: durum.okuma.company,
              text: durum.okuma.rawText,
              domain: durum.okuma.domain,
            }}
            baglanti={durum.okuma.baglanti}
          />
        </div>

        <footer className="alt-not karar-notu" role="note">
          <p className="karar-cumlesi">{SONUC_METNI.kararCumlesi}</p>
        </footer>
      </>
    );
  }

  if (durum.tur === 'okunan_metin') {
    const backLabel =
      durum.oncekiDurum.tur === 'sonuc'
        ? OKUNAN_METIN_EKRANI.geriDon
        : OKUNAN_METIN_EKRANI.hatayaDon;

    return (
      <>
        <ReadTextView
          source={durum.okuma.source}
          text={durum.okuma.rawText}
          backLabel={backLabel}
          onBack={() => setDurum(durum.oncekiDurum)}
        />
        <footer className="alt-not" role="note">
          <p className="sabit-not">{SKOR_NOTU}</p>
        </footer>
      </>
    );
  }

  return (
    <>
      <div className="icerik-yigini">
        {durum.tur === 'bos' ? (
          <section className="kart">
            <p className="aciklama">{PANEL_METNI.bosAciklama}</p>
            <button
              type="button"
              className="ikincil-dugme"
              onClick={() => {
                void chrome.runtime.openOptionsPage();
              }}
            >
              {PANEL_METNI.siteleriSec}
            </button>
          </section>
        ) : null}

        {durum.tur === 'okunuyor' ? (
          <section className="kart durum-karti" role="status" aria-live="polite">
            <p className="aciklama">{PANEL_METNI.okunuyor}</p>
          </section>
        ) : null}

        {durum.tur === 'analiz_ediliyor' ? (
          <section className="kart durum-karti" role="status" aria-live="polite">
            <p className="aciklama">{PANEL_METNI.analizEdiliyor}</p>
          </section>
        ) : null}

        {durum.tur === 'giris' ? (
          <LoginForm
            key={durum.girisAnahtari}
            initialError={durum.hataMesaji}
            onSuccess={() => handleLoginSuccess(durum.girisAnahtari)}
          />
        ) : null}

        {durum.tur === 'desteklenmeyen' ? (
          <section
            className="kart"
            role="status"
            aria-labelledby="desteklenmeyen-baslik"
          >
            <h2 id="desteklenmeyen-baslik" className="alt-baslik">
              {PANEL_METNI.desteklenmeyenBasligi}
            </h2>
            <p className="aciklama">{DESTEKLENMEYEN_SAYFA_MESAJI}</p>
          </section>
        ) : null}

        {durum.tur === 'hata' ? (
          <>
            <ErrorView code={durum.kod} message={durum.mesaj} />
            {durum.okuma ? (
              <div className="islem-satiri">
                <button
                  type="button"
                  className="ikincil-dugme"
                  onClick={() => {
                    if (!durum.okuma) return;
                    setDurum({
                      tur: 'okunan_metin',
                      oncekiDurum: durum,
                      okuma: durum.okuma,
                    });
                  }}
                >
                  {SONUC_METNI.okunanMetniGor}
                </button>
              </div>
            ) : null}
          </>
        ) : null}
      </div>

      <footer className="alt-not" role="note">
        <p className="sabit-not">{SKOR_NOTU}</p>
      </footer>
    </>
  );
}

export default function App() {
  return (
    <main className="panel">
      <header className="panel-ust">
        <h1 id="hirelign-baslik" className="baslik">
          {PANEL_METNI.uygulamaAdi}
        </h1>
      </header>
      <HataSiniri>
        <PanelIcerigi />
      </HataSiniri>
    </main>
  );
}
