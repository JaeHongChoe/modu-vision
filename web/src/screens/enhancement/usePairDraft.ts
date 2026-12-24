import { useCallback, useState } from 'react';
import type { PairDraft, PairMode } from '../../domain/enhancement';
import { useAccount } from '../TeamSession';

/** 고른 쌍은 서버에 저장하는 계약이 없어 이 브라우저에만 남는다 (프로젝트별). 쓸 수 없으면 화면 안에서만 유지한다. */
export interface PairState {
  mode: PairMode;
  real: PairDraft[];
  synthetic: PairDraft[];
}

// 팀에서는 계정마다 따로 둔다. 작성자가 없는 이전 버전의 초안은 누구에게도 보이지 않고 지우지도 않는다.
// 로그인 없이 쓰는 설치는 이전 키를 그대로 쓴다.
const scope = (projectId: string, owner?: string) =>
  owner === undefined ? projectId : `team/${encodeURIComponent(owner)}/${projectId}`;
const key = (projectId: string, owner?: string) => `mv-enh-pairs-${scope(projectId, owner)}`;
const empty: PairState = { mode: 'real', real: [], synthetic: [] };

export function loadPairs(projectId: string, owner?: string): PairState {
  try {
    const raw = localStorage.getItem(key(projectId, owner));
    if (!raw) return empty;
    const v = JSON.parse(raw) as Partial<PairState>;
    return {
      mode: v.mode === 'synthetic' ? 'synthetic' : 'real',
      real: Array.isArray(v.real) ? v.real : [],
      synthetic: Array.isArray(v.synthetic) ? v.synthetic : [],
    };
  } catch {
    return empty;
  }
}

export function savePairs(projectId: string, next: PairState, owner?: string) {
  try {
    localStorage.setItem(key(projectId, owner), JSON.stringify(next));
  } catch {
    /* 저장할 수 없으면 이 화면 안에서만 유지한다 */
  }
}

export function usePairDraft(projectId: string): [PairState, (next: PairState) => void] {
  const owner = useAccount()?.id;
  const [state, setState] = useState<PairState>(() => loadPairs(projectId, owner));
  const update = useCallback(
    (next: PairState) => {
      setState(next);
      savePairs(projectId, next, owner);
    },
    [projectId, owner],
  );
  return [state, update];
}

const jobKey = (projectId: string, owner?: string) => `mv-enh-job-${scope(projectId, owner)}`;
export function savedJob(projectId: string, owner?: string): string | null {
  try {
    return localStorage.getItem(jobKey(projectId, owner));
  } catch {
    return null;
  }
}
export function saveJob(projectId: string, id: string | null, owner?: string) {
  try {
    if (id) localStorage.setItem(jobKey(projectId, owner), id);
    else localStorage.removeItem(jobKey(projectId, owner));
  } catch {
    /* 무시 */
  }
}
