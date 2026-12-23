import { useEffect, useRef } from 'react';
import { useSetNormalLabel, type Project, type Dataset } from '../../api';
import { ambiguousLabel, labelSize, recognisedNormalLabel } from '../../domain/dataset';

/** 지정 해제 기록이 없는 이전 서버를 쓸 때만 이 브라우저의 선택을 참조한다. */
const declinedKey = (projectId: string) => `mv-normal-declined:${projectId}`;
function declinedNormal(projectId: string): boolean {
  try {
    return localStorage.getItem(declinedKey(projectId)) === '1';
  } catch {
    return false;
  }
}
function declineNormal(projectId: string, declined: boolean): void {
  try {
    if (declined) localStorage.setItem(declinedKey(projectId), '1');
    else localStorage.removeItem(declinedKey(projectId));
  } catch {
    /* 저장소를 못 쓰면 기억하지 않는다 */
  }
}

/** 사진을 검색하면 칸이 잠시 사라진다. 지정 여부와 저장 상태는 같은 프로젝트를 보는 동안 유지한다. */
export function useNormalLabel(
  projectId: string,
  project: Project | undefined,
  dataset: Dataset | undefined,
) {
  const setNormal = useSetNormalLabel(projectId);
  const autoNormal = useRef(false);
  useEffect(() => {
    if (
      !project ||
      project.task !== 'goodbad' ||
      project.normalLabel ||
      project.normalLabelRequired ||
      project.legacyNormalLabels != null ||
      project.activeModelId ||
      project.latestModelId ||
      (project.access &&
        (!project.access.actions.includes('operate') ||
          !project.access.actions.includes('manage'))) ||
      !dataset ||
      dataset.kind !== 'classification' ||
      ambiguousLabel(dataset.labels.map((label) => label.name)) ||
      autoNormal.current ||
      (project.normalLabelCleared ?? declinedNormal(projectId))
    )
      return;
    const names = dataset.labels.filter((l) => labelSize(l) > 0).map((l) => l.name);
    const found = names.length >= 2 ? recognisedNormalLabel(names) : null;
    if (!found) return;
    autoNormal.current = true;
    setNormal.mutate(found);
  }, [projectId, project, dataset, setNormal]);
  const saveNormal = (value: string) => {
    autoNormal.current = true;
    setNormal.mutate(value || null, {
      onSuccess: (saved) =>
        declineNormal(projectId, value === '' && saved.normalLabelCleared === undefined),
    });
  };
  /** 담당자가 `지정 안 함`이나 `종류만 분류`를 이미 골랐다 */
  const declined = project?.normalLabelCleared ?? declinedNormal(projectId);
  return { setNormal, saveNormal, declined };
}
