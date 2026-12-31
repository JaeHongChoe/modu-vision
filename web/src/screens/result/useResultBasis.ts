import { useRoutingForecast } from '../../api/routingForecast';
import type { RoutingForecast } from '../../api/generated';
import type { Project } from '../../api/types';
import { resultBasis, type ResultBasis } from '../../domain/resultBasis';
import { useNamedModel } from './useResultModel';

/** 저장한 평가가 자동 합격의 기준을 충족하는가. 묶음이 다르거나 그 평가를 쓸 수 없으면 undefined */
export function storedMet(
  data: RoutingForecast | null | undefined,
  model: string | null | undefined,
  split: string | null | undefined,
) {
  const stored = data?.stored;
  return stored &&
    stored.split === split &&
    data?.modelId === model &&
    !data?.evaluationOrientation &&
    !data?.regionMismatch &&
    !data?.regionHold
    ? (stored.certification?.met ?? stored.met)
    : undefined;
}

/** 지금 보고 있는 평가와 같은 묶음의 근거만 붙인다. */
export function useResultBasis(project: Project, basis: ResultBasis) {
  const pinned = useNamedModel();
  const model = pinned ?? project.activeModelId ?? project.latestModelId;
  const { data } = useRoutingForecast(project.id, basis.sorting ? null : model);
  return resultBasis(basis, storedMet(data, model, basis.split));
}
