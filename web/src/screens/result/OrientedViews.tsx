import { useEffect, useState } from 'react';
import { ApiError, useAlignedCrop, type JudgeInput, type JudgeResult } from '../../api';
import type { OrientedMetrics } from '../../api/oriented';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Pill } from '../../components/Tag';
import { saveBlob } from '../../domain/download';
import { degrees } from '../../domain/rotated';
import { scorePercentText } from '../../domain/thresholdText';
import { server } from '../../messages';
import { rotated as M } from '../../messages.rotated';

function pct(v: number | null) {
  if (v === null) return M.metricsNone;
  if (v > 0 && v < 0.001) return M.belowPointOne;
  if (v > 0.999 && v < 1) return M.overNinetyNine;
  return `${Math.round(v * 1000) / 10}%`;
}

/** 회전 박스 모델의 결과 지표: 위치 적중, 회전 IoU, 각도 오차. 서버가 잰 값 그대로이고 보정한 확률이 아니다. */
export function OrientedMetricsCard({
  metrics,
  split,
}: {
  metrics: OrientedMetrics;
  split: 'val' | 'test' | undefined;
}) {
  return (
    <Card pad className="stack" aria-labelledby="oriented-metrics">
      <h2 id="oriented-metrics" className="h3">
        {M.metricsTitle}
      </h2>
      <p className="small muted">
        {M.metricsLead(
          split ? server.splitWord(split) : '평가',
          metrics.photos,
          metrics.truthBoxes,
        )}
      </p>
      <div className="table-scroll">
        <table className="data-table oriented-table">
          <thead>
            <tr>
              <th scope="col">{M.metricsBudget}</th>
              <th scope="col">{M.metricsPointing}</th>
              <th scope="col">{M.metricsIou50}</th>
              <th scope="col">{M.metricsMeanIou}</th>
              <th scope="col">{M.metricsAngleMedian}</th>
              <th scope="col">{M.metricsAngleP90}</th>
            </tr>
          </thead>
          <tbody>
            {metrics.budgets.map((b) => (
              <tr key={b.budget}>
                <th scope="row">{M.metricsBudgetValue(b.budget)}</th>
                <td>{pct(b.pointingRecall)}</td>
                <td>{pct(b.iou50Recall)}</td>
                <td>{b.meanRotatedIoU === null ? M.metricsNone : b.meanRotatedIoU.toFixed(2)}</td>
                <td>
                  {degrees(b.angleMedian)}
                  {b.angleCount > 0 && (
                    <span className="small muted"> ({M.metricsAngleCount(b.angleCount)})</span>
                  )}
                </td>
                <td>{degrees(b.angleP90)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {metrics.budgets.every((b) => b.angleCount === 0) && (
        <p className="small">{M.metricsNoAngles}</p>
      )}
      <p className="small muted">
        {M.metricsNote}
        {metrics.candidateFloor === 'inspection_policy' && ' ' + M.metricsFloor}
      </p>
      <details className="adv">
        <summary>{M.metricsDetails}</summary>
        <div className="body small stack">
          <p>{M.metricsPointMethod}</p>
          <p>{M.metricsStrictMethod}</p>
          <p>{M.metricsAngleMethod}</p>
        </div>
      </details>
    </Card>
  );
}

/** 새 사진의 회전 박스 판정: 축 정렬 크롭(보기·내려받기), 정방향이 사용할 수 없다는 서버의 이유, 회전 후보 */
export function OrientedJudgmentView({
  projectId,
  judged,
  input,
}: {
  projectId: string;
  judged: JudgeResult;
  input: JudgeInput | null;
}) {
  const o = judged.oriented;
  const aligned = o?.alignment?.verdict === 'ALIGNED';
  const crop = useAlignedCrop(projectId, input, aligned);
  const [cropUrl, setCropUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!crop.data) {
      setCropUrl(null);
      return;
    }
    const url = URL.createObjectURL(crop.data.blob);
    setCropUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [crop.data]);
  if (!o) return null;
  const a = o.alignment;
  const u = o.upright;
  return (
    <section className="stack oriented-judgment" aria-label={M.judgeTitle}>
      <h3 className="h4">{M.alignTitle}</h3>
      <p className="small muted">{M.alignLead}</p>
      {a && (
        <p>
          <Pill tone={a.verdict === 'ALIGNED' ? 'ok' : 'warn'}>
            {a.verdict === 'ALIGNED' ? M.aligned : M.alignReview}
          </Pill>{' '}
          {a.verdict === 'ALIGNED'
            ? M.alignFacts(a.angle ?? null, a.confidence ?? null)
            : a.reason === 'one_part_required'
              ? M.onePartRequired(judged.marks.length, o.limitReached)
              : (M.alignReason[a.reason ?? ''] ?? M.alignReasonOther(a.reason ?? '?'))}
        </p>
      )}
      {aligned && crop.isPending && <p role="status">{M.cropLoading}</p>}
      {aligned && crop.isError && (
        <p role="alert">{crop.error instanceof ApiError ? crop.error.message : M.cropFailed}</p>
      )}
      {cropUrl && crop.data && (
        <figure className="aligned-crop">
          <img src={cropUrl} alt={M.cropAlt} />
          <figcaption className="small muted">{M.cropAlt}</figcaption>
          <Button
            size="sm"
            onClick={() => saveBlob(crop.data.blob, M.cropName(input?.file?.name ?? 'sample.png'))}
          >
            {M.cropDownload}
          </Button>
        </figure>
      )}

      <h3 className="h4">{M.uprightTitle}</h3>
      {u ? (
        <div role="status" className="stack">
          <p>
            <Pill tone="warn">{M.uprightUnavailable}</Pill>
          </p>
          <p className="small">
            {M.uprightReason[u.reason ?? ''] ?? M.uprightReasonOther(u.reason ?? '?')}
          </p>
        </div>
      ) : (
        <p className="small muted">{M.uprightOff}</p>
      )}
      <p className="small muted">{M.uprightNever}</p>

      {o.candidates.length > 0 && (
        <>
          <h3 className="h4">{M.candidatesTitle}</h3>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{M.candCls}</th>
                <th scope="col">{M.candScore}</th>
                <th scope="col">{M.candAxis}</th>
                <th scope="col">{M.candAngle}</th>
                {u && <th scope="col">{M.candHead}</th>}
              </tr>
            </thead>
            <tbody>
              {o.candidates.map((c, i) => (
                <tr key={i}>
                  <th scope="row">{c.cls}</th>
                  <td>{c.confidence === null ? M.metricsNone : scorePercentText(c.confidence)}</td>
                  <td>
                    {c.axisConfidence === null ? M.metricsNone : scorePercentText(c.axisConfidence)}
                  </td>
                  <td>{degrees(c.rotated.angle)}</td>
                  {u && <td>{c.headScore === null ? M.metricsNone : c.headScore.toFixed(2)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">{M.candNote}</p>
        </>
      )}
    </section>
  );
}
