import { describe, expect, it } from 'vitest';
import type { InspectionRow, InspectionRun } from '../api/inspection';
import {
  attentionCount,
  decisionWord,
  filterVerdicts,
  canDecide,
  isCarried,
  isPending,
  mergeRows,
  nextPending,
  policyLines,
  policyThreshold,
  runSource,
  reviewRank,
  runHeadline,
  sortForReview,
  suspicion,
  rankedForReview,
  unprocessedCount,
} from './inspection';

const run = (over: Partial<InspectionRun>): InspectionRun => ({
  id: 'r',
  modelId: 'm',
  mode: 'inspection',
  classes: ['OK', 'NG'],
  state: 'completed',
  total: 10,
  processed: 10,
  counts: {},
  reviewCount: 0,
  createdAt: null,
  folder: null,
  uploadedCount: null,
  policyRevision: 'p'.repeat(64),
  policy: null,
  ...over,
});
const row = (id: number, over: Partial<InspectionRow> = {}): InspectionRow => ({
  id,
  name: `${id}.png`,
  verdict: 'OK',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});

describe('검사가 끝난 것으로 읽혀도 되는가 (fail closed)', () => {
  it('모두 처리했고 확정하지 않은 재검이 없을 때만 끝났다고 한다', () => {
    expect(runHeadline(run({}))).toBe('done');
  });
  it('재검이 남았으면 끝나지 않은 것으로 읽는다', () => {
    expect(runHeadline(run({ reviewCount: 2 }))).toBe('attention');
  });
  it('서버가 끝났다고 해도 처리하지 못한 사진이 있으면 끝났다고 하지 않는다', () => {
    const r = run({ processed: 8 });
    expect(runHeadline(r)).toBe('attention');
    expect(unprocessedCount(r)).toBe(2);
    expect(attentionCount(r)).toBe(2);
  });
  it('중지·실패·진행 중은 각각 말하며, 중지했어도 재검이 남으면 그렇게 말한다', () => {
    expect(runHeadline(run({ state: 'aborted' }))).toBe('aborted');
    expect(runHeadline(run({ state: 'aborted', reviewCount: 1 }))).toBe('abortedAttention');
    expect(runHeadline(run({ state: 'failed' }))).toBe('failed');
    expect(runHeadline(run({ state: 'running', processed: 3 }))).toBe('running');
    expect(unprocessedCount(run({ state: 'running', processed: 3 }))).toBe(0);
  });
});

describe('검토 순서와 번호', () => {
  const rows = [
    row(1),
    row(2, { verdict: 'REVIEW', decision: 'OK' }),
    row(3, { verdict: 'NG' }),
    row(4, { verdict: 'REVIEW', reason: 'processing_failed' }),
    row(5, { verdict: 'REVIEW' }),
  ];
  it('확정하지 않은 재검 → 불합격 → 확정한 재검 → 합격, 같은 묶음은 번호 순', () => {
    expect(sortForReview(rows).map((r) => r.id)).toEqual([4, 5, 3, 2, 1]);
    expect(reviewRank(rows[1] as InspectionRow)).toBe(2);
  });
  it('번호는 정렬해도 바뀌지 않는다', () => {
    expect(sortForReview(rows).find((r) => r.name === '5.png')?.id).toBe(5);
  });
  it('재검 대기는 확정하지 않은 재검만이다', () => {
    expect(isPending(rows[1] as InspectionRow)).toBe(false);
    expect(isPending(rows[3] as InspectionRow)).toBe(true);
  });
  it('다음 재검 대기 사진으로 넘어가며 처음으로 돌아간다', () => {
    const sorted = sortForReview(rows);
    expect(nextPending(sorted, 0)).toBe(1);
    expect(nextPending(sorted, 1)).toBe(0);
    expect(nextPending([row(1)], 0)).toBe(-1);
    // 이 화면에서 이미 확정을 누른 번호는 목록이 다시 읽히기 전에도 건너뛴다
    expect(nextPending(sorted, 0, new Set([5]))).toBe(-1);
  });
  it('서로 다른 쿼리의 행은 번호로 합치고 뒤의 것이 앞의 것을 덮는다', () => {
    const merged = mergeRows([row(1)], [row(1, { decision: 'NG' }), row(2)]);
    expect(merged.map((r) => [r.id, r.decision])).toEqual([
      [1, 'NG'],
      [2, null],
    ]);
  });
});

describe('필터와 기준', () => {
  it('확인 필요는 재검과 불합격이고 전체는 합격을 마지막에 읽는다', () => {
    expect(filterVerdicts('attention')).toEqual(['REVIEW', 'NG']);
    expect(filterVerdicts('all')).toEqual(['REVIEW', 'NG', 'OK']);
    expect(filterVerdicts('NG')).toEqual(['NG']);
  });
  it('판정 기준은 행에 있을 때만 읽고 분류는 알려 주지 않는다', () => {
    expect(policyThreshold([row(1, { threshold: 0.6 })], 'location')).toBe(0.6);
    expect(policyThreshold([row(1)], 'location')).toBeNull();
    expect(policyThreshold([row(1, { threshold: 0.6 })], 'goodbad')).toBeNull();
  });
  it('확정한 판정은 화면 용어로 바꾸고 종류 이름은 그대로 둔다', () => {
    expect(decisionWord('OK')).toBe('합격');
    expect(decisionWord('NG')).toBe('불합격');
    expect(decisionWord('나사')).toBe('나사');
  });
});

describe('이 검사가 쓴 판정 기준과 출처', () => {
  const policy = (over = {}) => ({
    reviewThreshold: 0.8,
    defectThreshold: 0.6,
    normalLabel: '양품',
    automaticPassSuspended: null,
    modelCreatedAt: null,
    autoOkOverride: null,
    ...over,
  });

  it('분류는 서버가 기록한 기준으로 합격·불량 예측의 재검 기준을 말한다', () => {
    const r = run({ policy: policy() });
    const { lines, recorded } = policyLines(
      r,
      'goodbad',
      null,
      '2026. 12. 1. 오후 3:07',
      'efficientnet_b3',
    );
    expect(recorded).toBe(true);
    expect(lines).toContain('모델 efficientnet_b3 · 2026. 12. 1. 오후 3:07에 학습');
    // 모델 목록에서 찾지 못하면 잘린 작업 번호를 지어내지 않는다
    expect(policyLines(r, 'goodbad', null, null).lines[0]).toBe(
      '모델 목록에서 이 모델을 찾지 못했습니다',
    );
    expect(lines).toContain('정상 이름표: 양품');
    expect(lines).toContain('합격으로 예측한 사진: 확신도 80% 미만이면 재검');
    expect(lines).toContain('불량으로 예측한 사진: 확신도 60% 미만이면 재검');
  });

  it('기준이 1이면 합격 예측을 모두 재검으로 보낸다고 말한다', () => {
    const { lines } = policyLines(
      run({ policy: policy({ reviewThreshold: 1 }) }),
      'goodbad',
      null,
      null,
    );
    expect(lines).toContain('합격으로 예측한 사진: 모두 재검으로 보냄 (자동 합격 보류)');
  });

  it('검출·분할·이상 영역은 서버의 기준과 자동 합격 보류 여부를 말한다', () => {
    const r = run({ policy: policy({ reviewThreshold: 0.7, automaticPassSuspended: true }) });
    const { lines } = policyLines(r, 'location', null, null);
    expect(lines.some((l) => l.startsWith('불합격: 영역 확률 70% 이상'))).toBe(true);
    expect(lines).toContain('자동 합격 보류 중: 합격이 될 사진도 재검으로 보냅니다.');
    const anomaly = policyLines(
      run({ policy: policy({ reviewThreshold: 0.9613 }) }),
      'anomaly',
      null,
      null,
    );
    expect(anomaly.lines.some((l) => l.includes('이상 점수 0.961'))).toBe(true);
  });

  it('기록이 없는 이전 검사는 행의 기준만 쓰고 지어내지 않는다', () => {
    const { lines, recorded } = policyLines(run({ policy: null }), 'location', null, null);
    expect(recorded).toBe(false);
    expect(lines).toHaveLength(2);
    expect(policyLines(run({ policy: null }), 'location', 0.5, null).lines.length).toBeGreaterThan(
      2,
    );
  });

  it('출처는 등록 폴더 이름이나 올린 장수이고 이전 검사는 없다', () => {
    expect(runSource(run({ folder: '2라인 입고' }))).toBe("서버 폴더 '2라인 입고'");
    expect(runSource(run({ uploadedCount: 12 }))).toBe('올린 사진 12장');
    expect(runSource(run({}))).toBeNull();
  });
});

describe('이어받은 판정과 재검토 필요', () => {
  it('재검토가 필요한 사진은 기계 판정이 합격이어도 대기이고 검사는 끝난 것이 아니다', () => {
    const blocked = row(1, { needsReview: true, decisionSourceRun: null });
    expect(isPending(blocked)).toBe(true);
    expect(isCarried(blocked)).toBe(false);
    expect(runHeadline(run({ state: 'needs_review', needsReviewCount: 1 }))).toBe('needsReview');
    expect(runHeadline(run({ state: 'paused', watch: null }))).toBe('paused');
  });

  it('이어받은 판정은 대기가 아니지만 다시 판정해 바꿀 수 있다', () => {
    const carried = row(2, { decision: 'NG', decisionSourceRun: 'run-1', needsReview: false });
    expect(isCarried(carried)).toBe(true);
    expect(isPending(carried)).toBe(false);
    expect(canDecide(carried)).toBe(true);
    expect(canDecide(row(3, { decision: 'NG' }))).toBe(false);
    expect(canDecide(row(4, { verdict: 'REVIEW' }))).toBe(true);
  });

  it('같은 묶음 안에서는 불량 가능성이 높은 사진부터, 계산할 수 없는 사진은 뒤에 번호 순으로 놓는다', () => {
    const list = [
      row(1, { verdict: 'REVIEW', prediction: '양품', confidence: 0.95 }),
      row(2, { verdict: 'REVIEW', prediction: '양품', confidence: 0.61 }),
      row(3, { verdict: 'REVIEW', prediction: '불량', confidence: 0.55 }),
      row(4, { verdict: 'REVIEW' }),
      row(5, { verdict: 'NG', prediction: '불량', confidence: 0.99 }),
    ];
    const rank = (r: InspectionRow) => suspicion(r, 'goodbad', '양품');
    // 1 − 0.61 = 0.39 < 0.55 이므로 3이 2보다 앞, 0.05인 1이 그다음, 계산할 수 없는 4는 묶음의 끝
    expect(sortForReview(list, rank).map((r) => r.id)).toEqual([3, 2, 1, 4, 5]);
    expect(rankedForReview(list, rank)).toBe(true);
    expect(rankedForReview([row(9, { verdict: 'REVIEW' })], rank)).toBe(false);
    // 순위 함수가 없으면 이전처럼 번호 순
    expect(sortForReview(list).map((r) => r.id)).toEqual([1, 2, 3, 4, 5]);
  });

  it('이상 영역은 이상 점수, 종류 분류는 순위를 계산하지 않는다', () => {
    expect(suspicion(row(1, { score: 0.7 }), 'anomaly', null)).toBe(0.7);
    // 서버의 defectScore가 있으면 그것을 쓰고, null은 사람이 꼭 볼 사진이라 맨 앞이다
    expect(suspicion(row(1, { score: 0.7, defectScore: 0.2 }), 'anomaly', null)).toBe(0.2);
    expect(suspicion(row(1, { defectScore: null }), 'goodbad', '양품')).toBe(
      Number.POSITIVE_INFINITY,
    );
    // 점수를 정의하지 않는 작업의 null은 순위가 아니다
    expect(suspicion(row(1, { defectScore: null }), 'location', null)).toBeNull();
    expect(suspicion(row(1, { score: null }), 'anomaly', null)).toBeNull();
    expect(suspicion(row(1, { prediction: '너트', confidence: 0.9 }), 'kinds', null)).toBeNull();
  });

  it('재검토가 필요한 사진이 검토 순서의 맨 앞이다', () => {
    const order = sortForReview([
      row(1, { verdict: 'NG' }),
      row(2, { verdict: 'OK', needsReview: true }),
      row(3, { verdict: 'REVIEW' }),
    ]).map((r) => r.id);
    expect(order).toEqual([2, 3, 1]);
  });
});

describe('표본 확인 표시', () => {
  it('서버 fieldAssignment.stream이 audit인 사진만 표본이다', async () => {
    const { isAuditSample } = await import('./inspection');
    expect(isAuditSample({ fieldAssignment: { stream: 'audit' } })).toBe(true);
    expect(isAuditSample({ fieldAssignment: { stream: 'held' } })).toBe(false);
    expect(isAuditSample({ fieldAssignment: null })).toBe(false);
    expect(isAuditSample({})).toBe(false);
  });
});
