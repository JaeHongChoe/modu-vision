import { describe, expect, it } from 'vitest';
import { browserRecovery, memoryRecovery, recoveryKey } from './maskRecovery';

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

  it('브라우저 저장소를 쓸 수 없으면 조용히 넘어간다 (편집을 막지 않는다)', async () => {
    const key = recoveryKey('a', 'p1');
    await expect(
      browserRecovery.put(key, { strokes: [], revision: 1, at: 1 }),
    ).resolves.toBeUndefined();
    await expect(browserRecovery.get(key)).resolves.toBeNull();
    await expect(browserRecovery.delete(key)).resolves.toBeUndefined();
  });
});
