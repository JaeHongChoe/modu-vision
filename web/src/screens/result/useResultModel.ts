import { createContext, useContext } from 'react';
import { hasComparison } from '../../domain/training';
import {
  sameInspectionChoice,
  useModels,
  type InspectionChoice,
  type ModelList,
  type Project,
} from '../../api';

/** 결과와 프로젝트를 따로 읽는 사이에 같은 후보가 운영 모델이 될 수도 있다. */
export function matchesResultModel(
  project: Project,
  models?: ModelList,
  selection?: InspectionChoice,
) {
  if (!selection) return true;
  const activeId = project.activeModelId ?? null;
  return (
    (!models || models.activeModelId === activeId) &&
    sameInspectionChoice(selection, {
      modelId: activeId ?? project.latestModelId ?? null,
      trial: !activeId,
    })
  );
}

export const NamedModel = createContext<string | null>(null);
export const useNamedModel = () => useContext(NamedModel);

/** 결과 제목, 비교와 보고서에서 같은 모델을 고른다. 새 학습이 끝나도 운영 모델은 바뀌지 않는다. */
export function useResultModel(project: Project, enabled = true) {
  const models = useModels(project.id, enabled);
  const items = models.data?.items ?? [];
  // 목록을 읽지 못한 경우에도 운영 모델이 있는 프로젝트에서 다른 모델로 바꾸지 않는다.
  const activeId = models.data
    ? (models.data.activeModelId ?? null)
    : (project.activeModelId ?? null);
  // 최신 모델을 명시적으로 비운 프로젝트에서는 목록의 검증 전용 후보를 대신 쓰지 않는다.
  const pinned = useNamedModel();
  const usedId =
    pinned ??
    activeId ??
    (project.latestModelId === undefined
      ? (items.find((m) => !m.validationOnly && !m.searchId)?.id ?? null)
      : project.latestModelId);
  const canCompare =
    (project.access?.actions.includes('operate') ?? true) && hasComparison(items, usedId);
  const choice = { modelId: usedId, trial: !activeId, revision: project.settingsRevision };
  return { models, items, activeId, usedId, canCompare, choice, pinned };
}
