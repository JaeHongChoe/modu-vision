import { Link } from 'react-router-dom';
import type { DesignationBlocker, DuplicateConflicts, LargePhotoEstimate } from '../../api/types';
import { startChecks as C } from '../../messages.startChecks';

/** 같은 사진이 서로 다른 이름표로 들어 있어 학습을 시작할 수 없다. 중복 사진 화면으로 이어진다. */
export function DuplicateConflictNote({ conflicts }: { conflicts: DuplicateConflicts }) {
  const listed = conflicts.groups.slice(0, 5);
  return (
    <div className="warn" role="alert">
      <b>{C.duplicates.title}</b>
      <p>{C.duplicates.body(conflicts.count)}</p>
      <ul className="small">
        {listed.map((group) => (
          <li key={group.photos.join('\u0000')}>
            <bdi>{C.duplicates.item(group.photos, group.labels)}</bdi>
          </li>
        ))}
      </ul>
      {conflicts.count > listed.length && (
        <p className="small">{C.duplicates.more(conflicts.count - listed.length)}</p>
      )}
      <div className="acts">
        <Link className="btn sm" to={conflicts.reviewPath}>
          {C.duplicates.link}
        </Link>
      </div>
    </div>
  );
}

/**
 * 운영에 지정할 수 없는 모델이 되는 시작은 확인 상자를 눌러야 시작할 수 있다.
 * 이미 같은 사실을 말하는 사전 학습 파일 안내 안에 놓일 때는 확인 상자만 그린다 (`inline`).
 */
export function DesignationBlockerNote({
  blocker,
  confirmed,
  onConfirm,
  inline = false,
}: {
  blocker: DesignationBlocker;
  confirmed: boolean;
  onConfirm: (value: boolean) => void;
  inline?: boolean;
}) {
  const box = (
    <label className="check start-confirm">
      <input
        type="checkbox"
        checked={confirmed}
        onChange={(event) => onConfirm(event.target.checked)}
      />
      <span>
        {inline || <b>{C.blocker.title}. </b>}
        {C.blocker.confirm}
      </span>
    </label>
  );
  if (inline) return box;
  return (
    <div className="warn" role="alert">
      {box}
      <p className="small">
        {blocker.message} {blocker.howToRegister}
      </p>
    </div>
  );
}

/** 사진이 커서 조각 수가 많을 때의 학습·검사 예상 시간 */
export function LargePhotoNote({ estimate }: { estimate: LargePhotoEstimate }) {
  if (!estimate.warning) return null;
  const F = C.large.figures;
  return (
    <div className="warn" role="status">
      <b>{C.large.title}</b>
      <p>{estimate.warning}</p>
      <dl className="notice-figures">
        <div>
          <dt>{F.size}</dt>
          <dd>{F.sizeValue(estimate.medianWidth, estimate.medianHeight)}</dd>
        </div>
        <div>
          <dt>{F.tiles}</dt>
          <dd>{F.tilesValue(estimate.tilesPerPhoto)}</dd>
        </div>
        <div>
          <dt>{F.training}</dt>
          <dd>{F.range(estimate.trainingSecondsLow, estimate.trainingSecondsHigh)}</dd>
        </div>
        <div>
          <dt>{F.inspection}</dt>
          <dd>
            {F.seconds(
              estimate.inspectionSecondsPerPhotoLow,
              estimate.inspectionSecondsPerPhotoHigh,
            )}
          </dd>
        </div>
      </dl>
      <p className="small muted">{C.large.basis}</p>
    </div>
  );
}
