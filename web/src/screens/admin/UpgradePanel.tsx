import { upgradeFindings } from '../../domain/upgradeFindings';
import { num } from '../../domain/num';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import { useUpgradeCheck, useUpgradeReadiness } from '../../api/setupHooks';
import type { UpgradeReadiness } from '../../api/setup';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { LoadingBlock } from '../../components/StateMessage';
import { formatEventTime, formatGiB } from '../../domain/format';
import { care as C, upgrade as M } from '../../messages.serverCare';
import { ReadFailure } from '../StorageReadNotice';
import { helpPath } from '../help/manual';
import { useRunningVersion } from './AdminSummary';
import { Command } from './CareForm';
import { UpgradeComparisonCard } from './UpgradeComparisonCard';

const short = (revision: string | null | undefined) => revision?.slice(0, 12) ?? M.unknown;

/** 업그레이드 전 상태와 사전 점검, 서버에서 실행할 명령. 이 화면은 서비스를 멈추거나 데이터를 바꾸지 않는다. */
export function UpgradePanel() {
  const readiness = useUpgradeReadiness();
  const v = readiness.data;
  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      <p>
        <Link className="link" to={helpPath('administrator', '업그레이드-준비')}>
          {M.guide}
        </Link>
      </p>
      {readiness.isPending && <LoadingBlock text={M.loading} />}
      {readiness.isError && (
        <ReadFailure
          block
          standalone
          error={readiness.error}
          message={readiness.error instanceof ApiError ? readiness.error.message : M.failed}
          onRetry={() => void readiness.refetch()}
        />
      )}
      {v && (
        <>
          <State v={v} />
          <Check v={v} />
          <Steps v={v} />
        </>
      )}
      <UpgradeComparisonCard />
    </div>
  );
}

function State({ v }: { v: UpgradeReadiness }) {
  const work = v.runningWork;
  const total = (work.training ?? 0) + (work.inspections ?? 0) + (work.other ?? 0);
  const last = formatEventTime(v.lastBackupAt);
  const version = useRunningVersion();
  return (
    <section className="stack" aria-labelledby="upgrade-state">
      <h2 id="upgrade-state" className="h3">
        {M.stateTitle}
      </h2>
      <Card pad className="stack backup-facts">
        <table className="data-table">
          <tbody>
            <tr>
              <th scope="row">{M.version}</th>
              <td>{version || short(v.runningRevision ?? v.installedRevision)}</td>
            </tr>
            <tr>
              <th scope="row">{M.folder}</th>
              <td className="mono folder-path">{v.folder}</td>
            </tr>
            <tr>
              <th scope="row">{M.data}</th>
              <td className="mono folder-path">{v.dataFolder}</td>
            </tr>
            {v.checkout && (
              <tr>
                <th scope="row">{M.changes}</th>
                <td>
                  {v.localChanges == null
                    ? M.unknown
                    : v.localChanges
                      ? M.changesSome(v.localChanges)
                      : M.changesNone}
                </td>
              </tr>
            )}
            <tr>
              <th scope="row">{M.space}</th>
              <td>{M.spaceValue(formatGiB(v.freeBytes), formatGiB(v.minimumFreeBytes))}</td>
            </tr>
            <tr>
              <th scope="row">{M.backup}</th>
              <td>{last ?? M.backupNone}</td>
            </tr>
            <tr>
              <th scope="row">{M.work}</th>
              <td>{total ? M.workValue(work) : M.workNone}</td>
            </tr>
          </tbody>
        </table>
        {!v.checkout && <p className="prelabel-note">{M.bundle}</p>}
        {v.maintenanceRunning && <p className="prelabel-note warn">{M.maintenance}</p>}
        {!!v.runningRevision &&
          !!v.installedRevision &&
          v.runningRevision !== v.installedRevision && (
            <p className="prelabel-note warn">{M.installed(short(v.installedRevision))}</p>
          )}
        {!!v.localChanges && <p className="prelabel-note warn">{M.changesNote}</p>}
        {v.lastBackupBytes == null ? (
          <p className="prelabel-note warn">{M.spaceUnknown}</p>
        ) : (
          v.freeBytes - v.lastBackupBytes < v.minimumFreeBytes && (
            <p className="prelabel-note warn">{M.spaceLow(formatGiB(v.lastBackupBytes))}</p>
          )
        )}
        {!!work.training && <p className="prelabel-note warn">{M.workNote}</p>}
      </Card>
    </section>
  );
}

function Check({ v }: { v: UpgradeReadiness }) {
  const run = useUpgradeCheck();
  const c = v.check;
  const lines = c?.lines ?? [];
  const current = v.runningRevision ?? v.installedRevision;
  return (
    <section className="stack" aria-labelledby="upgrade-check">
      <h2 id="upgrade-check" className="h3">
        {M.checkTitle}
      </h2>
      <Card pad className="stack">
        <p className="small muted">{M.checkLead}</p>
        {!c && <p className="small">{M.checkNone}</p>}
        {c?.state === 'running' && <p role="status">{M.checkRunning}</p>}
        {c && c.state !== 'running' && (
          <p className="small muted">
            {M.checkAt} · {C.by(c.by, formatEventTime(c.finishedAt ?? c.startedAt))}
          </p>
        )}
        {c?.state === 'failed' && (
          <FormError>
            {M.checkFailed} {c.error}
          </FormError>
        )}
        {c?.state === 'succeeded' && (
          <>
            {(c.revision ?? null) !== (current ?? null) && (
              <p className="prelabel-note warn">{M.checkOther}</p>
            )}
            <p>
              <strong>
                {lines.length ? M.checkFindings(lines.length + (c.omitted ?? 0)) : M.checkOk}
              </strong>
            </p>
            {lines.length > 0 && (
              <ul className="care-findings small">
                {upgradeFindings(lines).map(({ title, paths }, index) => (
                  <li key={index}>
                    {title}
                    {paths.length > 0 && (
                      <details>
                        <summary>폴더 {num(paths.length)}개 · 경로 보기</summary>
                        <ul>
                          {paths.map((path, i) => (
                            <li key={i}>{path}</li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {!!c.omitted && <p className="small">{M.checkOmitted(c.omitted)}</p>}
            {c.needsAcknowledgement && <p className="prelabel-note warn">{M.checkAck}</p>}
          </>
        )}
        {run.error && (
          <FormError>{run.error instanceof ApiError ? run.error.message : C.failed}</FormError>
        )}
        <div>
          <Button
            size="sm"
            variant="primary"
            disabled={run.isPending || c?.state === 'running'}
            onClick={() => run.mutate()}
          >
            {M.checkRun}
          </Button>
        </div>
      </Card>
    </section>
  );
}

function Steps({ v }: { v: UpgradeReadiness }) {
  const c = v.commands;
  return (
    <section className="stack" aria-labelledby="upgrade-steps">
      <h2 id="upgrade-steps" className="h3">
        {M.stepsTitle}
      </h2>
      <p className="small muted">{M.stepsLead}</p>
      <Card pad className="stack">
        <h3 className="h4">{M.bundleTitle}</h3>
        <p>{M.bundleCheck}</p>
        <Command text={c.bundleCheck} label={M.bundleTitle} />
      </Card>
      <Card pad className="stack">
        <h3 className="h4">{M.restoreTitle}</h3>
        <p>{M.restore}</p>
        <Command text={c.restore} label={M.restoreTitle} />
      </Card>
      {c.upgrade && (
        <Card pad className="stack">
          <h3 className="h4">{M.upgradeTitle}</h3>
          <p>{M.pause}</p>
          <Command text={c.pauseSchedule} label={M.pause} />
          <p>{M.run}</p>
          <Command text={c.upgrade} label={M.upgradeTitle} />
          <p>{M.resume}</p>
          <Command text={c.resumeSchedule} label={M.resume} />
        </Card>
      )}
      {v.checkout && (
        <Card pad className="stack">
          <h3 className="h4">{M.rollbackTitle}</h3>
          {c.rollback ? (
            <>
              <p>{M.rollback(v.rollbackPrevious ?? '', v.rollbackArchive)}</p>
              <Command text={c.rollback} label={M.rollbackTitle} />
            </>
          ) : (
            <p className="small">{M.rollbackNone}</p>
          )}
        </Card>
      )}
    </section>
  );
}
