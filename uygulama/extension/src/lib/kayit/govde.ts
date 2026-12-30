import type { AnalyzeMineData, MinePosting } from '../api/schema';
import type { OkunmusIcerik } from '../mesajlar';
import { gorunmezKarakterleriAt } from '../reading/quality';

const EN_UZUN_BASLIK = 120;
const VARSAYILAN_BASLIK = 'İlan';

export interface KayitGovdesi {
  url: string;
  title: string;
  company: string | null;
  analysis: {
    analysis_version: 1;
    score: number;
    requirements: Array<{
      requirement: string;
      kind: string;
      type: string;
      status: string;
      closest: string | null;
      loss: number;
    }>;
    experience: {
      required_years: number | null;
      found_years: number | null;
      loss: number;
    };
  };
  posting: MinePosting;
}

/** Kontrol ve görünmez karakterleri atar, boşluğu sadeleştirir, en çok 120 kod noktası bırakır (AC-29). */
export function temizBaslik(metin: string | null | undefined): string | null {
  if (typeof metin !== 'string') return null;
  const sade = gorunmezKarakterleriAt(metin)
    .replace(/\p{Cc}/gu, ' ')
    .replace(/\s+/gu, ' ')
    .trim();
  if (sade.length === 0) return null;
  return [...sade].slice(0, EN_UZUN_BASLIK).join('').trim() || null;
}

/** Kayıt gövdesi (F3-SPEC §4.2): ilanın gereksinimleri girer; ilan metni, kanıt cümlesi ve analiz iç alanları girmez. */
export function kayitGovdesi(
  yanit: AnalyzeMineData,
  okuma: OkunmusIcerik,
  baglanti: string,
): KayitGovdesi {
  const adaptor = okuma.source === 'adapter';
  const title =
    (adaptor ? temizBaslik(okuma.title) : temizBaslik(yanit.job.title)) ?? VARSAYILAN_BASLIK;
  const company = adaptor ? temizBaslik(okuma.company) : null;
  return {
    url: baglanti,
    title,
    company,
    analysis: {
      analysis_version: 1,
      score: yanit.score,
      requirements: yanit.requirements.map((r) => ({
        requirement: r.requirement,
        kind: r.kind,
        type: r.type,
        status: r.status,
        closest: r.closest,
        loss: r.loss,
      })),
      experience: {
        required_years: yanit.experience.required_years,
        found_years: yanit.experience.found_years,
        loss: yanit.experience.loss,
      },
    },
    posting: yanit.posting,
  };
}
