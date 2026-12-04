import { usePersonName } from '../TeamSession';
import { useEffect, useId, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ApiError, useAnomalyChange, useProject, type Project } from '../../api';
import type { PassEvidence } from '../../api/passEvidence';
import type { SuspensionReason } from '../../api/anomaly';
import { Button } from '../../components/Button';
import { TypedConfirmDialog } from '../../components/Dialogs';
import { ProgressBar } from '../../components/ProgressBar';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import {
  captureEmpty,
  closedAgain,
  evidenceFigures,
  fieldFigures,
  evidenceState,
  headlineCapture,
  percentText,
  type EvidenceState,
} from '../../domain/passEvidence';
import { evidence as M, evidenceTime } from '../../messages.evidence';
import { formatDateTime } from '../../domain/format';
import { useFieldNotice } from '../../api/homeHooks';

const TONE: Record<EvidenceState, 'ok' | 'warn'> = {
  open: 'ok',
  held: 'warn',
  released: 'warn',
  goodOnly: 'warn',
  unverified: 'warn',
};

/** 결과 화면에서 근거 블록이 있는 곳. 일하는 화면의 "근거 보기"가 이곳을 열고 접힘을 펼친다. */
export const EVIDENCE_ANCHOR = 'pass-evidence';
export const evidencePath = (projectId: string) => `/p/${projectId}/result#${EVIDENCE_ANCHOR}`;

/** 자동 합격이 보류 중인가 (담당자가 먼저 허용했거나 열려 있으면 아니다) */
export function isHeld(project: Pick<Project, 'passEvidence'> | undefined | null): boolean {
  return !!project?.passEvidence && evidenceState(project.passEvidence) === 'held';
}

/**
 * 확인하고 쓰기의 자동 합격: 상태 낱말 하나, 작업자의 말로 한 문장, 보류 중이면 진행 한 줄과 주 단추 하나.
 * 상한·95%·목표·순위 표는 접힌 "근거 보기" 안에만 둔다. 목표 변경과 먼저 허용은 프로젝트 설정(담당자)에만 있다.
 */
export function PassEvidencePanel({
  project,
  evidence: e,
}: {
  project: Project;
  evidence: PassEvidence;
}) {
  const person = usePersonName();
  const titleId = useId();
  const location = useLocation();
  const state = evidenceState(e);
  const f = evidenceFigures(e);
  const manager = !!project.access?.actions.includes('manage');
  const canAdd = project.access?.actions.includes('label') ?? true;
  const fromAnchor = location.hash === `#${EVIDENCE_ANCHOR}`;
  const [open, setOpen] = useState(fromAnchor);
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!fromAnchor) return;
    setOpen(true);
    box.current?.scrollIntoView({ block: 'start' });
  }, [fromAnchor]);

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
            ? M.summary.released(person(e.override.actor), evidenceTime(e.override.at))
            : (M.summary.held[e.reason ?? ''] ?? M.summary.held.other!);
  const inspect =
    (project.task === 'location' || project.task === 'segmentation') &&
    e.reason === 'miss_bound_exceeded';
  const retrain = e.reason === 'scratch_initialization';
  const action = (state === 'held' || state === 'goodOnly') && canAdd;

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
      </div>

      {f.progress && state === 'held' && (
        <div className="evidence-progress">
          <span className="small">{M.progress(f.progress.goal - f.progress.have)}</span>
          <ProgressBar
            value={f.progress.have / f.progress.goal}
            label={M.progressLabel(f.progress.have, f.progress.goal)}
          />
          <span className="small muted num" aria-hidden="true">
            {M.progressCount(f.progress.have, f.progress.goal)}
          </span>
        </div>
      )}

      <div className="evidence-acts">
        {action && (
          <Link
            className="btn primary sm"
            to={`/p/${project.id}/${inspect ? 'result/inspect' : retrain ? 'train' : 'data'}`}
            title={inspect ? M.checkInspectionsAfter : retrain ? M.retrainAfter : M.addDefectsAfter}
          >
            {inspect ? M.checkInspections : retrain ? M.retrain : M.addDefects}
          </Link>
        )}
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

      {open && (
        <div className="evidence-details" id={`${titleId}-details`}>
          <EvidenceDetails project={project} evidence={e} state={state} manager={manager} />
        </div>
      )}
    </section>
  );
}

/** 접힘 안: 이유, 숫자는 문장으로, 각주, 순위, 설정으로 가는 길 */
function EvidenceDetails({
  project,
  evidence: e,
  state,
  manager,
}: {
  project: Project;
  evidence: PassEvidence;
  state: EvidenceState;
  manager: boolean;
}) {
  const f = evidenceFigures(e);
  const ff = fieldFigures(e);
  const again = closedAgain(e);
  return (
    <>
      {again ? (
        <ClosedAgain
          projectId={project.id}
          closed={again}
          lastChange={e.field?.lastChange ?? null}
        />
      ) : (
        e.reason &&
        state !== 'open' &&
        state !== 'unverified' && <p>{M.reason[e.reason] ?? M.reason.other}</p>
      )}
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
              <dt>{M.field.field}</dt>
              <dd>{M.field.fieldValue(ff.field.defects, ff.field.caught, ff.field.missed)}</dd>
            </div>
            {(ff.audit || state === 'open' || state === 'unverified' || again) && (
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
            {ff.field.good > 0 && <li>{M.field.good(ff.field.good)}</li>}
            {ff.unsampled > 0 && <li>{M.field.unsampled(ff.unsampled)}</li>}
            {state === 'held' && <li>{M.field.order}</li>}
            {ff.approximate && <li>{M.field.approximate}</li>}
          </ul>
        </>
      )}
      {state !== 'goodOnly' && (
        <dl className="evidence-facts">
          <div>
            <dt>{ff ? M.fact.checkedAll : M.fact.checked}</dt>
            <dd>
              {f.checked
                ? M.fact.checkedValue(f.checked.defects, f.checked.caught, f.checked.missed)
                : M.fact.checkedNone}
            </dd>
          </div>
          <div>
            <dt>{M.fact.bound}</dt>
            <dd>
              {f.bound
                ? f.bound.within
                  ? M.fact.boundMet(f.bound.upper, f.bound.target)
                  : M.fact.boundValue(f.bound.upper, f.bound.target)
                : M.fact.boundNone}
            </dd>
          </div>
          <div>
            <dt>{M.fact.needed}</dt>
            <dd>
              {f.needed === null
                ? M.fact.neededUnknown
                : f.needed === 0 && !e.reason
                  ? M.fact.neededMet
                  : M.fact.neededValue(f.needed)}
            </dd>
          </div>
        </dl>
      )}
      {state !== 'goodOnly' && <p className="small muted">{M.boundNote}</p>}
      {state === 'held' && <ReviewRanking evidence={e} />}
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
  lastChange,
}: {
  projectId: string;
  closed: NonNullable<ReturnType<typeof closedAgain>>;
  lastChange: string | null;
}) {
  const notice = useFieldNotice(projectId);
  const when = formatDateTime(notice?.time ?? lastChange);
  const text =
    closed.kind === 'closed'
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
            to={`/p/${projectId}/result/inspect/${notice.photo.runId}`}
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
  if (!held) return null;
  return (
    <p className={['held-note', className].filter(Boolean).join(' ')}>
      <Pill tone="warn">{M.state.held}</Pill>
      <span>{M.held.line}</span>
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

/**
 * 프로젝트 설정의 먼저 허용 (담당자): 가장 최근 모델이 "근거가 적어 보류"일 때만. 그때의 근거 표를 다시 보이고
 * 문구를 그대로 입력해야 한다. 담당자가 허용한 상태면 해제 단추가 있다.
 */
export function AutoPassRelease({ project }: { project: Project }) {
  const person = usePersonName();
  const e = project.passEvidence;
  const change = useAnomalyChange(project.id);
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  if (!e) return null;
  const state = evidenceState(e);
  if (state !== 'held' && state !== 'released') return null;
  const f = evidenceFigures(e);
  // 서버는 가장 최근 모델의 "근거가 적어 보류" 상태에만 먼저 허용을 받는다.
  const latest = (project.latestModelId ?? e.modelId) === e.modelId;
  // 서버가 받는 사유는 작업마다 다르다 (routes.py의 자동 합격 승인): 분류는 근거 부족만, 검출·분할은
  // 사전 학습 없이 학습한 모델만, 이상 영역은 둘 다. 받지 않는 사유에는 단추 대신 이유를 말한다.
  const accepted = releaseReasons(project.task);
  const reasonOk = e.reason !== null && accepted.includes(e.reason);
  const releasable =
    state === 'held' && reasonOk && e.modelId !== null && e.threshold !== null && latest;
  const notReleasable =
    state === 'held' && !reasonOk && e.reason !== null
      ? (M.actions.releaseRefused[e.reason as keyof typeof M.actions.releaseRefused] ??
        M.actions.releaseRefused.other)
      : null;
  const save = (enabled: boolean) => {
    if (!e.modelId || e.threshold === null || !e.reason) return;
    setError(null);
    change.mutate(
      {
        modelId: e.modelId,
        override: { enabled, reason: e.reason as SuspensionReason, threshold: e.threshold },
      },
      {
        onSuccess: () => {
          setOpen(false);
          toast(enabled ? M.actions.released : M.actions.revoked);
        },
        onError: (err) => {
          const text =
            err instanceof ApiError && err.code === 'limitation_changed'
              ? M.release.stale
              : err instanceof ApiError
                ? err.message
                : M.actions.failed;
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
          {M.summary.released(person(e.override.actor), evidenceTime(e.override.at))}
        </p>
      ) : (
        <p className="small muted">
          {releasable
            ? M.actions.releaseLead
            : notReleasable
              ? notReleasable
              : !latest
                ? M.actions.releaseNotLatest
                : null}
        </p>
      )}
      <div className="row">
        {releasable && (
          <Button size="sm" ref={trigger} onClick={() => setOpen(true)}>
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
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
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
        busy={change.isPending}
        error={error}
        onConfirm={() => save(true)}
      >
        <p>{M.release.lead}</p>
        <table className="data-table evidence-table">
          <caption className="small">{M.release.facts}</caption>
          <tbody>
            <tr>
              <th scope="row">{M.release.target}</th>
              <td className="num">{percentText(e.missRateTarget)}</td>
            </tr>
            <tr>
              <th scope="row">{M.release.checked}</th>
              <td className="num">{M.release.checkedValue(e.defects ?? 0, e.misses ?? 0)}</td>
            </tr>
            <tr>
              <th scope="row">{M.release.bound}</th>
              <td className="num">{f.bound ? M.release.boundValue(f.bound.upper) : '—'}</td>
            </tr>
            <tr>
              <th scope="row">{M.release.needed}</th>
              <td className="num">{f.needed !== null ? M.release.neededValue(f.needed) : '—'}</td>
            </tr>
          </tbody>
        </table>
      </TypedConfirmDialog>
    </div>
  );
}

/** 먼저 허용을 서버가 받는 보류 사유 (backend/api/v2/routes.py의 자동 합격 승인과 같다) */
export function releaseReasons(task: Project['task']): string[] {
  if (task === 'location' || task === 'segmentation') return ['scratch_initialization'];
  if (task === 'anomaly') return ['miss_bound_exceeded', 'scratch_initialization'];
  return ['miss_bound_exceeded'];
}
