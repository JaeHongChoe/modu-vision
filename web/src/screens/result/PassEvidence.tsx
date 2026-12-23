import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useProject, type Project } from '../../api';
import type { PassEvidence } from '../../api/passEvidence';
import { ProgressBar } from '../../components/ProgressBar';
import { useRoutingForecast } from '../../api/routingForecast';
import { RoutingForecastBlock } from './RoutingForecast';
import { PassProgressDetails, PassProgressLine } from './PassProgress';
import { Pill } from '../../components/Tag';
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
import { evidence as M, evidenceTime } from '../../messages.evidence';
import { overview } from '../../messages.operation';
import { holdAction, storedFirst } from '../../domain/nextStep';
import { formatDateTime } from '../../domain/format';
import { useFieldNotice } from '../../api/homeHooks';

export const TONE: Record<EvidenceState, 'ok' | 'warn'> = {
  open: 'ok',
  held: 'warn',
  goodOnly: 'warn',
  unconfirmed: 'warn',
};

/** 자동 합격 블록의 주 단추: 여는 곳, 이름, 누른 뒤의 일 */
const ACTION = {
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
export function isHeld(project: Pick<Project, 'passEvidence'> | undefined | null): boolean {
  return folderPassHeld(project?.passEvidence);
}

/** 화면에 쓸 상태. 허용이라는 응답의 상한이 목표를 넘으면 숫자가 서로 맞지 않으므로 허용으로 표시하지 않는다. */
function shownState(e: PassEvidence): EvidenceState {
  const state = evidenceState(e);
  return state === 'open' && evidenceFigures(e).bound?.within === false ? 'unconfirmed' : state;
}

/** 자동 합격 블록의 첫 문장 (작업자의 말). 운영 현황의 상태 줄도 같은 문장을 쓴다. */
export function evidenceSummary(e: PassEvidence): string {
  const state = shownState(e);
  const f = evidenceFigures(e);
  if (e.field?.deletedReview && e.reason === 'overdue_audit') return M.field.deletedOverdue;
  if (e.reason && isModelStop(e.reason)) return M.summary.held[e.reason] ?? M.summary.held.other!;
  const again = closedAgain(e);
  const summary = again
    ? again.kind === 'closed'
      ? M.summary.closedByEvidence
      : M.summary.closedAgain
    : state === 'open'
      ? f.checked
        ? M.summary.open(f.checked.defects)
        : M.summary.openNoCount
      : state === 'goodOnly'
        ? M.summary.goodOnly(e.targetReviewShare !== null ? percentText(e.targetReviewShare) : null)
        : state === 'unconfirmed'
          ? M.summary.unconfirmed
          : (M.summary.held[e.reason ?? ''] ?? M.summary.held.other!);
  if (
    !e.passCriterion ||
    e.reason === 'normal_label_changed' ||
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
    e.passCriterion.reason,
  ]
    .filter(Boolean)
    .join(' · ');
}

/**
 * 결과 확인의 자동 합격: 상태 낱말 하나, 작업자의 말로 한 문장, 보류 중이면 진행 한 줄과 주 단추 하나.
 * 상한·95%·목표·순위 표는 접힌 "근거 보기" 안에만 둔다. 목표 변경은 프로젝트 설정(담당자)에만 있다.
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
  const titleId = useId();
  const location = useLocation();
  const state = shownState(e);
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

  const summary = evidenceSummary(e);
  // 주 단추는 보류 원인을 따른다: 처음부터 학습·약한 위치는 다시 학습, 사진이 원인일 때만 불량 사진 추가.
  // 현장 근거 계약이 없는 이전 서버의 양품만 모델(goodOnly)은 불량 사진을 넣는 것이 다음 일이다.
  const stored = state === 'held' && !designationBlocked ? storedFirst(e, forecast.data) : null;
  // 양품만으로 시작해 불량 사진이 없는 경우에는 검사 결과에서 실제 불량을 먼저 찾는다.
  const collectFirst = e.onlyGood && !forecast.data?.labelledDefects;
  const act =
    state === 'goodOnly' || (stored && !collectFirst)
      ? 'photos'
      : state === 'held'
        ? holdAction(e.reason)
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
        <p className="evidence-lead">{summary}</p>
        <button
          type="button"
          className="link evidence-toggle"
          aria-expanded={open}
          aria-controls={`${titleId}-details`}
          onClick={() => setOpen(!open)}
        >
          {M.details} <span aria-hidden="true">{open ? '▴' : '▾'}</span>
        </button>
      </div>

      {unavailable && <p className="small evidence-closed">{M.field.deletedReview}</p>}
      {canOperate && stored && (
        <p className="small">{collectFirst ? M.goodOnlyFirst : M.storedFirst(stored)}</p>
      )}
      {!unavailable && canOperate && !stored && !pending && f.progress && state === 'held' && (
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

      <PassProgressLine forecast={forecast.data} />
      {open && <PassProgressDetails forecast={forecast.data} />}

      {canOperate && e.reason !== 'normal_label_changed' && (
        <RoutingForecastBlock
          projectId={project.id}
          modelId={e.modelId}
          variant={open ? 'full' : 'summary'}
          designationBlocked={designationBlocked}
        />
      )}

      {action && (
        <div className="evidence-acts">
          {prepare ? (
            <>
              <a className="btn primary sm" href="#operating-preparation">
                {M.prepareInspections}
              </a>
              <span className="small">{M.trialExcluded}</span>
            </>
          ) : (
            <Link
              className="btn primary sm"
              to={`/p/${project.id}/${ACTION[action].path}`}
              title={ACTION[action].after}
            >
              {ACTION[action].label}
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
            designationBlocked={designationBlocked}
          />
        </div>
      )}
    </section>
  );
}

/** 재지정 조건은 새 부품만 따로 계산한다. 기존 중지를 해제할 수량으로 안내하지 않는다. */
export function ReentryDetails({ evidence }: { evidence: PassEvidence }) {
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
      {f.missed > 0 ? (
        <p>{M.reentry.missed}</p>
      ) : (
        held && (
          <p>
            {f.additionalZeroMissDefectsNeeded > 0 &&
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
function EvidenceDetails({
  project,
  evidence: e,
  state,
  manager,
  designationBlocked,
}: {
  designationBlocked?: string;
  project: Project;
  evidence: PassEvidence;
  state: EvidenceState;
  manager: boolean;
}) {
  const f = evidenceFigures(e);
  const ff = fieldFigures(e);
  const unavailable = e.field?.deletedReview;
  const needed = !unavailable && totalNeed(e, f.needed);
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
        !(designationBlocked && e.reason === 'scratch_initialization') &&
        state !== 'open' && <p>{M.reason[e.reason] ?? M.reason.other}</p>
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
            {e.units && (
              <div>
                <dt>{M.field.units}</dt>
                <dd>{M.field.unitsValue(e.units.registered, e.units.opened)}</dd>
              </div>
            )}
            {(ff.audit ||
              (e.field?.auditUnknown && e.field.auditMissed > 0) ||
              state === 'open' ||
              (state === 'goodOnly' && !e.reason) ||
              again) && (
              <div>
                <dt>{M.field.audit}</dt>
                <dd>
                  {e.field?.auditUnknown
                    ? M.field.auditUnknown(e.field.auditMissed)
                    : ff.audit
                      ? M.field.auditValue(
                          ff.audit.bundles,
                          ff.audit.caught,
                          ff.audit.missed,
                          ff.audit.good,
                          ff.audit.pending,
                        ) +
                        (e.field?.auditPendingKnown === false
                          ? ` · ${M.field.auditPendingUnknown}`
                          : '')
                      : M.field.auditNone}
                </dd>
              </div>
            )}
          </dl>
          <ul className="small muted evidence-notes">
            {ff.validation && <li>{M.field.validationNote}</li>}
            {ff.field.good > 0 && <li>{M.field.good(ff.field.good)}</li>}
            {ff.unsampled > 0 && <li>{M.field.unsampled(ff.unsampled)}</li>}
            {state === 'held' && !unavailable && <li>{M.field.order}</li>}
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
            {!unavailable && waiting?.secondCheck && <li>{M.field.earlierSecond}</li>}
            {!unavailable && waiting && !waiting.secondCheck && (
              <li>
                앞선 검사에 확인하지 않은 사진이 있어 이후에 확정한 불량은 아직 집계에 반영되지
                않았습니다.{' '}
                <Link
                  className="link"
                  to={
                    waiting.runId
                      ? `/p/${project.id}/operate/inspect/${encodeURIComponent(waiting.runId)}`
                      : `/p/${project.id}/operate/records`
                  }
                  state={waiting.runId ? { review: true, photoId: waiting.rowId } : undefined}
                >
                  {waiting.runId ? '앞선 검사 확인' : '라인 결정 기록 보기'}
                </Link>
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
                  : M.fact.unmeasured}
            </dd>
          </div>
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
          {needed && (
            <div>
              <dt>{M.fact.needed}</dt>
              <dd>{needed}</dd>
            </div>
          )}
        </dl>
      )}
      {!changed && state !== 'goodOnly' && <p className="small muted">{M.boundNote}</p>}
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
  held,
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
  if (!(held ?? isHeld(project))) return null;
  // 검사 당시의 값이 있으면 보류였음을 안다. 없을 때만 지금 근거의 상태를 말한다.
  const unknown =
    held === undefined &&
    !!project.passEvidence &&
    evidenceState(project.passEvidence) === 'unconfirmed';
  return (
    <p className={['held-note', className].filter(Boolean).join(' ')}>
      <Pill tone="warn">{unknown ? M.state.unconfirmed : M.state.held}</Pill>
      <span>{unknown ? M.held.unconfirmed : M.held.line}</span>
      {count !== null && count > 0 && <span>{M.held.count(count)}</span>}
      <Link className="link" to={evidencePath(project.id)}>
        {M.held.link}
      </Link>
    </p>
  );
}

/** 프로젝트 번호만 있는 곳(오늘의 목록)에서 쓰는 같은 한 줄 */
export function ProjectHeldNote({
  projectId,
  held,
  className,
}: {
  projectId: string;
  /** 프로젝트 요약의 보류 여부 (automaticPassHeld). 요약이 주면 상세를 읽지 않는다. */
  held?: boolean | null;
  className?: string;
}) {
  if (typeof held === 'boolean')
    return <HeldNote project={{ id: projectId }} held={held} className={className} />;
  return <ProjectHeldFromDetail projectId={projectId} className={className} />;
}

/** 요약에 보류 여부가 없는 이전 서버·가짜 어댑터: 프로젝트 상세의 근거로 정한다 */
function ProjectHeldFromDetail({
  projectId,
  className,
}: {
  projectId: string;
  className?: string;
}) {
  const project = useProject(projectId).data;
  return project ? <HeldNote project={project} className={className} /> : null;
}
