import type { MineExperience, MineRequirement } from '../src/lib/api/schema';
import { DURUM_ETIKETI, KRITER_TURU, SONUC_METNI } from '../src/lib/ui/copy';

export interface LossTableProps {
  requirements: MineRequirement[];
  experience: MineExperience;
}

type LossRow =
  | { kind: 'requirement'; key: string; req: MineRequirement }
  | { kind: 'experience'; key: string; experience: MineExperience };

/** Map requirement match status to its exact Turkish label. */
export function durumEtiketi(req: MineRequirement): string {
  switch (req.status) {
    case 'matched':
      return DURUM_ETIKETI.matched;
    case 'near_miss':
      return `${DURUM_ETIKETI.near_miss_on_ek} ${req.closest ?? ''}`;
    case 'level_unknown':
      return DURUM_ETIKETI.level_unknown;
    case 'missing':
      return req.closest === req.requirement
        ? DURUM_ETIKETI.missing_yazili
        : DURUM_ETIKETI.missing;
  }
}

function formatSayi(value: number): string {
  return new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 }).format(
    value,
  );
}

function deneyimMetni(experience: MineExperience): string {
  const { required_years: requiredYears, found_years: foundYears } = experience;

  if (foundYears === null) {
    if (requiredYears !== null) {
      return `${SONUC_METNI.deneyimIlanOnEki} ${formatSayi(requiredYears)} ${SONUC_METNI.deneyimIstiyorOrta} ${SONUC_METNI.deneyimBulunamadi}`;
    }
    return SONUC_METNI.deneyimBulunamadi;
  }

  if (requiredYears !== null) {
    return `${SONUC_METNI.deneyimIlanOnEki} ${formatSayi(requiredYears)} ${SONUC_METNI.deneyimIstiyorOrta} ${SONUC_METNI.deneyimCvOnEki} ${formatSayi(foundYears)} ${SONUC_METNI.deneyimBulunduSonEki}`;
  }

  return `${SONUC_METNI.deneyimCvOnEki} ${formatSayi(foundYears)} ${SONUC_METNI.deneyimBulunduSonEki}`;
}

/** Years far under what the posting asks lower the whole score: said first, in words. */
export function oneCikanNeden(experience: MineExperience): string | null {
  const { required_years: istenen, found_years: bulunan, loss } = experience;
  if (!istenen || bulunan === null || loss === 0 || bulunan >= istenen / 3) return null;
  const sure =
    bulunan < 1 ? `yaklaşık ${Math.round(bulunan * 12)} ay` : `${formatSayi(bulunan)} yıl`;
  return SONUC_METNI.oneCikanNeden(formatSayi(istenen), sure);
}

/** Render the experience loss first, then the score-reducing criteria in API order. */
export function LossTable({ requirements, experience }: LossTableProps) {
  const lossRequirements = requirements.filter(
    (req) => req.status !== 'matched',
  );
  const rows: LossRow[] = lossRequirements.map((req, index) => ({
    kind: 'requirement',
    key: `req-${index}-${req.requirement}`,
    req,
  }));

  if (experience.loss > 0) {
    const expRow: LossRow = {
      kind: 'experience',
      key: 'experience',
      experience,
    };
    rows.unshift(expRow);
  }
  const neden = oneCikanNeden(experience);

  return (
    <section className="kart kayip-karti" aria-labelledby="kayip-baslik">
      <h2 id="kayip-baslik" className="alt-baslik">
        {SONUC_METNI.skoruDusurenlerBasligi}
      </h2>
      {neden !== null && <p className="kriter-durumu">{neden}</p>}

      {rows.length === 0 ? (
        <p className="ikincil-yazi">{SONUC_METNI.skoruDusurenYok}</p>
      ) : (
        <ul className="kayip-listesi">
          {rows.map((row) => {
            if (row.kind === 'experience') {
              return (
                <li
                  key={row.key}
                  className="kayip-satiri"
                  data-loss-row="experience"
                >
                  <span className="kayip-puani">−{row.experience.loss}</span>
                  <div className="kayip-icerik">
                    <div className="kayip-baslik-satiri">
                      <span className="kriter-adi">
                        {SONUC_METNI.deneyimSuresiBasligi}
                      </span>
                    </div>
                    <p className="kriter-durumu">
                      {deneyimMetni(row.experience)}
                    </p>
                  </div>
                </li>
              );
            }

            const { req } = row;
            return (
              <li
                key={row.key}
                className="kayip-satiri"
                data-loss-row="requirement"
              >
                <span className="kayip-puani">−{req.loss}</span>
                <div className="kayip-icerik">
                  <div className="kayip-baslik-satiri">
                    <span className="kriter-adi">{req.requirement}</span>
                    <span className="kriter-turu">
                      {KRITER_TURU[req.kind]}
                    </span>
                  </div>
                  <p className="kriter-durumu">{durumEtiketi(req)}</p>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {lossRequirements.some(
        (req) => req.kind === 'mandatory' && req.loss === 0,
      ) && <p className="kayip-notu">{SONUC_METNI.sifirKayipNotu}</p>}
      <p className="kayip-notu">{SONUC_METNI.kayipNotu}</p>
    </section>
  );
}
