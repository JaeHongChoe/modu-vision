import { useRelease } from '../../api/release';
import { PassNote } from '../../components/ReleaseNote';
import { useEffect, useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { BeforeDesignation } from './BeforeDesignation';
import { ApiError, useApi, useDesignations, type Project } from '../../api';
import {
  useApplyCalibration,
  useCalibration,
  useRollbackCalibration,
  type Calibration,
  type CalibrationEntry,
  type CalibrationRouted,
  type CalibrationSetting,
} from '../../api/calibration';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { operatingModel as OM } from '../../messages.operation';
import { PageHead } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { WarningBox } from '../../components/Warning';
import { formatShortId, formatStampSeconds } from '../../domain/format';
import { supportsCalibration } from '../../domain/tasks';
import { numberedModelTitle } from '../../domain/modelNames';
import { calibration as M, cutoff, pct } from '../../messages.calibration';
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { operatePath } from './paths';
import { RejectSafetyNotice } from './RejectSafetyNotice';
import '../../styles/calibration.css';

/**
 * 운영 → 모델 → 첫날 기준 맞춤. 사람이 확인한 현장 사진으로 불합격 기준과 판정 기준을 맞추고 같은 사진에서 전후를 비교한다.
 * 적용과 되돌리기는 운영 모델을 지정하는 사람(관리자, 프로젝트 소유자)이 사유와 함께 한다. 기록은 지정 이력에 남는다.
 * 판정 기준은 올리기만 하고, 자동 합격은 기존 근거 규칙이 정한다(backend/api/v2/calibration.py).
 */
export function CalibrationPanel({ project }: { project: Project }) {
  usePageTitle(M.title, project.name);
  const available = Boolean(useApi().calibration);
  const supported = supportsCalibration(project);
  const designations = useDesignations(project.id);
  const modelId = supported ? (designations.data?.activeModelId ?? null) : null;
  const query = useCalibration(project.id, modelId);
  const modelName = designations.data?.items.find((e) => e.modelId === modelId)?.modelDisplayName;
  return (
    <section className="screen" aria-labelledby="calibration-title">
      <PageHead
        id="calibration-title"
        back={{ to: operatePath(project.id, 'model'), label: OM.title }}
        above={project.name}
        title={M.title}
        lead={supported && M.lead}
      >
        {modelId && (
          <p className="small muted">
            {M.modelLine(numberedModelTitle({ id: modelId, displayName: modelName }))}
          </p>
        )}
      </PageHead>
      {!supported ? (
        <div className="stack">
          <p role="status">{M.unavailable.unsupported_task}</p>
          <Link to={operatePath(project.id, 'model')}>{M.designationLink}</Link>
        </div>
      ) : !available ? (
        <p className="muted">{M.noServer}</p>
      ) : designations.isLoading ||
        (designations.isFetching && !designations.isFetchedAfterMount) ? (
        <LoadingBlock text={M.loading} />
      ) : designations.isError ? (
        <ErrorBlock
          message={designations.error instanceof ApiError ? designations.error.message : M.failed}
          onRetry={() => void designations.refetch()}
        />
      ) : !modelId ? (
        <div className="stack">
          <BeforeDesignation project={project}>
            <p className="muted">{M.noModel}</p>
          </BeforeDesignation>
          <Link to={operatePath(project.id, 'model')}>{M.designationLink}</Link>
        </div>
      ) : query.isLoading || (query.isFetching && !query.isFetchedAfterMount) ? (
        <LoadingBlock text={M.loading} />
      ) : query.isError || !query.data ? (
        <ErrorBlock
          message={query.error instanceof ApiError ? query.error.message : M.failed}
          onRetry={() => void query.refetch()}
        />
      ) : (
        <Body
          key={modelId}
          project={project}
          modelId={modelId}
          data={query.data}
          reload={async () => {
            await Promise.all([designations.refetch(), query.refetch()]);
            document.getElementById('calibration-title')?.focus({ preventScroll: true });
            window.scrollTo({ top: 0 });
          }}
        />
      )}
    </section>
  );
}

function ConflictRecords({
  projectId,
  data,
  inspect,
}: {
  projectId: string;
  data: Calibration;
  inspect: boolean;
}) {
  const groups = data.conflictDetails;
  if (!groups?.length) return null;
  return (
    <div className="calibration-conflicts small">
      <strong>{M.conflictCount(data.conflictPhotos ?? groups.length, groups.length)}</strong>
      <ol>
        {groups.map((group, index) => (
          <li key={index}>
            {group.map((row, i) => (
              <div key={i} className="calibration-conflict-row">
                <span>{row.name || M.conflictMissingName}</span>
                <span>{M.conflictVerdict(row.verdict, formatStampSeconds(row.confirmedAt))}</span>
                <span>
                  {M.conflictPrediction(
                    row.prediction,
                    row.score,
                    group.map((r) => r.score),
                  )}
                </span>
                {row.runId && row.rowId ? (
                  <Link
                    to={operatePath(projectId, `inspect/${encodeURIComponent(row.runId)}`)}
                    state={{ review: true, photoId: row.rowId }}
                  >
                    {M.conflictReview(inspect, row.rowId)}
                  </Link>
                ) : row.name ? (
                  <Link
                    to={
                      operatePath(projectId, 'records') +
                      '?q=' +
                      encodeURIComponent(Array.from(row.name).slice(0, 128).join(''))
                    }
                  >
                    {M.conflictSearch}
                  </Link>
                ) : null}
              </div>
            ))}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Body({
  project,
  modelId,
  data: c,
  reload,
}: {
  project: Project;
  modelId: string;
  data: Calibration;
  reload: () => Promise<void>;
}) {
  const operate = project.access?.actions.includes('operate') ?? true;
  if (!c.available && c.unavailableReason === 'no_pass_gate')
    return (
      <div role="status" className="stack">
        <p>
          {M.unavailable.no_pass_gate} {operate ? M.checkNormal : M.askNormal}
        </p>
        <Link to={`/p/${project.id}/result`}>{M.resultLink}</Link>
      </div>
    );
  if (!c.available)
    return <p className="muted">{M.unavailable[c.unavailableReason ?? ''] ?? M.failed}</p>;
  const needed = Math.max(0, c.minimumPhotos - c.confirmed);
  const missingRejects = Math.max(0, c.minimumRejectCandidates - c.confirmedRejectCandidates);
  const inspect = project.access?.actions.includes('inspect') ?? true;
  const conflict = c.passReason === 'conflicting_confirmations';
  const needMore = !conflict && (!c.ready || missingRejects > 0);
  return (
    <div className="stack">
      <RejectSafetyNotice projectId={project.id} modelId={modelId} withAction={false} />
      <Card pad className="stack">
        <h2 className="h3">{M.progressTitle}</h2>
        {Boolean(c.regionRevision) && (
          <p className="small">{M.regionBasis(c.regionRevision ?? 0, c.excludedByRegion ?? 0)}</p>
        )}
        {Boolean(c.regionRevision && c.rejectSafety?.suspended) && (
          <p className="small muted">{M.regionSafety}</p>
        )}
        <p className="calibration-progress">
          <strong>{M.progress(c.confirmed, c.minimumPhotos)}</strong>
        </p>
        <progress
          className="calibration-meter"
          max={c.minimumPhotos}
          value={Math.min(c.confirmed, c.minimumPhotos)}
          aria-label={M.progressTitle}
        />
        <p className="small muted">
          {M.progressDetail(c.confirmedGood, c.confirmedDefects)}
          <br />
          {M.rejectProgress(c.confirmedRejectCandidates, c.minimumRejectCandidates)}
        </p>
        <p className="small muted">{M.latestOnly}</p>
        {!!c.excludedByReview && <p className="small">{M.excludedByReview(c.excludedByReview)}</p>}
        {conflict && (
          <WarningBox tone="warn" title={M.conflictTitle} body={M.conflictBody(inspect)}>
            <ConflictRecords projectId={project.id} data={c} inspect={inspect} />
            <Link className="btn" to={operatePath(project.id, 'inspect')}>
              {M.conflictLink}
            </Link>
          </WarningBox>
        )}
        {needMore && c.unavailableReason !== 'not_designated' && (
          <>
            <p className="small">
              {operate
                ? needed
                  ? M.notReady(needed)
                  : M.needRejected(missingRejects)
                : M.pendingChecks(needed, missingRejects, inspect)}
            </p>
            <p>
              <Link
                className={c.canApply ? 'btn' : 'btn primary'}
                to={operatePath(project.id, 'inspect')}
              >
                {operate ? M.inspectLink : M.conflictLink}
              </Link>
            </p>
          </>
        )}
        {c.unavailableReason === 'not_designated' && (
          <p className="small">{M.unavailable.not_designated}</p>
        )}
      </Card>
      {c.current && (
        <Settings
          current={c.current}
          proposed={c.proposed}
          training={c.trainingPassCutoff}
          suspended={Boolean(c.rejectSafety?.suspended)}
        />
      )}
      {c.ready && c.before && c.after && (
        <Compare
          before={c.before.held}
          after={c.after.held}
          beforeOpen={c.before.opened}
          afterOpen={c.after.opened}
          percent={c.auditPercent}
          limit={c.overturnLimit}
        />
      )}
      {c.ready && (
        <div className="stack small">
          {c.rejectReason && <p>{M.rejectReason[c.rejectReason]}</p>}
          {c.passReason && (
            <p>{c.confirmedDefects ? M.passReason[c.passReason] : M.noConfirmedDefects}</p>
          )}
          {!c.changed &&
            !needMore &&
            c.confirmedDefects > 0 &&
            c.rejectReason !== 'no_safe_cutoff' &&
            c.retrainReason !== 'defect_pass_blocked' && (
              <p role="status">{c.suggestRetrain ? M.fittedKeep : M.unchanged}</p>
            )}
        </div>
      )}
      {c.suggestRetrain && c.retrainReason && (
        <WarningBox
          tone="info"
          title={M.retrainTitle}
          body={M.retrain[c.retrainReason]!(
            c.after?.opened ? pct(c.after.opened.review / c.after.opened.photos) : '',
            pct(c.reviewShareLimit),
          )}
        >
          {operate ? (
            <Link className="btn" to={operatePath(project.id, 'model/field')}>
              {M.retrainLink}
            </Link>
          ) : (
            <p>{M.askRetrain}</p>
          )}
        </WarningBox>
      )}
      <Rules c={c} />
      <Actions
        key={c.regionRevision ?? 0}
        project={project}
        modelId={modelId}
        c={c}
        reload={reload}
      />
      <Safety c={c} />
      <History items={c.history ?? []} />
      <p>
        <Link to={operatePath(project.id, 'model')}>{M.designationLink}</Link>
      </p>
    </div>
  );
}

function Settings({
  current,
  proposed,
  training,
  suspended,
}: {
  current: CalibrationSetting;
  proposed?: CalibrationSetting | null;
  training?: number | null;
  /** 불합격 표본 확인이 지금 확인 없는 불합격을 멈춘 상태 (저장된 기준은 그대로다) */
  suspended: boolean;
}) {
  const auto = (s: CalibrationSetting) => (s.automaticReject ? M.automaticOn : M.automaticOff);
  // 저장된 기준이 '함'이어도 표본 확인이 멈춘 동안에는 불합격이 모두 재검으로 간다: 위의 알림과 같은 말을 한다.
  const now = suspended ? M.automaticSuspended : auto(current);
  const next =
    proposed && (suspended && !proposed.automaticReject ? M.automaticSuspended : auto(proposed));
  return (
    <section className="stack" aria-labelledby="calibration-setting">
      <h2 id="calibration-setting" className="h3">
        {M.settingTitle}
      </h2>
      <div className="table-scroll">
        <table className="data-table calibration-table">
          <thead>
            <tr>
              <th scope="col">{M.colItem}</th>
              <th scope="col" className="num">
                {M.colCurrent}
              </th>
              {proposed && (
                <th scope="col" className="num">
                  {M.colProposed}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            <Line
              label={M.passCutoff}
              a={cutoff(current.passCutoff)}
              b={proposed && cutoff(proposed.passCutoff)}
            />
            <Line
              label={M.rejectCutoff}
              a={cutoff(current.rejectCutoff)}
              b={proposed && cutoff(proposed.rejectCutoff)}
            />
            <Line label={M.automaticReject} a={now} b={next} />
          </tbody>
        </table>
      </div>
      {training != null && <p className="small muted">{M.trainingCutoff(cutoff(training))}</p>}
    </section>
  );
}

function Line({ label, a, b }: { label: string; a: string; b?: string | null | false }) {
  const changed = b != null && b !== false && b !== a;
  return (
    <tr>
      <th scope="row">{label}</th>
      <td className="num">{a}</td>
      {b != null && b !== false && <td className={changed ? 'num changed' : 'num'}>{b}</td>}
    </tr>
  );
}

export function Compare({
  before,
  after,
  beforeOpen,
  afterOpen,
  percent,
  limit,
}: {
  percent: number;
  limit: number;
  before: CalibrationRouted;
  after: CalibrationRouted;
  /** 자동 합격을 열지 않는 버전의 서버는 연 뒤의 수를 보내지 않는다 (notShown). 그 줄은 보이지 않는다. */
  beforeOpen: CalibrationRouted | null | undefined;
  afterOpen: CalibrationRouted | null | undefined;
}) {
  const { automaticPass } = useRelease();
  const share = (r: CalibrationRouted) =>
    M.share(r.personShare, r.personShareLow, r.personShareHigh);
  const rejectRate = (r: CalibrationRouted) => M.rate(r.goodRejected, r.rejected, M.noCandidates);
  const goodRate = (r: CalibrationRouted) => M.rate(r.goodRejected, r.good, M.notMeasured);
  const unreviewed = (r: CalibrationRouted) =>
    r.good ? M.goodRejected(r.goodRejected, percent) : M.notMeasured;
  const atRisk = (r: CalibrationRouted) =>
    r.defects ? M.photos(r.defectPassCandidates) : M.notMeasured;
  const missed = (r: CalibrationRouted) =>
    r.defects ? M.remaining(r.defectPassed, percent) : M.notMeasured;
  type Row = [string, string, string, number?, number?];
  const rows: Row[] = [
    [M.rowShareHeld, share(before), share(after)],
    ...(beforeOpen && afterOpen
      ? [[M.rowShareOpened, share(beforeOpen), share(afterOpen)] satisfies Row]
      : []),
    [M.rowRejectPurity(limit), rejectRate(before), rejectRate(after)],
    [M.rowGoodShare, goodRate(before), goodRate(after)],
    [M.rowGoodRejected, unreviewed(before), unreviewed(after)],
    [
      M.rowDefectCandidates,
      atRisk(before),
      atRisk(after),
      before.defectPassCandidates,
      after.defectPassCandidates,
    ],
    ...(beforeOpen && afterOpen
      ? [
          [
            M.rowDefectPassed,
            missed(beforeOpen),
            missed(afterOpen),
            percent < 100 ? beforeOpen.defectPassed : 0,
            percent < 100 ? afterOpen.defectPassed : 0,
          ] satisfies Row,
        ]
      : []),
  ];
  return (
    <section className="stack" aria-labelledby="calibration-compare">
      <h2 id="calibration-compare" className="h3">
        {M.compareTitle}
      </h2>
      <p className="small muted">{M.compareConditions(automaticPass)}</p>
      <PassNote />
      <div className="table-scroll">
        <table className="data-table calibration-table" data-testid="calibration-compare">
          <caption className="small muted">{M.compareCaption(before.photos)}</caption>
          <thead>
            <tr>
              <th scope="col">{M.colItem}</th>
              <th scope="col" className="num">
                {M.colCurrent}
              </th>
              <th scope="col" className="num">
                {M.colProposed}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, a, b, riskBefore, riskAfter]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                <td className={riskBefore ? 'num defect-risk' : 'num'}>{a}</td>
                <td className={riskAfter ? 'num defect-risk' : a !== b ? 'num changed' : 'num'}>
                  {b}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small" data-testid="calibration-fitted-note">
        {M.fittedOnSamePhotos}
      </p>
      <p className="small muted">{percent === 100 ? M.sampleAll : M.sampleRate(percent)}</p>
      {after.rejected > 0 && <p className="small">{M.fitLimit}</p>}
    </section>
  );
}

function Rules({ c }: { c: Calibration }) {
  return (
    <details className="calibration-rules">
      <summary>{M.rulesTitle}</summary>
      <ul className="small stack">
        {M.rules(c.overturnLimit, c.minimumPhotos, c.minimumRejectCandidates).map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </details>
  );
}

function ReasonField({
  id,
  value,
  onChange,
  missing,
  hint = M.reasonHint,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  missing: boolean;
  /** 사유의 예 (적용과 되돌리기가 다르다) */
  hint?: string;
}) {
  return (
    <div className="field">
      <label className="flabel" htmlFor={id}>
        {M.reasonLabel}
      </label>
      <textarea
        id={id}
        className="input"
        rows={2}
        maxLength={500}
        required
        aria-invalid={missing}
        aria-describedby={`${id}-hint${missing ? ` ${id}-err` : ''}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <span id={`${id}-hint`} className="hint">
        {hint}
      </span>
      {missing && (
        <p id={`${id}-err`} className="form-error">
          {M.reasonRequired}
        </p>
      )}
    </div>
  );
}

/** 적용 양식이 바뀌어도 응답이 화면 위나 이력 사이에 가려지지 않게 한다. */
function ActionNotice({ message, error = false }: { message: string; error?: boolean }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
    ref.current?.scrollIntoView({ block: 'center', behavior: 'instant' });
  }, [message]);
  return (
    <p
      ref={ref}
      tabIndex={-1}
      className={error ? 'form-error' : undefined}
      role={error ? 'alert' : 'status'}
    >
      {message}
    </p>
  );
}

function Actions({
  project,
  modelId,
  c,
  reload,
}: {
  project: Project;
  modelId: string;
  c: Calibration;
  reload: () => Promise<void>;
}) {
  const apply = useApplyCalibration(project.id, modelId);
  const rollback = useRollbackCalibration(project.id, modelId);
  const [reloading, setReloading] = useState(false);
  // A background refresh must never attach a reason to a different preview or application.
  const [approval, setApproval] = useState({ revision: c.previewRevision, text: '' });
  const [undo, setUndo] = useState({ id: c.rollbackTargetId, text: '' });
  const reason = approval.revision === c.previewRevision ? approval.text : '';
  const backReason = undo.id === c.rollbackTargetId ? undo.text : '';
  const setReason = (text: string) => setApproval({ revision: c.previewRevision, text });
  const setBackReason = (text: string) => setUndo({ id: c.rollbackTargetId, text });
  const target = c.history?.find((entry) => entry.id === c.rollbackTargetId);
  const [tried, setTried] = useState<'apply' | 'rollback' | null>(null);
  const id = useId();
  const stale = [apply.error, rollback.error].find(
    (e) =>
      e instanceof ApiError &&
      [
        'region_changed',
        'calibration_changed',
        'designation_changed',
        'calibration_not_ready',
        'calibration_unchanged',
        'nothing_to_roll_back',
      ].includes(e.code),
  );
  if (stale)
    return (
      <Card pad className="stack">
        <ActionNotice error message={stale.message} />
        <div>
          <Button
            disabled={reloading}
            onClick={async () => {
              setReloading(true);
              setReason('');
              setBackReason('');
              setTried(null);
              await reload();
              apply.reset();
              rollback.reset();
              setReloading(false);
            }}
          >
            {M.reload}
          </Button>
        </div>
      </Card>
    );
  const canChange = c.canApply || c.canRollback;
  const mayEdit = project.access ? project.access.actions.includes('operate') : true;
  if (!c.changed && !c.canRollback && !apply.isSuccess && !rollback.isSuccess) return null;
  return (
    <Card pad className="stack" role="region" aria-labelledby={`${id}-apply`}>
      <h2 id={`${id}-apply`} className="h3">
        {M.applyTitle}
      </h2>
      {apply.isSuccess && <ActionNotice message={M.applied} />}
      {rollback.isSuccess && <ActionNotice message={M.rolledBack} />}
      {!canChange && c.changed && mayEdit && <p className="small muted">{M.applyForbidden}</p>}
      {c.canApply && c.changed && c.proposed && (
        <form
          className="stack"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setTried('apply');
            if (!reason.trim() || !c.proposed) return;
            apply.mutate(
              {
                reason: reason.trim(),
                expected: c.proposed,
                expectedPreviewRevision: c.previewRevision,
                expectedRegionRevision: c.regionRevision,
              },
              {
                onSuccess: () => {
                  setReason('');
                  setBackReason('');
                  setTried(null);
                  rollback.reset();
                },
              },
            );
          }}
        >
          {c.rejectSafety?.suspended && c.proposed.automaticReject && (
            <p className="small" role="status">
              <strong>{M.resumeRejects}</strong>
            </p>
          )}
          <ReasonField
            id={`${id}-reason`}
            value={reason}
            onChange={setReason}
            missing={tried === 'apply' && !reason.trim()}
          />
          {apply.isError && (
            <ActionNotice
              error
              message={apply.error instanceof ApiError ? apply.error.message : M.failed}
            />
          )}
          <div className="row">
            <Button
              type="submit"
              variant="primary"
              disabled={apply.isPending || rollback.isPending}
            >
              {apply.isPending ? M.applying : M.apply}
            </Button>
          </div>
        </form>
      )}
      {c.canRollback && (
        <form
          className="stack calibration-rollback"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setTried('rollback');
            if (!backReason.trim()) return;
            rollback.mutate(
              {
                reason: backReason.trim(),
                expectedRegionRevision: c.regionRevision,
                expectedApplyId: c.rollbackTargetId,
              },
              {
                onSuccess: () => {
                  setBackReason('');
                  setReason('');
                  setTried(null);
                  apply.reset();
                },
              },
            );
          }}
        >
          <h3 className="h4">{M.rollbackTitle}</h3>
          <p className="small muted">
            {M.rollbackLead}
            {target && (
              <> {M.rollbackTarget(formatStampSeconds(target.at), formatShortId(target.id))}</>
            )}
          </p>
          {c.rollbackRestoresStop && (
            <p className="small" role="status">
              <strong>{M.restoreStop}</strong>
            </p>
          )}
          <ReasonField
            id={`${id}-back`}
            value={backReason}
            onChange={setBackReason}
            missing={tried === 'rollback' && !backReason.trim()}
            hint={M.rollbackReasonHint}
          />
          {rollback.isError && (
            <ActionNotice
              error
              message={rollback.error instanceof ApiError ? rollback.error.message : M.failed}
            />
          )}
          <div className="row">
            <Button type="submit" disabled={apply.isPending || rollback.isPending}>
              {M.rollback}
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}

function Safety({ c }: { c: Calibration }) {
  const s = c.rejectSafety;
  return (
    <section className="stack" aria-labelledby="calibration-safety">
      <h2 id="calibration-safety" className="h3">
        {M.safetyTitle}
      </h2>
      <p className="small muted">{M.safetyLead(s?.limit ?? c.overturnLimit)}</p>
      {s && (
        <p className="small">
          {M.safetyLine(s)} {s.suspended && <Pill tone="warn">{M.noticeTitle}</Pill>}
        </p>
      )}
      {s?.suspended && <p className="small">{M.noticeSafety(s)}</p>}
    </section>
  );
}

function History({ items }: { items: CalibrationEntry[] }) {
  const person = usePersonName();
  return (
    <section className="stack" aria-labelledby="calibration-history">
      <h2 id="calibration-history" className="h3">
        {M.historyTitle}
      </h2>
      {items.length === 0 ? (
        <p className="small muted">{M.historyEmpty}</p>
      ) : (
        <ul className="stack calibration-history">
          {items.map((e) => (
            <HistoryItem key={e.id} entry={e} person={person} />
          ))}
        </ul>
      )}
    </section>
  );
}

export function HistoryItem({
  entry: e,
  person,
}: {
  entry: CalibrationEntry;
  person: (actor: string | null | undefined) => string;
}) {
  const setting = (s?: CalibrationSetting | null) =>
    s ? M.settingText(s.passCutoff, s.rejectCutoff, s.automaticReject) : M.missingSetting;
  return (
    <li>
      <span className="small">
        {formatStampSeconds(e.at)} · {formatShortId(e.id)} · {person(e.actor)} ·{' '}
        {e.regionRevision != null && <>{M.region(e.regionRevision)} · </>}
        <Pill tone={e.action === 'rollback' ? 'warn' : undefined}>{M.action[e.action]}</Pill>
      </span>
      <p className="small">
        {setting(e.before)} →{' '}
        {e.action === 'rollback' && !e.after ? M.legacyRestore : setting(e.after)}
      </p>
      {e.rejectSafetyAction && (
        <p className="small">
          <strong>{M.safetyAction[e.rejectSafetyAction]}</strong>
        </p>
      )}
      {e.action === 'apply' && e.goodRejectedBefore != null && (
        <p className="small muted">
          {M.historyLine(e.photos, e.goodRejectedBefore, e.goodRejectedAfter ?? 0)}
        </p>
      )}
      <p className="small note-line">{e.reason}</p>
    </li>
  );
}
