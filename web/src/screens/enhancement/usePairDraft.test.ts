import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { loadPairs, saveJob, savePairs, savedJob, type PairState } from './usePairDraft';

const data = new Map<string, string>();
beforeEach(() => {
  data.clear();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  });
});
afterEach(() => vi.unstubAllGlobals());

const chosen: PairState = {
  mode: 'real',
  real: [{ highPhotoId: 'a', lowPhotoId: 'b', scene: '1' }],
  synthetic: [],
};

describe('고른 사진 쌍', () => {
  it('팀에서는 계정마다 따로 두어 다음 사람에게 보이지 않고, 돌아온 본인에게는 남아 있다', () => {
    savePairs('p', chosen, 'one');
    saveJob('p', 'job-1', 'one');
    expect(loadPairs('p', 'two').real).toEqual([]);
    expect(savedJob('p', 'two')).toBeNull();
    savePairs('p', { ...chosen, real: [] }, 'two');
    expect(loadPairs('p', 'one')).toEqual(chosen);
    expect(savedJob('p', 'one')).toBe('job-1');
  });

  it('작성자가 없는 이전 버전의 초안은 팀에서 보이지 않고 지워지지도 않는다. 로그인 없는 설치는 그대로 쓴다', () => {
    savePairs('p', chosen);
    saveJob('p', 'job-1');
    expect([...data.keys()]).toEqual(['mv-enh-pairs-p', 'mv-enh-job-p']);
    expect(loadPairs('p', 'one').real).toEqual([]);
    expect(savedJob('p', 'one')).toBeNull();
    saveJob('p', null, 'one');
    expect(loadPairs('p')).toEqual(chosen);
    expect(savedJob('p')).toBe('job-1');
  });
});
