import { useQueryClient } from '@tanstack/react-query';
import { ApiError, refreshInspectionPolicy, type useJudgePhoto } from '../../api';
import { Button } from '../../components/Button';
import { result as M } from '../../messages';

/** 사진을 자동으로 다른 모델에 보내지 않는다. 새 결과를 확인한 사람이 다시 선택한다. */
export function JudgeError({
  projectId,
  judge,
}: {
  projectId: string;
  judge: ReturnType<typeof useJudgePhoto>;
}) {
  const qc = useQueryClient();
  if (judge.changed) {
    const reload = async () => {
      await refreshInspectionPolicy(qc, projectId);
      judge.reset();
    };
    return (
      <div className="row" role="alert">
        <span>{M.judgeChanged}</span>
        <Button size="sm" onClick={() => void reload()}>
          {M.reloadCurrent}
        </Button>
      </div>
    );
  }
  if (!judge.isError) return null;
  return (
    <p role="alert" className="form-error">
      {judge.error instanceof ApiError ? judge.error.message : M.judgeFailed}
    </p>
  );
}
