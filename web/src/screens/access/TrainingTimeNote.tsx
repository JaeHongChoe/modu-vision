import type { Project } from '../../api';
import { LinkButton } from '../../components/Button';
import { formatStampSeconds } from '../../domain/format';
import { record as M } from '../../messages.record';
import { isLegacyModel, summaryOf, useTrainingHistory } from '../result/ModelRecord';
import { useResultModel } from '../result/useResultModel';

/**
 * 결과를 읽기만 하는 역할의 요약 위에 두는 줄: 수치가 학습 당시 이름표의 것이라는 표시, 학습 뒤 바뀐 사진 수,
 * 마지막으로 다시 평가한 결과. 담당자의 결과 화면(TrainingHistoryNote)과 같은 자료를 같은 문구 함수로 읽는다.
 */
export function TrainingTimeNote({ project }: { project: Project }) {
  const { items, usedId } = useResultModel(project);
  const model = items.find((m) => m.id === usedId && !isLegacyModel(m));
  const history = useTrainingHistory(project.id, model);
  const { changed, latest, failed, changesFailed } = history;
  if (!history.known || !(changed || latest || failed || changesFailed)) return null;
  return (
    <div className="training-history-note small" role="note">
      <b>{M.originalLabels}</b>
      {changed && !changesFailed && <span>{M.changedSince(changed)}</span>}
      {latest && (
        <span>
          {M.lastReview} · {formatStampSeconds(new Date(latest.evaluatedAt * 1000).toISOString())} ·{' '}
          {M.testUse(latest.evaluated, latest.originalTotal)} ·{' '}
          {summaryOf(latest, project.task === 'anomaly')}
          {latest.partial ? ` · ${M.partial}` : ''}
        </span>
      )}
      {failed && <span>{M.historyFailed}</span>}
      {changesFailed && <span>{M.changesFailed}</span>}
      {(failed || changesFailed) && (
        <LinkButton disabled={history.loading} onClick={history.retry}>
          {history.loading ? M.historyLoading : M.retryHistory}
        </LinkButton>
      )}
    </div>
  );
}
