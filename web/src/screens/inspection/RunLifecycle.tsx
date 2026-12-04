import { useState } from 'react';
import {
  ApiError,
  isActiveRun,
  useArchiveActions,
  useProjectManager,
  useInspectionArchive,
  type InspectionRun,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { formatDateTime } from '../../domain/format';
import { lifecycle as M } from '../../messages.lifecycle';
import { ReportButton } from '../result/ReportButton';

/** 검사 한 건의 보고서·보관·삭제. 보관과 삭제는 관리자만 한다. */
export function RunLifecycle({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const archive = useInspectionArchive(projectId, run.id);
  const { archive: archiveRun, remove } = useArchiveActions(projectId, run.id);
  const admin = useProjectManager(projectId);
  const [confirm, setConfirm] = useState(false);
  const active = isActiveRun(run.state);
  const info = archive.data;
  const archived = info?.archivedAt ? formatDateTime(info.archivedAt) : null;
  const deleted = info?.deletedAt ? formatDateTime(info.deletedAt) : null;
  const error = archiveRun.error ?? remove.error;

  return (
    <Card pad className="stack run-lifecycle" aria-labelledby="run-lifecycle-title">
      <h2 id="run-lifecycle-title" className="h3">
        {M.archiveHeading}
      </h2>
      <ReportButton projectId={projectId} target={{ kind: 'inspection', runId: run.id }} />
      <p className="small muted">{M.archiveLead}</p>
      {deleted ? (
        <p role="status">{M.deleted(deleted)}</p>
      ) : archived ? (
        <p role="status">{M.archived(archived)}</p>
      ) : null}
      {admin && !deleted && (
        <div className="row">
          {!info?.archivedAt && (
            <Button
              size="sm"
              disabled={active || archiveRun.isPending}
              onClick={() => archiveRun.mutate()}
            >
              {M.archive}
            </Button>
          )}
          {info?.archivedAt && (
            <Button
              size="sm"
              variant="danger"
              disabled={remove.isPending}
              onClick={() => setConfirm(true)}
            >
              {M.deleteRun}
            </Button>
          )}
        </div>
      )}
      {active && !info?.archivedAt && <p className="small muted">{M.archiveActive}</p>}
      {admin && !info?.archivedAt && !active && (
        <p className="small muted">{M.deleteRunNeedsArchive}</p>
      )}
      {!admin && <p className="small muted">이 작업에 필요한 권한이 없습니다.</p>}
      {error && (
        <p role="alert">{error instanceof ApiError ? error.message : '처리하지 못했습니다.'}</p>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={M.deleteRunTitle}
        body={M.deleteRunBody}
        keepLabel={M.deleteRunKeep}
        confirmLabel={M.deleteRunConfirm}
        onConfirm={() => remove.mutate()}
      />
    </Card>
  );
}
