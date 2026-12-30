import type { Reading, ReadingVerdict } from '../../api';
import { confidenceLevel, confidenceText, weakestIndex } from '../../domain/reading';
import { VerdictBadge } from '../../components/VerdictBadge';
import { reading as M } from '../../messages.reading';

const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

export function VerdictWord({ verdict }: { verdict: ReadingVerdict }) {
  return <VerdictBadge tone={tone[verdict]}>{M.readings.verdict[verdict]}</VerdictBadge>;
}

/**
 * 영역마다 읽은 글자, 문자별 신뢰도, 영역별 판정. 가장 낮은 문자를 밑줄로 보이고 색에만 기대지 않도록
 * 점수를 표로도 준다. thresholds는 영역별 자동 판정 기준(없으면 null).
 */
export function Readings({
  readings,
  thresholds,
}: {
  readings: readonly Reading[];
  thresholds?: readonly (number | null)[];
}) {
  if (readings.length === 0) return <p className="muted">{M.readings.noReadings}</p>;
  return (
    <ol className="readings">
      {readings.map((r, i) => {
        const threshold = thresholds?.[i] ?? null;
        const weak = weakestIndex(r.characterConfidence);
        const chars = [...r.text];
        return (
          <li key={i} className="reading">
            <div className="row between">
              <h3 className="h4">{M.readings.regionHeading(i + 1)}</h3>
              <VerdictWord verdict={r.verdict} />
            </div>
            <p className="reading-text mono" aria-label={`${M.readings.text} ${r.text}`}>
              {chars.length === 0 && <span className="muted">{M.readings.empty}</span>}
              {chars.map((c, k) => {
                const score = r.characterConfidence[k];
                const level = score === undefined ? 'low' : confidenceLevel(score, threshold);
                return (
                  <span
                    key={k}
                    className={`ch ${level}${k === weak ? ' weak' : ''}`}
                    title={score === undefined ? undefined : confidenceText(score)}
                  >
                    {c}
                  </span>
                );
              })}
            </p>
            <p className="small">
              {M.readings.confidence(confidenceText(r.confidence))} ·{' '}
              {M.readings.threshold(threshold)}
            </p>
            {weak >= 0 && chars[weak] !== undefined && (
              <p className="small muted">
                {M.readings.weakest(
                  chars[weak] as string,
                  confidenceText(r.characterConfidence[weak] as number),
                  weak,
                )}
              </p>
            )}
            {chars.length > 0 && (
              <details className="small">
                <summary>{M.readings.tableLabel}</summary>
                <table className="data-table char-table">
                  <caption className="sr">{M.readings.tableLabel}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{M.readings.char}</th>
                      {chars.map((c, k) => (
                        <th key={k} scope="col" className="mono">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <th scope="row">{M.readings.score}</th>
                      {chars.map((_, k) => {
                        const s = r.characterConfidence[k];
                        return (
                          <td key={k} className="num">
                            {s === undefined ? '–' : s.toFixed(3)}
                          </td>
                        );
                      })}
                    </tr>
                  </tbody>
                </table>
              </details>
            )}
            <p className="small muted mono">{M.readings.box(r.box)}</p>
          </li>
        );
      })}
    </ol>
  );
}
