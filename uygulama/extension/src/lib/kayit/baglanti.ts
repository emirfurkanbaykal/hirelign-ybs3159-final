const EN_UZUN_BAGLANTI = 2000;

/**
 * Kayıt için ilan bağlantısı (F3-SPEC §4.1). Yalnız https; parça (#…) atılır, yol ve sorgu kalır.
 * Ayrıştırılamayan, https olmayan ya da çok uzun bağlantıda null. Bağlantı depolamaya yazılmaz.
 */
export function kayitBaglantisi(href: string | undefined): string | null {
  if (typeof href !== 'string' || href.length === 0) return null;
  try {
    const url = new URL(href);
    if (url.protocol !== 'https:') return null;
    url.hash = '';
    const sonuc = url.href;
    return sonuc.length > EN_UZUN_BAGLANTI ? null : sonuc;
  } catch {
    return null;
  }
}
