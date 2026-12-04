import { weak as W } from '../../messages.weak';
import { useEffect, useMemo, useState } from 'react';
import { ApiError, useCanAdminister, useGpus, useServerQueue, useSetGpuSettings } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { LoadingBlock } from '../../components/StateMessage';
import { gpu as G } from '../../messages.line';

const mib = (n: number) => `${(n / 1024).toFixed(1)} GB`;

/** 서버 GPU 목록(메모리·쓰고 있는 학습)과 관리자 설정(쓸 GPU, 동시 학습 수). */
export function GpuPanel() {
  const gpus = useGpus();
  const queue = useServerQueue();
  const names = useMemo(
    () => new Map((queue.data ?? []).map((j) => [j.id, j.projectName])),
    [queue.data],
  );
  const save = useSetGpuSettings();
  const admin = useCanAdminister();
  const settings = gpus.data?.settings;
  const devices = useMemo(() => gpus.data?.devices ?? [], [gpus.data?.devices]);
  const [all, setAll] = useState(true);
  const [picked, setPicked] = useState<number[]>([]);
  const [max, setMax] = useState('64');
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    if (settings && !loaded) {
      setLoaded(true);
      setAll(settings.allowedGpuIndices === null);
      setPicked(settings.allowedGpuIndices ?? []);
      // 저장한 값이 없으면 서버가 GPU 수를 기본값으로 준다(defaultConcurrency).
      setMax(String(settings.maxConcurrentJobs));
    }
  }, [settings, loaded]);
  const gpuDefault = settings?.defaultConcurrency;
  const n = Number(max);
  const valid = Number.isInteger(n) && n >= 1 && n <= 64;
  const allowed = (index: number) =>
    settings
      ? settings.allowedGpuIndices === null || settings.allowedGpuIndices.includes(index)
      : true;
  const error = save.error instanceof ApiError ? save.error : null;
  // 서버 프로그램이 볼 수 없는 장치는 설정에서 허용해도 학습에 쓸 수 없다 (logicalIndex가 null).
  const hiddenAll = devices.length > 0 && devices.every((d) => d.logicalIndex === null);

  return (
    <div className="stack">
      <p className="lead">{G.lead}</p>
      {gpus.isPending && <LoadingBlock text={G.loading} />}
      {gpus.isError && (
        <p role="alert">{gpus.error instanceof ApiError ? gpus.error.message : G.failed}</p>
      )}
      {gpus.data && devices.length === 0 && <p className="muted">{G.none}</p>}
      {gpus.data?.weightFiles && (
        <Card pad className="stack">
          <h2 className="h3">{W.weightsTitle}</h2>
          {Object.entries(gpus.data.weightFiles).map(([file, status]) => (
            <p key={file}>
              {file} · {W.weightStatus(status)}
            </p>
          ))}
        </Card>
      )}
      {hiddenAll && (
        <p role="status" className="prelabel-note warn">
          {G.hiddenAll}
        </p>
      )}
      <div className="gpu-grid">
        {devices.map((d) => {
          const used = d.totalMiB - d.freeMiB;
          return (
            <Card
              key={d.uuid}
              pad
              className="stack gpu-card"
              aria-label={`${G.device(d.index)} ${d.name}`}
            >
              <div className="row between">
                <h2 className="h3">
                  {G.device(d.index)} · {d.name}
                </h2>
                <span
                  className={`pill ${allowed(d.index) && d.logicalIndex !== null ? 'ok' : 'warn'}`}
                >
                  {!allowed(d.index)
                    ? G.notAllowed
                    : d.logicalIndex === null
                      ? G.allowedButHidden
                      : G.allowed}
                </span>
              </div>
              <p className="small muted">
                {d.logicalIndex === null ? G.hiddenOne : G.logical(d.logicalIndex)}
              </p>
              <ProgressBar
                value={d.totalMiB ? used / d.totalMiB : 0}
                label={`${G.memory} ${G.memoryLine(mib(used), mib(d.totalMiB), mib(d.freeMiB))}`}
              />
              <p className="small">{G.memoryLine(mib(used), mib(d.totalMiB), mib(d.freeMiB))}</p>
              <p className="small">
                <b>{G.heldBy}</b>:{' '}
                {d.heldBy.length === 0
                  ? G.heldNone
                  : d.heldBy.map((j) => (
                      <span key={j}>{G.heldProject(names.get(j) ?? null)} </span>
                    ))}
              </p>
              {d.externalProcess && (
                <p role="status" className="prelabel-note warn">
                  {G.external}
                </p>
              )}
            </Card>
          );
        })}
      </div>

      <Card pad className="stack" aria-labelledby="gpu-settings">
        <h2 id="gpu-settings" className="h3">
          {G.settingsTitle}
        </h2>
        <p className="small muted">{G.settingsLead}</p>
        {!admin && <p role="status">{G.forbidden}</p>}
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid)
              save.mutate({
                allowedGpuIndices: all ? null : [...picked].sort((a, b) => a - b),
                maxConcurrentJobs: n,
              });
          }}
        >
          <label className="radio-line">
            <input type="radio" name="gpu-scope" checked={all} onChange={() => setAll(true)} />{' '}
            {G.allDevices}
          </label>
          <label className="radio-line">
            <input type="radio" name="gpu-scope" checked={!all} onChange={() => setAll(false)} />{' '}
            {G.pickDevices}
          </label>
          {!all && (
            <fieldset className="budget-choice">
              <legend className="sr">{G.pickDevices}</legend>
              {devices.map((d) => (
                <label key={d.index} className="check">
                  <input
                    type="checkbox"
                    checked={picked.includes(d.index)}
                    onChange={(e) =>
                      setPicked((p) =>
                        e.target.checked ? [...p, d.index] : p.filter((i) => i !== d.index),
                      )
                    }
                  />
                  {G.device(d.index)} · {d.name}
                </label>
              ))}
              {picked.length === 0 && <p role="status">{G.noneSelected}</p>}
            </fieldset>
          )}
          <div className="field">
            <label htmlFor="gpu-max">{G.maxJobs}</label>
            <input
              id="gpu-max"
              className="input"
              inputMode="numeric"
              value={max}
              aria-invalid={!valid}
              onChange={(e) => setMax(e.target.value)}
            />
            <span className="hint">{G.maxJobsHint}</span>
            {gpuDefault !== undefined && gpuDefault > 0 && (
              <span className="hint">{G.maxFromGpus(gpuDefault)}</span>
            )}
          </div>
          {!valid && <p role="alert">{G.invalidMax}</p>}
          <div className="row">
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={!admin || !valid || save.isPending}
            >
              {save.isPending ? G.saving : G.save}
            </Button>
          </div>
          {save.isSuccess && <p role="status">{G.saved}</p>}
          {save.isError && <p role="alert">{error?.message ?? G.saveFailed}</p>}
        </form>
      </Card>

      <Card pad className="stack" aria-labelledby="gpu-queue">
        <h2 id="gpu-queue" className="h3">
          {G.queueTitle}
        </h2>
        <p className="small muted">{G.queueLead}</p>
        {queue.isPending && <LoadingBlock text={G.queueLoading} />}
        {queue.isError && (
          <p role="alert">
            {queue.error instanceof ApiError ? queue.error.message : G.queueFailed}
          </p>
        )}
        {queue.data && queue.data.length === 0 && <p className="muted">{G.queueEmpty}</p>}
        {queue.data && queue.data.length > 0 && (
          <table className="data-table">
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
              {queue.data.map((j) => (
                <tr key={j.id}>
                  <td>{j.position === null ? G.queueNoPosition : j.position}</td>
                  <th scope="row">
                    {j.projectName}
                    <span className="small muted mono"> · {j.id.slice(-10)}</span>
                  </th>
                  <td>{G.queueKind[j.kind] ?? j.kind}</td>
                  <td>{G.queueState[j.state] ?? j.state}</td>
                  <td>{j.gpuIndex === null ? G.queueNoGpu : G.device(j.gpuIndex)}</td>
                  <td>{j.waitReason ? (G.waitReasonText[j.waitReason] ?? j.waitReason) : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card pad className="stack">
        <h2 className="h3">{G.rules}</h2>
        <ul className="small keylist">
          {G.waitRules.map(([k, v]) => (
            <li key={k}>
              <b>{k}</b>: {v}
            </li>
          ))}
        </ul>
        <p className="small muted">{G.cpuNote}</p>
      </Card>
    </div>
  );
}
