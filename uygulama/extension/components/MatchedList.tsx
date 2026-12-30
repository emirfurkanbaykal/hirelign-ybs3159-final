import { useState } from 'react';
import type { MineRequirement } from '../src/lib/api/schema';
import { KRITER_TURU, SONUC_METNI } from '../src/lib/ui/copy';
import { durumEtiketi } from './LossTable';

export interface MatchedListProps {
  items: MineRequirement[];
}

/** Collapsible list of matched requirements and their CV evidence sentences. */
export function MatchedList({ items }: MatchedListProps) {
  const [open, setOpen] = useState(false);

  return (
    <section className="kart karsilanan-karti">
      <button
        type="button"
        className="acilir-dugme"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
      >
        <span>{`${SONUC_METNI.karsiladiginKriterlerOnEki} (${items.length}) ${open ? '▾' : '▸'}`}</span>
      </button>

      {open && items.length > 0 ? (
        <ul className="karsilanan-listesi">
          {items.map((item, index) => (
            <li
              key={`matched-${index}-${item.requirement}`}
              className="karsilanan-satiri"
            >
              <div className="kayip-baslik-satiri">
                <span className="kriter-adi">{item.requirement}</span>
                <span className="kriter-turu">{KRITER_TURU[item.kind]}</span>
                <span className="kanit-etiketi">{durumEtiketi(item)}</span>
              </div>
              {item.evidence ? (
                <p className="kanit-cumlesi">{item.evidence}</p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
