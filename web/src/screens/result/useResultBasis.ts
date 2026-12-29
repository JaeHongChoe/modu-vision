import { useRoutingForecast } from '../../api/routingForecast';
import type { Project } from '../../api/types';
import { resultBasis, type ResultBasis } from '../../domain/resultBasis';
import { useNamedModel } from './useResultModel';

/** 지금 보고 있는 평가와 같은 묶음의 근거만 붙인다. */
export function useResultBasis(project: Project, basis: ResultBasis) {
  const pinned = useNamedModel();
  const model = pinned ?? project.activeModelId ?? project.latestModelId;
  const { data } = useRoutingForecast(project.id, basis.sorting ? null : model);
  const stored = data?.stored;
  const met =
    stored &&
    stored.split === basis.split &&
    data?.modelId === model &&
    !data?.evaluationOrientation &&
    !data?.regionMismatch &&
    !data?.regionHold
      ? (stored.certification?.met ?? stored.met)
      : undefined;
  return resultBasis(basis, met);
}
