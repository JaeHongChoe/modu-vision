import { classReview } from '../messages.routing';
import type { ModelUse } from '../api/generated';
import type { Results } from '../api/types';
import { result as M } from '../messages';
import { shape as SH } from '../messages.review';
import { evalCharts as EC } from '../messages.evalcharts';

/**
 * 결과의 큰 숫자와, 있으면 그 바로 아래 혼동 행렬.
 * 불량을 양품으로 분류했으면 그 수를 크게 쓰고, 판정 기준에서 놓친 수를 구분한다. 정답 수와 정확도는 그 아래에 작게 둔다.
 * 양품과 불량을 가르지 않는 모델은 정답 수를 보여 준다. 정확도는 큰 숫자로 쓰지 않는다.
 * onCell이 있으면 사진이 있는 칸을 눌러 그 칸의 사진을 연다 (openable이 true인 칸만).
 */
export function ScoreBlock({
  results: R,
  modelUse,
  scope,
  onCell,
  openable,
}: {
  results: Results;
  modelUse?: ModelUse | null;
  scope?: string;
  onCell?: (truth: number, predicted: number) => void;
  openable?: (truth: number, predicted: number) => boolean;
}) {
  const { score, tally, confusion, outcome: o } = R;
  if (!o && !tally && !confusion) return null;
  const errors = o?.errors;
  const bound = o && o.missed === 0 && o.defects === modelUse?.defects && modelUse.bound;
  const second = o
    ? [
        errors ? classReview.criterion + ' ' + o.missed + '장' : null,
        errors && bound,
        o.goods > 0 && o.overcalls !== null && M.outcome.overcalls(o.goods, o.overcalls),
        tally && M.outcome.correct(tally.correct, tally.total),
        score !== null && M.outcome.accuracy(score),
      ]
    : [score !== null && M.outcome.accuracy(score)];
  return (
    <div
      className="score"
      data-zero-misses={o && o.defects > 0 && o.missed === 0}
      data-class-errors={!!errors}
    >
      <span className="num">
        {o
          ? o.defects > 0
            ? `${errors || o.missed} / ${o.defects}`
            : M.outcome.unmeasured
          : tally
            ? `${tally.correct} / ${tally.total}`
            : '–'}
        {!errors && bound && <span className="score-bound"> · {bound}</span>}
      </span>
      <span className="cap">
        {scope && <>{scope} · </>}
        {o
          ? o.defects > 0
            ? errors
              ? classReview.errors
              : M.outcome.missedCaption
            : M.outcome.noDefectCaption
          : M.tallyCaption(R.cohort)}
      </span>
      {second.some(Boolean) && <span className="cap">{second.filter(Boolean).join(' · ')}</span>}
      {confusion && (
        <div className="table-scroll">
          <table className="cm">
            <caption className="small muted">
              {M.confusionCaption}
              {onCell && (
                <>
                  <br />
                  {EC.confusionHint}
                </>
              )}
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
