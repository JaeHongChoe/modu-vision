import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  browserRecovery,
  LOOKUP_LIMIT_MS,
  memoryRecovery,
  openingCopy,
  recoveryKey,
} from './maskRecovery';

afterEach(() => vi.useRealTimers());

describe('저장하지 않은 획의 복구본', () => {
  it('프로젝트와 사진마다 따로 둔다', () => {
    expect(recoveryKey('a', 'p1')).not.toBe(recoveryKey('a', 'p2'));
    expect(recoveryKey('a', 'p1')).not.toBe(recoveryKey('b', 'p1'));
  });

  it('기존 단일 사용 복구본과 팀 계정별 복구본을 서로 구분한다', () => {
    expect(recoveryKey('a', 'p1')).toBe('a/p1');
    expect(
      new Set(
        [undefined, 'one', 'two', 'one/two', 'one%2Ftwo'].map((owner) =>
          recoveryKey('a', 'p1', owner),
        ),
      ).size,
    ).toBe(5);
  });

  it('메모리 저장소: 남기고, 읽고, 지운다', async () => {
    const store = memoryRecovery();
    const key = recoveryKey('a', 'p1');
    await store.put(key, { strokes: [], revision: 3, at: 1 });
    expect((await store.get(key))?.revision).toBe(3);
    await store.delete(key);
    expect(await store.get(key)).toBeNull();
  });

  it('저장소가 답하지 않으면 정한 시간 뒤 복구본 없이 연다', async () => {
    vi.useFakeTimers();
    const silent = { ...memoryRecovery(), keys: () => new Promise<string[]>(() => {}) };
    const opened = vi.fn();
    void openingCopy(silent, recoveryKey('a', 'p1')).then(opened);
    await vi.advanceTimersByTimeAsync(LOOKUP_LIMIT_MS - 1);
    expect(opened).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(opened).toHaveBeenCalledWith(null);
  });

  it('저장소가 답하면 기다리지 않고 남은 복구본을 준다', async () => {
    const store = memoryRecovery();
    const key = recoveryKey('a', 'p1');
    await store.put(key, { strokes: [], revision: 3, at: 1 });
    expect((await openingCopy(store, key))?.revision).toBe(3);
  });

  it('브라우저 저장소를 쓸 수 없으면 조용히 넘어간다 (편집을 막지 않는다)', async () => {
    const key = recoveryKey('a', 'p1');
    await expect(
      browserRecovery.put(key, { strokes: [], revision: 1, at: 1 }),
    ).resolves.toBeUndefined();
    await expect(browserRecovery.get(key)).resolves.toBeNull();
    await expect(browserRecovery.delete(key)).resolves.toBeUndefined();
  });
});
