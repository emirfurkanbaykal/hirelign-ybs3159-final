import type { AnalyzeMineData } from '../api/schema';
import { KOSUL_METNI } from '../ui/copy';

const AZ_KOSUL_ESIGI = 3;

type KosulGirdisi = Pick<AnalyzeMineData, 'requirements' | 'experience'>;

/** Gereksinim satırları + (istenen deneyim yılı > 0 ise 1). */
export function karsilastirilabilenKosulSayisi(data: KosulGirdisi): number {
  const yil = data.experience.required_years;
  return data.requirements.length + (yil !== null && yil > 0 ? 1 : 0);
}

/** 3'ten az koşulda E76 uyarısı, aksi halde null. */
export function azKosulUyarisi(data: KosulGirdisi): string | null {
  const n = karsilastirilabilenKosulSayisi(data);
  return n < AZ_KOSUL_ESIGI ? KOSUL_METNI.azKosul(n) : null;
}
