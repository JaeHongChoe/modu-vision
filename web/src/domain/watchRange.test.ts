import { describe, expect, it } from 'vitest';
import { uncertainPeriodStart, watchRange } from './inspection';

type Run = Parameters<typeof watchRange>[0];
const run = (total: number, ...last: (number | null)[]): Run => ({
  total,
  modelSwitches: last.map((lastPhotoNumber) => ({
    at: '2026-12-24T09:00:00+00:00',
    previousModelId: 'job_a',
    modelId: 'job_b',
    lastPhotoNumber,
  })),
});

describe('검사 기준을 바꾼 구간의 사진 범위', () => {
  it('번호가 이어지면 다음 번호로 말하고, 마지막 구간에 사진이 없으면 접수 없음이라고 한다', () => {
    expect(watchRange(run(12, 6), 0)).toBe('사진 7번부터');
    expect(watchRange(run(6, 6), 0)).toBe('접수 없음');
    expect(watchRange(run(0, 0), 0)).toBe('접수 없음');
    expect(watchRange(run(3, 0), 0)).toBe('첫 사진부터');
    expect(watchRange(run(3, null), 0)).toBeNull();
    expect(uncertainPeriodStart(run(12, 6))).toBeNull();
    expect(uncertainPeriodStart(run(12))).toBeNull();
  });

  it('번호가 건너뛴 뒤에는 그 구간의 사진을 읽은 결과로 접수 여부를 정한다', () => {
    // 10장을 접수한 뒤 복원했다. 다음 사진은 10,000,011번이고 모두 15장을 접수했다.
    const jumped = run(15, 10, 10_000_015);
    expect(uncertainPeriodStart(jumped)).toBe(10_000_015);
    expect(watchRange(jumped, 0)).toBe('사진 11번부터');
    expect(watchRange(jumped, 1, false)).toBe('접수 없음');
    expect(watchRange(jumped, 1, true)).toBe('이 시각부터 접수한 사진');
    expect(watchRange(jumped, 1)).toBeNull();
  });

  it('번호가 건너뛴 뒤의 앞 구간은 다음 구간의 기록으로 정한다', () => {
    const jumped = run(18, 10_000_015, 10_000_015, 10_000_018);
    expect(watchRange(jumped, 0)).toBe('접수 없음');
    expect(watchRange(jumped, 1)).toBe('이 시각부터 접수한 사진');
  });
});
