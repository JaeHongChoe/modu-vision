import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type {
  Dataset,
  DesignationBlocker,
  DuplicateConflicts,
  LargePhotoEstimate,
  TrainingFromNothing,
} from '../../api/types';
import type { EvaluationSample, HeldOutOutlook } from '../../api/generated';
import { useCanAdminister, usePhotoEvaluationSample } from '../../api';
import { modelName } from '../../domain/modelNames';
import { train as M } from '../../messages';
import { startChecks as C } from '../../messages.startChecks';
import { rounds as R } from '../../messages.rounds';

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

/** 운영에 지정할 수 없는 모델이 되는 시작의 확인란. 이것을 눌러야 시작할 수 있으므로 시작 단추와 함께 보이는 곳에 둔다. */
export function StartConfirmation({
  confirmed,
  onConfirm,
  titled = false,
}: {
  confirmed: boolean;
  onConfirm: (value: boolean) => void;
  titled?: boolean;
}) {
  return (
    <div className="start-confirm">
      <label className="check">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(event) => onConfirm(event.target.checked)}
        />
        <span>
          {titled && <b>{C.blocker.title}. </b>}
          {C.blocker.confirm}
        </span>
      </label>
      {!titled && (
        <a
          className="link small"
          href="#designation-reason"
          onClick={(event) => {
            event.preventDefault();
            const reason = document.getElementById('designation-reason');
            reason?.focus({ preventScroll: true });
            reason?.scrollIntoView({ block: 'center' });
          }}
        >
          {C.blocker.reason}
        </a>
      )}
    </div>
  );
}

/** 운영에 지정할 수 없는 모델이 되는 까닭과 할 일. 확인란을 다른 곳에 두는 화면에서는 `children` 없이 제목만 적는다. */
export function DesignationBlockerNote({
  blocker,
  children,
}: {
  blocker: DesignationBlocker;
  children?: ReactNode;
}) {
  return (
    <div className="warn" role="alert">
      {children ?? <b>{C.blocker.title}</b>}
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
        <p className="small">
          {now.ratios[2] === 0 && !anomaly
            ? H.needAtDefault(need, minimum, defects)
            : H.need(need, minimum, defects)}
        </p>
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

/**
 * 사전 학습 파일 없이 처음부터 시작하는 분류 학습: 없는 파일과 결과의 한계, 할 일, 학습 강도를 고르지 않는 까닭.
 * 시작 단추 바로 위에 놓인다.
 */
export function ScratchNote({ facts, labels }: { facts: TrainingFromNothing; labels: number }) {
  return (
    <div className="warn" role="status" data-testid="scratch-note">
      <b>{R.scratch.title}</b>
      <p>
        {scratchCause(facts)} <ScratchResult facts={facts} labels={labels} />
      </p>
      <p className="small">{R.scratch.strength(facts.rounds)}</p>
    </div>
  );
}

/** 처음부터 시작하는 까닭: 어느 모델의 무엇이 없는가 */
export const scratchCause = (facts: Pick<TrainingFromNothing, 'reason' | 'model'>) =>
  R.scratch.cause[facts.reason](modelName(facts.model).primary);

/** 그렇게 만든 모델의 한계와 할 일 */
function ScratchResult({ facts, labels }: { facts: TrainingFromNothing; labels: number }) {
  const admin = useCanAdminister();
  const S = R.scratch;
  // 파일 설치가 자동 합격까지 열 수 있는 것은 이름표 2개의 빠른 분류뿐이다.
  const result =
    labels > 2
      ? S.resultAnyway.labels
      : facts.model === 'frozen_resnet18'
        ? S.result
        : S.resultAnyway.model;
  return (
    <>
      {result} {S.ask[facts.reason][admin ? 'admin' : 'member']}
    </>
  );
}

/** 후보 시험: 까닭은 후보마다 적고(`scratchCause`), 한계와 할 일은 후보 아래에 한 번 적는다. */
export function ScratchCandidatesNote({
  facts,
  labels,
}: {
  facts: TrainingFromNothing;
  labels: number;
}) {
  return (
    <div className="warn" role="status" data-testid="scratch-candidates">
      <b>{R.scratch.candidates}</b>
      <p>
        <ScratchResult facts={facts} labels={labels} />
      </p>
    </div>
  );
}

/** 고급 학습: 사전 학습 없이 시작하면서 직접 넣은 회차가 짧다. 값은 그대로 두고 시작하기 전에 알리기만 한다. */
export function ShortScratchNote({ epochs, needed }: { epochs: number; needed: number }) {
  return (
    <div className="warn" role="status" data-testid="short-scratch">
      <b>{R.scratch.shortTitle}</b>
      <p>{R.scratch.short(epochs, needed)}</p>
    </div>
  );
}

export function PhotoEvaluationNote({
  projectId,
  dataset,
  brief,
}: {
  projectId: string;
  dataset: Dataset;
  brief?: boolean;
}) {
  const sample = usePhotoEvaluationSample(projectId, dataset);
  return <EvaluationNote sample={sample} brief={brief} counting={sample === undefined} />;
}

export function EvaluationNote({
  sample,
  counting,
  brief,
}: {
  counting?: boolean;
  sample?: EvaluationSample | null;
  brief?: boolean;
}) {
  if (counting)
    return (
      <p className="small muted" role="status">
        {C.counting}
      </p>
    );
  if (!sample) return null;
  const missing = sample.defects < sample.minimum || sample.good < sample.minimum;
  return (
    <p className={missing ? 'small warn-text' : 'small muted'}>{C.evaluation(sample, brief)}</p>
  );
}
