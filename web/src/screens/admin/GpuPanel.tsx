import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ApiError,
  useCanAdminister,
  useGpus,
  useServerQueue,
  useSetGpuSettings,
  type GPUDevice,
  type GPUInventory,
  type GPUSettings,
  type QueueJob,
  type QueueReservation,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { LoadingBlock } from '../../components/StateMessage';
import { actionProblem } from '../../api/storageWarning';
import { ActionMessage, ReadFailure } from '../StorageReadNotice';
import { gpu as G } from '../../messages.line';
import { DeviceProblemNote } from '../../components/TrainingNotices';
import { gpuSetup as S } from '../../messages.adminSetup';
import { QueueReservations } from './QueueReservations';
import { useSettingsAnchor } from './useSettingsAnchor';
import { formatShortId } from '../../domain/format';
import { trainingGpus } from '../../domain/trainingGpus';
import { serverQueueTitle } from '../../messages.sfStart';

const mib = (n: number) => (n > 0 && n < 1024 ? G.memoryUnit(n) : `${(n / 1024).toFixed(1)} GiB`);
const visible = (device: GPUDevice) => device.logicalIndex != null;
const samePolicy = (a: GPUSettings, b: GPUSettings) =>
  a.maxConcurrentJobs === b.maxConcurrentJobs &&
  JSON.stringify(a.allowedGpuIndices) === JSON.stringify(b.allowedGpuIndices);

export function GpuPanel() {
  const gpus = useGpus();
  const queue = useServerQueue();
  const current = gpus.isSuccess ? gpus.data : undefined;
  const jobs = new Map<string, QueueJob | QueueReservation>();
  if (queue.isSuccess) {
    for (const job of queue.data.items) jobs.set(job.id, job);
    // A held reservation can outlive the active job. A reservation alone never proves GPU use.
    for (const item of queue.data.unconfirmedReservations ?? []) jobs.set(item.jobId, item);
  }
  const training = current?.training;
  const cpuMode = training?.state === 'cpu';
  const deviceProblem = training?.state === 'unavailable' || training?.state === 'unchecked';
  const weights = Object.values(current?.weightFiles ?? {});
  return (
    <div className="stack">
      <p className="lead">{cpuMode ? G.cpuLead : G.lead}</p>
      {cpuMode && (
        <p role="status" className="prelabel-note warn">
          {S.cpuMode}
        </p>
      )}
      {deviceProblem && training && <DeviceProblemNote device={training} link={false} />}
      {gpus.isPending && <LoadingBlock text={G.loading} />}
      {gpus.isError && (
        <ReadFailure
          error={gpus.error}
          message={
            gpus.error instanceof ApiError && gpus.error.code === 'gpu_inventory_unavailable'
              ? gpus.error.message
              : G.failed
          }
          onRetry={() => void gpus.refetch()}
        />
      )}
      {current && current.devices.length === 0 && <p className="muted">{G.none}</p>}
      {weights.length > 0 && (
        <p className="small row">
          <span>
            {S.pretrainedLine(weights.filter((w) => w === 'verified').length, weights.length)}
          </span>
          <Link className="link" to="/admin/pretrained">
            {S.pretrainedOpen}
          </Link>
        </p>
      )}
      {current && current.devices.length > 0 && (
        <>
          {!current.devices.some(visible) && !cpuMode && !deviceProblem && (
            <p role="status" className="prelabel-note warn">
              {G.hiddenAll}
            </p>
          )}
          <div className="gpu-grid">
            {current.devices.map((d) => (
              <DeviceCard key={d.uuid} device={d} inventory={current} jobs={jobs} />
            ))}
          </div>
        </>
      )}
      {gpus.data && <SettingsCard inventory={gpus.data} query={gpus} />}
      <QueueCard query={queue} devices={current?.devices} />
      <details className="adv">
        <summary>{G.rules}</summary>
        <div className="body">
          <p className="small muted">{G.rulesLead}</p>
          <ul className="small keylist">
            {Object.entries(G.waitRules).map(([key, [name, action]]) => (
              <li key={key}>
                <b>{name}</b> · <span>{action}</span>
              </li>
            ))}
          </ul>
          <p className="small muted">{G.cpuNote}</p>
        </div>
      </details>
    </div>
  );
}

function DeviceCard({
  device: d,
  inventory,
  jobs,
}: {
  device: GPUDevice;
  inventory: GPUInventory;
  jobs: Map<string, QueueJob | QueueReservation>;
}) {
  const mode = inventory.training?.state;
  const cpu = mode === 'cpu';
  const indices = inventory.settings.allowedGpuIndices;
  const permitted = indices === null || indices.includes(d.index);
  const status = cpu
    ? G.cpuUnused
    : !permitted
      ? G.notAllowed
      : !visible(d)
        ? G.allowedButHidden
        : mode === 'unchecked'
          ? G.unverified
          : mode === 'unavailable'
            ? G.blocked
            : trainingGpus([d], inventory.training, indices).length
              ? G.allowed
              : G.restricted;
  const used = d.totalMiB - d.freeMiB;
  const known =
    Number.isSafeInteger(d.totalMiB) &&
    Number.isSafeInteger(d.freeMiB) &&
    d.totalMiB > 0 &&
    d.freeMiB >= 0 &&
    used >= 0;
  const holders = d.heldBy.map((id) => {
    const job = id ? jobs.get(id) : undefined;
    const projectId = d.heldByProjects?.[id];
    if (!job || (projectId && projectId !== job.projectId)) return undefined;
    if (job.gpuIndex != null && job.gpuIndex !== d.index) return undefined;
    return job;
  });
  // An all-device reservation is also returned on a CPU-only server.
  const assigned =
    !cpu &&
    holders.every(
      (job) =>
        job &&
        'kind' in job &&
        job.kind === 'training' &&
        job.gpuIndex === d.index &&
        job.state === 'running',
    );
  return (
    <Card pad className="stack gpu-card" aria-label={`${G.device(d.index)} ${d.name}`}>
      <div className="row between">
        <h2 className="h3">
          {G.device(d.index)} · {d.name}
        </h2>
        <span className={`pill ${status === G.allowed ? 'ok' : 'warn'}`}>{status}</span>
      </div>
      {!cpu && (
        <p className="small muted">{visible(d) ? G.logical(d.logicalIndex) : G.hiddenOne}</p>
      )}
      {known ? (
        <>
          <ProgressBar
            value={used / d.totalMiB}
            label={`${G.memory} ${G.memoryLine(mib(used), mib(d.totalMiB), mib(d.freeMiB))}`}
          />
          <div className="stack-sm">
            <p className="small">{G.memoryLine(mib(used), mib(d.totalMiB), mib(d.freeMiB))}</p>
            <details className="small muted">
              <summary>{G.memoryBasis}</summary>
              <p>
                {G.memoryLine(
                  G.memoryUnit(used),
                  G.memoryUnit(d.totalMiB),
                  G.memoryUnit(d.freeMiB),
                )}
              </p>
              <p>{G.memoryNote}</p>
            </details>
          </div>
        </>
      ) : (
        <p className="small">{G.memoryUnknown}</p>
      )}
      <p className="small">
        <b>{assigned ? G.heldBy : G.hold}</b>:{' '}
        {d.heldBy.length === 0
          ? S.heldNone
          : holders.map((job) => G.heldProject(job?.projectName ?? null)).join(', ')}
      </p>
      {!assigned && d.heldBy.length > 0 && <p className="small muted">{G.holdNote}</p>}
      {d.externalProcess && (
        <p role="status" className="prelabel-note warn">
          {cpu ? G.externalOnly : G.external}
        </p>
      )}
    </Card>
  );
}

type Draft = { all: boolean; picked: number[]; max: string; previous: GPUSettings };

function SettingsCard({
  inventory,
  query,
}: {
  inventory: GPUInventory;
  query: ReturnType<typeof useGpus>;
}) {
  const admin = useCanAdminister();
  const save = useSetGpuSettings();
  useSettingsAnchor('gpu-settings', true);
  const [draft, setDraft] = useState<Draft | null>(null);
  const { settings, devices } = inventory;
  const current = draft ?? {
    all: settings.allowedGpuIndices === null,
    picked: settings.allowedGpuIndices ?? [],
    max: String(settings.maxConcurrentJobs),
    previous: settings,
  };
  const { all, picked, max, previous } = current;
  const n = Number(max);
  const valid = /^\d+$/.test(max) && n >= 1 && n <= 64;
  const allowed = devices.filter(visible).map((d) => d.index);
  const selected = all ? allowed : allowed.filter((i) => picked.includes(i));
  const usable = trainingGpus(devices, inventory.training, all ? null : picked).length;
  const invalidSelection = !all && selected.length !== picked.length;
  const next = {
    allowedGpuIndices: all ? null : [...picked].sort((a, b) => a - b),
    maxConcurrentJobs: n,
  };
  const edited = draft !== null && !samePolicy(previous, next);
  const stale =
    !save.isPending &&
    (!samePolicy(previous, settings) ||
      (save.error instanceof ApiError && save.error.code === 'gpu_settings_changed'));
  const locked = !admin || stale || query.isError || save.isPending;
  const canSave = !locked && edited && valid && !invalidSelection;
  const edit = (changes: Partial<Omit<Draft, 'previous'>>) => {
    save.reset();
    setDraft({ ...current, ...changes });
  };
  const reload = async () => {
    const response = await query.refetch();
    if (!response.isSuccess) return;
    save.reset();
    setDraft(null);
  };
  const hasDevices = inventory.training?.state !== 'cpu' && allowed.length > 0;
  const pinned = inventory.training?.preference.match(/^cuda:(\d+)$/)?.[1];
  return (
    <Card pad className="stack" aria-labelledby="gpu-settings">
      <h2 id="gpu-settings" className="h3" tabIndex={-1}>
        {G.settingsTitle}
      </h2>
      {!admin && <p role="status">{G.forbidden}</p>}
      {!hasDevices ? (
        <p className="small">{S.noUsable}</p>
      ) : (
        <>
          <p className="small muted">{G.settingsLead}</p>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (canSave)
                save.mutate({ settings: next, previous }, { onSuccess: () => setDraft(null) });
            }}
          >
            <label className="radio-line">
              <input
                type="radio"
                name="gpu-scope"
                checked={all}
                disabled={locked}
                onChange={() => edit({ all: true })}
              />{' '}
              {G.allDevices}
            </label>
            <label className="radio-line">
              <input
                type="radio"
                name="gpu-scope"
                checked={!all}
                disabled={locked}
                onChange={() => edit({ all: false })}
              />{' '}
              {G.pickDevices}
            </label>
            {!all && (
              <fieldset className="budget-choice stack-sm gpu-choices">
                <legend className="sr">{G.pickDevices}</legend>
                {devices.map((d) => (
                  <label key={d.index} className="check">
                    <input
                      type="checkbox"
                      disabled={locked || !visible(d)}
                      checked={picked.includes(d.index)}
                      onChange={(e) =>
                        edit({
                          picked: e.target.checked
                            ? [...picked, d.index]
                            : picked.filter((i) => i !== d.index),
                        })
                      }
                    />
                    {G.device(d.index)} · {d.name}
                    {visible(d) ? '' : ` · ${G.allowedButHidden}`}
                  </label>
                ))}
                {picked
                  .filter((i) => !devices.some((d) => d.index === i))
                  .map((i) => (
                    <p key={i}>
                      {G.device(i)} · {G.unknownDevice}
                    </p>
                  ))}
                {invalidSelection && (
                  <div role="alert" className="row warn">
                    <span>{G.checkHidden}</span>
                    <Button size="sm" disabled={locked} onClick={() => edit({ picked: selected })}>
                      {G.removeHidden}
                    </Button>
                  </div>
                )}
                {picked.length === 0 && (
                  <p role="status" className="prelabel-note warn">
                    {G.noneSelected}
                  </p>
                )}
              </fieldset>
            )}
            <div className="field">
              <label htmlFor="gpu-max">{G.maxJobs}</label>
              <input
                id="gpu-max"
                className="input num"
                inputMode="numeric"
                value={max}
                disabled={locked}
                aria-invalid={!valid}
                onChange={(e) => edit({ max: e.target.value })}
              />
              <span className="hint">{G.maxJobsHint}</span>
              {all && settings.defaultConcurrency === allowed.length && (
                <span className="hint">{S.maxFromUsable(allowed.length)}</span>
              )}
              {valid && !query.isError && !stale && (
                <>
                  <strong className="small">{S.maxCapped(Math.min(n, selected.length))}</strong>
                  {usable > 0 && usable < n && (
                    <span className="hint">{S.selectedLimit(usable, n)}</span>
                  )}
                  {!all && selected.length > 0 && !usable && inventory.training?.state === 'ok' && (
                    <span className="small warn-text">{G.noneUsable}</span>
                  )}
                </>
              )}
              {pinned !== undefined && <span className="hint">{S.pinned(Number(pinned))}</span>}
              {(inventory.training?.state === 'unavailable' ||
                inventory.training?.state === 'unchecked') && (
                <span className="small warn-text">{S.trainingBlocked}</span>
              )}
            </div>
            {!valid && <p role="alert">{G.invalidMax}</p>}
            {query.isError && <p className="small warn-text">{G.staleRead}</p>}
            {stale && (
              <div className="row warn" role="alert">
                <span>{G.stale}</span>
                <Button size="sm" disabled={query.isFetching} onClick={() => void reload()}>
                  {G.reload}
                </Button>
              </div>
            )}
            <div className="row">
              <Button type="submit" size="sm" variant="primary" disabled={!canSave}>
                {save.isPending ? G.saving : G.save}
              </Button>
              {!stale && !save.isPending && edited && (
                <span className="small muted">{G.edited}</span>
              )}
              {query.isSuccess && save.isSuccess && samePolicy(save.data, settings) && (
                <p role="status" className="small form-ok">
                  {G.saved}
                </p>
              )}
            </div>
            {save.isError && !stale && (
              <p role="alert">
                <ActionMessage
                  admin={admin}
                  problem={actionProblem(
                    save.error,
                    save.error instanceof ApiError ? save.error.message : G.saveFailed,
                  )}
                />
              </p>
            )}
          </form>
        </>
      )}
    </Card>
  );
}

function WaitReason({ job }: { job: QueueJob }) {
  const code = job.waitReason;
  const rule = code && Object.hasOwn(G.waitRules, code) ? G.waitRules[code] : undefined;
  if (!rule) return code || job.state === 'queued' ? G.noReason : G.queueNoPosition;
  return (
    <details>
      <summary>{rule[0]}</summary>
      <p className="small muted">
        {code &&
        Object.hasOwn(G.waitReasonText, code) &&
        G.waitReasonText[code] !== rule[0] &&
        (code === 'priority' || code === 'device_reserved')
          ? G.waitReasonText[code] + ' · '
          : ''}
        {rule[1]}
      </p>
    </details>
  );
}

function QueueCard({
  query,
  devices,
}: {
  query: ReturnType<typeof useServerQueue>;
  devices: GPUDevice[] | undefined;
}) {
  const jobs = query.isSuccess ? query.data.items : undefined;
  return (
    <Card pad className="stack" aria-labelledby="gpu-queue">
      <h2 id="gpu-queue" className="h3">
        {serverQueueTitle}
      </h2>
      <p className="small muted">{G.queueLead}</p>
      {query.isPending && <LoadingBlock text={G.queueLoading} />}
      {query.isError && (
        <ReadFailure
          error={query.error}
          message={
            query.error instanceof ApiError && query.error.code === 'queue_changed'
              ? G.queueChanged
              : G.queueFailed
          }
          onRetry={() => void query.refetch()}
        />
      )}
      <QueueReservations
        items={query.data?.unconfirmedReservations ?? []}
        devices={devices}
        available={query.isSuccess}
        readError={query.error}
      />
      {jobs && jobs.length === 0 && (
        <p className="muted">
          {query.data?.unconfirmedReservations?.length ? G.queueOnlyReservations : G.queueEmpty}
        </p>
      )}
      {jobs && jobs.length > 0 && (
        <div className="table-scroll">
          <table className="data-table min-wide gpu-queue">
            <thead>
              <tr>
                <th scope="col">{G.queueColPosition}</th>
                <th scope="col">{G.queueColProject}</th>
                <th scope="col">{G.queueColKind}</th>
                <th scope="col">{G.queueColState}</th>
                <th scope="col">{G.queueColGpu}</th>
                <th scope="col">{G.queueColReason}</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id}>
                  <td>{j.position ?? G.queueNoPosition}</td>
                  <th scope="row">
                    {j.projectName}
                    <details className="small muted">
                      <summary>
                        {G.jobId} · {G.jobNumber(j.id)}
                      </summary>
                      {j.id.startsWith('job_') && (
                        <b title={j.id}>{G.queueJobNumber(formatShortId(j.id.slice(4)))} </b>
                      )}
                      <span className="mono">{j.id}</span>
                    </details>
                  </th>
                  <td>
                    {Object.hasOwn(G.queueKind, j.kind) ? G.queueKind[j.kind] : G.queueUnknown}
                  </td>
                  <td>
                    {Object.hasOwn(G.queueState, j.state) ? G.queueState[j.state] : G.queueUnknown}
                  </td>
                  <td>{j.gpuIndex === null ? G.queueNoGpu : G.device(j.gpuIndex)}</td>
                  <td>
                    <WaitReason job={j} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
