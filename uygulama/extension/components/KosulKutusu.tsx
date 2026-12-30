import { KOSUL_METNI } from '../src/lib/ui/copy';

export interface KosulKutusuProps {
  kosullar: readonly string[];
  sayilmayanlar: readonly string[];
  /** Motorun 40'tan fazla olduğu için göstermediği koşul sayısı. */
  kosullarFazlasi?: number;
  sayilmayanlarFazlasi?: number;
}

/** Skora girmeyen koşullar ve koşul sayılmayan ifadeler; ikisi de boşsa çizmez. */
export function KosulKutusu({
  kosullar,
  sayilmayanlar,
  kosullarFazlasi = 0,
  sayilmayanlarFazlasi = 0,
}: KosulKutusuProps) {
  if (
    kosullar.length === 0 &&
    sayilmayanlar.length === 0 &&
    kosullarFazlasi <= 0 &&
    sayilmayanlarFazlasi <= 0
  ) {
    return null;
  }

  return (
    <>
      {kosullar.length > 0 || kosullarFazlasi > 0 ? (
        <section className="kart kosul-kutusu" aria-labelledby="kosul-baslik">
          <h2 id="kosul-baslik" className="alt-baslik">
            {KOSUL_METNI.kutuBasligi}
          </h2>
          <p className="ikincil-yazi">{KOSUL_METNI.kutuAciklamasi}</p>
          <ul className="kosul-listesi">
            {kosullar.map((kosul, i) => (
              <li key={`${i}-${kosul}`}>{kosul}</li>
            ))}
            {kosullarFazlasi > 0 ? <li>{KOSUL_METNI.fazlaKosul(kosullarFazlasi)}</li> : null}
          </ul>
        </section>
      ) : null}
      {sayilmayanlar.length > 0 || sayilmayanlarFazlasi > 0 ? (
        <p className="ikincil-yazi kosul-sayilmayanlar">
          {[
            KOSUL_METNI.sayilmayanlarOnEki,
            sayilmayanlar.join(', '),
            sayilmayanlarFazlasi > 0 ? KOSUL_METNI.fazlaSayilmayan(sayilmayanlarFazlasi) : '',
          ]
            .filter((p) => p !== '')
            .join(' ')}
        </p>
      ) : null}
    </>
  );
}
