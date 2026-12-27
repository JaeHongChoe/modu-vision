import { EvaluationNote } from './StartChecks';
import type { TrainingPlan } from '../../api';
import { LinkButton } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { train as M } from '../../messages';

export function PendingLabelChecks({
  counts,
  onRefresh,
}: {
  counts: TrainingPlan['labelChecks'];
  onRefresh: () => void;
}) {
  if (!counts) return null;
  return (
    <>
      <EvaluationNote sample={counts.evaluationSample} />
      {!!counts.pending && (
        <WarningBox
          tone="warn"
          title={M.pendingLabels(counts.pending)}
          body={M.pendingLabelDetail(counts.below)}
        >
          <LinkButton onClick={onRefresh}>{M.refreshLabels}</LinkButton>
        </WarningBox>
      )}
    </>
  );
}
