import { z } from 'zod';

const OTURUM_ANAHTARI_DEPO_ANAHTARI = 'hirelign_oturum_anahtari';

const OturumAnahtariSemasi = z.string().trim().min(1);

/**
 * Oturum anahtarını yalnızca `chrome.storage.session` üzerinden okur.
 */
export async function getOturumAnahtari(): Promise<string | null> {
  const sonuc = await chrome.storage.session.get(OTURUM_ANAHTARI_DEPO_ANAHTARI);
  const ayrisma = OturumAnahtariSemasi.safeParse(
    sonuc[OTURUM_ANAHTARI_DEPO_ANAHTARI],
  );
  return ayrisma.success ? ayrisma.data : null;
}

/**
 * Oturum anahtarını doğrular ve yalnızca `chrome.storage.session` içine yazar.
 */
export async function setOturumAnahtari(anahtar: string): Promise<void> {
  const dogrulanan = OturumAnahtariSemasi.parse(anahtar);
  await chrome.storage.session.set({
    [OTURUM_ANAHTARI_DEPO_ANAHTARI]: dogrulanan,
  });
}

/**
 * Oturum anahtarını `chrome.storage.session` içinden siler.
 */
export async function temizle(): Promise<void> {
  await chrome.storage.session.remove(OTURUM_ANAHTARI_DEPO_ANAHTARI);
}
