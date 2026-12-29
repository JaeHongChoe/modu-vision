import { useEffect, useRef, useState } from 'react';
import { ApiError, useReleaseReservation, type GPUDevice, type QueueReservation } from '../../api';
import { storageWarning } from '../../api/storageWarning';
import { ActionMessage } from '../StorageReadNotice';
import { Button } from '../../components/Button';
import { Drawer } from '../../components/Dialogs';
import { readableText } from '../../domain/readableText';
import { lengthWarning } from '../../messages.input';
import { gpu as G } from '../../messages.line';

const M = G.reservation;
function device(item: QueueReservation, devices: GPUDevice[] | undefined) {
  if (item.deviceScope === 'entire') return M.entire;
  if (item.deviceScope === 'group') return M.group;
  if (item.deviceScope === 'identified') return M.identified;
  if (item.gpuIndex === null) return M.noDevice;
  const name = G.device(item.gpuIndex);
  if (item.state === 'remote') return name;
  if (!devices) return `${name} · ${G.unverified}`;
  return devices.some((d) => d.index === item.gpuIndex) ? name : `${name} · ${G.unknownDevice}`;
}

interface ReleaseProblem {
  text: string;
  storage?: string | null;
}

function ReleaseMessage({ problem, project }: { problem: ReleaseProblem; project: string }) {
  return (
    <>
      {problem.text}
      {problem.storage && (
        <>
          {' '}
          <ActionMessage admin project={project} problem={{ storage: problem.storage }} />
        </>
      )}
    </>
  );
}

interface Props {
  items: QueueReservation[];
  devices: GPUDevice[] | undefined;
  available: boolean;
  readError: unknown;
}

export function QueueReservations({ items, devices, available, readError }: Props) {
  // Keep the exact owner the administrator reviewed. A new poll cannot replace it in the drawer.
  const [item, setItem] = useState<QueueReservation | null>(null);
  const [reason, setReason] = useState('');
  const [checked, setChecked] = useState(false);
  const [notice, setNotice] = useState<
    (ReleaseProblem & { error: boolean; project: string }) | null
  >(null);
  const [problem, setProblem] = useState<ReleaseProblem | null>(null);
  const sent = useRef(false);
  const release = useReleaseReservation();
  const stale =
    !!item &&
    !items.some(
      (now) =>
        now.jobId === item.jobId &&
        now.projectId === item.projectId &&
        now.revision === item.revision &&
        now.state === 'ready',
    );
  const storage = !available ? storageWarning(readError) : null;
  const readProblem = storage
    ? M.readFailedStorage
    : !available
      ? M.readFailed
      : stale
        ? M.changed
        : '';
  const currentError = problem ?? (readProblem ? { text: readProblem, storage } : null);
  // Once a poll invalidates the review, opening a fresh dialog is required even if the row reappears.
  useEffect(() => {
    if (item && readProblem && !problem && !release.isPending) {
      setProblem({ text: readProblem, storage });
      setChecked(false);
    }
  }, [item, readProblem, storage, problem, release.isPending]);
  const issue = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(reason)
    ? M.reasonLine
    : reason && !readableText(reason)
      ? M.reasonUnreadable
      : lengthWarning(reason.trim(), 500);
  const valid = !issue && [...reason.trim()].length >= 3;
  const ready = !!item && !currentError && checked && valid && !release.isPending;
  const close = () => {
    setItem(null);
    setChecked(false);
    setReason('');
    setProblem(null);
  };
  const submit = () => {
    if (!ready || !item || sent.current) return;
    sent.current = true;
    release.mutate(
      { item, reason: reason.trim() },
      {
        onSuccess: (result) => {
          sent.current = false;
          const confirmed = result.jobId === item.jobId && result.released === true;
          setNotice({
            text: M.outcome(
              item.jobId,
              !confirmed ? M.unknown : result.outcomeRecorded ? M.done : M.partial,
            ),
            error: !confirmed || !result.outcomeRecorded,
            project: item.projectId,
          });
          close();
        },
        onError: (error) => {
          sent.current = false;
          const text =
            error instanceof ApiError && error.code === 'reservation_changed'
              ? M.changed
              : error instanceof ApiError && ['reservation_held', 'forbidden'].includes(error.code)
                ? error.message
                : M.unknown;
          const shortage = storageWarning(error);
          setProblem({ text, storage: shortage });
          setChecked(false);
          setNotice({
            text: M.outcome(item.jobId, text),
            error: true,
            project: item.projectId,
            storage: shortage,
          });
        },
      },
    );
  };
  if (!items.length && !item && !notice && !release.isPending) return null;
  return (
    <>
      {release.isPending && !item && !notice && <p role="status">{M.working}</p>}
      {notice && (
        <p role={notice.error ? 'alert' : 'status'} className={notice.error ? 'warn' : 'form-ok'}>
          <ReleaseMessage problem={notice} project={notice.project} />
        </p>
      )}
      {available && items.length > 0 && (
        <div className="stack">
          <h3 className="h4">{M.title}</h3>
          <p className="small muted">{M.lead}</p>
          {items.map((owner) => (
            <div key={owner.jobId} className="prelabel-note warn stack-sm">
              <div className="row between">
                <strong id={'reserved-device-' + owner.jobId}>
                  {owner.projectName} · {device(owner, devices)}
                </strong>
                {owner.state === 'ready' && (
                  <Button
                    size="sm"
                    aria-describedby={`reserved-device-${owner.jobId} reserved-job-${owner.jobId}`}
                    disabled={release.isPending}
                    onClick={() => {
                      setItem(owner);
                      setNotice(null);
                      setProblem(null);
                    }}
                  >
                    {M.review}
                  </Button>
                )}
              </div>
              <span className="small mono" id={'reserved-job-' + owner.jobId}>
                {G.jobId} · {owner.jobId}
              </span>
              <p className="small">{M.state[owner.state] ?? M.state.unverified}</p>
            </div>
          ))}
        </div>
      )}
      <Drawer
        open={item !== null}
        onOpenChange={(open) => {
          if (!open) close();
        }}
        title={M.heading}
        closeLabel={M.close}
      >
        {item && (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <dl className="facts-list">
              <dt>{G.queueColProject}</dt>
              <dd>{item.projectName}</dd>
              <dt>{G.jobId}</dt>
              <dd className="mono">{item.jobId}</dd>
              <dt>{M.reservedDevice}</dt>
              <dd>{device(item, devices)}</dd>
            </dl>
            <p>{M.consequence}</p>
            <div className="field">
              <label className="flabel" htmlFor="release-reason">
                {M.reason}
              </label>
              <textarea
                id="release-reason"
                rows={3}
                className="input admin-evidence"
                autoComplete="off"
                disabled={release.isPending}
                value={reason}
                aria-invalid={issue ? true : undefined}
                aria-describedby={issue ? 'release-error release-detail' : 'release-detail'}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing)
                    return;
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }}
                onChange={(e) => setReason(e.target.value)}
              />
              {issue && (
                <p className="form-error" id="release-error" role="alert">
                  {issue}
                </p>
              )}
              <p id="release-detail" className="small muted">
                {M.hint}
              </p>
            </div>
            <label className="gpu-release-check">
              <input
                type="checkbox"
                disabled={release.isPending || !!currentError}
                checked={checked}
                onChange={(e) => setChecked(e.target.checked)}
              />
              <span>{M.check}</span>
            </label>
            {currentError && (!release.isPending || release.isError) && (
              <p className="warn" role="alert">
                <ReleaseMessage problem={currentError} project={item.projectId} />
              </p>
            )}
            <div className="row">
              <Button type="button" disabled={release.isPending} onClick={close}>
                {M.keep}
              </Button>
              <Button type="submit" variant="danger" disabled={!ready}>
                {release.isPending ? M.working : M.submit}
              </Button>
            </div>
          </form>
        )}
      </Drawer>
    </>
  );
}
