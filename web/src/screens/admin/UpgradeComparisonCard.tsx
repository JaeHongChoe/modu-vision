import { useEffect, useId, useRef, useState } from 'react';
import { ApiError, useInspections } from '../../api';
import { useUpgradeChange, useUpgradeComparisons } from '../../api/setupHooks';
import type { UpgradeComparisons } from '../../api/setup';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { LoadingBlock } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { formatEventTime } from '../../domain/format';
import { upgradeComparison as M } from '../../messages.adminSetup';

type Report = UpgradeComparisons['reports'][number];
type Reference = UpgradeComparisons['references'][number];

const problem = (error: unknown, fallback: string) =>
  error instanceof ApiError && error.message ? error.message : fallback;

type Unread = NonNullable<Report['unreadRecords']>[number];

/** 읽을 수 없어 대조에서 빠진 기록의 수와 번호. `most`를 넘는 번호는 수로만 적는다. */
function UnreadRecords({ row, most }: { row: Unread; most?: number }) {
  return (
    <>
      {M.unread(row.total)}{' '}
      <span className="mono">{M.unreadNames(row.records.slice(0, most), row.total)}</span>
    </>
  );
}

function UnreadList({ rows, most }: { rows: Unread[]; most?: number }) {
  return (
    <ul className="care-findings small">
      {rows.map((row) => (
        <li key={row.projectId}>
          {row.projectName} · <UnreadRecords row={row} most={most} />
        </li>
      ))}
    </ul>
  );
}

function ReportFacts({ report }: { report: Report }) {
  const unresolved = report.outcome === 'kept' || report.outcome === 'return_failed';
  const unread = report.unreadRecords ?? [];
  const notices = report.notices ?? [];
  return (
    <div className="stack-sm">
      <p>
        <strong>{M.result[report.result]}</strong> · {M.release(report.release)} ·{' '}
        {formatEventTime(report.at)}
      </p>
      {report.outcome ? (
        <p className={unresolved ? 'prelabel-note warn' : undefined}>{M.outcome[report.outcome]}</p>
      ) : (
        report.result === 'blocked' && <p>{M.notSwitched}</p>
      )}
      {report.approval && (
        <p className="small">
          {M.approvedBy(report.approval.by, formatEventTime(report.approval.at) ?? '')} ·{' '}
          {report.approval.reason}
        </p>
      )}
      {notices.length > 0 && (
        <>
          <h4 className="h4">{M.noticesTitle}</h4>
          <ul className="upgrade-notices">
            {notices.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </>
      )}
      {report.models.length > 0 && (
        <div className="table-scroll">
          <table className="data-table min-wide">
            <thead>
              <tr>
                {M.modelCols.map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {report.models.map((model) => (
                <tr key={model.projectId}>
                  <th scope="row">{model.projectName}</th>
                  <td>
                    {M.photos(model.judged, model.photos)}
                    <div className="small muted">
                      {M.basis[model.basis]} · {M.notPassed(model.notPassed)}
                    </div>
                    <div className="small">
                      {M.unchanged(model.unchanged, model.heldCandidates ?? null)}
                    </div>
                    {unread
                      .filter((row) => row.projectId === model.projectId)
                      .map((row) => (
                        <div key={row.projectId} className="small">
                          {M.unread(row.total)}
                        </div>
                      ))}
                  </td>
                  <td className="num">{M.count(model.newPass)}</td>
                  <td className="num">{M.count(model.lostPass)}</td>
                  <td className="num">{M.count(model.changed)}</td>
                  <td className="num">{M.count(model.notCompared + model.neitherJudged)}</td>
                  <td className="num">{M.score(model.scoreMoved, model.scoreMovedMost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {/* 번호는 길어서 표 안에 두면 열 제목이 끊긴다. */}
      {unread.length > 0 && (
        <UnreadList rows={unread} most={report.models.length > 0 ? 3 : undefined} />
      )}
      {report.findings.length > 0 && (
        <>
          <h4 className="h4">{M.findingsTitle}</h4>
          <ul className="care-findings small">
            {report.findings.map((item, index) => (
              <li key={index}>
                {M.finding[item.kind]} · {item.projectName}
                {item.photoName && ` · ${item.photoName}`}
                {item.before && ` · ${item.before} → ${item.after}`}
                {item.cause && ` · ${M.cause(item.cause)}`}
              </li>
            ))}
          </ul>
          {report.findingsTotal > report.findings.length && (
            <p className="small muted">{M.shown(report.findings.length, report.findingsTotal)}</p>
          )}
        </>
      )}
      {report.photos.length > 0 && (
        <Fold summary={`${M.photosTitle} ${M.count(report.photosTotal)}`}>
          <div className="table-scroll">
            <table className="data-table min-wide">
              <thead>
                <tr>
                  {M.photoCols.map((name) => (
                    <th key={name} scope="col">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {report.photos.map((photo, index) => (
                  <tr key={index}>
                    <td>{photo.projectName}</td>
                    <td>{photo.photoName}</td>
                    <td>
                      {photo.before}
                      {photo.scoreBefore != null && ` · ${photo.scoreBefore.toFixed(4)}`}
                    </td>
                    <td>
                      {photo.after}
                      {photo.scoreAfter != null && ` · ${photo.scoreAfter.toFixed(4)}`}
                    </td>
                    <td>{M.change[photo.kind]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {report.photosTotal > report.photos.length && (
            <p className="small muted">{M.shown(report.photos.length, report.photosTotal)}</p>
          )}
        </Fold>
      )}
    </div>
  );
}

/** 승인하기 전에 읽을 내용: 무엇을 승인하고, 대조하지 못한 것은 무엇인지. */
export function ApprovalScope({ report }: { report: Report }) {
  const unread = report.unreadRecords ?? [];
  return (
    <>
      {report.withoutComparison && <p className="prelabel-note warn">{M.withoutComparison}</p>}
      <p className="small">{report.withoutComparison ? M.withoutBody : M.approveBody}</p>
      {unread.length > 0 && (
        <div className="stack-sm">
          <p className="small">{M.unreadApproval}</p>
          <UnreadList rows={unread} />
        </div>
      )}
    </>
  );
}

/** 화면의 보고서를 지금 믿을 수 있는가. 아니면 승인을 보내지 않고 그 까닭을 적는다. */
type Reading = 'read' | 'reading' | 'failed' | 'otherSending';
const WAITS = { reading: M.rereading, failed: M.notReread, otherSending: M.otherSending };

/**
 * 막힌 보고서 하나의 승인. 최신과 이전 보고서의 칸이 함께 있을 수 있으며 사유와 비밀번호는 칸마다 따로다. 비밀번호는
 * 보낸 뒤 바로 지운다. 위에 있는 보고서만 승인한다: 서버가 거절하면 보고서를 다시 읽고, 다 읽기 전에는 어느 칸에서도 보낼
 * 수 없다. 다른 보고서가 오면 그 자리의 칸은 새로 만들어져 사유가 비어 있다.
 */
export function Approval({
  report,
  reading,
  open,
  setOpen,
  onSend,
  onAnswer,
}: {
  report: Report;
  reading: Reading;
  open: boolean;
  setOpen: (open: boolean) => void;
  onSend: () => void;
  /** 답이 왔다. 그사이 이 칸이 없어졌어도 부른다. */
  onAnswer: () => void;
}) {
  const change = useUpgradeChange();
  const [reason, setReason] = useState('');
  const [password, setPassword] = useState('');
  const id = useId();
  if (!open)
    return (
      <div>
        <Button onClick={() => setOpen(true)}>{M.approve}</Button>
      </div>
    );
  const ready =
    reading === 'read' && reason.trim().length >= 10 && password !== '' && !change.isPending;
  return (
    <form
      className="stack"
      aria-labelledby={`${id}-title`}
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready) return;
        setPassword('');
        onSend();
        change
          .mutateAsync({ kind: 'approve', reportId: report.id, reason: reason.trim(), password })
          .catch(() => undefined) // 까닭은 change.error로 보인다.
          .finally(onAnswer);
      }}
    >
      <h4 className="h4" id={`${id}-title`}>
        {M.approveTitle}
      </h4>
      <ApprovalScope report={report} />
      <div className="field">
        <label htmlFor={`${id}-reason`}>{M.reason}</label>
        <textarea
          id={`${id}-reason`}
          className="input"
          rows={3}
          maxLength={1000}
          required
          value={reason}
          disabled={change.isPending}
          aria-describedby={`${id}-reason-hint`}
          onChange={(event) => setReason(event.target.value)}
        />
        <span className="hint" id={`${id}-reason-hint`}>
          {report.withoutComparison ? M.withoutReasonHint : M.reasonHint}
        </span>
      </div>
      <div className="field">
        <label htmlFor={`${id}-password`}>{M.password}</label>
        <input
          id={`${id}-password`}
          className="input"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          disabled={change.isPending}
          onChange={(event) => setPassword(event.target.value)}
        />
      </div>
      {change.isError && (
        <p role="alert" className="form-error">
          {problem(change.error, M.approveFailed)}
        </p>
      )}
      <div className="row">
        <Button type="submit" variant="primary" disabled={!ready}>
          {change.isPending ? M.submitting : M.submit}
        </Button>
        <Button
          disabled={change.isPending}
          onClick={() => {
            setPassword('');
            setOpen(false);
          }}
        >
          {M.cancel}
        </Button>
        {reading !== 'read' && (
          <span role="status" className="small">
            {WAITS[reading]}
          </span>
        )}
      </div>
    </form>
  );
}

/**
 * 승인을 적던 보고서가 다른 보고서로 바뀌었다. 새 보고서가 이미 승인되었어도, 방금 보낸 승인이 기록된 것으로 읽히지
 * 않게 새 보고서 앞에서 먼저 말한다. 적던 칸이 없어지므로 초점도 여기로 옮긴다.
 */
export function ReportChanged({ sent }: { sent: keyof typeof M.sentApproval | null }) {
  const note = useRef<HTMLParagraphElement>(null);
  useEffect(() => note.current?.focus(), []);
  return (
    <p role="alert" tabIndex={-1} ref={note} className="prelabel-note warn report-changed">
      {[M.reportChanged, sent && M.sentApproval[sent], M.readChanged].filter(Boolean).join(' ')}
    </p>
  );
}

function RunChoice({ reference, onDone }: { reference: Reference; onDone: () => void }) {
  const runs = useInspections(reference.projectId);
  const change = useUpgradeChange();
  const [runId, setRunId] = useState('');
  const id = useId();
  if (runs.isPending) return <LoadingBlock text={M.chooseLoading} />;
  if (runs.isError)
    return (
      <ReadFailure
        error={runs.error}
        message={M.chooseFailed}
        onRetry={() => void runs.refetch()}
      />
    );
  const done = runs.data.filter((run) => run.state === 'completed' && run.total > 0);
  if (!done.length) return <p className="small muted">{M.chooseEmpty}</p>;
  return (
    <div className="stack-sm">
      <div className="field">
        <label htmlFor={id}>{M.chooseLabel}</label>
        <select
          id={id}
          className="input"
          value={runId}
          disabled={change.isPending}
          onChange={(event) => setRunId(event.target.value)}
        >
          <option value="">{M.choose}</option>
          {done.map((run) => (
            <option key={run.id} value={run.id}>
              {M.run(
                formatEventTime(run.createdAt),
                run.total,
                (run.counts.NG ?? 0) + (run.counts.REVIEW ?? 0),
              )}
            </option>
          ))}
        </select>
      </div>
      {change.isError && (
        <p role="alert" className="form-error">
          {problem(change.error, M.referenceFailed)}
        </p>
      )}
      <div className="row">
        <Button
          size="sm"
          variant="primary"
          disabled={!runId || change.isPending}
          onClick={() =>
            change.mutate(
              {
                kind: 'reference',
                projectId: reference.projectId,
                runId,
                expectedRunId: reference.runId ?? null,
              },
              { onSuccess: onDone },
            )
          }
        >
          {M.pin}
        </Button>
        <Button size="sm" disabled={change.isPending} onClick={onDone}>
          {M.cancel}
        </Button>
      </div>
    </div>
  );
}

function References({ data }: { data: UpgradeComparisons }) {
  const change = useUpgradeChange();
  const [choosing, setChoosing] = useState<string | null>(null);
  return (
    <>
      <h3 className="h4">{M.referenceTitle}</h3>
      <p className="small muted">{M.referenceLead(data.recentPhotos, data.notPassedPhotos)}</p>
      {change.isError && (
        <p role="alert" className="form-error">
          {problem(change.error, M.referenceFailed)}
        </p>
      )}
      {data.references.length === 0 ? (
        <p className="small muted">{M.noModels}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                {M.referenceCols.map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.references.map((row) => (
                <tr key={row.projectId}>
                  <th scope="row">{row.projectName}</th>
                  <td>
                    {row.runId
                      ? M.pinnedSet(
                          row.photos ?? 0,
                          formatEventTime(row.pinnedAt),
                          row.pinnedBy ?? null,
                        )
                      : M.defaultSet}
                    {row.runId && (
                      <span className="small muted"> · 검사 번호 {row.runId.slice(0, 6)}</span>
                    )}
                    {row.runId && row.readable === false && (
                      <p role="alert" className="prelabel-note warn">
                        {M.referenceUnreadable}
                      </p>
                    )}
                    {choosing === row.projectId && (
                      <RunChoice reference={row} onDone={() => setChoosing(null)} />
                    )}
                  </td>
                  <td>
                    {choosing !== row.projectId && (
                      <div className="row">
                        <Button
                          size="sm"
                          aria-label={M.chooseAria(row.projectName)}
                          onClick={() => setChoosing(row.projectId)}
                        >
                          {M.choose}
                        </Button>
                        {row.runId && (
                          <Button
                            size="sm"
                            aria-label={M.unpinAria(row.projectName)}
                            disabled={change.isPending}
                            onClick={() =>
                              change.mutate({
                                kind: 'reference',
                                projectId: row.projectId,
                                runId: null,
                                expectedRunId: row.runId ?? null,
                              })
                            }
                          >
                            {M.unpin}
                          </Button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** 저장 공간 화면의 업그레이드 대조: 마지막 보고서와 승인, 기준 자료, 되돌리기용 사본. 단일 사용자 설치에는 없다. */
export function UpgradeComparisonCard() {
  const query = useUpgradeComparisons();
  const data = query.data;
  /** 열린 승인 칸. newest: 최신 보고서의 자리에서 열었다. */
  const [forms, setForms] = useState<{ id: string; newest: boolean; sent: boolean }[]>([]);
  /** 승인을 적던 보고서가 바뀌었다. sent: 바뀌기 전에 승인을 보낸 보고서 */
  const [changed, setChanged] = useState<{ sent: string | null } | null>(null);
  const [sending, setSending] = useState<string | null>(null);
  if (data && !data.teamInstall) return null;
  const reports = data?.reports ?? [];
  const [latest, ...earlier] = reports;
  const listed = (id: string) => reports.find((report) => report.id === id);
  // 최신의 자리에서 밀려났거나 목록에서 없어진 보고서의 칸은 닫고, 최신의 칸이었으면 새 보고서의 칸을 대신 연다.
  const lost = latest
    ? forms.filter((form) => form.id !== latest.id && (form.newest || !listed(form.id)))
    : [];
  // 승인을 마친 보고서의 칸은 끝났다. 다음 보고서는 적던 중에 바뀐 것이 아니다.
  const left = forms.filter((form) => !lost.includes(form) && !listed(form.id)?.approval);
  if (latest && lost.length) {
    setChanged({ sent: lost.find((form) => form.sent)?.id ?? null });
    const writing =
      lost.some((form) => form.newest) && latest.result === 'blocked' && !latest.approval;
    setForms(writing ? [...left, { id: latest.id, newest: true, sent: false }] : left);
  } else if (left.length < forms.length) setForms(left);
  const before = changed?.sent ? listed(changed.sent) : undefined;
  const outcome = !before ? 'unknown' : before.approval ? 'recorded' : 'notRecorded';
  const approval = (report: Report, newest: boolean) => {
    const put = (form: { sent: boolean } | null) => {
      setForms((all) => [
        ...all.filter((other) => other.id !== report.id),
        ...(form ? [{ id: report.id, newest, ...form }] : []),
      ]);
      // 바뀌었다는 말은 새 보고서의 칸을 쓰거나 닫을 때까지 남는다.
      if (newest) setChanged(null);
    };
    const reading = query.isFetching ? 'reading' : query.isError ? 'failed' : 'read';
    return (
      <Approval
        key={report.id}
        report={report}
        reading={sending && sending !== report.id ? 'otherSending' : reading}
        open={forms.some((form) => form.id === report.id)}
        setOpen={(open) => put(open ? { sent: false } : null)}
        onSend={() => {
          put({ sent: true });
          setSending(report.id);
        }}
        onAnswer={() => setSending(null)}
      />
    );
  };
  return (
    <section aria-labelledby="upgrade-comparison-title" className="stack">
      <h2 id="upgrade-comparison-title" className="h3">
        {M.title}
      </h2>
      {query.isPending && <LoadingBlock text={M.loading} />}
      {query.isError && (
        <ReadFailure
          block
          standalone
          error={query.error}
          message={problem(query.error, M.failed)}
          onRetry={() => void query.refetch()}
        />
      )}
      {data && (
        <Card pad className="stack backup-facts">
          <p className="small muted">{M.lead}</p>
          <p className="small muted">{M.treatment}</p>
          {(data.unreadable ?? 0) > 0 && (
            <p role="alert" className="prelabel-note warn">
              {M.unreadable(data.unreadable ?? 0)}
            </p>
          )}
          {(data.unreadableProjects ?? []).length > 0 && (
            <p role="alert" className="prelabel-note warn">
              {M.unreadableProjects(data.unreadableProjects ?? [])}
            </p>
          )}
          <h3 className="h4">{M.latest}</h3>
          {changed && latest && (
            <ReportChanged key={'changed-' + latest.id} sent={changed.sent ? outcome : null} />
          )}
          {latest ? (
            <ReportFacts report={latest} />
          ) : (
            !data.unreadable && <p className="small muted">{M.empty}</p>
          )}
          {latest?.result === 'blocked' &&
            (latest.approval ? (
              <p role="status" className="prelabel-note">
                {M.approved}
              </p>
            ) : (
              approval(latest, true)
            ))}
          {earlier.length > 0 && (
            <Fold summary={M.earlierCount(earlier.length)}>
              <div className="stack">
                {earlier.map((report) => (
                  <div key={report.id}>
                    <ReportFacts report={report} />
                    {report.result === 'blocked' && (
                      <>
                        <p className="small">{M.newerReport}</p>
                        {!report.approval && approval(report, false)}
                      </>
                    )}
                  </div>
                ))}
              </div>
            </Fold>
          )}
          <References data={data} />
          {data.kept && (
            <>
              <h3 className="h4">{M.keptTitle}</h3>
              {data.kept.openedAt ? (
                <>
                  <p>{M.kept(data.kept.previous, formatEventTime(data.kept.expiresAt))}</p>
                  <p className="small">{M.keptOpen}</p>
                </>
              ) : (
                <p role="alert" className="prelabel-note warn">
                  {M.keptUnfinished}
                </p>
              )}
              <pre className="mono small table-scroll">{data.kept.command}</pre>
            </>
          )}
        </Card>
      )}
    </section>
  );
}
