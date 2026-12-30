import { useEffect, useRef, useState } from 'react';
import { LINKEDIN_UYARISI, SITE_METNI } from '../src/lib/siteler/metin';
import {
  secilenSiteler,
  siteEkle,
  siteKaldir,
  SITELER,
  type Kimlik,
} from '../src/lib/siteler/siteler';

export function SiteSecimi() {
  const [secili, setSecili] = useState<ReadonlySet<Kimlik>>(new Set());
  const [hata, setHata] = useState<string | null>(null);
  const [uyariAcik, setUyariAcik] = useState(false);
  const [onay, setOnay] = useState(false);
  const [mesgul, setMesgul] = useState<ReadonlySet<Kimlik>>(new Set());
  const mesgulRef = useRef<Set<Kimlik>>(new Set());
  const dokunuldu = useRef(false);
  const onayKutusu = useRef<HTMLInputElement>(null);

  function mesgulYap(kimlik: Kimlik, deger: boolean) {
    if (deger) mesgulRef.current.add(kimlik);
    else mesgulRef.current.delete(kimlik);
    setMesgul(new Set(mesgulRef.current));
  }

  useEffect(() => {
    let iptal = false;
    void secilenSiteler().then((liste) => {
      if (!iptal && !dokunuldu.current) setSecili(new Set(liste));
    });
    return () => {
      iptal = true;
    };
  }, []);

  useEffect(() => {
    if (uyariAcik) onayKutusu.current?.focus();
  }, [uyariAcik]);

  function ekle(kimlik: Kimlik, uyariKabul?: boolean) {
    if (mesgulRef.current.has(kimlik)) return;
    dokunuldu.current = true;
    mesgulYap(kimlik, true);
    // Senkron çağrı: izin isteği tıklamayla aynı olay döngüsünde gider.
    const soz = siteEkle(kimlik, uyariKabul ? { uyariKabul: true } : undefined);
    void soz.finally(() => mesgulYap(kimlik, false)).then((sonuc) => {
      if (sonuc.ok) {
        setHata(null);
        setSecili((onceki) => new Set(onceki).add(kimlik));
        if (kimlik === 'linkedin') {
          setUyariAcik(false);
          setOnay(false);
        }
      } else if (sonuc.neden === 'reddedildi') {
        setHata(SITE_METNI.reddedildi);
      } else if (sonuc.neden === 'kayit_hatasi') {
        setHata(SITE_METNI.kayitHatasi);
      }
    });
  }

  function kaldir(kimlik: Kimlik) {
    if (mesgulRef.current.has(kimlik)) return;
    dokunuldu.current = true;
    mesgulYap(kimlik, true);
    void siteKaldir(kimlik).then(
      () => {
        mesgulYap(kimlik, false);
        setSecili((onceki) => {
          const yeni = new Set(onceki);
          yeni.delete(kimlik);
          return yeni;
        });
      },
      () => mesgulYap(kimlik, false),
    );
  }

  function tikla(kimlik: Kimlik, uyari: boolean) {
    setHata(null);
    if (secili.has(kimlik)) kaldir(kimlik);
    else if (uyari) {
      setOnay(false);
      setUyariAcik(true);
    } else ekle(kimlik);
  }

  return (
    <section>
      <h1 style={{ fontSize: '20px', margin: '0 0 8px' }}>{SITE_METNI.baslik}</h1>
      <p style={{ margin: '0 0 16px' }}>{SITE_METNI.aciklama}</p>
      <ul style={{ listStyle: 'none', padding: 0, margin: '0 0 16px' }}>
        {SITELER.map((s) => {
          const var_ = secili.has(s.kimlik);
          const eylem = var_ ? SITE_METNI.kaldir : SITE_METNI.ekle;
          return (
            <li
              key={s.kimlik}
              data-site={s.kimlik}
              style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '6px 0' }}
            >
              <span style={{ minWidth: '110px' }}>{s.ad}</span>
              <span style={{ minWidth: '70px' }}>{var_ ? SITE_METNI.eklendi : ''}</span>
              <button
                type="button"
                aria-label={`${s.ad}: ${eylem}`}
                disabled={mesgul.has(s.kimlik)}
                onClick={() => tikla(s.kimlik, s.uyari)}
              >
                {eylem}
              </button>
            </li>
          );
        })}
      </ul>
      {hata ? <p role="alert">{hata}</p> : null}
      {uyariAcik ? (
        <section role="region" aria-live="polite" aria-labelledby="linkedin-uyari-baslik">
          <h2 id="linkedin-uyari-baslik" style={{ fontSize: '16px' }}>{SITE_METNI.linkedinBaslik}</h2>
          <p>{LINKEDIN_UYARISI}</p>
          <label>
            <input ref={onayKutusu} type="checkbox" checked={onay} onChange={(e) => setOnay(e.target.checked)} />{' '}
            {SITE_METNI.linkedinOnayKutusu}
          </label>
          <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
            <button type="button" disabled={!onay} onClick={() => ekle('linkedin', true)}>
              {SITE_METNI.linkedinEkle}
            </button>
            <button
              type="button"
              onClick={() => {
                setUyariAcik(false);
                setOnay(false);
              }}
            >
              {SITE_METNI.vazgec}
            </button>
          </div>
        </section>
      ) : null}
      <p style={{ marginTop: '16px' }}>{SITE_METNI.digerSiteler}</p>
    </section>
  );
}
