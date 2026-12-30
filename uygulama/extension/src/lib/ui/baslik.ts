import { temizBaslik } from '../kayit/govde';
import { SONUC_METNI } from './copy';

/**
 * Panel başlığı (F3-SPEC §4.4, AC-73). Adaptör ve seçim yolunda okunan başlık önce gelir,
 * yoksa motorun başlığı. Readability başlığı kullanılmaz (K2-04). Hiçbiri yoksa
 * "Başlık okunamadı" (SONUC_METNI.baslikOkunamadi).
 */
export function panelBasligi(
  okuma: { source: string; title: string | null },
  jobTitle: string | null | undefined,
): string {
  const okunan =
    okuma.source === 'adapter' || okuma.source === 'selection' ? temizBaslik(okuma.title) : null;
  return okunan ?? temizBaslik(jobTitle) ?? SONUC_METNI.baslikOkunamadi;
}
