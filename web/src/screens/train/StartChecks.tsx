import { Link } from 'react-router-dom';
import type { HeldOutOutlook } from '../../api/generated';
import type { DesignationBlocker, DuplicateConflicts, LargePhotoEstimate } from '../../api/types';
import { train as M } from '../../messages';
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

/**
 * 첫 학습 전: 지금 비율로 시험 사진이 되는 불량 수와 자동 합격에 필요한 수, 모아야 할 전체 불량 수, 그 수를 채우는 비율과 그 대가.
 * 서버가 사진을 나눌 규칙으로 계산한 수만 적고 권하지 않는다 (splits.held_out_outlook).
 * 첫 학습 뒤 시험 불량이 모자라면 서버가 정한 문장을 그대로 보인다. 결과 화면의 자동 합격 조건과 같은 문장이다.
 */
export function HeldOutNote({
  outlook,
  anomaly,
  settingsPath,
}: {
  outlook: HeldOutOutlook | null | undefined;
  anomaly: boolean;
  settingsPath?: string;
}) {
  if (outlook?.notice)
    return (
      <p className="small" data-testid="held-out-note">
        {outlook.notice}
      </p>
    );
  if (!outlook?.changeable) return null;
  const { now, enough, defects, minimum, need } = outlook;
  const H = C.heldOut;
  return (
    <section className="stack-sm" aria-label={H.title} data-testid="held-out-note">
      <p>
        <b>{H.title}</b>
      </p>
      <p className="small">{H.now(now.testDefects, minimum)}</p>
      {now.testDefects < minimum && need != null && (
        <p className="small">{H.need(need, minimum, defects)}</p>
      )}
      {enough ? (
        <p className="small">
          {H.enough(enough.ratios, enough.testDefects)}{' '}
          {anomaly
            ? H.anomalyPrice(
                [now.trainPhotos, enough.trainPhotos],
                [now.validationDefects, enough.validationDefects],
              )
            : H.price(now.trainDefects, enough.trainDefects)}
        </p>
      ) : (
        now.testDefects < minimum && (
          <p className="small">
            {defects < minimum
              ? H.tooFew(defects, minimum)
              : H.noShare(defects, minimum, now.ratios[1] ?? 0)}{' '}
            {H.general}
          </p>
        )
      )}
      {settingsPath && (
        <Link className="link small" to={settingsPath} state={{ focusSplit: true }}>
          {M.firstSplit}
        </Link>
      )}
    </section>
  );
}

/** 학습할 모델에 합격선을 정할 수 없으면 서버가 정한 한 문장을 시작 단추 앞에 적는다 (pass_line.py) */
export function PassLineNote({ notice }: { notice: string | null | undefined }) {
  if (!notice) return null;
  return (
    <p className="small warn-text" data-testid="pass-line-note">
      {notice}
    </p>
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
