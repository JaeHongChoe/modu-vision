import { QueryClient } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './api/types';
import { inspectionStartError, keys } from './api/hooks';
import { creationRequests } from './api/useOnePress';
import { receivedFiles, type PlannedFile } from './domain/uploadPlan';

afterEach(() => {
  vi.useRealTimers();
});

describe('SV28 첫 답을 잃은 뒤 다시 보낸 시작이 바뀐 기준 때문에 거절될 때', () => {
  const refused = new ApiError('inspection_policy_changed', '판정 기준이 바뀌었습니다.');
  const reread = async (error: unknown) => {
    const qc = new QueryClient();
    qc.setQueryData(keys.project('p'), { id: 'p' });
    void inspectionStartError(qc, 'p', error);
    return qc.getQueryState(keys.project('p'))?.isInvalidated;
  };
  let told: unknown;
  beforeEach(async () => {
    vi.useFakeTimers();
    let n = 0;
    const press = creationRequests()('검사가', '/start', { revision: 1 }, async () => {
      if (!n++) throw new ApiError('unreachable', '');
      throw refused;
    }).catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(1000);
    told = await press;
    expect(n).toBe(2);
    expect(told).toMatchObject({ code: 'outcome_unknown' });
    expect(await reread(refused)).toBe(true);
  });
  it('바뀐 기준을 다시 읽어, 같은 시작이 같은 이유로 계속 거절되지 않게 한다', async () => {
    expect(await reread(told)).toBe(true);
  });
});

describe('SV24 같은 이름이 여럿인 묶음에서 저장된 파일', () => {
  const batch = ['x', 'y', 'z'].map((body) => {
    const file = new File([body], 'part.png');
    return { file, path: 'part.png', name: 'part.png' } as unknown as PlannedFile;
  });
  const paths = ['part.png', 'part.png'];
  it.each([0, 1, 2])('손상된 파일이 %s번째이면 나머지 둘만 저장된 것이다', (at) => {
    const got = receivedFiles(batch, paths, [{ name: 'part.png', sourceIndex: at }]);
    expect(got).toEqual(batch.filter((_, i) => i !== at).map((f) => f.file));
  });
  it('순번을 주지 않는 이전 서버이면 어느 것도 저장된 파일로 짚지 않는다', () => {
    expect(receivedFiles(batch, paths, [{ name: 'part.png' }])).toEqual([]);
  });
});
