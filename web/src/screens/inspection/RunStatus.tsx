import type { InspectionRun } from '../../api';
import { Pill } from '../../components/Tag';
import {
  attentionCount,
  openReviewCount,
  runStateText,
  secondCheckAttention,
  waitsToStore,
} from '../../domain/inspection';
import { inspection } from '../../messages';
import { line } from '../../messages.line';
import { operation } from '../../messages.operation';

/** 검사 중에는 완료된 사진 수가 계속 바뀐다. 역할과 관계없이 상태와 시험 여부를 수치와 함께 표시한다. */
export function RunStatus({ run, silent = false }: { run: InspectionRun; silent?: boolean }) {
  const check = secondCheckAttention(run);
  const checkState = run.secondChecks?.pending
    ? inspection.secondCheckPending
    : run.secondChecks?.unmatched
      ? inspection.secondCheckUnmatched
      : inspection.secondCheckDifference;
  return (
    <>
      {run.trial && <Pill tone="warn">{operation.trial.tag}</Pill>}{' '}
      {run.watch && <Pill>{line.live.tag}</Pill>}{' '}
      {run.deletedAt ? (
        <Pill>{inspection.atDeletion(inspection.state[run.state])}</Pill>
      ) : (run.state === 'running' || run.state === 'accepted') &&
        !silent &&
        !waitsToStore(run) ? (
        // 되고 있는 일은 경고가 아니다: 재검의 주황 대신 진행의 파란색을 쓴다.
        <span className="pill going">{runStateText(run)}</span>
      ) : (
        <Pill
          tone={
            run.state === 'failed'
              ? 'bad'
              : run.state === 'completed' && attentionCount(run) === 0 && !check
                ? 'ok'
                : 'warn'
          }
        >
          {run.state === 'completed' &&
          (openReviewCount(run) > 0 || (!check && run.reviewCount > 0))
            ? inspection.processingDone
            : run.state === 'completed' && check
              ? checkState
              : runStateText(run, silent)}
        </Pill>
      )}
    </>
  );
}
