import { usePersonName } from '../TeamSession';
import { useNavigate } from 'react-router-dom';
import { ApiError, useReviewRegion, type InspectionRow } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatShortId } from '../../domain/format';
import { carriedDecisionOf, decisionWord } from '../../domain/inspection';
import { carry as C } from '../../messages.line';

/** 이어받은 판정 표시 (목록 칸 안의 작은 표지). 이어받은 판정은 조용히: 누가 · 언제 한 줄 */
export function CarryMarker({ row }: { row: InspectionRow }) {
  const person = usePersonName();
  if (row.needsReview)
    return (
      <span className="carry-tag">
        <Pill tone="warn">{C.needsReviewTag}</Pill> <span className="small">{C.rowBlocked}</span>
      </span>
    );
  const carried = carriedDecisionOf(row);
  if (carried)
    return (
      <span
        className="carry-tag is-quiet small muted"
        title={C.carriedLineAria(formatShortId(carried.sourceRun))}
      >
        {C.carriedLine(person(carried.reviewer) || null, formatDateTime(carried.reviewedAt))}
      </span>
    );
  return null;
}

/**
 * 한 장씩 확인 화면의 이어받은 판정과 재검토 필요 설명, 영역별 확인·해제.
 * 영역 기록은 사진 판정을 바꾸지 않고, 근거가 바뀌었으면 서버가 409로 거절해 최신 상태를 다시 읽는다.
 */
export function CarryPanel({
  projectId,
  runId,
  row,
}: {
  projectId: string;
  runId: string;
  row: InspectionRow;
}) {
  const person = usePersonName();
  const navigate = useNavigate();
  const toast = useToast();
  const review = useReviewRegion(projectId, runId);
  const regions = row.regionDecisions ?? [];
  const carried = carriedDecisionOf(row);
  if (!row.needsReview && !carried && regions.length === 0) return null;
  const source = carried ? formatShortId(carried.sourceRun) : '';
  const record = (index: number, decision: 'confirm' | 'dismiss', hash: string) =>
    review.mutate(
      { rowId: row.id, index, decision, evidenceHash: hash },
      {
        onSuccess: () => toast(C.regionRecorded),
        onError: (e) => toast(e instanceof ApiError ? e.message : C.regionFailed),
      },
    );
  const stateWord = (d: 'confirm' | 'dismiss' | null) =>
    d === 'confirm' ? C.stateConfirm : d === 'dismiss' ? C.stateDismiss : C.stateNone;
  return (
    <div className="stack carry-panel">
      {row.needsReview && (
        <div role="alert">
          <WarningBox tone="warn" title={C.needsReviewTitle} body={C.needsReviewBody} />
        </div>
      )}
      {carried && (
        <div className="stack carry-quiet" role="status">
          <p className="small">
            <b>
              {C.carriedLine(person(carried.reviewer) || null, formatDateTime(carried.reviewedAt))}
            </b>
            {' · '}
            {C.carriedDecision(decisionWord(carried.decision))}
          </p>
          <p className="small muted">{C.carriedBody(source, null)}</p>
          <div>
            <LinkButton
              onClick={() => navigate(`/p/${projectId}/result/inspect/${carried.sourceRun}`)}
            >
              {C.openSource}
            </LinkButton>
          </div>
        </div>
      )}
      {regions.length > 0 && (
        <div className="stack">
          <h3>{C.regionsTitle}</h3>
          <p className="small muted">{C.regionsLead}</p>
          <ul className="stack">
            {regions.map((r, i) => (
              <li key={r.evidenceHash} className="row between">
                <span>
                  <b>{C.regionLine(i + 1)}</b> · {stateWord(r.decision)}
                  <span className="small muted">
                    {' '}
                    · {r.sourceRun ? C.fromRun(formatShortId(r.sourceRun)) : C.direct}
                  </span>
                </span>
                <span className="row">
                  <Button
                    size="sm"
                    aria-label={C.confirmAria(i + 1)}
                    disabled={review.isPending || r.decision === 'confirm'}
                    onClick={() => record(i, 'confirm', r.evidenceHash)}
                  >
                    {C.confirm}
                  </Button>
                  <Button
                    size="sm"
                    aria-label={C.dismissAria(i + 1)}
                    disabled={review.isPending || r.decision === 'dismiss'}
                    onClick={() => record(i, 'dismiss', r.evidenceHash)}
                  >
                    {C.dismiss}
                  </Button>
                </span>
              </li>
            ))}
          </ul>
          <p className="small muted">{C.regionNote}</p>
        </div>
      )}
    </div>
  );
}
