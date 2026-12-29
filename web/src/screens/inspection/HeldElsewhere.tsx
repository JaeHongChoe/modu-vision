import { Link } from 'react-router-dom';
import type { InspectionRow } from '../../api';
import { operatePath } from '../operation/paths';
import { heldPass as M } from '../../messages.review';

/** 이 사진의 합격을 막고 있는, 같은 사진에 대한 다른 곳의 불합격 또는 이견. 볼 수 없는 사람에게는 서버가 보내지 않는다. */
export function RejectElsewhere({ projectId, row }: { projectId: string; row: InspectionRow }) {
  const there = row.rejectElsewhere;
  if (!there) return null;
  const line = there.lineDecisionId;
  if (!line && !there.run) return null;
  const path = `inspect/${line ? `line/${encodeURIComponent(line)}` : encodeURIComponent(there.run!)}`;
  const name = there.photoName ?? (there.photoId ? M.photoNumber(there.photoId) : M.noName);
  return (
    <span className="note-line">
      {there.disputed ? M.disputed : M.rejected}
      {': '}
      <Link
        className="link"
        to={operatePath(projectId, path)}
        {...(line ? {} : { state: { review: true, photoId: String(there.photoId) } })}
      >
        {line ? M.line : M.inspection(there.runDisplayName ?? there.run!)} · {name}
      </Link>
    </span>
  );
}

/** 확인할 일 목록에 있는 보류의 까닭. 그 밖의 까닭은 한 시기의 합격을 한꺼번에 끝내므로 목록에 넣지 않는다. */
const LISTED = new Set([
  'conflicting_decisions',
  'deleted_inspection_reject',
  'drift_hold',
  'drift_no_reference',
  'drift_calculation_failed',
  'drift_collecting',
  'stop_unconfirmed',
  'pass_basis_unknown',
  'unlinked_reject',
  'second_check_pending',
]);

/** 모델의 합격이 재검이 되었으나 어느 목록에도 없는 사진: 누가 무엇을 하면 되는지 그 사진의 화면이 말한다. */
export const actsHere = (row: InspectionRow) =>
  !row.decision && !!row.recordedVerdict && !!row.handoutStop && !LISTED.has(row.handoutStop.code);
