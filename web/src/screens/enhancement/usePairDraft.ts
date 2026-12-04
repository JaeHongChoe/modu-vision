import { useCallback, useState } from 'react';
import type { PairDraft, PairMode } from '../../domain/enhancement';

/** 고른 쌍은 서버에 저장하는 계약이 없어 이 브라우저에만 남는다 (프로젝트별). 쓸 수 없으면 화면 안에서만 유지한다. */
export interface PairState {
  mode: PairMode;
  real: PairDraft[];
  synthetic: PairDraft[];
}

const key = (projectId: string) => `mv-enh-pairs-${projectId}`;
const empty: PairState = { mode: 'real', real: [], synthetic: [] };

function load(projectId: string): PairState {
  try {
    const raw = localStorage.getItem(key(projectId));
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

export function usePairDraft(projectId: string): [PairState, (next: PairState) => void] {
  const [state, setState] = useState<PairState>(() => load(projectId));
  const update = useCallback(
    (next: PairState) => {
      setState(next);
      try {
        localStorage.setItem(key(projectId), JSON.stringify(next));
      } catch {
        /* 저장할 수 없으면 이 화면 안에서만 유지한다 */
      }
    },
    [projectId],
  );
  return [state, update];
}

const jobKey = (projectId: string) => `mv-enh-job-${projectId}`;
export function savedJob(projectId: string): string | null {
  try {
    return localStorage.getItem(jobKey(projectId));
  } catch {
    return null;
  }
}
export function saveJob(projectId: string, id: string | null) {
  try {
    if (id) localStorage.setItem(jobKey(projectId), id);
    else localStorage.removeItem(jobKey(projectId));
  } catch {
    /* 무시 */
  }
}
