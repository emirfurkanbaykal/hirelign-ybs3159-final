import type { ReadSource } from '../src/lib/reading/read';
import { OKUNAN_METIN_EKRANI } from '../src/lib/ui/copy';

export interface ReadTextViewProps {
  source: ReadSource;
  text: string;
  onBack: () => void;
  backLabel?: string;
}

/** Read-only view displaying the full extracted job text and its extraction source. */
export function ReadTextView({
  source,
  text,
  onBack,
  backLabel,
}: ReadTextViewProps) {
  return (
    <section
      className="kart okunan-metin-karti"
      aria-labelledby="okunan-metin-baslik"
    >
      <div className="okunan-metin-ust">
        <h2 id="okunan-metin-baslik" className="alt-baslik">
          {OKUNAN_METIN_EKRANI.baslik}
        </h2>
        <button type="button" className="ikincil-dugme" onClick={onBack}>
          {backLabel ?? OKUNAN_METIN_EKRANI.geriDon}
        </button>
      </div>

      <p className="kaynak-satiri">
        <span className="kaynak-basligi">
          {OKUNAN_METIN_EKRANI.kaynakBasligi}:{' '}
        </span>
        <span className="kaynak-etiketi">
          {OKUNAN_METIN_EKRANI.kaynaklar[source]}
        </span>
      </p>

      <p className="duzeltme-notu">{OKUNAN_METIN_EKRANI.duzeltmeBilgisi}</p>

      <pre
        className="okunan-metin-alani"
        aria-label={OKUNAN_METIN_EKRANI.metinEtiketi}
      >
        {text}
      </pre>
    </section>
  );
}
