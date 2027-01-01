import { ApiError } from '../../api';
import { Button } from '../../components/Button';
import { KIND_GONE } from '../../domain/boxKinds';
import { detection as M, segmentation } from '../../messages';
import { saveState as S } from '../../messages.editor';
import { labelEdit as L } from '../../messages.labeledit';
import { clockText, type SaveStatus } from './useBoxEdits';

/**
 * 저장의 끝은 셋이다: 서버가 저장했다고 답했거나, 거절했거나, 답이 없다. 답이 없는 동안에는 어느 자리에서도 저장하지
 * 못했다고도, 저장되었다고도 말하지 않는다. 저장 줄과 학습 앞의 줄은 같은 것을 말한다.
 */

/** 박스 편집기의 `다음` 앞의 줄. 저장에 대해 할 말이 없으면 null */
export function boxBeforeTrain(
  status: SaveStatus,
  edits: { pending: boolean; onlyEmpty: boolean },
): string | null {
  if (status.kind !== 'error') return null;
  if (status.code === KIND_GONE) return L.kindBeforeTrain;
  if (!edits.pending || status.code === 'revision_conflict') return null;
  if (status.code === 'annotation_reload_failed')
    return status.unconfirmed ? S.refusedBeforeTrain : S.conflictBeforeTrain;
  if (status.unconfirmed) return status.refusal ? S.refusedBeforeTrain : S.unknownBeforeTrain;
  return edits.onlyEmpty ? S.retryEmptyBeforeTrain : S.retryBeforeTrain;
}

/** 끝나지 않은 마스크 저장의 말과 단추. step: 되돌리기·다시 실행의 저장이어서 다시 보낼 획이 없다. */
export function maskProblem(error: Error, step: boolean) {
  const code = error instanceof ApiError ? error.code : null;
  const unknown = code === 'mask_unknown';
  const reloadFailed = code === 'mask_reload_failed' || code === 'mask_conflict_unread';
  /** 나중에 보낸 저장만 거절되었다. 앞의 저장은 다시 읽어야 안다. */
  const refusedLater = code === 'mask_refused_unknown';
  const whole = reloadFailed || unknown || refusedLater || code === 'mask_stored_before';
  return {
    text:
      whole || error.message === segmentation.overtaken
        ? error.message
        : `${segmentation.saveFailed} ${error.message}`,
    act: unknown && !step ? 'resend' : reloadFailed || unknown || refusedLater ? 'reload' : null,
    beforeTrain:
      code === 'mask_conflict_unread'
        ? S.conflictBeforeTrain
        : reloadFailed || refusedLater || (unknown && step)
          ? segmentation.unknownStepNext
          : unknown
            ? segmentation.unknownNext
            : null,
  } as const;
}

/**
 * 저장 상태 한 줄. 높이가 고정되어 있어 상태가 바뀌어도 편집기가 움직이지 않는다(검토 4장 8번).
 * 실패하면 이유와 `다시 저장`(다시 읽기 실패이거나, 앞의 저장을 모르는 채 나중 것이 거절되었으면 `다시 불러오기`)을 보인다.
 */
export function SaveLine({
  status,
  currentId,
  pending,
  kindAction,
  onRetry,
}: {
  status: SaveStatus;
  currentId: string;
  pending: boolean;
  /** 종류가 없는 박스: 그 사진을 열거나 종류를 고르는 칸을 펼치는 단추. 칸이 보이면 단추가 없다. */
  kindAction: string | null;
  onRetry: () => void;
}) {
  if (status.kind === 'error')
    return (
      <div className="save-line error" role="alert">
        <span>{S.failed(status.file, status.message)}</span>
        {(status.code !== KIND_GONE || kindAction) && (
          <Button size="sm" disabled={pending || status.checking} onClick={onRetry}>
            {kindAction ??
              (status.code === 'annotation_reload_failed' || status.refusal
                ? M.retryLoad
                : status.code === 'revision_conflict'
                  ? currentId === status.photoId
                    ? S.dismissConflict
                    : S.openConflict
                  : S.retry)}
          </Button>
        )}
      </div>
    );
  return (
    <p className="save-line small muted" role="status">
      {status.kind === 'saving'
        ? S.saving
        : status.kind === 'pending'
          ? S.pending
          : status.kind === 'saved'
            ? S.saved(clockText(status.at))
            : S.idle}
    </p>
  );
}
