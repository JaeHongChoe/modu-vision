import { describe, expect, it } from 'vitest';
import type { InspectionRun } from '../../api/inspection';
import { inspectionWork, unprocessedCount } from './inspectionWork';

const batch: InspectionRun = {
  id: 'a'.repeat(32),
  modelId: 'job_a',
  state: 'aborted',
  mode: 'inspection',
  classes: [],
  total: 6,
  processed: 4,
  reviewCount: 2,
  counts: { NG: 2, REVIEW: 2 },
  policyRevision: 'v1',
  policy: null,
  createdAt: null,
  folder: null,
  uploadedCount: 6,
};
const watch: InspectionRun = {
  ...batch,
  uploadedCount: null,
  folder: '실시간',
  queueLength: 3,
  watch: {
    folder: '실시간',
    quietSeconds: 30,
    maxAttempts: 1,
    temporaryPattern: '',
    publication: 'settled',
    copyTo: null,
  },
};
describe('검사 당시의 미처리 내역', () => {
  it('두 사람 확인만 남은 검사도 재검이 남은 검사이다', () => {
    expect(inspectionWork([{ ...batch, unconfirmedPassCount: 2 }], []).open).toHaveLength(1);
    expect(inspectionWork([{ ...batch, unconfirmedPassCount: 1 }], []).open).toHaveLength(1);
  });
  it('실시간 검사는 접수 후 미처리 사진을 대기 파일에 다시 더하지 않는다', () => {
    expect(unprocessedCount(batch)).toBe(2);
    expect(unprocessedCount(watch)).toBe(3);
    const onlyArrivals = { ...watch, total: 0, processed: 0, reviewCount: 0, counts: {} };
    expect(unprocessedCount(onlyArrivals)).toBe(3);
    expect(unprocessedCount({ ...onlyArrivals, queueLength: 0 })).toBe(0);
    expect(inspectionWork([{ ...onlyArrivals, queueLength: 0 }], []).incomplete).toEqual([]);
  });
  it.each(['completed', 'needs_review', 'aborted', 'failed'] as const)(
    '미처리 사진과 재검을 따로 확인한다 (%s)',
    (state) => {
      const result = inspectionWork([{ ...batch, state }], []);
      expect(result.open).toHaveLength(1);
      expect(result.open[0]?.reviewCount).toBe(2);
      expect(result.incomplete).toHaveLength(1);
      expect(result.incomplete[0]?.left).toBe(2);
      expect(result.active).toBe(false);
    },
  );
  it.each(['paused', 'running', 'accepted', 'stopping'] as const)(
    '실행 도중 대기는 종료 당시 수량이 아니다 (%s)',
    (state) => {
      const result = inspectionWork([{ ...watch, state }], []);
      expect(result.active).toBe(true);
      expect(result.incomplete).toEqual([]);
      expect(result.open).toHaveLength(1);
    },
  );
  it('파일 대기 수가 미처리 수보다 작거나 불분명한 경우를 0개로 보지 않는다', () => {
    for (const queueLength of [0, 1, -1, 1e30, '2', false, 3.5, null, undefined]) {
      const run = { ...watch, queueLength } as InspectionRun;
      expect(unprocessedCount(run)).toBeNull();
      expect(inspectionWork([run], []).incomplete[0]?.left).toBeNull();
    }
    for (const progress of [
      { total: 1 },
      { processed: 7 },
      { processed: -1 },
      { processed: 1.5 },
      { total: 1e30 },
    ]) {
      expect(unprocessedCount({ ...batch, ...progress })).toBeNull();
    }
  });
  it('중간에 삭제한 검사에는 사진 열기와 재검 확정 경로를 남기지 않는다', () => {
    const archived = { ...batch, archivedAt: '2026-01-01' };
    const removed = { ...archived, deletedAt: '2026-01-02' };
    const result = inspectionWork([archived], [removed]);
    expect(result.open).toEqual([]);
    expect(result.incomplete).toEqual([{ run: removed, left: 2 }]);
  });
  it('보관한 운영 검사를 비운영 검사보다 먼저 두고 별도 검사로 센다', () => {
    const archived = { ...batch, archivedAt: '2026-01-01' };
    const trial = { ...batch, id: 'b'.repeat(32), trial: true };
    const deleted = { ...batch, id: 'c'.repeat(32), deletedAt: '2026-01-02' };
    const result = inspectionWork([trial, archived], [deleted]);
    expect(result.open).toEqual([archived, trial]);
    expect(result.incomplete.map((x) => x.run)).toEqual([archived, deleted, trial]);
  });
  it('재검 수가 잘못되어도 다른 검사에서 확인한 재검과 미처리 수량은 남긴다', () => {
    for (const reviewCount of [5, -1, 0.4, '1', undefined, null]) {
      const run = { ...watch, id: 'd'.repeat(32), reviewCount } as InspectionRun;
      const result = inspectionWork([run, batch], []);
      expect(result.unknownReviews).toBe(true);
      expect(result.open).toEqual([batch]);
      expect(result.incomplete).toContainEqual({ run, left: 3 });
    }
  });
});
