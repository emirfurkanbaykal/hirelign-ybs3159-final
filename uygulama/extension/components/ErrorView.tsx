import { getWebUrl } from '../src/lib/auth/session';
import { HATA_MESAJI, PANEL_METNI } from '../src/lib/ui/copy';

const WEB_BAGLANTISI_KODLARI = new Set([
  'consent_required',
  'saved_cv_not_found',
]);

export interface ErrorViewProps {
  code?: string | null;
  message?: string | null;
}

/** Resolve an API or extension error code to a safe Turkish user message. */
export function resolveErrorMessage(
  code?: string | null,
  message?: string | null,
): string {
  if (typeof code === 'string' && code.length > 0 && code !== 'unknown') {
    if (Object.prototype.hasOwnProperty.call(HATA_MESAJI, code)) {
      return HATA_MESAJI[code as keyof typeof HATA_MESAJI];
    }
    return HATA_MESAJI.unknown_error;
  }

  if (typeof message === 'string' && message.trim().length > 0) {
    return message;
  }

  return HATA_MESAJI.unknown_error;
}

/** Display a structured, accessible Turkish error card inside the side panel. */
export function ErrorView({ code, message }: ErrorViewProps) {
  const text = resolveErrorMessage(code, message);
  const showWebLink =
    typeof code === 'string' && WEB_BAGLANTISI_KODLARI.has(code);

  return (
    <section
      className="kart hata-karti"
      role="alert"
      aria-labelledby="hata-baslik"
    >
      <h2 id="hata-baslik" className="alt-baslik">
        {PANEL_METNI.hataBasligi}
      </h2>
      <p className="hata-mesaji">{text}</p>
      {showWebLink ? (
        <p className="web-baglanti-satiri">
          <a
            className="web-baglanti"
            href={getWebUrl()}
            target="_blank"
            rel="noopener noreferrer"
          >
            {PANEL_METNI.webdeAc}
          </a>
        </p>
      ) : null}
    </section>
  );
}
