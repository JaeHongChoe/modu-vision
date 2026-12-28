import { useDesignations } from '../../api';
import type { DesignationEntry } from '../../api/designation';
import { formatDateTime } from '../../domain/format';
import { modelNumber } from '../../domain/modelNames';
import type { OperatingModel } from '../../messages.designated';

/** 지정 이력(최근 것부터)에서 지금 운영 모델의 번호와 지정한 시각을 읽는다 */
export function operatingModelOf(
  items: readonly Pick<DesignationEntry, 'at' | 'modelId'>[] | undefined,
  modelId: string | null | undefined,
): OperatingModel | null {
  if (!modelId) return null;
  const at = items?.find((entry) => entry.modelId === modelId)?.at;
  return {
    number: modelNumber(modelId),
    designated: formatDateTime(at),
    earlier: !!items?.some((entry) => entry.modelId !== modelId),
  };
}

export const useOperatingModel = (projectId: string, modelId: string | null | undefined) =>
  operatingModelOf(useDesignations(projectId).data?.items, modelId);
