import { Fragment, useContext, useEffect, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import {
  usePreviewPhotoReindex,
  useReindexPhotos,
  useVerifyPhotos,
  type TransferProgress,
  useProjectDisk,
  useProject,
  useProjects,
  useRetention,
  useServerDisk,
  useSetRetention,
  ApiError,
  type DiskReport,
  useRelease,
} from '../../api';
import { useBackups, useCopyReports, useCopyRetention } from '../../api/setupHooks';
import { storageWarning } from '../../api/storageWarning';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { ErrorBlock, LoadingBlock, RetryNotice } from '../../components/StateMessage';
import { notOffered, ReadFailure } from '../StorageReadNotice';
import { SharedReadCode } from '../sharedReadCode';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { BackupCard } from './BackupCard';
import { LineOriginalsCard } from './LineOriginalsCard';
import { CopyReportCard } from './CopyReportCard';
import { CopyRetentionCard } from './CopyRetentionCard';
import { useSettingsAnchor } from './useSettingsAnchor';
import {
  diskCapacity,
  diskRate,
  diskSize,
  exactSize,
  knownSize,
  lifecycle,
} from '../../messages.lifecycle';
import { copyReports } from '../../messages.adminSetup';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { durationText, record } from '../../messages.record';
import { lineOriginals } from '../../messages.lineOriginals';
import { reviewedReindex } from '../../domain/reindex';

const M = lifecycle.disk;
const R = lifecycle.retention;
const BACKUP = '#backup-title';

export function StoragePanel() {
  const backups = useBackups();
  const server = useServerDisk();
  const copies = useCopyReports();
  const { hash, search } = useLocation();
  const projects = useProjects();
  const [params, setParams] = useSearchParams();
  const [initial, setInitial] = useState('');
  // A link to a deleted or inaccessible project must never operate on the new first row.
  const linked = params.get('project');
  const requested = linked ?? initial;
  useEffect(() => {
    if (linked === null && !initial && projects.data?.[0] && !projects.isError) {
      setInitial(projects.data[0].id);
    }
  }, [projects.data, projects.isError, linked, initial]);
  const project = projects.data?.find((p) => p.id === requested);
  const projectId = project?.id;
  const target = useProject(projectId);
  const name =
    target.isSuccess && !target.isFetching && target.data.id === projectId
      ? target.data.name
      : undefined;
  const kept = useCopyRetention();
  const projectDisk = useProjectDisk(projectId);
  const retention = useRetention(projectId);
  // 여러 조회가 함께 실패하면 실패 상자는 맨 위에 하나만 두고, 구역마다 읽지 못한 것만 한 줄로 적는다.
  // 공간 부족(507)은 관리 화면 위쪽의 공통 안내가 맡는다.
  const failed = [server, kept, copies, projects, projectDisk, retention].filter(
    ({ error }) => error && !storageWarning(error) && !notOffered(error),
  );
  const together = failed.length > 1;
  const missing = (linked !== null || !!initial) && !projectId;
  const requestedMissing = projects.isError || (projects.isSuccess && missing);
  const missingHeading = hash === '#retention-title' ? 'retention-title' : 'originals-title';
  useSettingsAnchor(missingHeading, requestedMissing);

  // 백업은 따로 연다. 주소의 #backup-title이 고르므로 이전 링크도 그대로 백업을 연다.
  const parts = (
    <nav className="subnav" aria-label={M.parts}>
      <Link to={{ search, hash: '' }} aria-current={hash === BACKUP ? undefined : 'page'}>
        {M.capacityPart}
      </Link>
      <Link to={{ search, hash: BACKUP }} aria-current={hash === BACKUP ? 'page' : undefined}>
        {M.backupPart}
      </Link>
    </nav>
  );
  if (hash === BACKUP)
    return (
      <div className="stack" data-storage-panel>
        {parts}
        <BackupCard />
      </div>
    );
  return (
    <div className="stack" data-storage-panel>
      {parts}
      {together && (
        <ErrorBlock
          message={M.failed}
          onRetry={() => failed.forEach((read) => void read.refetch())}
        />
      )}
      <SharedReadCode.Provider
        value={together ? (error) => failed.some((read) => read.error === error) : null}
      >
        <section aria-labelledby="disk-server" className="stack">
          <h2 id="disk-server" className="h3">
            {M.server}
          </h2>
          {server.isPending && <LoadingBlock text={M.loading} />}
          {server.isError ? (
            <ReadFailure
              block={!storageWarning(server.error)}
              error={server.error}
              message={together ? M.serverFailed : M.failed}
              onRetry={() => void server.refetch()}
            />
          ) : (
            server.data && (
              <DiskCard
                server
                report={server.data}
                afterUpgrade={server.data.afterUpgrade}
                unavailable={server.data.unavailableProjects}
                asked={copies.data?.items.reduce(
                  (sum, { question }) =>
                    sum + (question && question.confirmedAt == null ? question.count : 0),
                  0,
                )}
                retry={() => void server.refetch()}
              />
            )
          )}
        </section>
        <CopyRetentionCard team={Boolean(backups.data?.teamInstall)} />
        <CopyReportCard team={Boolean(backups.data?.teamInstall)} />
        <section aria-labelledby="disk-project" className="stack">
          <h2 id="disk-project" className="h3">
            {requestedMissing ? (
              <span id={missingHeading} tabIndex={-1}>
                {M.project}
              </span>
            ) : (
              M.project
            )}
          </h2>
          {projects.isPending && <LoadingBlock text={M.projectsLoading} />}
          {projects.isError && (
            <ReadFailure
              block={!storageWarning(projects.error)}
              error={projects.error}
              message={M.projectsFailed}
              onRetry={() => void projects.refetch()}
            />
          )}
          {projects.isSuccess && (
            <>
              {missing && (
                <RetryNotice message={M.notFound} onRetry={() => void projects.refetch()} />
              )}
              {!projects.data.length && <p className="muted">{M.noProjects}</p>}
              {!!projects.data.length && (
                <label className="row">
                  <span className="small">{M.projectPick}</span>
                  <select
                    className="select"
                    value={projectId ?? ''}
                    onChange={(e) => {
                      const next = new URLSearchParams(params);
                      next.set('project', e.target.value);
                      setParams(next, { replace: true, preventScrollReset: true });
                    }}
                  >
                    {!projectId && (
                      <option disabled value="">
                        {M.select}
                      </option>
                    )}
                    {projects.data.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.id === projectId
                          ? (name ?? (target.isError ? M.missing : M.targetLoading))
                          : p.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {project && target.isError && (
                <ReadFailure
                  error={target.error}
                  message={M.targetFailed}
                  onRetry={() => void target.refetch()}
                />
              )}
              {project && (
                <ProjectStorage key={project.id} projectId={project.id} projectName={name} />
              )}
            </>
          )}
        </section>
      </SharedReadCode.Provider>
    </div>
  );
}

function ProjectStorage({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string | undefined;
}) {
  const { line } = useRelease();
  const disk = useProjectDisk(projectId);
  const shared = useContext(SharedReadCode);
  const retention = useRetention(projectId);
  useSettingsAnchor('originals-title', !disk.isPending && !retention.isPending);
  useSettingsAnchor('retention-title', !disk.isPending && !retention.isPending);
  return (
    <>
      {disk.isPending && <LoadingBlock text={M.loading} />}
      {disk.isError ? (
        <ReadFailure
          block={!storageWarning(disk.error)}
          error={disk.error}
          message={shared?.(disk.error) ? M.projectFailed : M.failed}
          onRetry={() => void disk.refetch()}
        />
      ) : (
        disk.data && (
          <DiskCard
            report={disk.data}
            unavailable={disk.data.unavailableProjects}
            retry={() => void disk.refetch()}
          />
        )
      )}
      <OriginalsCard
        projectId={projectId}
        projectName={projectName}
        transfer={retention.isSuccess ? retention.data.originalTransfer : undefined}
      />
      {line && (
        <LineOriginalsCard key={projectId} projectId={projectId} targetKnown={!!projectName} />
      )}
      <RetentionCard projectId={projectId} retention={retention} targetKnown={!!projectName} />
    </>
  );
}

/** Tables count managed files. The meter describes the entire underlying volume. */
function DiskCard({
  report,
  server = false,
  afterUpgrade,
  unavailable = 0,
  asked = 0,
  retry,
}: {
  report: DiskReport;
  server?: boolean;
  afterUpgrade?: string | null;
  unavailable?: number;
  /** 확인을 기다리느라 지우지 못한 사본의 수 */
  asked?: number;
  retry: () => void;
}) {
  const b = report.bytes;
  const { line } = useRelease();
  const rows: [string, number][] = [
    [M.photos, b?.photos],
    [M.models, b?.models],
    [M.runs, b?.runs],
    // 라인 연동이 없는 버전에서는 이전 버전이 남긴 사진이 있을 때만 적는다. 합계는 늘 모든 줄의 합이다.
    ...(line || b?.linePhotos !== 0
      ? [[lineOriginals.diskRow, b?.linePhotos] satisfies [string, number]]
      : []),
    [M.caches, b?.caches],
  ];
  const complete = rows.every(([, n]) => knownSize(n));
  const used = complete ? rows.reduce((sum, [, n]) => sum + n, 0) : NaN;
  const { total, free, minimum, ratio, lowSpace } = diskCapacity(report);
  const rate = diskRate(ratio);
  const sumLabel = unavailable > 0 ? M.subtotal : M.sum;
  const details: [string, number][] = [
    [M.total, report.totalBytes],
    [M.free, report.freeBytes],
    [M.minimum, report.minimumFreeBytes],
    ...rows,
    [sumLabel, used],
  ];
  const usage = ratio === null ? M.volumeUnknown : M.volume(rate);
  const capacity = (
    <>
      <h3 className="h4">{usage}</h3>
      {ratio !== null && <ProgressBar value={ratio} label={usage} valueText={rate} />}
      <p className="small">
        {M.total} {total} · {M.free} {free} · {M.minimum} {minimum}
      </p>
      {lowSpace === false && <p className="small muted">{M.healthy}</p>}
    </>
  );
  return (
    <Card pad className="stack disk-card">
      {lowSpace && (
        <div role="alert" className="prelabel-note warn stack-sm">
          <p>{M.nearlyFull(free, minimum)}</p>
          {afterUpgrade && <p>{afterUpgrade}</p>}
          {asked > 0 && (
            <p>
              {copyReports.lowSpace(asked)}{' '}
              <Link className="link" to="#copy-reports-title">
                {copyReports.lowSpaceLink}
              </Link>
            </p>
          )}
        </div>
      )}
      {unavailable > 0 && (
        <RetryNotice message={M.unavailableProjects(unavailable)} onRetry={retry} />
      )}
      {(!knownSize(used) || ratio === null || lowSpace === null) && (
        <RetryNotice message={M.incomplete} onRetry={retry} />
      )}
      {server && capacity}
      <table className="data-table">
        <caption>{server ? M.allProjects : M.selectedProject}</caption>
        <tbody>
          {rows.map(([label, n]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td className="num">{diskSize(n)}</td>
            </tr>
          ))}
          <tr>
            <th scope="row">{sumLabel}</th>
            <td className="num">
              <strong>{diskSize(used)}</strong>
            </td>
          </tr>
        </tbody>
      </table>
      {!server && (
        <details className="adv" open={lowSpace !== false || ratio === null}>
          <summary>{M.projectVolume}</summary>
          <div className="body stack">{capacity}</div>
        </details>
      )}
      <details className="adv">
        <summary>{M.calculation}</summary>
        <div className="body stack-sm">
          <p className="small muted">
            {M.units} {M.usage}
          </p>
          <dl className="facts-list small">
            {details.map(([label, bytes]) => (
              <Fragment key={label}>
                <dt>{label}</dt>
                <dd className="num">{exactSize(bytes)}</dd>
              </Fragment>
            ))}
          </dl>
        </div>
      </details>
    </Card>
  );
}

type PolicyEdit = { previous: number | null; on: boolean; count: string };
function RetentionCard({
  projectId,
  retention,
  targetKnown,
}: {
  projectId: string;
  targetKnown: boolean;
  retention: ReturnType<typeof useRetention>;
}) {
  const save = useSetRetention(projectId);
  const keep = retention.data?.keepRecentModels;
  const [draft, setDraft] = useState<PolicyEdit | null>(null);
  const current = draft ?? { on: keep != null, count: String(keep ?? 3), previous: keep ?? null };
  const { on, count, previous } = current;
  const n = Number(count);
  const valid = !on || (Number.isInteger(n) && n >= 1 && n <= 1000);
  const next = on ? n : null;
  const storedZero = keep === 0 && on && count === '0';
  const edited = !!draft && ((!valid && !storedZero) || next !== previous);
  const stale =
    (draft && keep !== undefined && previous !== keep) ||
    (save.error instanceof ApiError && save.error.code === 'retention_changed');
  const disabled =
    !targetKnown || save.isPending || retention.isError || !!stale || keep === undefined;
  const edit = (change: Partial<Pick<PolicyEdit, 'on' | 'count'>>) => {
    save.reset();
    setDraft({ ...current, ...change });
  };
  const reload = async () => {
    const result = await retention.refetch();
    if (result.isError || result.data?.keepRecentModels === undefined) return;
    save.reset();
    setDraft(null);
  };
  const canSave = edited && valid && !disabled;
  return (
    <Card pad className="stack" aria-labelledby="retention-title" {...cardHelpProps('retention')}>
      <div className="row between">
        <h3 id="retention-title" tabIndex={-1}>
          {R.title}
        </h3>
        <CardHelpLink card="retention" />
      </div>
      <p className="small muted">{R.lead}</p>
      {retention.isPending && <LoadingBlock text={R.loading} />}
      {(retention.isError || (retention.isSuccess && keep === undefined)) && (
        <ReadFailure
          block={!storageWarning(retention.error)}
          error={retention.error}
          message={R.failed}
          onRetry={() => void retention.refetch()}
        />
      )}
      {retention.data && keep !== undefined && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (canSave)
              save.mutate(
                { retention: { keepRecentModels: next }, previous },
                { onSuccess: () => setDraft(null) },
              );
          }}
        >
          {keep === 0 && (
            <p className="prelabel-note warn" role="alert">
              {R.zero}
            </p>
          )}
          <label className="radio-line">
            <input
              type="radio"
              name="retention"
              checked={!on}
              disabled={disabled}
              onChange={() => edit({ on: false })}
            />{' '}
            {R.off}
          </label>
          <label className="radio-line">
            <input
              type="radio"
              name="retention"
              checked={on}
              disabled={disabled}
              onChange={() => edit({ on: true })}
            />{' '}
            {R.on}
          </label>
          {on && (
            <label className="row">
              <span className="small">{R.count}</span>
              <input
                className="input num"
                type="number"
                min={1}
                max={1000}
                step={1}
                disabled={disabled}
                value={count}
                onChange={(e) => edit({ count: e.target.value })}
                aria-invalid={!valid && !storedZero}
              />
            </label>
          )}
          {!valid && !storedZero && <p role="alert">{n > 1000 ? R.tooMany : R.invalid}</p>}
          {stale && (
            <div className="row warn" role="alert">
              <span>{R.stale}</span>
              <Button size="sm" disabled={retention.isFetching} onClick={() => void reload()}>
                {R.reload}
              </Button>
            </div>
          )}
          <div className="row">
            <Button type="submit" size="sm" variant="primary" disabled={!canSave}>
              {R.save}
            </Button>
            {!stale && retention.isSuccess && (
              <p className="small muted" role="status">
                {save.isPending
                  ? R.saving
                  : edited
                    ? R.edited
                    : save.isSuccess && save.data?.keepRecentModels === keep
                      ? R.saved
                      : ''}{' '}
                {keep === null ? R.offNote : keep > 0 ? R.onNote(keep) : null}
              </p>
            )}
          </div>
        </form>
      )}
      {save.error && !stale && <FormError>{save.error.message ?? M.failed}</FormError>}
    </Card>
  );
}

const O = record.originals;

/**
 * 사진 원본: 기존 프로젝트를 처음 열면 서버가 사진 원본을 보관 저장소로 옮긴다(백그라운드). 그 진행을 조용한 한 줄로,
 * 그리고 원본 확인에 실패했을 때 고치는 길(사진 폴더 확인 → 재색인)을 둔다. 작업자의 화면에는 나오지 않는다.
 */
function OriginalsCard({
  projectId,
  projectName,
  transfer,
}: {
  projectId: string;
  projectName: string | undefined;
  transfer: TransferProgress | undefined;
}) {
  const verify = useVerifyPhotos(projectId);
  const reindex = useReindexPhotos(projectId);
  const preview = usePreviewPhotoReindex(projectId);
  const busy = !projectName || verify.isPending || reindex.isPending || preview.isPending;
  const plan = projectName && reviewedReindex(preview.data, projectName) ? preview.data : null;
  const error = verify.error ?? preview.error ?? reindex.error;
  const newIds = reindex.isSuccess ? reindex.variables.added + reindex.variables.changed : 0;
  const liveError = error instanceof ApiError && error.code === 'photo_integrity';
  return (
    <Card pad className="stack" aria-labelledby="originals-title" {...cardHelpProps('originals')}>
      <div className="row between">
        <h3 id="originals-title" tabIndex={-1}>
          {O.title}
        </h3>
        <CardHelpLink card="originals" />
      </div>
      {projectName && (
        <p className="small">
          <bdi>{O.project(projectName, projectId)}</bdi>
        </p>
      )}
      <p className="small muted">{O.lead}</p>
      {transfer && <TransferLine transfer={transfer} />}
      <div className="row">
        <Button
          size="sm"
          disabled={busy}
          onClick={() => {
            reindex.reset();
            preview.reset();
            verify.mutate();
          }}
        >
          {verify.isPending ? O.verifying : O.verify}
        </Button>
        <Button
          size="sm"
          disabled={busy}
          onClick={() => {
            verify.reset();
            reindex.reset();
            if (projectName) preview.mutate(projectName);
          }}
        >
          {reindex.isPending ? O.reindexing : preview.isPending ? O.previewing : O.reindex}
        </Button>
      </div>
      {(verify.data || reindex.data) && !error && (
        <p className="small form-ok" role="status">
          {reindex.data ? O.reindexed(reindex.data.indexed) : O.verified(verify.data!.verified)}
        </p>
      )}
      {newIds > 0 && !error && (
        <p className="small">
          {O.next(newIds)}{' '}
          <Link className="link" to={'/p/' + encodeURIComponent(projectId) + '/data'}>
            {O.photos}
          </Link>
        </p>
      )}
      {error && (
        <FormError>{liveError ? O.changed : ((error as ApiError).message ?? M.failed)}</FormError>
      )}
      {preview.isSuccess && !plan && <FormError>{O.incompletePlan}</FormError>}
      {plan && (
        <ConfirmDialog
          {...cardHelpProps('originals')}
          open
          onOpenChange={(open) => {
            if (!open) preview.reset();
          }}
          title={O.reindexTitle}
          body={
            <span className="stack">
              <bdi>{O.project(plan.projectName, projectId)}</bdi>
              <strong>{O.total(plan)}</strong>
              <span className={plan.missing || plan.changed ? 'warn-text' : ''}>
                {O.changes(plan)}
              </span>
              <span>{O.effects(plan)}</span>
              {plan.added > 0 && plan.missing > 0 && <span>{O.movement}</span>}
              <strong>{O.check(plan)}</strong>
            </span>
          }
          keepLabel={O.keep}
          confirmLabel={O.reindexConfirm}
          onConfirm={() => reindex.mutate(plan)}
        />
      )}
    </Card>
  );
}

function TransferLine({ transfer: t }: { transfer: TransferProgress }) {
  const failed = Object.keys(t.failures ?? {});
  const [shown, setShown] = useState(20);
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
          {failed.length ? O.partial(failed.length) : O.incomplete}
        </p>
        {failed.length > 0 && (
          <details className="adv">
            <summary>{O.failedList}</summary>
            <div className="body">
              <ul className="integrity-list small mono">
                {failed.slice(0, shown).map((name) => (
                  <li key={name}>{name}</li>
                ))}
              </ul>
              {shown < failed.length && (
                <Button size="sm" onClick={() => setShown((n) => n + 20)}>
                  {O.more(failed.length - shown)}
                </Button>
              )}
            </div>
          </details>
        )}
      </div>
    );
  return (
    <p className="originals-line small muted" role="status">
      {t.state === 'done' ? O.done : t.state === 'queued' ? O.queued : O.incomplete}
    </p>
  );
}
