import type { Results } from '../api/types';
import { result as M } from '../messages';
import { shape as SH } from '../messages.review';
import { evalCharts as EC } from '../messages.evalcharts';

/**
 * 결과의 큰 숫자와, 있으면 그 바로 아래 혼동 행렬.
 * 점수가 null이면(검증 사진을 모델 선택에도 썼을 때) 시험 성적처럼 보이지 않도록 정답 수만 보여 준다.
 * onCell이 있으면 사진이 있는 칸을 눌러 그 칸의 사진을 연다 (openable이 true인 칸만).
 */
export function ScoreBlock({
  results: R,
  scope,
  onCell,
  openable,
}: {
  results: Results;
  scope?: string;
  onCell?: (truth: number, predicted: number) => void;
  openable?: (truth: number, predicted: number) => boolean;
}) {
  const { score, tally, confusion } = R;
  return (
    <div className="score">
      <span className="num">
        {score !== null ? `${score}%` : tally ? `${tally.correct} / ${tally.total}` : '–'}
      </span>
      <span className="cap">
        {scope && <>{scope} · </>}
        {score !== null ? M.accuracyCaption : M.tallyCaption}
      </span>
      {confusion && (
        <div className="table-scroll">
          <table className="cm">
            <caption className="small muted">
              {M.confusionCaption}
              {onCell && ` ${EC.confusionHint}`}
            </caption>
            <thead>
              <tr>
                <th scope="col">{M.confusionCorner}</th>
                {confusion.labels.map((l) => (
                  <th scope="col" key={l}>
                    {l}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {confusion.cells.map((row, i) => (
                <tr key={confusion.labels[i]}>
                  <th scope="row">{confusion.labels[i]}</th>
                  {row.map((v, j) => (
                    <ConfusionCell
                      key={j}
                      count={v}
                      hit={i === j}
                      open={
                        onCell && v > 0 && (openable?.(i, j) ?? true)
                          ? {
                              label: EC.confusionCellAria(
                                confusion.labels[i] ?? '',
                                confusion.labels[j] ?? '',
                                v,
                              ),
                              onClick: () => onCell(i, j),
                            }
                          : undefined
                      }
                    />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** 사진이 없는 칸은 대각선에서도 성공·실패 색이나 이동 단추를 쓰지 않는다. */
export function ConfusionCell({
  count,
  hit,
  open,
}: {
  count: number;
  hit: boolean;
  open?: { label: string; onClick: () => void };
}) {
  if (count === 0) return <td>0</td>;
  const content = (
    <>
      {count}
      <small className="cm-tag">{hit ? SH.confusionHit : SH.confusionMiss}</small>
    </>
  );
  return (
    <td className={hit ? 'hit' : 'miss'}>
      {open ? (
        <button type="button" className="cm-open" aria-label={open.label} onClick={open.onClick}>
          {content}
        </button>
      ) : (
        content
      )}
    </td>
  );
}
