import { SKOR_METNI } from '../src/lib/ui/copy';

export interface ScoreRingProps {
  score: number;
  band: 'red' | 'yellow' | 'green';
}

const BAND_COLORS: Readonly<Record<ScoreRingProps['band'], string>> = {
  red: '#B95050',
  yellow: '#C68D2A',
  green: '#248A64',
};

const RADIUS = 44;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** Display the match score ring with accessible label, band text, and exact definition. */
export function ScoreRing({ score, band }: ScoreRingProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const offset = CIRCUMFERENCE * (1 - clamped / 100);
  const strokeColor = BAND_COLORS[band];
  const ariaLabel = `${SKOR_METNI.halkaEtiketOnEki} %${clamped}`;

  return (
    <section className="kart skor-karti" aria-label={ariaLabel}>
      <div className="skor-ust">
        <div className="skor-halka-sarici" role="img" aria-label={ariaLabel}>
          <svg
            className="skor-halka"
            viewBox="0 0 112 112"
            width="112"
            height="112"
            aria-hidden="true"
          >
            <circle
              cx="56"
              cy="56"
              r={RADIUS}
              fill="none"
              stroke="#D5E0ED"
              strokeWidth="10"
            />
            <circle
              data-band={band}
              cx="56"
              cy="56"
              r={RADIUS}
              fill="none"
              stroke={strokeColor}
              strokeWidth="10"
              strokeLinecap="round"
              strokeDasharray={CIRCUMFERENCE}
              strokeDashoffset={offset}
              transform="rotate(-90 56 56)"
            />
          </svg>
          <span className="skor-degeri">%{clamped}</span>
        </div>
      </div>
      <p className="skor-tanimi">{SKOR_METNI.tanim}</p>
    </section>
  );
}
