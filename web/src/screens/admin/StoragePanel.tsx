import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  useReindexPhotos,
  useVerifyPhotos,
  type TransferProgress,
  useProjectDisk,
  useProjects,
  useRetention,
  useServerDisk,
  useSetRetention,
  type ApiError,
  type DiskReport,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { LoadingBlock } from '../../components/StateMessage';
import { formatGiB } from '../../domain/format';
import { lifecycle } from '../../messages.lifecycle';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { durationText, record } from '../../messages.record';

const M = lifecycle.disk;
const R = lifecycle.retention;

export function StoragePanel() {
  const server = useServerDisk();
  const projects = useProjects();
  // 학습 실패 화면의 `저장 공간 열기`는 그 프로젝트를 골라 둔 채로 연다 (?project=)
  const [params] = useSearchParams();
  const [projectId, setProjectId] = useState(params.get('project') ?? '');
  useEffect(() => {
    if (!projectId && projects.data?.[0]) setProjectId(projects.data[0].id);
  }, [projects.data, projectId]);

  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      <section aria-labelledby="disk-server">
        <h2 id="disk-server" className="h3">
          {M.server}
        </h2>
        {server.isPending && <LoadingBlock text={M.loading} />}
        {server.isError && <p role="alert">{M.failed}</p>}
        {server.data && <DiskCard report={server.data} />}
      </section>
      <section aria-labelledby="disk-project" className="stack">
        <h2 id="disk-project" className="h3">
          {M.project}
        </h2>
        {projects.data?.length === 0 && <p className="muted">{M.noProjects}</p>}
        {!!projects.data?.length && (
          <label className="row">
            <span className="small">{M.projectPick}</span>
            <select
              className="select"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
            >
              {projects.data.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {projectId && <ProjectStorage key={projectId} projectId={projectId} />}
      </section>
    </div>
  );
}

function ProjectStorage({ projectId }: { projectId: string }) {
  const disk = useProjectDisk(projectId);
  return (
    <>
      {disk.isPending && <LoadingBlock text={M.loading} />}
      {disk.isError && <p role="alert">{M.failed}</p>}
      {disk.data && <DiskCard report={disk.data} />}
      <OriginalsCard projectId={projectId} />
      <RetentionCard projectId={projectId} />
    </>
  );
}

function DiskCard({ report }: { report: DiskReport }) {
  // 서버는 네 분류를 항상 주지만 스키마는 선택 필드로 선언한다 (audit 8-1). 없으면 0으로 읽는다.
  const b = report.bytes;
  const rows: [string, number][] = [
    [M.photos, b.photos ?? 0],
    [M.models, b.models ?? 0],
    [M.runs, b.runs ?? 0],
    [M.caches, b.caches ?? 0],
  ];
  const used = rows.reduce((sum, [, n]) => sum + n, 0);
  const nearlyFull = report.freeBytes < report.minimumFreeBytes;
  return (
    <Card pad className="stack disk-card">
      <table className="data-table">
        <tbody>
          {rows.map(([label, n]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{formatGiB(n)}</td>
            </tr>
          ))}
          <tr>
            <th scope="row">{M.sum}</th>
            <td>{formatGiB(used)}</td>
          </tr>
        </tbody>
      </table>
      <ProgressBar
        value={report.totalBytes ? 1 - report.freeBytes / report.totalBytes : 0}
        label={`${M.total} ${formatGiB(report.totalBytes)} · ${M.free} ${formatGiB(report.freeBytes)}`}
      />
      <p className="small">
        {M.total} {formatGiB(report.totalBytes)} · {M.free} {formatGiB(report.freeBytes)} ·{' '}
        {M.minimum} {formatGiB(report.minimumFreeBytes)}
      </p>
      {nearlyFull ? (
        <p role="alert" className="prelabel-note warn">
          {M.nearlyFull(formatGiB(report.freeBytes), formatGiB(report.minimumFreeBytes))}
        </p>
      ) : (
        <p className="small muted">
          {M.healthy(formatGiB(report.freeBytes), formatGiB(report.minimumFreeBytes))}
        </p>
      )}
    </Card>
  );
}

function RetentionCard({ projectId }: { projectId: string }) {
  const retention = useRetention(projectId);
  const save = useSetRetention(projectId);
  const keep = retention.data?.keepRecentModels ?? null;
  const [on, setOn] = useState(false);
  const [count, setCount] = useState('3');
  useEffect(() => {
    if (retention.data) {
      setOn(keep !== null);
      if (keep !== null) setCount(String(keep));
    }
  }, [retention.data, keep]);
  const n = Number(count);
  const valid = !on || (Number.isInteger(n) && n >= 1);
  return (
    <Card pad className="stack" aria-labelledby="retention-title">
      <h3 id="retention-title">{R.title}</h3>
      <p className="small muted">{R.lead}</p>
      {retention.isPending && <LoadingBlock text={M.loading} />}
      {retention.data && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) save.mutate({ keepRecentModels: on ? n : null });
          }}
        >
          <label className="radio-line">
            <input type="radio" name="retention" checked={!on} onChange={() => setOn(false)} />{' '}
            {R.off}
          </label>
          <label className="radio-line">
            <input type="radio" name="retention" checked={on} onChange={() => setOn(true)} /> {R.on}
          </label>
          {on && (
            <label className="row">
              <span className="small">{R.count}</span>
              <input
                type="number"
                min={1}
                step={1}
                value={count}
                onChange={(e) => setCount(e.target.value)}
                aria-invalid={!valid}
              />
            </label>
          )}
          {!valid && <p role="alert">{R.invalid}</p>}
          <div className="row">
            <Button type="submit" size="sm" disabled={!valid || save.isPending}>
              {R.save}
            </Button>
          </div>
          <p className="small muted" role="status">
            {save.isSuccess ? `${R.saved} ` : ''}
            {(save.data?.keepRecentModels ?? keep) === null
              ? R.offNote
              : R.onNote((save.data?.keepRecentModels ?? keep) as number)}
          </p>
        </form>
      )}
      {(save.error ?? retention.error) && (
        <p role="alert">
          {((save.error ?? retention.error) as ApiError | null)?.message ?? M.failed}
        </p>
      )}
    </Card>
  );
}

const O = record.originals;

/**
 * 사진 원본: 기존 프로젝트를 처음 열면 서버가 사진 원본을 보관 저장소로 옮긴다(백그라운드). 그 진행을 조용한 한 줄로,
 * 그리고 원본 확인에 실패했을 때 고치는 길(사진 폴더 확인 → 재색인)을 둔다. 작업자의 화면에는 나오지 않는다.
 */
function OriginalsCard({ projectId }: { projectId: string }) {
  const retention = useRetention(projectId);
  const verify = useVerifyPhotos(projectId);
  const reindex = useReindexPhotos(projectId);
  const [confirm, setConfirm] = useState(false);
  const transfer = retention.data?.originalTransfer;
  const error = verify.error ?? reindex.error;
  return (
    <Card pad className="stack" aria-labelledby="originals-title">
      <h3 id="originals-title">{O.title}</h3>
      <p className="small muted">{O.lead}</p>
      {transfer && <TransferLine transfer={transfer} />}
      <div className="row">
        <Button
          size="sm"
          disabled={verify.isPending || reindex.isPending}
          onClick={() => verify.mutate()}
        >
          {verify.isPending ? O.verifying : O.verify}
        </Button>
        <Button
          size="sm"
          disabled={verify.isPending || reindex.isPending}
          onClick={() => setConfirm(true)}
        >
          {reindex.isPending ? O.reindexing : O.reindex}
        </Button>
      </div>
      {(verify.data || reindex.data) && !error && (
        <p className="small form-ok" role="status">
          {reindex.data ? O.reindexed(reindex.data.indexed) : O.verified(verify.data!.verified)}
        </p>
      )}
      {error && <FormError>{(error as ApiError).message ?? M.failed}</FormError>}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={O.reindexTitle}
        body={O.reindexBody}
        keepLabel={O.keep}
        confirmLabel={O.reindexConfirm}
        onConfirm={() => {
          verify.reset();
          reindex.mutate();
        }}
      />
    </Card>
  );
}

function TransferLine({ transfer: t }: { transfer: TransferProgress }) {
  const failed = Object.keys(t.failures);
  const num = (n: number) => n.toLocaleString('ko-KR');
  if (t.state === 'running')
    return (
      <p className="originals-line small" role="status">
        {O.running(num(t.checked), num(t.total))}
        {t.estimatedSeconds ? O.left(durationText(t.estimatedSeconds)) : ''}
      </p>
    );
  if (t.state === 'partial' || failed.length > 0)
    return (
      <div className="stack-sm">
        <p className="originals-line small warn-text" role="status">
          {O.partial(failed.length)}
        </p>
        <details className="adv">
          <summary>{O.failedList}</summary>
          <div className="body">
            <ul className="integrity-list small mono">
              {failed.slice(0, 20).map((name) => (
                <li key={name}>{name}</li>
              ))}
            </ul>
          </div>
        </details>
      </div>
    );
  return (
    <p className="originals-line small muted" role="status">
      {t.state === 'done' ? O.done : O.queued}
    </p>
  );
}
