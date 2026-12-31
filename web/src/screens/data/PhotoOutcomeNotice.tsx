import { usePhotoOutcome } from '../../api';
import { Button } from '../../components/Button';
import { usePageToast } from '../../components/Toast';
import { board as M } from '../../messages';

/** 결과를 확인하지 못한 사진 작업(이동·삭제·제외·되돌리기·영구 삭제). 목록을 다시 읽을 때까지 남는다. */
export function PhotoOutcomeNotice({ projectId }: { projectId: string }) {
  const { outcome, reading } = usePhotoOutcome(projectId);
  const toast = usePageToast();
  if (!outcome) return null;
  return (
    <div className="warn row" role="alert">
      <span>{outcome.message}</span>
      <Button
        size="sm"
        disabled={reading.isPending}
        onClick={() => reading.mutate(outcome, { onSuccess: () => toast(M.listRead) })}
      >
        {reading.isPending ? M.readingList : M.readList}
      </Button>
    </div>
  );
}
