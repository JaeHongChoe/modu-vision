import { inputState, receptionFailed } from '../../messages.inputState';
import { ReadFailure } from '../StorageReadNotice';
import { useReception } from './useReception';
import { useState } from 'react';
import {
  ApiError,
  isInterruptedWatch,
  useCancelInspection,
  useControlWatch,
  useInspectionFolders,
  type InspectionRun,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { runStateText, waitsToStore } from '../../domain/inspection';
import { line as L } from '../../messages.line';
import { outputFolderLabel } from './folderNames';

/** 실시간 검사의 현재 상태: 판정한 수, 대기 파일 수, 일시 정지, 중지. 판정 수는 아래 요약이 말한다. */
export function WatchPanel({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const toast = useToast();
  const control = useControlWatch(projectId);
  const cancel = useCancelInspection(projectId);
  const folders = useInspectionFolders(projectId);
  const [confirm, setConfirm] = useState(false);
  const input = useReception(projectId, [run]);
  const reception = input.of(run.id);
  const watch = run.watch;
  if (!watch) return null;
  const paused = run.state === 'paused';
  const waits = waitsToStore(run);
  const interrupted = isInterruptedWatch(run);
  const resume = interrupted || paused;
  const busy = control.isPending || cancel.isPending || confirm;
  const marker = watch.publication === 'marker';
  const stopping = run.state === 'stopping';
  const replaced = run.replacedPhotos?.count ?? 0;
  const error = control.error ?? cancel.error;
  return (
    <Card pad className="stack watch-panel" aria-labelledby="watch-title">
      <div className="run-head">
        <h2 id="watch-title" className="h3">
          {L.live.title}{' '}
          <Pill
            tone={
              interrupted
                ? 'bad'
                : paused || stopping || waits || reception !== 'receiving'
                  ? 'warn'
                  : 'ok'
            }
          >
            {interrupted
              ? L.live.interrupted
              : stopping
                ? L.live.stopping
                : paused
                  ? L.live.paused
                  : waits
                    ? runStateText(run)
                    : inputState[reception]}
          </Pill>
        </h2>
        <div className="row">
          {!stopping && (
            <Button
              size="sm"
              disabled={busy}
              onClick={() =>
                control.mutate({
                  runId: run.id,
                  action: resume ? 'resume' : 'pause',
                  expectedStop: resume ? (run.stopNumber ?? 0) : undefined,
                })
              }
            >
              {resume ? L.live.resume : L.live.pause}
            </Button>
          )}
          <Button
            variant="danger"
            size="sm"
            disabled={stopping || busy}
            onClick={() => setConfirm(true)}
          >
            {stopping ? L.live.stopping : L.live.stop}
          </Button>
        </div>
      </div>
      <div className="run-counts" role="group" aria-label={L.live.title} aria-live="polite">
        <div className="n">
          <b>{run.processed - replaced}</b>
          <span>{L.live.processed}</span>
        </div>
        {replaced > 0 && (
          <div className="c">
            <b>{replaced}</b>
            <span>{L.live.replacedLabel}</span>
          </div>
        )}
        {run.duplicateFrames && (
          <div className="c">
            <b>{run.duplicateFrames.skipped}</b>
            <span>{L.live.duplicateLabel}</span>
          </div>
        )}
        <div className="c">
          <b>{interrupted ? '—' : (run.queueLength ?? '—')}</b>
          <span>
            {L.live.queue}
            {paused && ` · ${L.live.lastScan}`}
          </span>
        </div>
        {marker && (
          <div className="c">
            <b>{interrupted ? '—' : (run.waitingForMarker ?? '—')}</b>
            <span>
              {L.live.marker}
              {paused && ` · ${L.live.lastScan}`}
            </span>
          </div>
        )}
      </div>
      <ul className="small keylist">
        <li>{L.live.folder(watch.folder)}</li>
        <li>{L.live.arrival(L.live.arrivalWord[watch.publication])}</li>
        <li>
          {watch.copyTo
            ? L.live.sorted(outputFolderLabel(folders.data, watch.copyTo))
            : L.live.notSorted}
        </li>
      </ul>
      <p className="small muted">
        {L.live.queueNote}
        {marker && ` ${L.live.markerNote}`}
      </p>
      {marker && !interrupted && run.waitingForMarker == null && (
        <p className="small warn" role="status">
          {L.live.markerUnknown}
        </p>
      )}
      {input.error && (
        <ReadFailure
          error={input.error}
          message={receptionFailed}
          onRetry={input.retry}
          projectId={projectId}
        />
      )}
      {paused && <p role="status">{L.live.pausedBody}</p>}
      {interrupted && <p className="small warn">{L.live.interruptedBody}</p>}
      {!resume && !stopping && <p className="small muted">{L.live.pauseNote}</p>}
      {error && (
        <p role="alert">{error instanceof ApiError ? error.message : L.live.controlFailed}</p>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={L.live.stopConfirmTitle}
        body={
          run.queueLength && run.queueLength > 0
            ? `${L.live.stopQueued(run.queueLength)} ${L.live.stopConfirmBody}`
            : L.live.stopConfirmBody
        }
        keepLabel={resume ? L.live.cancelStop : L.live.stopKeep}
        confirmLabel={L.live.stopYes}
        onConfirm={() => cancel.mutate(run.id, { onSuccess: () => toast(L.live.stopRequested) })}
      />
    </Card>
  );
}
