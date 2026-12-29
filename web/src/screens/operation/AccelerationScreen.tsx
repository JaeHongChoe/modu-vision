import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { BeforeDesignation } from './BeforeDesignation';
import { ApiError, useApi, type Project } from '../../api';
import type { AccelerationView, CheckReport } from '../../api/acceleration';
import {
  useAcceleration,
  useCancelAccelerationCheck,
  useReleaseAcceleration,
  useStartAccelerationCheck,
} from '../../api/accelerationHooks';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { Fold } from '../../components/Fold';
import { PageHeading } from '../../components/PageHeading';
import { ProgressBar } from '../../components/ProgressBar';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import { formatStampSeconds } from '../../domain/format';
import { inspectionTask } from '../../domain/tasks';
import { sessionReuseText } from '../../domain/sessionReuse';
import { acceleration as X } from '../../messages.acceleration';
import { area as A } from '../../messages.operation';
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { AccelerationInstall } from './AccelerationInstall';
import { operatePath } from './paths';
import './acceleration.css';

const runtimeName = (id: string) => X.runtimes.name[id] ?? id;
/** 한 장도 비교하지 못한 확인. 잰 뒤에 기준을 충족하지 못한 것과 다르다. */
const notCompared = (report: CheckReport) => report.state === 'refused' && !report.counts?.compared;
const checkLabel = (report: CheckReport) =>
  notCompared(report)
    ? X.report.state.not_compared
    : report.state === 'passed' && !report.current
      ? X.report.outdatedState
      : X.report.state[report.state];
const checkTone = (report: CheckReport) =>
  report.state === 'passed' && report.current
    ? 'ok'
    : report.state === 'refused' && !notCompared(report)
      ? 'bad'
      : 'warn';
const reasonText = (code: string, sorting: boolean) =>
  (sorting ? X.sorting.reasons[code] : undefined) ??
  X.report.reasons[code] ??
  X.report.reasonOther(code);
const isSorting = (report: CheckReport, sorting: boolean) =>
  report.comparisonMode ? report.comparisonMode === 'sorting' : sorting;
const VERDICT_TONE = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/**
 * 운영 → 모델 → 검사 실행 가속. 운영 모델을 TensorRT·OpenVINO로 실행하면 얼마나 빠르고 어느 사진에서 답이 달라지는지
 * 평가 사진으로 측정한다. 측정일 뿐이며 판정은 모두 기준 실행이 한다. 이전 버전의 적용 기록은 이유와 함께 보이고 지울 수 있다.
 */
export function AccelerationScreen({ project }: { project: Project }) {
  usePageTitle(X.title, project.name);
  const service = useApi().acceleration;
  const modelId = project.activeModelId ?? null;
  const status = useAcceleration(project.id, modelId);
  const actions = project.access?.actions;
  const canCheck = !actions || actions.includes('operate');
  const canManage = !actions || actions.includes('manage');
  const sorting = inspectionTask(project) === 'kinds';

  let body;
  if (!service) body = <p className="muted">{X.unavailable}</p>;
  else if (!modelId)
    body = (
      <BeforeDesignation project={project}>
        <div role="status">
          <WarningBox tone="info" title={X.noModelTitle} body={X.noModelBody} />
        </div>
      </BeforeDesignation>
    );
  else if (status.isError)
    body = (
      <ErrorBlock
        message={status.error instanceof ApiError ? status.error.message : X.loadFailed}
        onRetry={() => void status.refetch()}
      />
    );
  else if (!status.data) body = <LoadingBlock />;
  else
    body = (
      <Body
        key={modelId}
        projectId={project.id}
        modelId={modelId}
        view={status.data}
        sorting={sorting}
        canCheck={canCheck}
        canManage={canManage}
      />
    );

  return (
    <section className="screen">
      <div className="page-head">
        <Link className="link" to={operatePath(project.id, 'model')}>
          {X.back}
        </Link>
        <p className="eyebrow field-control">{A.eyebrow(project.name)}</p>
        <PageHeading>{X.title}</PageHeading>
        {modelId && <p className="lead">{sorting ? X.sorting.lead : X.lead}</p>}
        {!canCheck && <p className="small muted">{X.readOnly}</p>}
      </div>
      {body}
    </section>
  );
}

function Body({
  projectId,
  modelId,
  view,
  canCheck,
  sorting,
  canManage,
}: {
  projectId: string;
  modelId: string;
  view: AccelerationView;
  canCheck: boolean;
  sorting: boolean;
  canManage: boolean;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const start = useStartAccelerationCheck(projectId, modelId);
  const cancel = useCancelAccelerationCheck(projectId, modelId);
  const checks = view.checks ?? [];
  const shown = checks.find((c) => c.id === selected) ?? checks[0] ?? null;
  const startError = start.error instanceof ApiError ? start.error.message : null;

  const showReport = (id: string) => {
    setSelected(id);
    if (shown?.id === id) focusReport();
  };

  useEffect(() => {
    if (selected) focusReport();
  }, [selected]);

  if (!view.supported)
    return (
      <div role="status">
        <WarningBox
          tone="info"
          title={X.title}
          body={X.unsupported[view.unsupportedReason ?? ''] ?? X.unsupported.unsupported_task ?? ''}
        />
      </div>
    );

  return (
    <div className="stack accel-body">
      {/* 확인의 진행과 결과를 첫 화면에 둔다. 자세한 표는 아래 결과 카드에 있다. */}
      {view.running && (
        <Card pad className="stack" aria-busy="true">
          <div role="status" aria-live="polite" className="stack">
            <h2 className="h3">{X.running.title(runtimeName(view.running.runtime))}</h2>
            <ProgressBar
              value={
                view.running.total && view.running.done != null
                  ? view.running.done / view.running.total
                  : null
              }
              label={X.running.progress(view.running.done, view.running.total)}
            />
            <p className="small">{X.running.progress(view.running.done, view.running.total)}</p>
            <p className="small muted">{X.running.note}</p>
          </div>
          {canCheck && (
            <div>
              <Button
                size="sm"
                disabled={cancel.isPending}
                onClick={() => cancel.mutate((view.running as CheckReport).id)}
              >
                {X.running.cancel}
              </Button>
            </div>
          )}
        </Card>
      )}
      {!view.running && checks[0] && (
        <Latest report={checks[0]} sorting={sorting} onShow={() => showReport(checks[0]!.id)} />
      )}

      <Current projectId={projectId} modelId={modelId} view={view} canManage={canManage} />

      <Card pad role="region" className="stack" aria-labelledby="accel-runtimes">
        <h2 id="accel-runtimes" className="h3">
          {X.runtimes.title}
        </h2>
        <p className="small muted">{X.runtimes.lead}</p>
        <div className="table-scroll">
          <table className="data-table min-wide accel-runtimes">
            <caption className="sr">{X.runtimes.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{X.runtimes.head.name}</th>
                <th scope="col">{X.runtimes.head.device}</th>
                <th scope="col">{X.runtimes.head.state}</th>
                <th scope="col">{X.runtimes.head.last}</th>
                <th scope="col">
                  <span className="sr">{X.runtimes.check}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">
                  {X.runtimes.name.reference}
                  <span className="accel-sub">{X.runtimes.kind.reference}</span>
                </th>
                <td>
                  {view.inspection?.since && '시작 설정 · '}
                  {X.device(view.referenceDevice)}
                </td>
                <td>
                  <span className="pill quiet">{X.runtimes.referenceState}</span>
                </td>
                <td className="muted">—</td>
                <td />
              </tr>
              {view.runtimes.map((r) => {
                const last = checks.find((c) => c.runtime === r.id);
                return (
                  <tr key={r.id}>
                    <th scope="row">
                      {runtimeName(r.id)}
                      <span className="accel-sub">{X.runtimes.kind[r.id]}</span>
                    </th>
                    <td>{X.device(r.device)}</td>
                    <td>
                      <span className={`pill ${r.available ? 'quiet' : 'warn'}`}>
                        {r.available
                          ? X.runtimes.available
                          : (X.reason[r.reason ?? ''] ?? r.reason)}
                      </span>
                    </td>
                    <td>
                      {last ? (
                        <span>
                          {checkLabel(last)} · {formatStampSeconds(last.startedAt)}
                        </span>
                      ) : (
                        <span className="muted">{X.runtimes.noCheck}</span>
                      )}
                    </td>
                    <td className="accel-action">
                      {canCheck && (
                        <Button
                          size="sm"
                          disabled={!r.available || Boolean(view.running) || start.isPending}
                          onClick={() => start.mutate(r.id, { onSuccess: () => setSelected(null) })}
                        >
                          {view.running?.runtime === r.id ? X.runtimes.checking : X.runtimes.check}
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {startError && (
          <p role="alert" className="form-error">
            {startError}
          </p>
        )}
      </Card>

      {shown && <Report key={shown.id} report={shown} sorting={isSorting(shown, sorting)} />}

      <History view={view} shown={shown?.id ?? null} onShow={setSelected} />

      <AccelerationInstall view={view} canManage={canManage} />

      <Fold summary={X.report.method}>
        <ul className="accel-method">
          {(sorting ? X.sorting.methodBody : X.report.methodBody).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </Fold>
    </div>
  );
}

function focusReport() {
  const title = document.getElementById('accel-report');
  title?.focus({ preventScroll: true });
  title?.scrollIntoView({ block: 'start' });
}

/** 마지막 확인이 어떻게 끝났는지 한 줄로 */
function Latest({
  report,
  sorting,
  onShow,
}: {
  report: CheckReport;
  sorting: boolean;
  onShow: () => void;
}) {
  const [reason] = report.reasons ?? [];
  const compared = report.counts?.compared ?? 0;
  return (
    <Card pad className="row between" data-testid="accel-latest">
      <p role="status">
        <b>{X.latest(runtimeName(report.runtime))}</b>{' '}
        <span className={`pill ${checkTone(report)}`}>{checkLabel(report)}</span>{' '}
        <span className="small muted">
          {[
            formatStampSeconds(report.finishedAt ?? report.startedAt),
            compared > 0 ? X.report.comparedPhotos(compared) : null,
            report.speedup != null ? X.report.speedup(report.speedup) : null,
          ]
            .filter(Boolean)
            .join(' · ')}
        </span>
        {report.state === 'refused' && reason && (
          <span className="accel-sub">{reasonText(reason, isSorting(report, sorting))}</span>
        )}
      </p>
      <Button size="sm" onClick={onShow}>
        {X.showLatest}
      </Button>
    </Card>
  );
}

function Current({
  projectId,
  modelId,
  view,
  canManage,
}: {
  projectId: string;
  modelId: string;
  view: AccelerationView;
  canManage: boolean;
}) {
  // 다른 화면과 같은 이름으로 사람을 적는다 (단일 사용자 구성의 내부 계정 이름을 그대로 보이지 않는다)
  const person = usePersonName();
  const [confirm, setConfirm] = useState<AccelerationView['earlierApproval']>(null);
  const release = useReleaseAcceleration(projectId, modelId);
  const earlier = view.earlierApproval;
  return (
    <Card pad role="region" className="stack" aria-labelledby="accel-current">
      <div className="row between">
        <h2 id="accel-current" className="h3">
          {X.current.title}
        </h2>
        <span className="pill quiet">{X.current.reference}</span>
      </div>
      <p>
        <b>{X.runtimes.name.reference}</b>
        <span className="muted">
          {' · '}
          {view.inspection?.since ? 'CPU' : X.device(view.referenceDevice)}
        </span>
        <br />
        {X.current.referenceBody}
      </p>
      {earlier && (
        <>
          <div role="status">
            <WarningBox
              tone="warn"
              title={X.current.earlierTitle}
              body={X.current.earlierBody(runtimeName(earlier.runtime))}
            />
          </div>
          <p className="small muted">
            {X.current.appliedLine(
              (earlier.appliedAt && formatStampSeconds(earlier.appliedAt)) || '—',
              earlier.appliedBy ? person(earlier.appliedBy) : '—',
              earlier.checkId ?? '—',
            )}
          </p>
        </>
      )}
      {view.sessionReuse && (
        <p className="small muted">
          <b>{X.session.title}</b> · {sessionReuseText(view.sessionReuse)}
        </p>
      )}
      {earlier && canManage && (
        <div>
          <Button size="sm" disabled={release.isPending} onClick={() => setConfirm(earlier)}>
            {X.current.release}
          </Button>
        </div>
      )}
      {release.error instanceof ApiError && (
        <p role="alert" className="form-error">
          {release.error.message}
        </p>
      )}
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={X.current.releaseTitle}
        body={X.current.releaseBody}
        keepLabel={X.current.keep}
        confirmLabel={X.current.releaseConfirm}
        onConfirm={() => {
          if (confirm) release.mutate(confirm);
        }}
      />
    </Card>
  );
}

const ZERO = 'zero';
const COMPARE_ROWS: {
  key: keyof NonNullable<CheckReport['counts']>;
  rule: 'allowed' | 'zero' | 'reported';
}[] = [
  { key: 'same', rule: 'reported' },
  { key: 'stricter', rule: 'allowed' },
  { key: 'lenient', rule: 'zero' },
  { key: 'modelLenient', rule: 'zero' },
  { key: 'scoreShiftExceeded', rule: 'zero' },
  { key: 'referenceFailed', rule: 'zero' },
  { key: 'acceleratedFailed', rule: 'zero' },
  { key: 'labelChanged', rule: 'reported' },
  { key: 'regionCountChanged', rule: 'reported' },
];

const SORTING_ROWS: typeof COMPARE_ROWS = [
  { key: 'same', rule: 'reported' },
  { key: 'labelChanged', rule: 'zero' },
  { key: 'scoreShiftExceeded', rule: 'zero' },
  { key: 'referenceFailed', rule: 'zero' },
  { key: 'acceleratedFailed', rule: 'zero' },
];

function Report({ sorting, report }: { report: CheckReport; sorting: boolean }) {
  // 다른 화면과 같은 이름으로 사람을 적는다 (단일 사용자 구성의 내부 계정 이름을 그대로 보이지 않는다)
  const person = usePersonName();
  const name = runtimeName(report.runtime);
  const counts = report.counts ?? {};
  const compared = counts.compared ?? 0;
  const tone = checkTone(report);
  const failures = !!(counts.referenceFailed || counts.acceleratedFailed);
  const timed = compared > 0;
  const mode = report.comparisonMode;
  const speedWarning = report.state === 'passed' ? X.report.speedWarning(report.speedup) : null;
  const priorFormat = !mode && timed;
  const asPercent = mode === 'classification' || mode === 'detection' || mode === 'segmentation';
  const lead =
    report.state === 'passed'
      ? priorFormat
        ? X.report.previousResult(compared)
        : sorting
          ? X.sorting.passedBody(compared)
          : X.report.passedBody(compared)
      : report.state === 'refused'
        ? notCompared(report)
          ? X.report.notComparedBody
          : X.report.refusedBody
        : report.state === 'cancelled'
          ? X.report.cancelledBody
          : X.report.failedBody;
  return (
    <Card pad role="region" className="stack" aria-labelledby="accel-report">
      <div className="row between">
        <h2 id="accel-report" tabIndex={-1} className="h3">
          {X.report.title(name)}
        </h2>
        <span className={`pill ${tone}`} data-state={report.state}>
          {checkLabel(report)}
        </span>
      </div>
      <p>{lead}</p>
      {timed && <p className="small muted">{X.measurement}</p>}
      {priorFormat && <p className="small muted">{X.report.previous}</p>}
      {speedWarning && <WarningBox tone="warn" title={speedWarning} body={X.report.speedAdvice} />}
      {report.state === 'refused' && (report.reasons ?? []).length > 0 && (
        <ul className="accel-reasons" role="list">
          {(report.reasons ?? []).map((code) => (
            <li key={code}>{reasonText(code, sorting)}</li>
          ))}
        </ul>
      )}

      {failures && <p className="small">{X.report.failedPairs}</p>}
      {(timed || failures) && (
        <div className="accel-grid">
          <div className="table-scroll">
            <table className="data-table accel-compare">
              <caption>{sorting ? X.sorting.compareCaption : X.report.compareCaption}</caption>
              <thead>
                <tr>
                  <th scope="col">{X.report.compareHead.item}</th>
                  <th scope="col" className="num">
                    {X.report.compareHead.count}
                  </th>
                  <th scope="col">{X.report.compareHead.rule}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">{X.report.rows.compared}</th>
                  <td className="num">{X.report.comparedOf(compared, report.total ?? compared)}</td>
                  <td className="muted">—</td>
                </tr>
                {(sorting ? SORTING_ROWS : COMPARE_ROWS).map(({ key, rule }) => {
                  if (!timed && key !== 'referenceFailed' && key !== 'acceleratedFailed')
                    return null;
                  const n = counts[key] ?? 0;
                  return (
                    <tr key={key} className={rule === ZERO && n > 0 ? 'accel-breach' : undefined}>
                      <th scope="row">
                        {(sorting ? X.sorting.rows[key] : undefined) ?? X.report.rows[key]}
                      </th>
                      <td className="num">{n.toLocaleString('ko-KR')}</td>
                      <td className={rule === ZERO ? undefined : 'muted'}>{X.report.rule[rule]}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {timed && (
              <p className="small muted accel-shift">
                {X.report.shift(
                  report.maxPassShift,
                  report.maxAbsShift,
                  report.tolerance ?? 0.001,
                  sorting,
                )}
              </p>
            )}
          </div>
          {timed ? (
            <div className="table-scroll">
              <table className="data-table accel-speed">
                <caption>{X.report.speedCaption}</caption>
                <thead>
                  <tr>
                    <th scope="col">{X.report.speedHead.item}</th>
                    <th scope="col" className="num">
                      {X.report.speedHead.reference}
                    </th>
                    <th scope="col" className="num">
                      {X.report.speedHead.accelerated}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {(['medianMs', 'p95Ms', 'inferenceMs', 'prepareMs'] as const).map((k) => (
                    <tr key={k}>
                      <th scope="row">
                        {priorFormat && k === 'medianMs'
                          ? X.report.oldMedian
                          : X.report.speedRows[k]}
                      </th>
                      <td className="num">
                        {k === 'prepareMs' ? '—' : X.report.ms(report.reference?.[k])}
                      </td>
                      <td className="num">{X.report.ms(report.accelerated?.[k])}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="accel-speedup">{X.report.speedup(report.speedup)}</p>
              <p className="small muted">{X.report.speedNote}</p>
            </div>
          ) : (
            <p className="muted">{X.report.noTimings}</p>
          )}
        </div>
      )}

      {(report.examples ?? []).length > 0 && (
        <div className="table-scroll">
          <table className="data-table min-wide">
            <caption>
              {failures
                ? X.report.failedExamples
                : sorting
                  ? X.sorting.examples
                  : X.report.examplesCaption}
            </caption>
            <thead>
              <tr>
                <th scope="col">{X.report.examplesHead.name}</th>
                <th scope="col">{X.report.examplesHead.truth}</th>
                <th scope="col">{X.report.examplesHead.reference}</th>
                <th scope="col">{X.report.examplesHead.accelerated}</th>
                <th scope="col" className="num">
                  {sorting ? X.sorting.score : X.report.examplesHead.score}
                </th>
                <th scope="col">{X.report.examplesHead.kind}</th>
              </tr>
            </thead>
            <tbody>
              {(report.examples ?? []).map((e) => (
                <tr key={e.photoId}>
                  <th scope="row" className="mono">
                    {e.name ?? e.photoId}
                  </th>
                  <td>{e.truth ?? '—'}</td>
                  <td>
                    {sorting && e.referenceLabel ? (
                      e.referenceLabel
                    ) : (
                      <Verdict value={e.referenceVerdict} label={e.referenceLabel} />
                    )}
                  </td>
                  <td>
                    {sorting && e.acceleratedLabel ? (
                      e.acceleratedLabel
                    ) : (
                      <Verdict value={e.acceleratedVerdict} label={e.acceleratedLabel} />
                    )}
                  </td>
                  <td className="num">
                    {X.report.score(e.referenceScore)} → {X.report.score(e.acceleratedScore)}
                  </td>
                  <td>
                    {(sorting ? X.sorting.kind[e.kind] : undefined) ??
                      X.report.kind[e.kind] ??
                      e.kind}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <dl className="accel-conditions">
        <div>
          <dt>{X.report.cond.device}</dt>
          <dd>{X.device({ ...report.device, cores: null })}</dd>
        </div>
        <div>
          <dt>{X.report.cond.referenceDevice}</dt>
          <dd>{X.device({ ...report.referenceDevice, cores: null })}</dd>
        </div>
        <div>
          <dt>{X.report.cond.photos}</dt>
          <dd>
            {X.report.photos(
              report.total ?? 0,
              X.report.split[report.split ?? ''] ?? report.split ?? '—',
              report.unavailable ?? 0,
            )}
          </dd>
        </div>
        <div>
          <dt>{X.report.cond.photoSize}</dt>
          <dd>{report.photoSize ? `${report.photoSize[0]} × ${report.photoSize[1]}` : '—'}</dd>
        </div>
        {!sorting && report.threshold != null && (
          <div>
            <dt>{X.report.cond.thresholds[mode ?? ''] ?? X.report.cond.threshold}</dt>
            <dd>{X.report.threshold(report.threshold, asPercent)}</dd>
          </div>
        )}
        {(mode === 'classification' || mode === 'anomaly') && report.threshold != null && (
          <div>
            <dt>
              {mode === 'anomaly' ? X.report.cond.rejectScore : X.report.cond.rejectConfidence}
            </dt>
            <dd>
              {report.defectThreshold != null
                ? X.report.threshold(report.defectThreshold, asPercent)
                : mode === 'anomaly'
                  ? X.report.cond.noRejectScore
                  : '—'}
            </dd>
          </div>
        )}
        <div>
          <dt>{X.report.cond.versions}</dt>
          <dd className="mono">
            {Object.entries(report.versions)
              .filter(([k]) => k !== 'onnxruntime-module')
              .map(([k, v]) => `${k} ${v}`)
              .join(' · ')}
          </dd>
        </div>
        <div>
          <dt>{X.report.cond.when}</dt>
          <dd>{formatStampSeconds(report.startedAt)}</dd>
        </div>
        <div>
          <dt>{X.report.cond.who}</dt>
          <dd>{person(report.requestedBy)}</dd>
        </div>
        <div>
          <dt>{X.report.cond.id}</dt>
          <dd className="mono">{report.id}</dd>
        </div>
      </dl>

      {report.state === 'passed' && !report.current && (
        <p className="small muted" role="status">
          {X.report.outdated}
        </p>
      )}
    </Card>
  );
}

function Verdict({ value, label }: { value?: string | null; label?: string | null }) {
  const tone = value ? VERDICT_TONE[value as keyof typeof VERDICT_TONE] : undefined;
  return (
    <span className="accel-verdict">
      {tone ? (
        <VerdictBadge tone={tone}>
          {X.report.verdict[value as string] ?? (value as string)}
        </VerdictBadge>
      ) : (
        <span className="muted">{X.report.noVerdict}</span>
      )}
      {label && <span className="accel-sub">{label}</span>}
    </span>
  );
}

function History({
  view,
  shown,
  onShow,
}: {
  view: AccelerationView;
  shown: string | null;
  onShow: (id: string) => void;
}) {
  // 다른 화면과 같은 이름으로 사람을 적는다 (단일 사용자 구성의 내부 계정 이름을 그대로 보이지 않는다)
  const person = usePersonName();
  const checks = view.checks ?? [];
  const events = view.events ?? [];
  return (
    <Card pad role="region" className="stack" aria-labelledby="accel-history">
      <h2 id="accel-history" className="h3">
        {X.history.title}
      </h2>
      {checks.length >= 10 && <p className="small muted">{X.history.recent}</p>}
      {checks.length === 0 ? (
        <p className="muted">{X.history.none}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table min-wide">
            <caption className="sr">{X.history.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{X.history.head.when}</th>
                <th scope="col">{X.report.cond.id}</th>
                <th scope="col">{X.history.head.runtime}</th>
                <th scope="col">{X.history.head.state}</th>
                <th scope="col" className="num">
                  {X.history.head.compared}
                </th>
                <th scope="col">{X.history.head.speedup}</th>
                <th scope="col">
                  <span className="sr">{X.history.show}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {checks.map((c) => (
                <tr key={c.id} className={c.id === shown ? 'accel-shown' : undefined}>
                  <td>{formatStampSeconds(c.startedAt)}</td>
                  <td className="mono">{c.id}</td>
                  <td>{runtimeName(c.runtime)}</td>
                  <td>{checkLabel(c)}</td>
                  <td className="num">{(c.counts?.compared ?? 0).toLocaleString('ko-KR')}</td>
                  <td>{X.report.speedup(c.speedup)}</td>
                  <td className="accel-action">
                    {c.id === shown ? (
                      <span className="small muted">{X.history.showing}</span>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => onShow(c.id)}>
                        {X.history.show}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {events.length > 0 && (
        <div className="table-scroll">
          <table className="data-table min-wide">
            <caption>{X.history.eventsTitle}</caption>
            <thead>
              <tr>
                <th scope="col">{X.history.eventsHead.when}</th>
                <th scope="col">{X.history.eventsHead.actor}</th>
                <th scope="col">{X.history.eventsHead.action}</th>
                <th scope="col">{X.history.eventsHead.check}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e, i) => (
                <tr key={`${e.at}-${i}`}>
                  <td>{formatStampSeconds(e.at)}</td>
                  <td>{person(e.actor)}</td>
                  <td>
                    {X.history.eventLine(
                      X.history.action[e.action] ?? e.action,
                      e.action === 'applied' && e.runtime ? runtimeName(e.runtime) : null,
                      e.stricter,
                    )}
                  </td>
                  <td className="mono">{e.checkId ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
