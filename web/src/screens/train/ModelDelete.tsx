import { useState } from 'react';
import { Link } from 'react-router-dom';
import { formatDateTime, formatShortId } from '../../domain/format';
import { modelNumber } from '../../domain/modelNames';
import { ApiError, useProjectManager, useDeleteModel } from '../../api';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { lifecycle as M } from '../../messages.lifecycle';

function InspectionLinks({ projectId, ids }: { projectId: string; ids: string[] }) {
  const [shown, setShown] = useState(3);
  const prefixes = new Set<string>();
  const duplicates = new Set<string>();
  for (const id of ids) {
    const prefix = formatShortId(id);
    if (prefixes.has(prefix)) duplicates.add(prefix);
    prefixes.add(prefix);
  }
  return (
    <>
      {ids.slice(0, shown).map((id) => {
        const prefix = formatShortId(id);
        return (
          <Link key={id} className="link" to={`/p/${projectId}/operate/inspect/${id}`}>
            {M.openInspection(duplicates.has(prefix) ? id : prefix)}
          </Link>
        );
      })}
      {shown < ids.length && (
        <Button size="sm" onClick={() => setShown((n) => n + 10)}>
          {M.moreInspections(ids.length - shown)}
        </Button>
      )}
    </>
  );
}

/** 삭제 기록과 일치하는 파일만 정리합니다. 이미 삭제한 모델을 선택 목록에 돌려놓지 않습니다. */
export function PendingModelCleanup({
  projectId,
  modelId,
  deletedAt,
}: {
  projectId: string;
  modelId: string;
  deletedAt: string;
}) {
  const manage = useProjectManager(projectId);
  const cleanup = useDeleteModel(projectId, deletedAt);
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const title = M.modelPending(modelNumber(modelId), formatDateTime(deletedAt) ?? '');
  const changed =
    cleanup.error instanceof ApiError && cleanup.error.code === 'deletion_changed'
      ? cleanup.error.message
      : null;
  return (
    <div role="alert">
      <WarningBox
        tone="warn"
        title={title}
        body={changed ?? (manage ? M.modelPendingHelp : M.pendingRole)}
      >
        {manage && !changed && (
          <>
            <Button
              size="sm"
              variant="danger"
              aria-label={M.retryModelLabel(modelNumber(modelId))}
              disabled={cleanup.isPending || cleanup.isSuccess}
              onClick={() => setConfirm(true)}
            >
              {M.retryModel}
            </Button>
            {cleanup.isError && <p>{M.modelRetryFailed}</p>}
            <ConfirmDialog
              open={confirm}
              onOpenChange={setConfirm}
              title={M.retryModelTitle}
              body={M.retryModelBody(modelNumber(modelId), formatDateTime(deletedAt) ?? '')}
              keepLabel={M.deleteModelKeep}
              confirmLabel={M.deleteModelConfirm}
              onConfirm={() =>
                cleanup.mutate(modelId, { onSuccess: () => toast(M.retryModelDone) })
              }
            />
          </>
        )}
      </WarningBox>
    </div>
  );
}

/** 모델 삭제. 사용 중·진행 중·보관 전 검사가 참조하는 모델은 서버가 거절하고 이유를 말한다. */
export function ModelDelete({
  remove,
  projectId,
  modelId,
  name,
  description,
  inUse,
}: {
  remove: ReturnType<typeof useDeleteModel>;
  projectId: string;
  modelId: string;
  name: string;
  description: { name: string | null; note: string | null };
  inUse: boolean;
}) {
  const admin = useProjectManager(projectId);
  const toast = useToast();
  const [confirm, setConfirm] = useState<{
    title: string;
    name: string | null;
    note: string | null;
  } | null>(null);
  const refusal =
    typeof remove.variables === 'object' &&
    remove.variables.id === modelId &&
    remove.error instanceof ApiError
      ? remove.error
      : null;
  return (
    <div className="stack model-delete">
      <h3>{M.deleteModel}</h3>
      {inUse && <p className="small muted">{M.deleteModelInUse}</p>}
      {!admin && <p className="small muted">이 작업에 필요한 권한이 없습니다.</p>}
      <div>
        <Button
          size="sm"
          variant="danger"
          disabled={!admin || remove.isPending}
          onClick={() => setConfirm({ title: name, ...description })}
        >
          {M.deleteModel}
        </Button>
      </div>
      {refusal && (
        <div role="alert">
          <WarningBox tone="warn" title={M.deleteRefusedTitle} body={refusal.message}>
            {refusal.code === 'model_inspection_reference' && refusal.details.length > 0 && (
              <InspectionLinks projectId={projectId} ids={refusal.details} />
            )}
          </WarningBox>
        </div>
      )}
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={M.deleteModelTitle}
        body={
          M.deleteModelBody(confirm?.title ?? name) +
          (confirm?.note ? ` 메모는 ‘${confirm.note}’입니다.` : '')
        }
        keepLabel={M.deleteModelKeep}
        confirmLabel={M.deleteModelConfirm}
        onConfirm={() =>
          confirm &&
          remove.mutate(
            { id: modelId, name: confirm.name, note: confirm.note },
            { onSuccess: () => toast(M.deleteModelDone) },
          )
        }
      />
    </div>
  );
}
