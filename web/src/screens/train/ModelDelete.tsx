import { useState } from 'react';
import { ApiError, useProjectManager, useDeleteModel } from '../../api';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { lifecycle as M } from '../../messages.lifecycle';

/** 모델 삭제(관리자). 사용 중·진행 중·보관 전 검사가 참조하는 모델은 서버가 거절하고 이유를 말한다. */
export function ModelDelete({
  projectId,
  modelId,
  name,
  inUse,
}: {
  projectId: string;
  modelId: string;
  name: string;
  inUse: boolean;
}) {
  const admin = useProjectManager(projectId);
  const remove = useDeleteModel(projectId);
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const refusal = remove.error instanceof ApiError ? remove.error : null;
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
          onClick={() => {
            remove.reset();
            setConfirm(true);
          }}
        >
          {M.deleteModel}
        </Button>
      </div>
      {refusal && (
        <div role="alert">
          <WarningBox tone="warn" title={M.deleteRefusedTitle} body={refusal.message} />
        </div>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={M.deleteModelTitle}
        body={M.deleteModelBody(name)}
        keepLabel={M.deleteModelKeep}
        confirmLabel={M.deleteModelConfirm}
        onConfirm={() => remove.mutate(modelId, { onSuccess: () => toast(M.deleteModelDone) })}
      />
    </div>
  );
}
