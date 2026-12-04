import { useState } from 'react';
import { ApiError, useCancelInspection, useControlWatch, type InspectionRun } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { line as L } from '../../messages.line';

/** 실시간 검사의 현재 상태: 판정한 수, 대기 파일 수, 일시 정지, 중지. 판정 수는 아래 요약이 말한다. */
export function WatchPanel({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const toast = useToast();
  const control = useControlWatch(projectId);
  const cancel = useCancelInspection(projectId);
  const [confirm, setConfirm] = useState(false);
  const watch = run.watch;
  if (!watch) return null;
  const paused = run.state === 'paused';
  const stopping = run.state === 'stopping';
  const error = control.error ?? cancel.error;
  return (
    <Card pad className="stack watch-panel" aria-labelledby="watch-title">
      <div className="run-head">
        <h2 id="watch-title" className="h3">
          {L.live.title}{' '}
          <Pill tone={paused ? 'warn' : stopping ? 'warn' : 'ok'}>
            {stopping ? L.live.stopping : paused ? L.live.paused : L.live.watching}
          </Pill>
        </h2>
        <div className="row">
          {!stopping && (
            <Button
              size="sm"
              disabled={control.isPending}
              onClick={() => control.mutate({ runId: run.id, action: paused ? 'resume' : 'pause' })}
            >
              {paused ? L.live.resume : L.live.pause}
            </Button>
          )}
          <Button
            variant="danger"
            size="sm"
            disabled={stopping || cancel.isPending}
            onClick={() => setConfirm(true)}
          >
            {stopping ? L.live.stopping : L.live.stop}
          </Button>
        </div>
      </div>
      <div className="run-counts" role="group" aria-label={L.live.title} aria-live="polite">
        <div className="n">
          <b>{run.processed}</b>
          <span>{L.live.processed}</span>
        </div>
        <div className="c">
          <b>{run.queueLength ?? 0}</b>
          <span>{L.live.queue}</span>
        </div>
      </div>
      <ul className="small keylist">
        <li>{L.live.folder(watch.folder)}</li>
        <li>{L.live.arrival(L.live.arrivalWord[watch.publication])}</li>
        <li>{watch.copyTo ? L.live.sorted(watch.copyTo) : L.live.notSorted}</li>
      </ul>
      <p className="small muted">{L.live.queueNote}</p>
      {paused && <p role="status">{L.live.pausedBody}</p>}
      {!paused && <p className="small muted">{L.live.pauseNote}</p>}
      {error && (
        <p role="alert">{error instanceof ApiError ? error.message : L.live.controlFailed}</p>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={L.live.stopConfirmTitle}
        body={L.live.stopConfirmBody}
        keepLabel={L.live.stopKeep}
        confirmLabel={L.live.stopYes}
        onConfirm={() => cancel.mutate(run.id, { onSuccess: () => toast(L.live.stopping) })}
      />
    </Card>
  );
}
