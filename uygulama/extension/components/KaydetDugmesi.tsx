import { useRef, useState } from 'react';
import { kaydetIlan } from '../src/lib/api/kaydet';
import type { AnalyzeMineData } from '../src/lib/api/schema';
import { getWebUrl } from '../src/lib/auth/session';
import { kayitGovdesi } from '../src/lib/kayit/govde';
import type { OkunmusIcerik } from '../src/lib/mesajlar';
import { KAYIT_METNI } from '../src/lib/ui/copy';

export interface KaydetDugmesiProps {
  yanit: AnalyzeMineData;
  okuma: OkunmusIcerik;
  /** Analizin geldiği okuma kaydının bağlantısı; yoksa kaydedilemez. */
  baglanti: string | null;
  /** Üst bileşenin tuttuğu kayıt durumu; verilirse yerel durumun yerine geçer (ekran değişiminde korunur). */
  durum?: KayitDurumu;
  /** Kayıt durumu her değiştiğinde çağrılır. */
  onDurum?: (durum: KayitDurumu) => void;
  /** Kayıt sırasında oturum bittiğinde (giriş gerekir) çağrılır; panel giriş ekranına geçer. */
  onOturumBitti?: (mesaj: string) => void;
}

export type KayitDurumu =
  | { tur: 'hazir' }
  | { tur: 'kaydediliyor' }
  | { tur: 'kaydedildi' }
  | { tur: 'hata'; mesaj: string };

/** "İlanı kaydet" (F3-SPEC §4.4). Yeni analizde bileşen yeniden kurulur, durum Hazır'a döner. */
export function KaydetDugmesi({
  yanit,
  okuma,
  baglanti,
  durum: disDurum,
  onDurum,
  onOturumBitti,
}: KaydetDugmesiProps) {
  const [yerelDurum, setYerelDurum] = useState<KayitDurumu>({ tur: 'hazir' });
  const durum = disDurum ?? yerelDurum;
  const setDurum = (yeni: KayitDurumu) => {
    setYerelDurum(yeni);
    onDurum?.(yeni);
  };
  const suruyorRef = useRef(false);

  if (durum.tur === 'kaydedildi') {
    return (
      <div className="kayit-alani" role="status">
        <p className="kayit-durumu">{KAYIT_METNI.kaydedildi}</p>
        <a
          className="web-baglanti"
          href={`${getWebUrl()}/#kayitli`}
          target="_blank"
          rel="noopener noreferrer"
        >
          {KAYIT_METNI.listeBaglantisi}
        </a>
        <p className="ikincil-yazi">{KAYIT_METNI.goruntuNotu}</p>
      </div>
    );
  }

  const kaydediliyor = durum.tur === 'kaydediliyor';
  const pasif = baglanti === null || kaydediliyor;

  async function kaydet() {
    if (baglanti === null || suruyorRef.current || durum.tur === 'kaydediliyor') return;
    suruyorRef.current = true;
    setDurum({ tur: 'kaydediliyor' });
    try {
      const sonuc = await kaydetIlan(kayitGovdesi(yanit, okuma, baglanti));
      if (!sonuc.ok && sonuc.requiresLogin) {
        setDurum({ tur: 'hazir' });
        onOturumBitti?.(sonuc.message);
      } else {
        setDurum(sonuc.ok ? { tur: 'kaydedildi' } : { tur: 'hata', mesaj: sonuc.message });
      }
    } catch {
      setDurum({ tur: 'hata', mesaj: KAYIT_METNI.kaydedilemedi });
    } finally {
      suruyorRef.current = false;
    }
  }

  return (
    <div className="kayit-alani">
      <button
        type="button"
        className="ikincil-dugme"
        disabled={pasif}
        onClick={() => {
          void kaydet();
        }}
      >
        {kaydediliyor ? KAYIT_METNI.kaydediliyor : KAYIT_METNI.kaydet}
      </button>
      {baglanti === null ? <p className="ikincil-yazi">{KAYIT_METNI.baglantiYok}</p> : null}
      {durum.tur === 'hata' ? (
        <p className="hata-notu" role="alert">
          {durum.mesaj}
        </p>
      ) : null}
    </div>
  );
}
