import type { Project } from '../../api';
import { useRelease } from '../../api/release';
import { useRoutingForecast } from '../../api/routingForecast';
import { canTrain } from '../../domain/resumeStep';
import { fieldLimit } from '../../messages.evidence';

/** 위험 상한이 없는 이전 모델은 근거 카드가 없다. 이때도 서버가 판정한 학습 조건을 쓴다. */
export function useFieldLimit(project: Project, modelId: string | null) {
  const { automaticPass } = useRelease();
  const current =
    modelId &&
    modelId === project.activeModelId &&
    project.classificationMode !== 'sorting' &&
    (project.task === 'goodbad' || project.task === 'kinds');
  const evidence = project.passEvidence;
  const { data } = useRoutingForecast(project.id, current && !evidence ? modelId : null);
  if (!current || (evidence?.modelId && evidence.modelId !== modelId)) return null;
  const trains = canTrain(project);
  if (project.normalLabelRequired)
    return fieldLimit('normal_label_required', automaticPass, undefined, trains);
  if (evidence) return fieldLimit(evidence.reason, automaticPass, evidence.remedy, trains);
  if (!data?.held || data.modelId !== modelId) return null;
  const basis = data.progress?.conditions.find(
    (row) => row.key === 'training_basis' && row.state === 'blocked',
  );
  return fieldLimit(data.holdReason ?? basis?.reason, automaticPass, data.remedy, trains);
}
