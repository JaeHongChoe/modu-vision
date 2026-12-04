import type { Results } from '../api/types';
import { result as M } from '../messages';
import { shape as SH } from '../messages.review';

/**
 * 결과의 큰 숫자와, 있으면 그 바로 아래 혼동 행렬.
 * 점수가 null이면(검증 사진을 모델 선택에도 썼을 때) 시험 성적처럼 보이지 않도록 정답 수만 보여 준다.
 */
export function ScoreBlock({ results: R }: { results: Results }) {
  const { score, tally, confusion } = R;
  return (
    <div className="score">
      <span className="num">
        {score !== null ? `${score}%` : tally ? `${tally.correct} / ${tally.total}` : '–'}
      </span>
      <span className="cap">{score !== null ? M.accuracyCaption : M.tallyCaption}</span>
      {confusion && (
        <div className="table-scroll">
          <table className="cm">
            <caption className="small muted">{M.confusionCaption}</caption>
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
                    <td key={j} className={i === j ? 'hit' : v ? 'miss' : ''}>
                      {v}
                      {i === j ? (
                        <small className="cm-tag">{SH.confusionHit}</small>
                      ) : v ? (
                        <small className="cm-tag">{SH.confusionMiss}</small>
                      ) : null}
                    </td>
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
