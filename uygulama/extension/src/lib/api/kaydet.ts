import {
  getEngineUrl,
  getValidTokenWithStatus,
  isAbortError,
  logout,
  refreshSessionWithStatus,
} from '../auth/session';
import type { KayitGovdesi } from '../kayit/govde';
import { HATA_MESAJI, KAYIT_METNI } from '../ui/copy';

const KAYIT_ZAMAN_ASIMI_MS = 15_000;

export type KaydetSonucu =
  | { ok: true }
  | { ok: false; code: string; message: string; requiresLogin?: boolean };

type Cevap =
  | { tur: 'ok' }
  | { tur: 'yetkisiz' }
  | { tur: 'hata'; kod: string | null };

async function hataKodu(response: Response, signal: AbortSignal): Promise<string | null> {
  try {
    const json: unknown = await new Promise((cozul, reddet) => {
      const iptal = () => reddet(new DOMException('aborted', 'AbortError'));
      if (signal.aborted) return iptal();
      signal.addEventListener('abort', iptal, { once: true });
      response.json().then(cozul, reddet);
    });
    if (typeof json === 'object' && json !== null && 'code' in json) {
      const kod = (json as { code?: unknown }).code;
      return typeof kod === 'string' ? kod : null;
    }
    return null;
  } catch (hata) {
    if (signal.aborted || isAbortError(hata)) throw hata;
    return null;
  }
}

async function gonder(govde: string, token: string): Promise<Cevap> {
  const denetci = new AbortController();
  const zamanlayici = setTimeout(() => denetci.abort(), KAYIT_ZAMAN_ASIMI_MS);
  try {
    const response = await fetch(`${getEngineUrl()}/api/v1/vault/jobs`, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: govde,
      signal: denetci.signal,
    });
    if (response.status === 401) return { tur: 'yetkisiz' };
    if (response.ok) return { tur: 'ok' };
    return { tur: 'hata', kod: await hataKodu(response, denetci.signal) };
  } finally {
    clearTimeout(zamanlayici);
  }
}

function hataSonucu(kod: string | null): KaydetSonucu {
  if (kod === 'consent_required') {
    return { ok: false, code: kod, message: HATA_MESAJI.consent_required };
  }
  if (kod === 'vault_not_configured') {
    return { ok: false, code: kod, message: KAYIT_METNI.kasaKapali };
  }
  return {
    ok: false,
    code: kod === 'request_validation_error' ? kod : 'unknown',
    message: KAYIT_METNI.kaydedilemedi,
  };
}

type Basarisiz = Extract<KaydetSonucu, { ok: false }>;

const AG_HATASI: Basarisiz = {
  ok: false,
  code: 'network_error',
  message: HATA_MESAJI.network_error,
};

const OTURUM_BITTI: Basarisiz = {
  ok: false,
  code: 'session_expired',
  requiresLogin: true,
  message: HATA_MESAJI.session_expired,
};

function cevabiCevir(cevap: Exclude<Cevap, { tur: 'yetkisiz' }>): KaydetSonucu {
  return cevap.tur === 'ok' ? { ok: true } : hataSonucu(cevap.kod);
}

/** İlanı kaydeder (F3-SPEC §4.3). Hiçbir durumda istisna fırlatmaz. */
export async function kaydetIlan(govde: KayitGovdesi): Promise<KaydetSonucu> {
  try {
    const belirtec = await getValidTokenWithStatus();
    if (!belirtec.ok) {
      return belirtec.requiresLogin
        ? { ...OTURUM_BITTI, message: belirtec.message }
        : belirtec.message === HATA_MESAJI.network_error
          ? AG_HATASI
          : { ok: false, code: 'unknown', message: belirtec.message };
    }

    const metin = JSON.stringify(govde);
    let cevap: Cevap;
    try {
      cevap = await gonder(metin, belirtec.token);
    } catch {
      return AG_HATASI;
    }

    if (cevap.tur === 'yetkisiz') {
      const yenileme = await refreshSessionWithStatus();
      if (!yenileme.ok) {
        return yenileme.requiresLogin
          ? { ...OTURUM_BITTI, message: yenileme.message }
          : yenileme.message === HATA_MESAJI.network_error
            ? AG_HATASI
            : { ok: false, code: 'unknown', message: yenileme.message };
      }
      try {
        cevap = await gonder(metin, yenileme.token);
      } catch {
        return AG_HATASI;
      }
      if (cevap.tur === 'yetkisiz') {
        await logout();
        return OTURUM_BITTI;
      }
    }

    return cevabiCevir(cevap);
  } catch {
    return { ok: false, code: 'unknown', message: KAYIT_METNI.kaydedilemedi };
  }
}
