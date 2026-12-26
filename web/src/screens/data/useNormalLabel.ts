import { useSetNormalLabel, type Project, type Dataset } from '../../api';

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

/**
 * 양품 이름표의 저장. 이름만 보고 저장하지 않으며, 사람이 답할 때만 보낸다.
 * 사진을 검색하면 칸이 잠시 사라지므로 저장 상태는 같은 프로젝트를 보는 동안 유지한다.
 */
export function useNormalLabel(
  projectId: string,
  project: Project | undefined,
  dataset: Dataset | undefined,
) {
  const setNormal = useSetNormalLabel(projectId);
  /** 화면에 있는 이름표와 사진 수를 읽은 때의 설정 번호. 답은 이 번호와 함께만 저장한다. */
  const revision = dataset?.kind === 'classification' ? dataset.settingsRevision : null;
  const saveNormal = (value: string, seen = revision, misses?: number) => {
    setNormal.mutate(
      { label: value || null, revision: seen, misses },
      {
        onSuccess: (saved) =>
          declineNormal(projectId, value === '' && saved.normalLabelCleared === undefined),
      },
    );
  };
  /** 담당자가 `지정 안 함`이나 `종류만 분류`를 이미 골랐다 */
  const declined = project?.normalLabelCleared ?? declinedNormal(projectId);
  return { setNormal, saveNormal, revision, declined };
}
