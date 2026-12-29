import { useRemovalHolds } from '../../api/lifecycleHooks';
import { readingHolds, removalWarning } from '../../messages.lifecycle';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ApiError,
  isOpenRun,
  useArchiveActions,
  useProjectManager,
  useInspectionArchive,
  type InspectionArchive,
  type InspectionRun,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock } from '../../components/StateMessage';
import { formatDateTime, formatShortId } from '../../domain/format';
import { inspection } from '../../messages';
import { runStart } from '../../messages.review';
import { usePageTitle } from '../../usePageTitle';
import { lifecycle as M } from '../../messages.lifecycle';
import { deleteRun } from '../../messages.sfRun';
import { ReportButton } from '../result/ReportButton';

/** 검사 파일을 다시 열지 않고 삭제 시각과 정리 상태만 표시합니다. */
export function DeletedRun({ project, archive }: { project: Project; archive: InspectionArchive }) {
  const manage = useProjectManager(project.id);
  const { remove } = useArchiveActions(project.id, archive.id, archive.deletedAt ?? '');
  const [confirm, setConfirm] = useState(false);
  usePageTitle(M.deletedTitle, project.name);
  return (
    <section className="screen">
      <Link className="link" to={`/p/${project.id}/operate/inspect`}>
        {inspection.backToRuns}
      </Link>
      <div>
        <p className="eyebrow">
          {project.name} · {runStart.runIdTitle(formatShortId(archive.id))}
        </p>
        <PageHeading>{M.deletedTitle}</PageHeading>
      </div>
      <Card pad className="stack run-lifecycle" aria-labelledby="run-lifecycle-title">
        <h2 id="run-lifecycle-title" className="h3">
          {inspection.archiveFilter.deleted}
        </h2>
        <p role="status">{M.deleted(formatDateTime(archive.deletedAt) ?? '')}</p>
        <p className="small muted">{M.deletedLog}</p>
        {archive.cleanupPending === false && <p className="small">{M.cleanupDone}</p>}
        {archive.cleanupPending && (
          <>
            <p role="alert">
              {remove.error instanceof ApiError && remove.error.code === 'deletion_changed'
                ? remove.error.message
                : remove.isError
                  ? M.retryFailed
                  : M.pending}{' '}
              {!manage && M.pendingRole}
            </p>
            {manage && (
              <div>
                <Button
                  variant="danger"
                  disabled={remove.isPending}
                  onClick={() => setConfirm(true)}
                >
                  {M.retryCleanup}
                </Button>
                <ConfirmDialog
                  open={confirm}
                  onOpenChange={setConfirm}
                  title={M.retryTitle}
                  body={M.retryBody}
                  keepLabel={M.deleteRunKeep}
                  confirmLabel={M.deleteRunConfirm}
                  onConfirm={() => remove.mutate()}
                />
              </div>
            )}
          </>
        )}
      </Card>
    </section>
  );
}

/** 검사 한 건의 보고서·보관·삭제. */
export function RunLifecycle({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const archive = useInspectionArchive(projectId, run.id);
  const admin = useProjectManager(projectId);
  const [confirm, setConfirm] = useState(false);
  const preview = useRemovalHolds();
  const [reviewCount, setReviewCount] = useState(run.reviewCount);
  const { archive: archiveRun, remove } = useArchiveActions(
    projectId,
    run.id,
    undefined,
    (count) => {
      setReviewCount(count);
      setConfirm(true);
      preview.mutate({ projectId, run: run.id });
    },
  );
  const active = isOpenRun(run);
  const info = archive.data;
  const archived = info?.archivedAt ? formatDateTime(info.archivedAt) : null;
  const error = archiveRun.error ?? remove.error;

  return (
    <Card pad className="stack run-lifecycle" aria-labelledby="run-lifecycle-title">
      <h2 id="run-lifecycle-title" className="h3">
        {M.archiveHeading}
      </h2>
      <ReportButton
        projectId={projectId}
        target={{ kind: 'inspection', runId: run.id }}
        trial={!!run.trial}
        sorting={run.mode === 'sorting'}
      />
      <p className="small muted">{M.archiveLead}</p>
      {archive.isError ? (
        <ErrorBlock message={M.archiveFailed} onRetry={() => void archive.refetch()} />
      ) : archived ? (
        <p role="status">{M.archived(archived)}</p>
      ) : null}
      {admin && info && !archive.isError && !info.deletedAt && (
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
              disabled={remove.isPending || preview.isPending}
              onClick={() => {
                setReviewCount(run.reviewCount);
                setConfirm(true);
                preview.mutate({ projectId, run: run.id });
              }}
            >
              {preview.isPending ? readingHolds : M.deleteRun}
            </Button>
          )}
        </div>
      )}
      {active && info && !archive.isError && !info.archivedAt && (
        <p className="small muted">{M.archiveActive}</p>
      )}
      {admin && info && !archive.isError && !info.archivedAt && !active && (
        <p className="small muted">{M.deleteRunNeedsArchive}</p>
      )}
      {!admin && <p className="small muted">{M.archivePermission}</p>}
      {error && (
        <div className="stack" role="alert">
          <p>{error instanceof ApiError ? error.message : M.archiveError}</p>
          {error instanceof ApiError && error.code === 'inspection_evidence_pending' && (
            <Link className="link" to={`/p/${projectId}/operate`}>
              {M.pendingChecks}
            </Link>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirm && !preview.isPending}
        onOpenChange={setConfirm}
        title={M.deleteRunTitle}
        body={
          (error instanceof ApiError && error.code === 'open_reviews_increased'
            ? error.message + ' '
            : '') +
          deleteRun.body(reviewCount, M.deleteRunBody) +
          removalWarning(preview.data)
        }
        keepLabel={M.deleteRunKeep}
        confirmLabel={M.deleteRunConfirm}
        onConfirm={() => remove.mutate(reviewCount)}
      />
    </Card>
  );
}
