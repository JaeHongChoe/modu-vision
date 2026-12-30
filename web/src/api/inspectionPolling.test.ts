import { environmentManager, QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { inspectionInterval } from './inspectionPolling';
import type { InspectionRun } from './inspection';
import { ApiError } from './types';

const run = (state: InspectionRun['state']) => ({ id: 'r', state }) as InspectionRun;

/** 화면과 같은 조회. `answer`가 던지면 서버가 응답하지 않은 때다. 요청한 시각(ms)을 모은다. */
function watch(answer: () => InspectionRun) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const started = Date.now();
  const asked: number[] = [];
  const observer = new QueryObserver<InspectionRun>(qc, {
    queryKey: ['inspection'],
    queryFn: () => {
      asked.push(Date.now() - started);
      return new Promise((resolve) => resolve(answer()));
    },
    refetchInterval: inspectionInterval,
  });
  const stop = observer.subscribe(() => {});
  return { asked, observer, close: () => (stop(), qc.clear()) };
}

describe('검사를 읽지 못한 동안 다시 읽는 간격', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // 조회 라이브러리는 화면이 없는 환경에서 주기적으로 읽지 않는다.
    environmentManager.setIsServer(() => false);
  });
  afterEach(() => {
    vi.useRealTimers();
    environmentManager.setIsServer(() => typeof window === 'undefined');
  });

  it.each([
    ['연결이 끊긴 때', () => new Error('Failed to fetch')],
    ['저장 공간이 모자란 때', () => new ApiError('disk_nearly_full', '저장 공간 부족')],
  ])('%s에는 5초, 10초, 30초로 늘리고 그 뒤 30초를 유지한다', async (_, error) => {
    let down = false;
    const w = watch(() => {
      if (down) throw error();
      return run('running');
    });
    await vi.advanceTimersByTimeAsync(2_500);
    expect(w.asked).toEqual([0, 1_000, 2_000]);
    down = true;
    await vi.advanceTimersByTimeAsync(80_000);
    expect(w.asked.slice(3)).toEqual([3_000, 8_000, 18_000, 48_000, 78_000]);
    // 다시 읽으면 진행 중인 검사의 1초 간격으로 돌아간다. 다음에 끊기면 처음부터 센다.
    down = false;
    await vi.advanceTimersByTimeAsync(28_000);
    expect(w.asked.slice(8)).toEqual([108_000, 109_000, 110_000]);
    down = true;
    await vi.advanceTimersByTimeAsync(8_000);
    expect(w.asked.slice(11)).toEqual([111_000, 116_000]);
    w.close();
  });

  it('한 번도 읽지 못한 검사도 간격을 늘린다', async () => {
    const w = watch(() => {
      throw new ApiError('not_found', '없음');
    });
    await vi.advanceTimersByTimeAsync(50_000);
    expect(w.asked).toEqual([0, 5_000, 15_000, 45_000]);
    w.close();
  });

  it('‘다시 시도’는 간격을 기다리지 않고 읽는다', async () => {
    let down = true;
    const w = watch(() => {
      if (down) throw new Error('끊김');
      return run('completed');
    });
    await vi.advanceTimersByTimeAsync(16_000);
    expect(w.asked).toEqual([0, 5_000, 15_000]);
    down = false;
    await w.observer.refetch();
    expect(w.asked).toEqual([0, 5_000, 15_000, 16_000]);
    await vi.advanceTimersByTimeAsync(10_500);
    expect(w.asked.slice(4)).toEqual([26_000]);
    w.close();
  });
});
