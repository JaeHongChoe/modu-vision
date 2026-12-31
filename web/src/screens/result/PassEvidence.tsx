import { usePersonName } from '../TeamSession';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ApiError, useAnomalyChange, type Project } from '../../api';
import type { CutoffRemedy, FieldCounts, PassEvidence } from '../../api/passEvidence';
import type { SuspensionReason } from '../../api/anomaly';
import { useRelease } from '../../api/release';
import { Button } from '../../components/Button';
import { PassNote } from '../../components/ReleaseNote';
import { TypedConfirmDialog } from '../../components/Dialogs';
import { ProgressBar } from '../../components/ProgressBar';
import { useRoutingForecast } from '../../api/routingForecast';
import { ForecastStatus, RoutingForecastBlock } from './RoutingForecast';
import { PassProgressDetails, PassProgressLine } from './PassProgress';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import {
  captureEmpty,
  closedAgain,
  evidenceFigures,
  fieldFigures,
  evidenceState,
  folderPassHeld,
  isModelStop,
  headlineCapture,
  percentText,
  type EvidenceState,
} from '../../domain/passEvidence';
import { release } from '../../messages.release';
import {
  evidence as M,
  evidenceTime,
  heldSaid,
  offered,
  offeredAdvice,
} from '../../messages.evidence';
import { overview } from '../../messages.operation';
import { holdAction, neverOpens, storedFirst } from '../../domain/nextStep';
import { formatDateTime } from '../../domain/format';
import { useFieldNotice } from '../../api/homeHooks';

export const TONE: Record<EvidenceState, 'ok' | 'warn'> = {
  open: 'ok',
  held: 'warn',
  released: 'warn',
  goodOnly: 'warn',
  unverified: 'warn',
};

/** 늘 있는 보류 사유: 근거가 모자라거나 합격 기준이 없다. 까닭은 근거 보기 안에 있다. */
const ORDINARY = new Set([
  'miss_bound_exceeded',
  'no_independent_defect_check',
  'stored_evaluation_required',
  'independent_defect_missed',
  'calibration_defect_missed',
  'insufficient_localization',
  'scratch_initialization',
  'trained_from_nothing',
  'model_without_pass_cutoff',
  'more_than_two_labels',
  'no_training_pass_cutoff',
]);

/** 자동 합격 블록의 단추: 여는 곳, 이름, 누른 뒤의 일 */
const ACTION = {
  miss: { path: 'operate/records', label: M.correctMiss, after: M.correctMiss },
  role: { path: 'data', label: M.checkRole, after: M.checkRoleAfter },
  retrain: { path: 'train', label: M.retrain, after: M.retrainAfter },
  photos: { path: 'data', label: M.addDefects, after: M.addDefectsAfter },
  inspections: {
    path: 'operate/inspect',
    label: M.checkInspections,
    after: M.checkInspectionsAfter,
  },
} as const;

/** 결과 화면에서 근거 블록이 있는 곳. 일하는 화면의 "근거 보기"가 이곳을 열고 접힘을 펼친다. */
export const EVIDENCE_ANCHOR = 'pass-evidence';
export const evidencePath = (projectId: string) => `/p/${projectId}/result#${EVIDENCE_ANCHOR}`;

/** 폴더 검사에서 합격 후보를 사람이 확인하는가 */
export function isHeld(
  project: Pick<Project, 'passEvidence' | 'activeModelId' | 'passState'> | undefined | null,
): boolean {
  return (
    project?.passState === 'held' || folderPassHeld(project?.passEvidence, project?.activeModelId)
  );
}

/** 자동 합격 블록의 첫 문장 (작업자의 말). 운영 현황의 상태 줄도 같은 문장을 쓴다. */
export function evidenceSummary(
  e: PassEvidence,
  person: (u: string) => string,
  trial = false,
  /** 학습할 수 있는 사람인가. 아니면 담당자가 할 일로 말한다 (V7) */
  trains = true,
): string {
  const state = evidenceState(e);
  const f = evidenceFigures(e);
  if (e.field?.deletedReview && e.reason === 'overdue_audit') return M.field.deletedOverdue;
  if (e.reason === 'automatic_pass_not_offered') return M.summary.held[e.reason]!;
  if (e.reason && isModelStop(e.reason)) return heldSaid(e.reason, trains) ?? M.summary.held.other!;
  const again = closedAgain(e);
  const summary = again
    ? again.kind === 'closed'
      ? M.summary.closedByEvidence
      : M.summary.closedAgain
    : state === 'open'
      ? f.checked
        ? M.summary.open(f.checked.defects)
        : M.summary.openNoCount
      : state === 'unverified'
        ? M.summary.unverified
        : state === 'goodOnly'
          ? M.summary.goodOnly(
              e.targetReviewShare !== null ? percentText(e.targetReviewShare) : null,
            )
          : state === 'released' && e.override
            ? [
                M.summary.released(person(e.override.actor), evidenceTime(e.override.at), trial),
                e.override.writtenReason,
              ]
                .filter(Boolean)
                .join(' · ')
            : (heldSaid(e.reason ?? '', trains) ?? M.summary.held.other!);
  if (
    !e.passCriterion ||
    e.reason === 'normal_label_changed' ||
    e.reason === 'label_added_after_training' ||
    e.reason?.startsWith('inspection_region_')
  )
    return summary;
  return [
    summary,
    // '기준 미충족 · 합격 후보 재검'은 보류 문장이 이미 말하므로 덧붙이지 않는다
    e.passCriterion.rule === 'held'
      ? null
      : state === 'held' && e.passCriterion.rule === 'manager_exception'
        ? overview.passCriterion.storedException
        : overview.passCriterion[e.passCriterion.rule],
    e.passCriterion.reason === e.override?.writtenReason ? null : e.passCriterion.reason,
  ]
    .filter(Boolean)
    .join(' · ');
}

/**
 * 결과 확인의 자동 합격: 상태 낱말 하나, 작업자의 말로 한 문장, 보류 중이면 진행 한 줄과 주 단추 하나.
 * 상한·95%·목표·순위 표는 접힌 "근거 보기" 안에만 둔다. 목표 변경과 먼저 허용은 프로젝트 설정(담당자)에만 있다.
 */
export function PassEvidencePanel({
  project,
  evidence: e,
  details,
  designationBlocked,
}: {
  designationBlocked?: string;
  project: Project;
  evidence: PassEvidence;
  details?: ReactNode;
}) {
  const person = usePersonName();
  const titleId = useId();
  const location = useLocation();
  const { automaticPass } = useRelease();
  // 자동 합격을 열지 않는 버전에서는 이전 버전이 남긴 허용 기록이 있어도 보류다.
  const state = automaticPass ? evidenceState(e) : 'held';
  const f = evidenceFigures(e);
  const manager = !!project.access?.actions.includes('manage');
  const forecast = useRoutingForecast(project.id, e.modelId);
  const canOperate = project.access?.actions.includes('operate') ?? true;
  const canAdd = project.access?.actions.includes('label') ?? true;
  const fromAnchor = location.hash === `#${EVIDENCE_ANCHOR}`;
  const [open, setOpen] = useState(fromAnchor);
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!fromAnchor) return;
    setOpen(true);
    box.current?.scrollIntoView({ block: 'start' });
  }, [fromAnchor]);

  const noLine = !!forecast.data?.modelUse?.noPassLine || neverOpens(e.reason);
  // 늘 있는 보류는 표시만 둔다. 중지, 허용, 기준이 바뀐 경우는 펼치지 않아도 문장이 보인다.
  const plain =
    state === 'held' && !e.field?.deletedReview && !closedAgain(e) && ORDINARY.has(e.reason ?? '');
  const full = open || !plain || !automaticPass;
  const trialRelease = state === 'released' && !project.activeModelId;
  const summary = evidenceSummary(e, person, trialRelease, canOperate);
  // 주 단추는 보류 원인을 따른다: 처음부터 학습·약한 위치는 다시 학습, 사진이 원인일 때만 불량 사진 추가.
  // 현장 근거 계약이 없는 이전 서버의 양품만 모델(goodOnly)은 불량 사진을 넣는 것이 다음 일이다.
  const orientationHold =
    forecast.data?.evaluationOrientation || forecast.data?.trainingOrientation;
  const stored =
    state === 'held' && !designationBlocked && !orientationHold
      ? storedFirst(e, forecast.data)
      : null;
  // 양품만으로 시작해 불량 사진이 없는 경우에는 검사 결과에서 실제 불량을 먼저 찾는다.
  const collectFirst = e.onlyGood && !forecast.data?.labelledDefects;
  const act = !automaticPass
    ? offered(automaticPass, e.reason)
      ? holdAction(e.reason, e.passLine)
      : 'none'
    : state === 'goodOnly' || (stored && !collectFirst)
      ? 'photos'
      : state === 'held'
        ? holdAction(e.reason, e.passLine)
        : 'none';
  const pending =
    act === 'inspections' &&
    e.reason === 'miss_bound_exceeded' &&
    (forecast.isFetching || forecast.isError || !!designationBlocked);
  const unavailable = e.field?.deletedReview;
  const action =
    !pending && act !== 'none' && canOperate && canAdd && !(unavailable && act === 'inspections')
      ? act
      : null;
  const prepare = action === 'inspections' && !project.activeModelId;
  // 합격선을 정할 수 있는 모델은 학습 설정에서 고른다: 학습 화면의 자동 비교는 다시 다른 종류를 고를 수 있다.
  const lineRetrain = action === 'retrain' ? e.passLine : undefined;

  return (
    <section
      ref={box}
      id={EVIDENCE_ANCHOR}
      className={`card pad pass-evidence state-${state}`}
      aria-labelledby={titleId}
    >
      <div className="evidence-head">
        <h2 id={titleId} className="h3">
          {M.title}
        </h2>
        <Pill tone={TONE[state]}>{M.state[state]}</Pill>
        {full && summary && <p className="evidence-lead">{summary}</p>}
        <button
          type="button"
          className="link evidence-toggle"
          aria-expanded={open}
          aria-controls={`${titleId}-details`}
          onClick={() => setOpen(!open)}
        >
          {M.details}
        </button>
      </div>

      <PassNote said={summary} />
      {automaticPass &&
        full &&
        state === 'held' &&
        e.passLine &&
        !summary.includes(e.passLine.advice) && <p className="small">{e.passLine.advice}</p>}
      {unavailable && <p className="small evidence-closed">{M.field.deletedReview}</p>}
      {automaticPass && open && canOperate && stored && (
        <p className="small">{collectFirst ? M.goodOnlyFirst : M.storedFirst(stored)}</p>
      )}
      {automaticPass &&
        open &&
        !noLine &&
        !unavailable &&
        canOperate &&
        !stored &&
        !pending &&
        act !== 'miss' &&
        !orientationHold &&
        forecast.data?.modelUse?.code !== 'not_usable' &&
        f.progress &&
        state === 'held' && (
          <div className="evidence-progress">
            <span className="small">
              {M.progress(
                f.progress.goal - f.progress.have,
                forecast.isError ? undefined : forecast.data?.stored?.minimum,
              )}
            </span>
            <ProgressBar
              value={f.progress.have / f.progress.goal}
              label={M.progressLabel(f.progress.have, f.progress.goal)}
            />
            <span className="small muted num" aria-hidden="true">
              {M.progressCount(f.progress.have, f.progress.goal)}
            </span>
          </div>
        )}

      {automaticPass && open && !orientationHold && <PassProgressLine forecast={forecast.data} />}
      {automaticPass && open && !orientationHold && (
        <PassProgressDetails forecast={forecast.data} />
      )}

      {canOperate &&
        e.reason !== 'normal_label_changed' &&
        (open ? (
          <RoutingForecastBlock
            projectId={project.id}
            modelId={e.modelId}
            variant="full"
            afterDesignation={trialRelease}
            designationBlocked={designationBlocked}
          />
        ) : (
          // 접힌 칸에서는 이미 읽은 답의 실패만 말한다. 여기서 새로 읽는 칸을 열면 실패할 때마다 다시 요청한다.
          forecast.isError && (
            <p className="small muted routing-forecast">
              <ForecastStatus query={forecast} />
            </p>
          )
        ))}

      {full && action && (
        <div className="evidence-acts">
          {prepare ? (
            <>
              <a className="btn sm" href="#operating-preparation">
                {M.prepareInspections}
              </a>
              <span className="small">{M.trialExcluded}</span>
            </>
          ) : (
            <Link
              className="btn sm"
              to={`/p/${project.id}/${lineRetrain ? 'train/advanced/settings' : ACTION[action].path}`}
              title={
                e.reason === 'label_added_after_training'
                  ? (offeredAdvice(automaticPass, e.reason) ?? undefined)
                  : (lineRetrain?.advice ?? ACTION[action].after)
              }
            >
              {ACTION[action].label}
            </Link>
          )}
          {action === 'miss' && (
            <Link className="btn sm" to={`/p/${project.id}/operate/model`}>
              {M.newModel}
            </Link>
          )}
        </div>
      )}

      {open && (
        <div className="evidence-details" id={`${titleId}-details`}>
          {details}
          <EvidenceDetails
            project={project}
            evidence={e}
            state={state}
            manager={manager}
            noLine={noLine}
            designationBlocked={designationBlocked}
          />
        </div>
      )}
    </section>
  );
}

/** 현장 확인의 수가 앞선 사진 한 장에서 멈췄을 때: 어느 사진인지, 판정하면 이어서 센다는 것, 그 사진으로 가는 길. */
export function CountStopped({
  projectId,
  waiting,
}: {
  projectId: string;
  waiting: NonNullable<FieldCounts['waitingForReview']>;
}) {
  if (waiting.secondCheck) return <>{M.field.earlierSecond}</>;
  return (
    <>
      {M.field.stopped(waiting.returnedFor, waiting.heldCaught)}{' '}
      <Link
        className="link"
        to={
          waiting.runId
            ? `/p/${projectId}/operate/inspect/${encodeURIComponent(waiting.runId)}`
            : `/p/${projectId}/operate/records`
        }
        state={waiting.runId ? { review: true, photoId: waiting.rowId } : undefined}
      >
        {waiting.runId ? M.field.openWaiting : M.field.openWaitingLine}
      </Link>
    </>
  );
}

/** 재지정 조건은 새 부품만 따로 계산한다. 기존 중지를 해제할 수량으로 안내하지 않는다. */
export function ReentryDetails({ evidence }: { evidence: PassEvidence }) {
  const { automaticPass } = useRelease();
  const f = evidence.reentry;
  if (!f) return null;
  const held = evidence.reason === 'redesignation_confirmation_required';
  return (
    <div className="small">
      <h3 className="h4">{M.reentry.title}</h3>
      <p>
        {M.reentry.counts(f.confirmedGood, f.caught, f.missed)}
        {f.missRateUpper95 !== null && (
          <>
            {' '}
            ·{' '}
            {M.reentry.upper(
              percentText(f.missRateUpper95, 'up'),
              percentText(evidence.missRateTarget),
            )}
          </>
        )}
      </p>
      <p className="muted">{M.reentry.since(evidenceTime(f.since))}</p>
      {f.confirmedGood === 0 && f.caught + f.missed > 0 && (
        <p>
          {evidence.field?.approximateUnits && <>{M.reentry.approximate} </>}
          {M.reentry.mixed}
        </p>
      )}
      {!automaticPass ? null : f.missed > 0 ? (
        <p>{M.reentry.missed}</p>
      ) : (
        held && (
          <p>
            {!!f.additionalZeroMissDefectsNeeded &&
              M.reentry.needed(f.additionalZeroMissDefectsNeeded)}{' '}
            {f.confirmedGood === 0 && M.reentry.missingGood}
          </p>
        )
      )}
    </div>
  );
}

/** 재지정 보류는 새 부품만 따로 집계하므로 전체 기간의 잔여량과 중복 표시하지 않는다. */
export function totalNeed(e: PassEvidence, needed: number | null) {
  if (e.reason === 'redesignation_confirmation_required' && e.reentry) return null;
  if (needed === null) return M.fact.neededUnknown;
  return needed === 0 && !e.reason ? M.fact.neededMet : M.fact.neededValue(needed);
}

/** 접힘 안: 이유, 숫자는 문장으로, 각주, 순위, 설정으로 가는 길 */
export function EvidenceDetails({
  project,
  evidence: e,
  state,
  manager,
  noLine,
  designationBlocked,
}: {
  designationBlocked?: string;
  project: Project;
  evidence: PassEvidence;
  state: EvidenceState;
  manager: boolean;
  /** 합격 기준이 없는 모델: 놓칠 수 있는 비율은 위 카드의 한 값만 쓴다 */
  noLine: boolean;
}) {
  const { automaticPass } = useRelease();
  const f = evidenceFigures(e);
  const ff = fieldFigures(e);
  const unavailable = e.field?.deletedReview;
  const needed = automaticPass && !unavailable && totalNeed(e, f.needed);
  const waiting = e.field?.waitingForReview;
  const again = closedAgain(e);
  const changed = e.reason === 'normal_label_changed';
  return (
    <>
      {changed ? (
        <p>{M.changedRole}</p>
      ) : unavailable && e.reason === 'overdue_audit' ? null : again || isModelStop(e.reason) ? (
        <ClosedAgain
          projectId={project.id}
          closed={again}
          stopReason={isModelStop(e.reason) ? e.reason : null}
          lastChange={e.field?.lastChange ?? null}
        />
      ) : (
        e.reason &&
        offered(automaticPass, e.reason) &&
        !(designationBlocked && e.reason === 'scratch_initialization') &&
        state !== 'open' &&
        state !== 'unverified' && <p>{offeredAdvice(automaticPass, e.reason, e.remedy)}</p>
      )}
      <ReentryDetails evidence={e} />
      {ff && (
        <>
          <dl className="evidence-facts">
            {ff.validation && (
              <div>
                <dt>{M.field.validation}</dt>
                <dd>{M.field.validationValue(ff.validation.defects, ff.validation.misses)}</dd>
              </div>
            )}
            <div>
              <dt>{e.reentry ? M.reentry.all : M.field.field}</dt>
              <dd>
                {waiting && !ff.field.defects
                  ? unavailable
                    ? M.field.deletedCount
                    : M.reentry.waiting
                  : M.field.fieldValue(ff.field.defects, ff.field.caught, ff.field.missed)}
              </dd>
            </div>
            {automaticPass && e.units && (
              <div>
                <dt>{M.field.units}</dt>
                <dd>{M.field.unitsValue(e.units.registered, e.units.opened)}</dd>
              </div>
            )}
            {(ff.audit ||
              (automaticPass && (state === 'open' || state === 'unverified' || again))) && (
              <div>
                <dt>{M.field.audit}</dt>
                <dd>
                  {ff.audit
                    ? M.field.auditValue(
                        ff.audit.bundles,
                        ff.audit.caught,
                        ff.audit.missed,
                        ff.audit.good,
                        ff.audit.pending,
                      )
                    : M.field.auditNone}
                </dd>
              </div>
            )}
          </dl>
          <ul className="small muted evidence-notes">
            {ff.validation && <li>{M.field.validationNote}</li>}
            {ff.field.good > 0 && <li>{M.field.good(ff.field.good)}</li>}
            {ff.unsampled > 0 && <li>{M.field.unsampled(ff.unsampled)}</li>}
            {state === 'held' && !unavailable && !waiting && <li>{M.field.order}</li>}
            {ff.approximate && <li>{M.field.approximate}</li>}
            {e.field?.secondChecksPending && (
              <li>
                {M.field.secondPending(e.field.secondChecksPending)}{' '}
                {!unavailable && (
                  <Link className="link" to={`/p/${project.id}/operate`}>
                    {M.field.openChecks}
                  </Link>
                )}
              </li>
            )}
            {!unavailable && waiting && (
              <li>
                <CountStopped projectId={project.id} waiting={waiting} />
              </li>
            )}
          </ul>
        </>
      )}
      {!changed && state !== 'goodOnly' && (
        <dl className="evidence-facts">
          <div>
            <dt>{ff ? M.fact.checkedAll : M.fact.checked}</dt>
            <dd>
              {f.checked
                ? M.fact.checkedValue(f.checked.defects, f.checked.caught, f.checked.missed)
                : e.defects === 0
                  ? M.fact.checkedNone
                  : M.release.unmeasured}
            </dd>
          </div>
          {!noLine && (
            <div>
              <dt>{e.reentry ? M.reentry.allBound : M.fact.bound}</dt>
              <dd>
                {f.bound
                  ? f.bound.within
                    ? M.fact.boundMet(f.bound.upper, f.bound.target)
                    : M.fact.boundValue(f.bound.upper, f.bound.target)
                  : M.fact.boundNone}
              </dd>
            </div>
          )}
          {!noLine && needed && (
            <div>
              <dt>{M.fact.needed}</dt>
              <dd>{needed}</dd>
            </div>
          )}
        </dl>
      )}
      {!changed && state !== 'goodOnly' && (
        <p className="small muted">
          {M.countedByPart}
          {!noLine && ` ${M.boundNote}`}
        </p>
      )}
      {!changed && state === 'held' && <ReviewRanking evidence={e} />}
      <p className="small">
        {manager ? (
          <Link
            className="link"
            to={`/p/${project.id}/settings#pass-targets`}
            state={{ from: `/p/${project.id}/result` }}
          >
            {M.actions.target}
          </Link>
        ) : (
          <span className="muted">{M.actions.managerOnly}</span>
        )}
      </p>
    </>
  );
}

/** 다시 닫힌 이유: 쉬운 말 한 문장, 날짜, 그 사진으로 가는 길 (홈 요약의 마지막 현장 알림) */
function ClosedAgain({
  projectId,
  closed,
  stopReason,
  lastChange,
}: {
  projectId: string;
  closed: ReturnType<typeof closedAgain>;
  stopReason: string | null;
  lastChange: string | null;
}) {
  const notice = useFieldNotice(projectId);
  const when = formatDateTime(notice?.time ?? (stopReason ? null : lastChange));
  const text = stopReason
    ? M.reason[stopReason]
    : !closed || closed.kind === 'closed'
      ? M.closed.evidence
      : closed.audit
        ? M.closed.auditMiss(closed.misses)
        : M.closed.fieldMiss(closed.misses);
  return (
    <p className="evidence-closed">
      <span>{text}</span>
      {when && <span className="muted"> {M.closed.at(when)}</span>}
      {notice?.photo && (
        <>
          {' '}
          <Link
            className="link"
            to={`/p/${projectId}/operate/inspect/${notice.photo.runId}`}
            state={{ review: true, photoId: notice.photo.photoId }}
          >
            {M.closed.photo}
          </Link>
        </>
      )}
      {notice?.linePhotoUrl && (
        <>
          {' '}
          <a className="link" href={notice.linePhotoUrl} target="_blank" rel="noreferrer">
            {M.closed.photo}
          </a>
        </>
      )}
    </p>
  );
}

/** 검증에서 잰 재검 목록 순위: 대표 한 문장, 구간 표는 한 번 더 접는다. */
function ReviewRanking({ evidence: e }: { evidence: PassEvidence }) {
  const rows = e.reviewRanking;
  if (rows.length === 0) return null;
  if (captureEmpty(rows)) return <p className="small muted">{M.ranking.empty}</p>;
  const lead = headlineCapture(rows);
  return (
    <div className="evidence-ranking">
      <h3 className="h4">{M.ranking.title}</h3>
      {lead && (
        <p>
          {M.ranking.lead(
            percentText(lead.fraction),
            lead.reviewed,
            lead.defectsFound,
            lead.totalDefects,
          )}
        </p>
      )}
      <details className="adv">
        <summary>{M.ranking.table}</summary>
        <div className="body table-scroll">
          <table className="data-table evidence-table">
            <caption className="small muted">{M.ranking.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{M.ranking.colTop}</th>
                <th scope="col" className="num">
                  {M.ranking.colReviewed}
                </th>
                <th scope="col" className="num">
                  {M.ranking.colFound}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.fraction}>
                  <th scope="row">{M.ranking.top(percentText(r.fraction))}</th>
                  <td className="num">{M.ranking.reviewed(r.reviewed, r.total)}</td>
                  <td className="num">{M.ranking.found(r.defectsFound, r.totalDefects)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

/**
 * 일하는 화면(검사 결과·한 장씩 확인·오늘)의 한 줄. 보류 중일 때만 보이고, 근거는 결과 화면으로 연결한다.
 * 설명을 되풀이하지 않는다.
 */
export function HeldNote({
  project,
  held = isHeld(project),
  count = null,
  className,
}: {
  project: Pick<Project, 'id'> & Partial<Project>;
  /** 보류였는가. 검사 결과는 검사 당시의 값(automaticPassHeld)을 넘긴다. 없으면 지금 프로젝트의 근거로 정한다. */
  held?: boolean;
  /** 보류 때문에 재검으로 간 사진 수 (검사 요약의 heldGoodReviewCount) */
  count?: number | null;
  className?: string;
}) {
  const { automaticPass } = useRelease();
  if (!held) return null;
  return (
    <p className={['held-note', className].filter(Boolean).join(' ')}>
      <Pill tone="warn">{M.state.held}</Pill>
      <span>{automaticPass ? M.held.line : release.automaticPass}</span>
      {count !== null && count > 0 && <span>{M.held.count(count)}</span>}
      <Link className="link" to={evidencePath(project.id)}>
        {M.held.link}
      </Link>
    </p>
  );
}

/** 서버가 받지 않는 사유는 설정 화면에서도 원인과 다음 행동을 함께 설명한다. */
export function refusalReason(
  reason: string,
  remedy?: CutoffRemedy,
  passLine?: PassEvidence['passLine'],
): string {
  // 자동 합격을 여는 버전의 설정에서만 부른다.
  if (neverOpens(reason)) return `${M.summary.held[reason]} ${offeredAdvice(true, reason, remedy)}`;
  const refusal = M.actions.releaseRefused;
  if (passLine) return `${passLine.advice} ${refusal.other}`;
  if (Object.hasOwn(refusal, reason)) return refusal[reason as keyof typeof refusal];
  const why = Object.hasOwn(M.reason, reason) ? M.reason[reason] : null;
  if (why && isModelStop(reason)) return why;
  return [why, refusal.other].filter(Boolean).join(' ');
}

/**
 * 프로젝트 설정의 먼저 허용 (담당자): 현재 선택한 모델이 "근거가 적어 보류"일 때만. 그때의 근거 표를 다시 보이고
 * 문구를 그대로 입력해야 한다. 담당자가 허용한 상태면 해제 단추가 있다.
 */
export function AutoPassRelease({ project }: { project: Project }) {
  const { automaticPass } = useRelease();
  const person = usePersonName();
  const e = project.passEvidence;
  const change = useAnomalyChange(project.id);
  const toast = useToast();
  const [opened, setOpened] = useState<string | null>(null);
  const [writtenReason, setWrittenReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  if (!automaticPass || !e || project.access?.canDesignate === false) return null;
  const state = evidenceState(e);
  if (state !== 'held' && state !== 'released') return null;
  const f = evidenceFigures(e);
  // 서버는 현재 선택한 모델의 "근거가 적어 보류" 상태에만 먼저 허용을 받는다.
  const selected = (project.activeModelId ?? project.latestModelId ?? e.modelId) === e.modelId;
  const trial = !project.activeModelId;
  // 서버가 받는 사유는 작업마다 다르다 (routes.py의 자동 합격 승인): 분류는 근거 부족만, 검출·분할은
  // 허용하지 않고, 이상 영역은 근거 부족과 사전 학습 없이 학습한 모델을 받는다. 받지 않는 사유에는 단추 대신 이유를 말한다.
  const accepted = releaseReasons();
  const reasonOk = e.reason !== null && accepted.includes(e.reason);
  const releasable =
    state === 'held' && reasonOk && e.modelId !== null && e.threshold !== null && selected;
  const notReleasable =
    state === 'held' && !reasonOk && e.reason !== null
      ? project.task === 'anomaly'
        ? M.actions.noException
        : refusalReason(e.reason, e.remedy, e.passLine)
      : null;
  const revision =
    e.releaseRevision ??
    JSON.stringify([
      e.modelId,
      e.threshold,
      e.reason,
      e.missRateTarget,
      e.regionRevision,
      e.defects,
      e.misses,
    ]);
  const changed = opened !== null && revision !== opened;
  const save = (enabled: boolean) => {
    if (
      !e.modelId ||
      e.threshold === null ||
      !e.reason ||
      (enabled && (!releasable || opened !== revision))
    )
      return;
    if (enabled && !writtenReason.trim()) {
      setError('자동 합격 예외 허용 사유를 입력하십시오.');
      return;
    }
    setError(null);
    change.mutate(
      {
        modelId: e.modelId,
        override: {
          enabled,
          reason: e.reason as SuspensionReason,
          threshold: e.threshold,
          writtenReason: enabled ? writtenReason.trim() : undefined,
          releaseRevision: e.releaseRevision,
          expectedRegionRevision: e.regionRevision,
        },
      },
      {
        onSuccess: () => {
          setOpened(null);
          setWrittenReason('');
          toast(
            !enabled ? M.actions.revoked : trial ? M.actions.trialReleased : M.actions.released,
          );
        },
        onError: (err) => {
          if (err instanceof ApiError && err.code === 'limitation_changed') {
            setOpened(null);
            setWrittenReason('');
            toast(M.release.stale);
            return;
          }
          const text = err instanceof ApiError ? err.message : M.actions.failed;
          if (enabled) setError(text);
          else toast(text);
        },
      },
    );
  };
  return (
    <div className="stack release-box">
      {state === 'released' && e.override ? (
        <p className="small">
          {
            overview.passCriterion[
              e.passCriterion?.rule ??
                (e.override.writtenReason ? 'manager_exception' : 'legacy_allowance')
            ]
          }
          {' · '}
          {M.summary.released(person(e.override.actor), evidenceTime(e.override.at), trial)}
          {e.override.writtenReason && ` · ${e.override.writtenReason}`}
        </p>
      ) : (
        <p className="small muted">
          {releasable
            ? trial
              ? M.actions.trialReleaseLead
              : M.actions.releaseLead
            : notReleasable
              ? notReleasable
              : !selected
                ? M.actions.releaseNotLatest
                : null}
        </p>
      )}
      <div className="row">
        {releasable && (
          <Button
            size="sm"
            ref={trigger}
            disabled={change.isPending}
            onClick={() => {
              setWrittenReason('');
              setError(null);
              setOpened(revision);
            }}
          >
            {M.actions.release}
          </Button>
        )}
        {state === 'released' && (
          <Button size="sm" disabled={change.isPending} onClick={() => save(false)}>
            {M.actions.revoke}
          </Button>
        )}
      </div>
      <TypedConfirmDialog
        open={opened !== null && releasable}
        onOpenChange={(next) => {
          setOpened(next ? revision : null);
          if (!next) {
            setError(null);
            requestAnimationFrame(() => trigger.current?.focus());
          }
        }}
        title={M.release.title}
        word={M.release.confirmWord}
        typeLabel={M.release.typeLabel(M.release.confirmWord)}
        mismatch={M.release.mismatch}
        keepLabel={M.release.keep}
        confirmLabel={M.release.confirm}
        busy={change.isPending || changed}
        error={changed ? M.release.stale : error}
        onConfirm={() => save(true)}
      >
        <p>{trial ? M.release.trialLead : M.release.lead}</p>
        <label className="field">
          <span className="flabel">자동 합격 예외 허용 사유</span>
          <textarea
            className="input"
            aria-required="true"
            maxLength={500}
            value={writtenReason}
            onChange={(event) => setWrittenReason(event.target.value)}
          />
        </label>
        <table className="data-table evidence-table">
          <caption className="small">{M.release.facts}</caption>
          <tbody>
            <tr>
              <th scope="row">{M.release.target}</th>
              <td className="num">{percentText(e.missRateTarget)}</td>
            </tr>
            {e.field && e.validation && (
              <tr>
                <th scope="row">{M.fact.checked}</th>
                <td className="num">
                  {M.release.checkedValue(e.validation.defects, e.validation.misses)}
                </td>
              </tr>
            )}
            <tr>
              <th scope="row">{e.field ? M.fact.checkedAll : M.fact.checked}</th>
              <td className="num">
                {f.checked
                  ? M.release.checkedValue(f.checked.defects, f.checked.missed)
                  : e.defects === 0
                    ? M.release.checkedValue(0, null)
                    : M.release.unmeasured}
              </td>
            </tr>
            <tr>
              <th scope="row">{e.field ? M.release.fieldBound : M.release.bound}</th>
              <td className="num">
                {f.bound ? M.release.boundValue(f.bound.upper) : M.release.unmeasured}
              </td>
            </tr>
            <tr>
              <th scope="row">
                {e.field ? M.release.fieldNeeded : M.release.needed}
                {f.needed !== null && f.needed > 0 && (
                  <div className="small muted">{M.release.neededCondition}</div>
                )}
              </th>
              <td className="num">
                {f.needed !== null ? M.release.neededValue(f.needed) : M.release.unmeasured}
              </td>
            </tr>
          </tbody>
        </table>
      </TypedConfirmDialog>
    </div>
  );
}

/**
 * 먼저 허용을 서버가 받는 보류 사유. 없다: 이유가 miss_bound_exceeded인 결과는 어떤 유형에서도 담당자의 허용으로
 * 합격이 되지 않고, 분류·검출·분할의 다른 보류 사유도 허용으로 풀 수 없다 (backend/api/v2/exception_policy.py).
 */
export function releaseReasons(): string[] {
  return [];
}
