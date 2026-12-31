import { describe, expect, it } from 'vitest';
import { carryNotice, stoppedRun } from '../messages.inspect';
import { release } from '../messages.release';
import {
  isOpenRun,
  isInterruptedWatch,
  type InspectionRow,
  type InspectionRun,
} from '../api/inspection';
import {
  isProcessingFailed,
  watchChange,
  watchPeriods,
  inspectionOutlines,
  attentionCount,
  availableReview,
  reviewQueue,
  reviewPrefetchCount,
  reviewRunStatus,
  reviewListLabel,
  reviewReason,
  saysHold,
  shortHold,
  secondCheckText,
  runReviewLead,
  isWaitingPass,
  decisionStatus,
  previousDecisionLine,
  rowVerdict,
  rowVerdictSpoken,
  recheckReason,
  saidDecision,
  carriedDecisionOf,
  defaultRowFilter,
  sortingCounts,
  decisionWord,
  filterVerdicts,
  canDecide,
  canOverride,
  isCarried,
  isPending,
  mergeRows,
  nextPending,
  policyLines,
  policyThreshold,
  runSource,
  reviewRank,
  runHeadline,
  heldPassCount,
  openReviewCount,
  runStateText,
  sortForReview,
  suspicion,
  rankedForReview,
  unprocessedCount,
} from './inspection';

it('재검 사진을 미리 받을 때 현재 사진과 뒤따르는 사진의 크기를 각각 제한한다', () => {
  expect(reviewPrefetchCount({ width: 256, height: 256 })).toBe(32);
  expect(reviewPrefetchCount({ width: 257, height: 256 })).toBe(6);
  expect(reviewPrefetchCount({ width: 1024, height: 1024 })).toBe(6);
  expect(reviewPrefetchCount({ width: 1024, height: 1025 })).toBe(2);
  expect(reviewPrefetchCount({ width: 0, height: 0 })).toBe(2);
  expect(reviewPrefetchCount(null)).toBe(2);
});

it('첫 확정 직후에는 먼 사진의 조회가 현재 사진을 막지 않도록 미리 받을 수를 차례로 늘린다', () => {
  const small = { width: 256, height: 256 };
  expect([0, 1, 2, 25, 26, 105].map((n) => reviewPrefetchCount(small, n))).toEqual([
    6, 7, 8, 31, 32, 32,
  ]);
  expect(reviewPrefetchCount({ width: 257, height: 256 }, 105)).toBe(6);
  expect(reviewPrefetchCount({ width: 1024, height: 1025 }, 105)).toBe(2);
  expect(reviewPrefetchCount(null, 105)).toBe(2);
});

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

it('한 장씩 확인의 위치는 시작할 때 선택한 목록을 함께 표시합니다', () => {
  expect(reviewListLabel('attention', false, 'with')).toBe('재검·불합격');
  expect(reviewListLabel('all', false, 'with')).toBe('전체');
  expect(reviewListLabel('REVIEW', true, 'with')).toBe('자동 판정 중 재검');
  expect(reviewListLabel('NG', false, 'only')).toBe('불합격 · 이어받은 판정만');
});

it('확인 시작은 아직 확정하지 않고 다른 사람이 맡지 않은 첫 사진부터 엽니다', () => {
  const rows = [
    row(1, { verdict: 'REVIEW', decision: 'NG' }),
    row(2, { verdict: 'REVIEW' }),
    row(3, { needsReview: true }),
    row(4, { verdict: 'REVIEW' }),
  ];
  expect(availableReview(rows, null)?.id).toBe(2);
  expect(availableReview(rows, { 2: 'other', 3: 'mine' })?.id).toBe(3);
  expect(availableReview(rows, { 2: 'other', 3: 'other' })?.id).toBe(4);
  expect(availableReview(rows, { 2: 'other', 3: 'other', 4: 'other' })).toBeUndefined();
});

it('확인할 위치는 원본 배열 순서대로 두며 후보, 영역, 박스 중 서버가 판정한 쪽만 연결합니다', () => {
  const box = { x: 4, y: 3, w: 26, h: 25 };
  const region = { ...box, x: 8 };
  const candidate = { x: 11, y: 9, width: 21, height: 17, area: 300, peakScore: 0.75 };
  const regionDecisions = [{ evidenceHash: 'a', decision: null, sourceRun: null }];
  const photo = row(1, { boxes: [box], regionDecisions });
  expect(inspectionOutlines(photo)).toEqual({ outlines: [box], offset: 0 });
  expect(inspectionOutlines({ ...photo, regions: [region] })).toEqual({
    outlines: [box, region],
    offset: 1,
  });
  expect(inspectionOutlines({ ...photo, regions: [region], candidates: [candidate] })).toEqual({
    outlines: [box, region, { x: 11, y: 9, w: 21, h: 17 }],
    offset: 2,
  });
  expect(inspectionOutlines({ ...photo, regions: [] }).offset).toBeNull();
  expect(inspectionOutlines({ ...photo, candidates: [] }).offset).toBeNull();
  expect(inspectionOutlines({ ...photo, boxes: [box, region] }).offset).toBeNull();
  expect(
    inspectionOutlines({
      ...photo,
      boxes: [{ ...box, w: 0 }, region],
      regionDecisions: [...regionDecisions, ...regionDecisions],
    }).offset,
  ).toBeNull();
});

it('현장 재검을 비운영 검사보다 먼저 열고 시험 건수를 별도로 셉니다', () => {
  const trial = run({ id: 't', createdAt: '2026-12-03', trial: true, reviewCount: 5 });
  const first = run({ id: 'f', createdAt: '2026-12-02', reviewCount: 2 });
  const old = run({ id: 'g', createdAt: '2026-12-01', reviewCount: 1 });
  const deleted = run({ deletedAt: '2026-12-01', reviewCount: 100 });
  const archived = run({ archivedAt: '2026-12-01', reviewCount: 100 });
  expect(reviewQueue([trial, old, first, deleted, archived])).toEqual({
    first,
    total: 8,
    waiting: 0,
    trialCount: 5,
    runs: 3,
  });
  const required = run({ ...archived, id: 'pending', pendingFieldReview: true, reviewCount: 1 });
  expect(
    reviewQueue([trial, archived, required, { ...deleted, pendingFieldReview: true }]),
  ).toEqual({
    first: required,
    total: 6,
    waiting: 0,
    trialCount: 5,
    runs: 2,
  });
  expect(reviewQueue([trial, run({ reviewCount: 0 })])).toEqual({
    first: trial,
    total: 5,
    waiting: 0,
    trialCount: 5,
    runs: 1,
  });
});

it('재검 수는 두 번째 확인을 기다리는 합격까지 센 전체이고, 첫 판정이 남은 검사를 먼저 엽니다', () => {
  const waits = run({ id: 'w', createdAt: '2026-12-03', reviewCount: 9, unconfirmedPassCount: 9 });
  const mixed = run({ id: 'm', createdAt: '2026-12-02', reviewCount: 8, unconfirmedPassCount: 1 });
  expect(reviewQueue([waits, mixed])).toEqual({
    first: mixed,
    total: 17,
    waiting: 10,
    trialCount: 0,
    runs: 2,
  });
  // 판정하는 검사자에게는 나눈 수가 오지 않는다: 같은 17장이고 나눈 수는 없다.
  const told = [waits, mixed].map((r) => ({ ...r, unconfirmedPassCount: undefined }));
  expect(reviewQueue(told)).toMatchObject({ total: 17, waiting: 0 });
});

describe('검사 목록의 판정 출처', () => {
  it('확정 기록과 별개로 재검으로 보낸 당시의 보류 사유를 설명한다', () => {
    const held = row(1, { verdict: 'REVIEW', reason: 'redesignation_confirmation_required' });
    const expected =
      '운영 모델을 다시 지정한 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.';
    expect(reviewReason(held)).toBe(expected);
    expect(
      reviewReason({
        ...held,
        decision: 'OK',
        reasonCode: 'operator_decision',
        reasonMessage: '작업자가 확인한 판정을 적용했습니다.',
      }),
    ).toBe(expected);
    expect(reviewReason(row(1, { reason: 'stored_evaluation_required' }))).toContain('저장 평가');
    expect(reviewReason(row(1, { reason: 'automatic_pass_override_revoked' }))).toContain('예외');
    expect(reviewReason(row(1, { reason: 'model_not_designated' }))).toContain('운영 모델');
  });
  it('합격 후보에는 잠금의 문장을, 합격 기준을 정하지 못하는 모델의 합격 후보에는 그 까닭을 말한다 (S478)', () => {
    const held = row(1, { verdict: 'REVIEW', reason: 'pass_candidate_held' });
    expect(reviewReason(held)).toContain('이번 버전은 자동 합격을 열지 않습니다.');
    // 표의 행에서는 그 문장 대신 짧은 표시를 쓴다
    expect(saysHold(reviewReason(held))).toBe(true);
    expect(shortHold(reviewReason(held)!)).toBe('모델은 합격으로 보았습니다. 자동 합격 보류.');
    expect(shortHold('흐림')).toBe('흐림');
    // 사유가 보류를 이미 말하면 같은 말을 덧붙이지 않는다
    expect(shortHold(`자동 합격을 보류합니다. ${release.automaticPass}`)).toBe(
      '자동 합격을 보류합니다.',
    );
    for (const [passHoldReason, says] of [
      ['more_than_two_labels', '이전 버전에서 이름표 3개 이상으로 학습한'],
      ['no_training_pass_cutoff', '학습 사진으로 합격 기준을 정하지 못한'],
      ['trained_from_nothing', '사전 학습 파일 없이'],
      ['model_without_pass_cutoff', '합격 기준을 정하지 않는'],
    ] as const) {
      expect(reviewReason({ ...held, passHoldReason })).toContain(says);
      expect(reviewReason({ ...held, passHoldReason })).not.toMatch(/때까지/);
    }
  });
  it('접수 때의 표본 확인 비율이 100%면 전수 확인을 설명하며 점수와 무관한 표본은 판정을 숨긴다', () => {
    const sample = row(1, {
      reason: 'reject_sample',
      rejectSample: { percent: 100, assignedAt: 1, receivedAt: 1 },
    });
    expect(reviewReason(sample)).toContain('100%');
    for (const reason of ['reject_sample', 'audit_sample']) {
      const full = row(1, { reason, fieldAssignment: { percent: 100 } });
      const partial = row(2, { reason, fieldAssignment: { percent: 99 } });
      expect(reviewReason(full)).toContain('100%');
      expect(reviewReason(full)).not.toContain('무작위');
      expect(reviewReason(partial)).toContain('무작위');
      if (reason === 'audit_sample') expect(reviewReason(full)).not.toMatch(/합격|불량/);
      else expect(reviewReason(full)).toContain('불합격');
      expect(reviewReason({ ...full, reasonCode: 'operator_decision', decision: 'NG' })).toBe(
        reviewReason(full),
      );
    }
  });
  it('새 이유는 같은 코드의 설명만 사용하고 설명이 없으면 알 수 없다고 한다', () => {
    const entry = row(1, {
      reason: 'new_rule',
      reasonCode: 'new_rule',
      reasonMessage: '새 기준을 확인하십시오.',
    });
    expect(reviewReason(entry)).toBe('새 기준을 확인하십시오.');
    expect(reviewReason({ ...entry, reasonCode: 'operator_decision' })).toContain(
      '사유를 확인할 수 없습니다',
    );
    expect(reviewReason(row(1, { reason: '__proto__' }))).toContain('사유를 확인할 수 없습니다');
  });
  it('두 사람이 다르게 본 사진은 재검 중일 때만 사유를 밝히고 첫 판정을 가립니다', () => {
    const returned = row(4, {
      verdict: 'REVIEW',
      returnedForDisagreement: true,
      decisionRevision: 2,
    });
    expect(decisionStatus(returned, null)).toBe('의견이 갈려 재검 대기');
    expect(decisionStatus({ ...returned, decision: 'NG' }, null)).toBe('불합격으로 확정');
    expect(decisionStatus({ ...returned, needsReview: true }, null)).toBe('재검토 필요');
  });
  it('현재 확정의 두 번째 확인만 표시하고 재검토나 마감에는 붙이지 않는다', () => {
    const decision = row(3, { decision: 'NG', secondCheck: 'pending' });
    expect(decisionStatus(decision, null)).toBe('불합격으로 확정 · 두 사람 확인 대기');
    expect(decisionStatus({ ...decision, secondCheck: 'agreed' }, null, true)).toBe(
      '종류 확정 · NG · 두 사람 확인 동의',
    );
    expect(decisionStatus({ ...decision, secondCheck: 'disagreed' }, null)).toContain('다른 의견');
    expect(decisionStatus({ ...decision, secondCheck: 'unmatched' }, null)).toContain(
      '기록 대조 필요',
    );
    expect(decisionStatus({ ...decision, needsReview: true }, null)).toBe('재검토 필요');
    expect(decisionStatus({ ...decision, closureReason: '오류' }, null)).not.toContain('두 사람');
  });
  it('자동 판정·확인 대기·재검토·사람의 확정을 구분한다', () => {
    expect(decisionStatus(row(1), null)).toBe('자동 합격');
    expect(decisionStatus(row(2, { verdict: 'NG' }), null)).toBe('자동 불합격');
    expect(decisionStatus(row(3, { verdict: 'REVIEW' }), null)).toBe('확인 대기');
    expect(decisionStatus(row(4, { verdict: null }), null)).toBe('판정 대기');
    expect(decisionStatus(row(5, { verdict: null, prediction: '큰 나사' }), null)).toBe(
      '자동 분류',
    );
    expect(decisionStatus(row(6, { decision: 'NG' }), '검사자')).toBe('불합격으로 확정 · 검사자');
    expect(decisionStatus(row(7, { decision: 'OK', needsReview: true }), '검사자')).toBe(
      '재검토 필요',
    );
  });
});

describe('검사가 끝난 것으로 읽혀도 되는가 (fail closed)', () => {
  it('모두 처리했고 확정하지 않은 재검이 없을 때만 끝났다고 한다', () => {
    expect(runHeadline(run({}))).toBe('done');
  });
  it('첫 판정을 마쳐도 두 번째 확인이 남거나 다른 의견이 있으면 구별한다', () => {
    const checks = { pending: 0, agreed: 2, disagreed: 0, unmatched: 0 };
    expect(runHeadline(run({ secondChecks: checks }))).toBe('done');
    for (const change of [{ pending: 1 }, { disagreed: 1 }, { unmatched: 1 }]) {
      const secondChecks = { ...checks, ...change };
      expect(runHeadline(run({ secondChecks }))).toBe('secondCheck');
      expect(runHeadline(run({ secondChecks, reviewCount: 1 }))).toBe('attention');
      expect(runHeadline(run({ secondChecks, state: 'aborted' }))).toBe('aborted');
      expect(runHeadline(run({ secondChecks, state: 'failed' }))).toBe('failed');
    }
  });
  it('두 사람 확인을 쓰지 않을 때 보류된 합격만 남아도 끝났다고 하지 않는다', () => {
    const held = run({ reviewCount: 1, unconfirmedPassCount: 1 });
    expect([runHeadline(held), openReviewCount(held), heldPassCount(held)]).toEqual([
      'heldPass',
      0,
      1,
    ]);
    const beside = run({ reviewCount: 2, unconfirmedPassCount: 1 });
    expect([runHeadline(beside), heldPassCount(beside)]).toEqual(['attention', 1]);
    const others = run({ reviewCount: 2, unconfirmedPassCount: 1, othersRejectCount: 1 });
    expect([runHeadline(others), heldPassCount(others)]).toEqual(['heldReject', 1]);
    // 두 사람 확인을 쓰면 그 확인의 말로 알린다
    const secondChecks = { pending: 0, agreed: 0, disagreed: 0, unmatched: 1 };
    const checked = run({ reviewCount: 1, unconfirmedPassCount: 1, secondChecks });
    expect([runHeadline(checked), heldPassCount(checked)]).toEqual(['secondCheck', 0]);
  });
  it('재검이 한 장이라도 있으면 어느 수의 조합도 끝났다고 하지 않는다', () => {
    const some = [undefined, null, 0, 1, 2];
    const checks = [
      undefined,
      ...[0, 1].flatMap((pending) =>
        [0, 1].flatMap((disagreed) =>
          [0, 1].map((unmatched) => ({ pending, agreed: 1, disagreed, unmatched })),
        ),
      ),
    ];
    for (const reviewCount of [1, 2, 3])
      for (const unconfirmedPassCount of some)
        for (const othersRejectCount of some)
          for (const secondChecks of checks) {
            const counts = { reviewCount, unconfirmedPassCount, othersRejectCount, secondChecks };
            expect(runHeadline(run(counts)), JSON.stringify(counts)).not.toBe('done');
          }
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
  it('한 장씩 확인 중에도 검사의 진행과 중단, 재검에 포함되지 않은 수를 구별한다', () => {
    const partial = { total: 460, processed: 116, reviewCount: 106 };
    expect(reviewRunStatus(run({ ...partial, state: 'running' }))).toEqual({
      warning: false,
      text: '460장 검사 중 · 재검이 더 생길 수 있습니다.',
    });
    expect(
      reviewRunStatus(run({ ...partial, state: 'running', processed: 10, reviewCount: 11 }))?.text,
    ).toBe('460장 검사 중 · 재검이 더 생길 수 있습니다.');
    expect(reviewRunStatus(run({ ...partial, state: 'failed' }))).toEqual({
      warning: true,
      text: '검사 중단 · 처리하지 못한 사진 344장',
    });
    expect(reviewRunStatus(run({ ...partial, state: 'aborted' }))?.text).toBe(
      '검사 중지 · 처리하지 못한 사진 344장',
    );
    expect(reviewRunStatus(run({ ...partial, state: 'completed' }))?.text).toBe(
      '처리하지 못한 사진 344장',
    );
    expect(reviewRunStatus(run({ state: 'failed' }))?.text).toBe('검사 중단');
    expect(reviewRunStatus(run({ reviewCount: 5 }))).toBeNull();
  });
  it('중지한 감시의 처리 전 사진, 미접수 파일과 완료 표시 대기를 중복 없이 센다', () => {
    const stopped = run({
      state: 'aborted',
      total: 6,
      processed: 4,
      queueLength: 5,
      waitingForMarker: 4,
      watch: {
        folder: '검사',
        publication: 'marker',
        quietSeconds: 1,
        maxAttempts: 2,
        temporaryPattern: '*.tmp*',
        copyTo: null,
      },
    });
    const interrupted = { ...stopped, state: 'failed', stopReason: '폴더 오류' } as const;
    expect(isInterruptedWatch(interrupted)).toBe(true);
    expect(isOpenRun(interrupted)).toBe(true);
    expect(isOpenRun({ ...interrupted, watch: null })).toBe(false);
    expect(isOpenRun({ ...interrupted, stopReason: null })).toBe(false);
    expect(isOpenRun({ ...stopped, stopReason: '중지함' })).toBe(false);
    expect(isOpenRun({ ...stopped, state: 'paused' })).toBe(true);
    expect(reviewRunStatus(stopped)?.text).toBe(
      '검사 중지 · 처리하지 못한 사진 2장 · 미접수 파일 3개 · 완료 표시 대기 4개',
    );
    expect(reviewRunStatus({ ...stopped, waitingForMarker: null })?.text).toContain(
      '완료 표시 대기 수 미확인',
    );
    expect(reviewRunStatus({ ...stopped, waitingForMarker: 0 })?.text).not.toContain(
      '완료 표시 대기',
    );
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
  it('확인 대기는 확정하지 않은 재검만이다', () => {
    expect(isPending(rows[1] as InspectionRow)).toBe(false);
    expect(isPending(rows[3] as InspectionRow)).toBe(true);
  });
  it('다음 확인 대기 사진으로 넘어가며 처음으로 돌아간다', () => {
    const sorted = sortForReview(rows);
    expect(nextPending(sorted, 0)).toBe(1);
    expect(nextPending(sorted, 1)).toBe(0);
    expect(nextPending([row(1)], 0)).toBe(-1);
    // 확정이 남아 있어도 다시 판정해야 끝나는 사진으로는 간다. 두 번째 확인만 남은 합격으로는 가지 않는다.
    const waits = { ...row(2), decision: 'REVIEW' };
    expect(nextPending([row(1), { ...waits, settledPassAsks: true }], 0)).toBe(1);
    expect(nextPending([row(1), { ...waits, secondCheck: 'pending' as const }], 0)).toBe(-1);
    // 이 화면에서 이미 확정을 누른 번호는 목록이 다시 읽히기 전에도 건너뛴다
    expect(nextPending(sorted, 0, new Set([5]))).toBe(-1);
  });
  it('불합격 사진을 확인하는 중이면 다음 불합격 사진으로 가고 합격·확정한 사진은 열지 않는다', () => {
    const list = [
      row(1, { verdict: 'REVIEW', decision: 'OK' }),
      row(2, { verdict: 'NG' }),
      row(3, { verdict: 'NG', decision: 'NG' }),
      row(4, { verdict: 'NG', reason: 'processing_failed' }),
      row(5, { verdict: 'NG' }),
      row(6),
    ];
    expect(nextPending(list, 1)).toBe(-1);
    expect(nextPending(list, 1, new Set([2]), true)).toBe(4);
    expect(nextPending(list, 1, new Set([2, 5]), true)).toBe(-1);
    // 뒤에 남은 것이 없으면 앞의 재검으로 돌아간다
    expect(nextPending([row(7, { verdict: 'REVIEW' }), ...list], 5, new Set([2, 5]), true)).toBe(0);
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
  it('실시간 검사에서도 대기 파일과 확인할 사진을 모두 처리하면 전체를 연다', () => {
    const watching = run({
      watch: {
        folder: '시험',
        publication: 'settled',
        quietSeconds: 1,
        maxAttempts: 2,
        temporaryPattern: '*.tmp',
        copyTo: null,
      },
      state: 'running',
      mode: 'sorting',
      queueLength: 0,
      counts: { 가: 4, 나: 6 },
    });
    expect(defaultRowFilter(watching)).toBe('all');
    expect(defaultRowFilter({ ...watching, reviewCount: 1 })).toBe('REVIEW');
    expect(defaultRowFilter({ ...watching, queueLength: 2 })).toBe('REVIEW');
    expect(defaultRowFilter({ ...watching, mode: 'inspection', counts: { OK: 10 } })).toBe('all');
    expect(defaultRowFilter({ ...watching, mode: 'inspection', counts: { NG: 1 } })).toBe(
      'attention',
    );
  });
  it('불합격 마감한 처리 실패는 NG라는 종류와 구분한다', () => {
    const sorting = run({ mode: 'sorting', counts: { NG: 2, REVIEW: 1 }, closedFailureCount: 1 });
    expect(sortingCounts(sorting)).toEqual([
      ['NG', 1],
      ['REVIEW', 1],
    ]);
    expect(sortingCounts({ ...sorting, closedFailureCount: 2 })).toEqual([['REVIEW', 1]]);
    expect(sortingCounts({ ...sorting, closedFailureCount: undefined })).toEqual([
      ['NG', 2],
      ['REVIEW', 1],
    ]);
  });
  it('처리가 끝나고 재검·불합격이 없으면 전체를 기본으로 연다', () => {
    expect(defaultRowFilter(run({ mode: 'sorting', counts: { NG: 2 } }))).toBe('all');
    expect(defaultRowFilter(run({ mode: 'sorting', reviewCount: 2 }))).toBe('REVIEW');
    expect(defaultRowFilter(run({ mode: 'sorting', state: 'running' }))).toBe('REVIEW');
    expect(defaultRowFilter(run({ counts: { OK: 10 } }))).toBe('all');
    expect(defaultRowFilter(run({ counts: { NG: 1 } }))).toBe('attention');
    expect(defaultRowFilter(run({ reviewCount: 1 }))).toBe('attention');
  });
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
  it('분류 결과와 이름이 겹치는 실제 판정, 재검토와 처리 실패 마감을 구별한다', () => {
    for (const name of [
      'OK',
      'NG',
      'REVIEW',
      '합격',
      '불합격',
      '재검',
      'constructor',
      '__proto__',
    ]) {
      const photo = row(1, { verdict: null, prediction: name });
      expect(rowVerdict(photo, true)).toEqual({
        tone: 'kind',
        text: `분류 · ${name}`,
        machineWord: `분류 · ${name}`,
      });
      const decided = { ...photo, decision: name, verdict: 'REVIEW' as const };
      expect(rowVerdict(decided, true)).toEqual({
        tone: 'kind',
        text: `분류 · ${name}`,
        machineWord: '재검',
      });
      expect(rowVerdict({ ...decided, needsReview: true }, true)).toEqual({
        tone: 'recheck',
        text: '재검',
        machineWord: '재검',
      });
    }
    const closure = row(2, { verdict: 'REVIEW', decision: 'NG', closureReason: '손상' });
    expect(rowVerdict(closure, true)).toEqual({ tone: 'bad', text: '불합격', machineWord: '재검' });
    expect(rowVerdict(row(3, { verdict: 'OK', decision: 'NG' }), false)).toEqual({
      tone: 'bad',
      text: '불합격',
      machineWord: '합격',
    });
  });
  it('두 사람 확인을 기다리는 합격은 합격 배지가 아니라 재검이며 낭독 문구도 같다', () => {
    const pass = row(1, { verdict: 'OK', decision: 'OK', reviewer: 'A' });
    for (const [secondCheck, why, now] of [
      ['pending', '두 사람 확인 대기', '두 번째 확인 대기'],
      ['unmatched', '기록 대조 필요', '기록 대조 필요'],
    ] as const) {
      // 서버는 지금의 판정을 verdict와 decision에, 당시 판정을 recordedVerdict에 준다.
      const waiting = {
        ...pass,
        verdict: 'REVIEW' as const,
        decision: 'REVIEW',
        recordedVerdict: 'OK',
        reasonCode: 'second_check_pending',
        reasonMessage: '두 사람 확인 대상입니다.',
        secondCheck,
      };
      expect(rowVerdict(waiting, false)).toMatchObject({
        tone: 'recheck',
        text: '재검',
        waiting: true,
      });
      expect(rowVerdictSpoken(waiting, false)).toContain('재검 · ');
      expect(rowVerdictSpoken(waiting, false)).toContain(why);
      // 첫 사람의 판정은 보조 문구로 남고, 확정이라고 적지 않는다.
      expect(decisionStatus(waiting, null)).toContain('첫 판정: 합격');
      expect(decisionStatus(waiting, null)).not.toContain('확정');
      expect(decisionStatus(waiting, null)).toContain(now);
      expect(isPending(waiting)).toBe(false); // 첫 사람의 재검 목록에는 다시 넣지 않는다
      expect(recheckReason(waiting)).toBeNull();
    }
    for (const settled of [pass, { ...pass, secondCheck: 'agreed' as const }]) {
      expect(rowVerdict(settled, false)).toEqual({ tone: 'ok', text: '합격', machineWord: '합격' });
      expect(rowVerdictSpoken(settled, false)).toBe('합격');
    }
    const reject = row(2, { verdict: 'OK', decision: 'NG', secondCheck: 'pending' });
    expect(rowVerdict(reject, false).text).toBe('불합격');
    const kind = row(3, {
      verdict: null,
      prediction: 'OK',
      decision: 'OK',
      secondCheck: 'pending',
    });
    expect(rowVerdict(kind, true).tone).toBe('kind');
  });
  it('답한 뒤의 변경으로 재검이 된 합격은 재검이고 이유를 낭독하며, 자동 합격이면 확인할 사진이다', () => {
    const stop = { code: 'drift_hold', message: '변화 감지로 자동 합격을 보류했습니다.' };
    const held = {
      verdict: 'REVIEW' as const,
      recordedVerdict: 'OK',
      handoutStop: stop,
      reasonCode: stop.code,
      reasonMessage: stop.message,
    };
    const own = row(1, held);
    expect(rowVerdict(own, false)).toMatchObject({ tone: 'recheck', text: '재검' });
    expect(rowVerdictSpoken(own, false)).toBe('재검 · ' + stop.message);
    expect(isPending(own)).toBe(true);
    expect(saidDecision(own)).toBeNull();
    const repeated = row(2, {
      ...held,
      decision: 'REVIEW',
      decisionSourceRun: 'a'.repeat(32),
      reviewer: 'A',
    });
    expect(rowVerdict(repeated, false)).toMatchObject({ tone: 'recheck', text: '재검' });
    expect(saidDecision(repeated)).toBe('OK');
    expect(carriedDecisionOf(repeated)?.decision).toBe('OK');
    expect(canDecide(own) && canDecide(repeated)).toBe(true);
    // 담당자가 합격으로 정리한 사진: 서버가 답할 수 있다고 알린 사람에게만 단추가 켜지고, 번복이 아니다.
    const settled = row(3, { ...held, decision: 'REVIEW', secondCheck: 'pending', reviewer: 'A' });
    expect(canDecide(settled)).toBe(false);
    expect(canDecide({ ...settled, settledPassAsks: true })).toBe(true);
    expect(canOverride({ ...settled, settledPassAsks: true })).toBe(false);
  });
  it('확정한 판정은 화면 용어로 바꾸고 종류 이름은 그대로 둔다', () => {
    expect(decisionWord('OK')).toBe('합격');
    expect(decisionWord('NG')).toBe('불합격');
    expect(decisionWord('나사')).toBe('나사');
    for (const label of ['NG', 'OK', 'REVIEW']) {
      expect(decisionWord(label, true)).toBe(label);
      expect(decisionStatus(row(1, { decision: label }), null, true)).toBe(`종류 확정 · ${label}`);
    }
    expect(
      decisionStatus(row(1, { decision: 'NG', closureReason: '파일 오류' }), null, true),
    ).toContain('불합격으로 확정');
    const closed = row(2, { decision: 'NG', closureReason: '파일 오류' });
    for (const sorting of [true, false]) {
      expect(decisionStatus(closed, '작업자', sorting)).toBe(
        '처리 불가 마감 · 불합격으로 확정 · 작업자',
      );
      expect(decisionStatus({ ...closed, needsReview: true }, null, sorting)).toBe('재검토 필요');
      expect(decisionStatus({ ...closed, closureReason: null }, null, sorting)).not.toContain(
        '처리 불가',
      );
    }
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

  it('종류 분류 당시의 확신도와 시험 여부를 새 양품 설정이나 합격 보류와 혼동하지 않는다', () => {
    const receipt = run({
      mode: 'sorting',
      trial: true,
      policy: policy({
        passCriterion: { rule: 'held' },
        autoOkOverride: { enabled: true, actor: 'a' },
      }),
    });
    const line = policyLines(receipt, 'goodbad', null, null).lines.join(' ');
    expect(line).toContain('종류 예측: 확신도 80% 미만이면 재검');
    expect(line).toContain('비운영 검사');
    expect(line).not.toMatch(/합격 후보|자동 합격|양품 이름표|불량으로/);
    expect(policyLines({ ...receipt, policy: null }, 'goodbad', 0.7, null).lines).toContain(
      '종류 예측: 확신도 70% 미만이면 재검',
    );
  });
  it('모델 이름이 바뀌거나 목록을 읽지 못해도 검사 당시 이름과 번호를 남긴다', () => {
    const when = '2026-12-01 15:07';
    const saved = `빠른 분류 · ${when}`;
    const r = run({ modelId: 'job_abcdef123', modelDisplayName: saved, policy: policy() });
    const identity = `모델 ${saved}에 학습 · 번호 abcdef`;
    for (const status of ['pending', 'error'] as const) {
      const { lines } = policyLines(r, 'goodbad', null, when, { status });
      expect(lines[0]).toBe(identity);
      expect(lines.join(' ')).not.toMatch(/찾지 못했습니다|현재 모델 이름/);
      expect(lines).toContain('합격으로 예측한 사진: 확신도 80% 미만이면 재검');
    }
    const renamed = policyLines(r, 'goodbad', null, when, '두 번째 기준');
    expect(renamed.lines.slice(0, 2)).toEqual([identity, '현재 모델 이름: 두 번째 기준']);
    expect(policyLines(r, 'goodbad', null, when, saved).lines.join(' ')).not.toContain(
      '현재 모델 이름',
    );
    expect(policyLines(r, 'goodbad', null, when, null).lines.slice(0, 2)).toEqual([
      identity,
      '모델 목록에서 이 모델을 찾지 못했습니다',
    ]);
    const old = run({ modelId: 'job_abcdef123' });
    expect(
      policyLines(old, 'goodbad', null, null, { status: 'error' }).lines.join(' '),
    ).not.toMatch(/찾지 못했습니다|abcdef/);
    expect(policyLines(old, 'goodbad', null, null, '모델 abcdef').lines[0]).toBe('모델 abcdef');
  });

  it('분류는 서버가 기록한 기준으로 합격·불량 예측의 재검 기준을 말한다', () => {
    const r = run({ modelId: 'job_1234567', policy: policy() });
    const { lines, recorded } = policyLines(
      r,
      'goodbad',
      null,
      '2026. 12. 1. 오후 3:07',
      'efficientnet_b3',
    );
    expect(recorded).toBe(true);
    expect(lines).toContain('모델 efficientnet_b3 · 2026. 12. 1. 오후 3:07에 학습 · 번호 123456');
    const when = '2026-12-01 15:07';
    expect(policyLines(r, 'goodbad', null, when, `빠른 분류 · ${when}`).lines[0]).toBe(
      `모델 빠른 분류 · ${when}에 학습 · 번호 123456`,
    );
    // 모델 목록에서 찾지 못하면 잘린 작업 번호를 지어내지 않는다
    expect(policyLines(r, 'goodbad', null, null).lines[0]).toBe(
      '모델 목록에서 이 모델을 찾지 못했습니다',
    );
    expect(lines).toContain('양품 이름표: 양품');
    expect(lines).toContain('합격으로 예측한 사진: 확신도 80% 미만이면 재검');
    expect(lines).toContain('불량으로 예측한 사진: 확신도 60% 미만이면 재검');
  });

  it('1에 가까운 기준을 100%로 반올림하지 않는다', () => {
    const { lines } = policyLines(
      run({ policy: policy({ reviewThreshold: 0.9976, defectThreshold: 0.99999 }) }),
      'goodbad',
      null,
      null,
    );
    expect(lines).toContain('합격으로 예측한 사진: 확신도 99.76% 미만이면 재검');
    expect(lines).toContain('불량으로 예측한 사진: 확신도 99.999% 미만이면 재검');
    expect(lines.join(' ')).not.toContain('100%');
  });

  it('자동 합격을 허용한 검사의 100% 기준과 실제 중지 사유를 접수 기록에서 구별한다', () => {
    const receipt = run({
      policy: policy({
        reviewThreshold: 1,
        automaticPassSuspended: false,
        automaticRejectHeld: true,
      }),
      heldRejectReviewCount: 9,
    });
    const lines = policyLines(receipt, 'goodbad', null, null).lines;
    expect(lines).toContain('합격으로 예측한 사진: 확신도 100% 미만이면 재검');
    expect(lines.join(' ')).not.toContain('자동 합격 보류');
    expect(lines.join(' ')).toContain('검사를 접수할 때 자동 불합격이 중지');
    expect(lines.join(' ')).toContain('자동 불합격 중지로 재검에 보낸 사진 9장');
    const later = policyLines({ ...receipt, policy: policy() }, 'goodbad', null, null).lines.join(
      ' ',
    );
    expect(later).not.toContain('접수할 때');
    expect(later).toContain('자동 불합격 중지로 재검에 보낸 사진 9장');
    expect(
      policyLines({ ...receipt, trial: true }, 'goodbad', null, null).lines.join(' '),
    ).not.toContain('자동 불합격');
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

  it('이상 점수의 합격·불합격 경계를 구분하고 기록이 없으면 불합격으로 단정하지 않는다', () => {
    const receipt = run({
      policy: policy({ normalLabel: 'good', reviewThreshold: 0.8934, defectThreshold: null }),
    });
    const read = (fail?: number | null) =>
      policyLines(receipt, 'anomaly', null, null, null, undefined, fail).lines.join(' ');
    expect(read(null)).toContain('합격 후보: 이상 점수 0.8934 미만');
    expect(read(null)).toContain('자동 불합격 기준 없음');
    expect(read(null)).not.toMatch(/good|불합격: 이상 점수/);
    expect(read()).toContain('자동 불합격 기준 기록 없음');
    expect(read(0.9541)).toContain('불합격 후보: 이상 점수 0.9541 이상');
    const interval = '재검: 합격 후보 기준 이상, 불합격 후보 기준 미만';
    expect(read(0.9541)).toContain(interval);
    expect(read(0.8934)).not.toContain(interval);
    expect(read(null)).not.toContain(interval);
    expect(read()).not.toContain(interval);
    const precise = policyLines(
      receipt,
      'anomaly',
      0.8859336376190186,
      null,
      null,
      undefined,
      0.9500728249549866,
    );
    expect(precise.lines).toContain('합격 후보: 이상 점수 0.8859336376190186 미만');
    expect(precise.lines).toContain('불합격 후보: 이상 점수 0.9500728249549866 이상');
    const dual = run({ policy: policy({ reviewThreshold: 0.4, defectThreshold: 0.8 }) });
    expect(policyLines(dual, 'anomaly', null, null).lines).toContain(
      '불합격 후보: 이상 점수 0.8000 이상',
    );
  });

  it('검출·분할·이상 영역은 서버의 기준과 자동 합격 보류 여부를 말한다', () => {
    const r = run({ policy: policy({ reviewThreshold: 0.7, automaticPassSuspended: true }) });
    const { lines } = policyLines(r, 'segmentation', null, null);
    expect(lines.some((l) => l.startsWith('불합격: 영역 확률 70% 이상'))).toBe(true);
    expect(lines).toContain('재검: 50% 이상 70% 미만');
    expect(lines).toContain('합격 후보: 50% 미만');
    const detection = policyLines(r, 'location', null, null).lines;
    expect(detection).toContain('불합격: 박스 확신도 70% 이상');
    expect(detection).toContain('재검: 50% 이상 70% 미만');
    expect(detection).toContain('합격 후보: 50% 미만');
    expect(detection).toContain('자동 합격 보류 중: 합격이 될 사진도 재검으로 보냅니다.');
    expect(lines).toContain('자동 합격 보류 중: 합격이 될 사진도 재검으로 보냅니다.');
    const anomaly = policyLines(
      run({ policy: policy({ reviewThreshold: 0.9613 }) }),
      'anomaly',
      null,
      null,
    );
    expect(anomaly.lines.some((l) => l.includes('이상 점수 0.961'))).toBe(true);
  });

  it('30%에서는 빈 재검 구간을 생략하고 비운영 검사를 자동 합격 허용으로 표시하지 않는다', () => {
    const r = run({
      trial: true,
      policy: policy({ reviewThreshold: 0.3, automaticPassSuspended: false }),
    });
    const { lines } = policyLines(r, 'segmentation', null, null);
    expect(lines).toContain('불합격: 영역 확률 30% 이상');
    expect(lines).toContain('합격 후보: 30% 미만');
    expect(lines.join(' ')).not.toMatch(/재검:|자동 합격을 허용/);
    expect(lines.join(' ')).toContain('비운영 검사에서는 합격 후보도 재검합니다.');
  });

  it.each([
    ['stored_evaluation', '저장 평가 기준 충족'],
    ['manager_exception', '담당자 서면 예외 허용'],
    ['legacy_allowance', '기존 명시적 허용 유지'],
  ])('검사 접수 시점의 자동 합격 근거 %s를 표시한다', (rule, label) => {
    const r = run({ policy: policy({ passCriterion: { rule } }) });
    expect(policyLines(r, 'goodbad', null, null).lines).toContain(label);
  });

  it.each(['location', 'segmentation'] as const)(
    '%s 판정이 보류 중이면 저장 평가 예외와 자동 합격을 구분합니다',
    (task) => {
      const r = run({
        policy: policy({
          automaticPassSuspended: true,
          passCriterion: { rule: 'manager_exception', reason: '기록 확인' },
        }),
      });
      const { lines } = policyLines(r, task, null, null);
      expect(lines).toContain('저장 평가에 담당자 서면 예외 허용');
      expect(lines.join(' ')).toContain('합격 후보');
      expect(lines.join(' ')).not.toContain('자동 합격을 허용');
    },
  );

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
  it('재검토가 필요한 사진은 자동 판정이 합격이어도 대기이고 검사는 끝난 것이 아니다', () => {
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

  it('무작위 확인 표본은 점수나 예측을 숨기고 번호 순으로 확인합니다', () => {
    const rank = (r: InspectionRow) => suspicion(r, 'goodbad', '양품');
    const blind = (id: number, defectScore: number) =>
      row(id, {
        verdict: 'REVIEW',
        fieldAssignment: { stream: 'audit' },
        defectScore,
        prediction: '불량',
        confidence: defectScore,
        score: defectScore,
      });
    const sampled = [blind(4, 0.99), blind(2, 0.01)];
    expect(sampled.map(rank)).toEqual([null, null]);
    expect(suspicion(sampled[0]!, 'anomaly', null)).toBeNull();
    expect(rankedForReview(sampled, rank)).toBe(false);
    const others = [
      row(1, { verdict: 'REVIEW', defectScore: 0.3 }),
      row(3, { verdict: 'REVIEW', defectScore: 0.85 }),
    ];
    expect(sortForReview([...others, ...sampled], rank).map((r) => r.id)).toEqual([2, 4, 3, 1]);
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
it('중지할 때 처리한 사진에 읽지 못한 파일이 있어도 모두 판정했다고 알리지 않는다', () => {
  expect(stoppedRun.attentionAllProcessed(1)).toContain('재검 1장을 확인');
  expect(stoppedRun.attentionAllProcessed(1)).not.toContain('모두 판정');
  expect(stoppedRun.allProcessed).not.toContain('모두 판정');
  expect(stoppedRun.queued(2, 1)).toContain('접수한 사진 중 재검 1장');
});

describe('실시간 검사의 사진별 기준', () => {
  const first = 'job_abcdef123';
  const next = 'job_987654321';
  const modelSwitches = [
    { at: '', lastPhotoNumber: 2, previousModelId: first, modelId: next },
    {
      at: '',
      lastPhotoNumber: 4,
      previousModelId: next,
      modelId: next,
      normalChanged: true,
      previousNormalLabel: '앞면',
      normalLabel: '뒷면',
    },
    {
      at: '',
      lastPhotoNumber: 4,
      previousModelId: next,
      modelId: next,
      normalChanged: true,
      previousNormalLabel: '뒷면',
      normalLabel: '표면',
    },
  ];
  it('사진 번호로 구간을 찾고 접수한 사진 없이 바뀐 구간도 번호에 넣는다', () => {
    const period = watchPeriods({ modelId: next, modelSwitches }, '표면');
    expect(period(row(2))).toMatchObject({
      number: 1,
      modelId: first,
      label: '구간 1 · 모델 abcdef',
      normal: '앞면',
      differentNormal: true,
    });
    expect(period(row(4))).toMatchObject({ number: 2, modelId: next, normal: '앞면' });
    expect(period(row(5))).toMatchObject({
      number: 4,
      modelId: next,
      normal: '표면',
      differentNormal: false,
    });
  });
  it('바뀐 뒤 돌아온 양품 이름표와 찍을 당시 서버에서 확인한 이름표를 대조한다', () => {
    const period = watchPeriods({ modelId: next, modelSwitches }, '표면');
    expect(period(row(1, { appliedNormalLabel: '양품' }))).toMatchObject({
      normal: '양품',
      differentNormal: true,
    });
    expect(period(row(1, { appliedNormalLabel: null })).normal).toBeNull();
    expect(watchPeriods({ modelId: first }, '양품')(row(1))).toMatchObject({
      label: null,
      normal: '양품',
      differentNormal: false,
    });
  });
  it('바뀐 사진 번호가 없거나 모순되면 마지막 구간의 기준으로 추측하지 않는다', () => {
    const invalid = watchPeriods(
      {
        modelId: next,
        modelSwitches: [{ ...modelSwitches[0]!, lastPhotoNumber: null }],
      },
      '표면',
    );
    expect(invalid(row(1))).toMatchObject({ modelId: null, number: null, normal: null });
    const period = watchPeriods({ modelId: next, modelSwitches }, '표면');
    expect(period(row(1, { modelId: next }))).toMatchObject({
      number: null,
      modelId: next,
      normal: null,
    });
    expect(period(row(1, { modelId: next, appliedNormalLabel: '적용' })).normal).toBe('적용');
  });
});

it('실시간 검사 기록에서 같은 모델의 기준 변경과 실제 모델 전환을 구분한다', () => {
  const same = { at: '', modelId: 'job_abcdef123', previousModelId: 'job_abcdef123' };
  const criteria = watchChange({
    ...same,
    lastPhotoNumber: 6,
    normalChanged: true,
    previousNormalLabel: '앞면',
    normalLabel: '뒷면',
  });
  expect(criteria).toBe('사진 7번부터 · 모델 abcdef · 양품 이름표 ‘앞면’ → ‘뒷면’');
  expect(
    watchChange({ ...same, normalChanged: true, normalLabel: '양품', previousNormalLabel: '양품' }),
  ).toContain('양품 이름표 변경 후 복귀');
  expect(
    watchChange({ ...same, modelId: 'job_123456abc', lastPhotoNumber: 0, regionChanged: true }),
  ).toBe('첫 사진부터 · 모델 abcdef → 모델 123456 · 검사 영역 변경');
  expect(watchChange(same)).not.toContain('→');
  expect(watchChange({ ...same, lastPhotoNumber: 6 }, 6)).toBe(
    '접수 없음 · 모델 abcdef · 지정 상태 또는 검사 기준 변경',
  );
});

it('이어받은 판정을 거둔 사진은 근거가 아니라 사람의 판정이 바뀌었거나 서로 다르다고 말한다', () => {
  const run = 'abcdef0123456789';
  const held = row(3, {
    verdict: 'REVIEW',
    needsReview: true,
    reasonCode: 'changed_evidence',
    previousDecision: { sourceRun: run, sourcePhotoId: 3, sourceSorting: false, decision: 'OK' },
  });
  expect(previousDecisionLine(held, 'row', false)).toBe(
    '이전 검사 abcdef에서 합격으로 확정했지만 근거가 달라 다시 판정합니다.',
  );
  const changed = { ...held, returnedFor: 'source_decision_changed' as const };
  expect(previousDecisionLine(changed, 'row', false)).toBe(
    '검사 abcdef의 합격 확정이 바뀌었거나 취소되어 다시 판정합니다.',
  );
  expect(previousDecisionLine(changed, 'body', false)).toContain(
    '검사 abcdef에서 합격으로 확정한 판정을 이어받았던 사진입니다. 그 뒤 원래 검사에서 판정이 바뀌었거나 취소되어 이어받은 판정을 거두었습니다.',
  );
  const conflict = {
    ...held,
    returnedFor: 'conflicting_decisions' as const,
    previousDecision: { sourceRun: run, sourcePhotoId: 3, sourceSorting: false, decision: 'NG' },
  };
  expect(previousDecisionLine(conflict, 'row', false)).toBe(
    '같은 사진에 사람이 내린 판정이 서로 달라 다시 판정합니다. 검사 abcdef의 판정은 불합격입니다.',
  );
  expect(previousDecisionLine(conflict, 'body', false)).toContain(
    '검사 abcdef에서는 불합격으로 확정했습니다. 판정이 서로 다른 동안에는 어느 쪽도 이어받지 않습니다.',
  );
  // 종류 분류는 종류 이름을 판정처럼 옮기지 않는다
  expect(
    previousDecisionLine(
      { ...changed, previousDecision: { sourceRun: run, sourceSorting: true, decision: 'NG' } },
      'row',
      false,
    ),
  ).toBe('검사 abcdef의 분류 · NG 확정이 바뀌었거나 취소되어 다시 판정합니다.');
  for (const line of [changed, conflict].flatMap((r) => [
    previousDecisionLine(r, 'row', false),
    previousDecisionLine(r, 'body', false),
  ]))
    expect(line).not.toContain('근거가 달라');
  expect(previousDecisionLine(row(1, { needsReview: true }), 'row', false)).toBeNull();
});

it('확정을 되돌린 사진과 이전 버전 기록을 읽지 못한 사진은 자동 판정이 아니라 다시 판정한다고 말한다', () => {
  const undone = row(2, { verdict: 'OK', needsReview: true, returnedFor: 'decision_undone' });
  expect(previousDecisionLine(undone, 'row', false)).toBe(
    '확정을 되돌린 사진이므로 자동 판정으로 돌아가지 않고 다시 판정합니다.',
  );
  expect(previousDecisionLine(undone, 'body', false)).toContain(
    '사람이 한 번 판단한 사진은 모델의 자동 판정으로 돌아가지 않습니다.',
  );
  expect(decisionStatus(undone, null)).toBe('재검토 필요');
  const legacy = row(4, { verdict: 'OK', needsReview: true, returnedFor: 'legacy_history' });
  expect(previousDecisionLine(legacy, 'row', false)).toBe(
    '이전 버전의 판정 기록을 확인할 수 없어 다시 판정합니다.',
  );
  expect(previousDecisionLine(legacy, 'body', false)).toContain('합격으로 보지 않습니다.');
});

it('검사 파일과 결정 기록이 서로 다른 사진은 그 이유와 할 일을 말한다', () => {
  const behind = row(3, {
    needsReview: true,
    returnedFor: 'record_behind',
    previousDecision: { sourceRun: 'abcdef', sourceSorting: false, decision: 'OK' },
  });
  expect(previousDecisionLine(behind, 'row', false)).toBe(
    '검사 파일과 결정 기록이 서로 달라 다시 판정합니다.',
  );
  expect(previousDecisionLine(behind, 'body', false)).toContain(
    '판정 이력을 확인한 뒤 사람이 다시 판정해야 합니다.',
  );
  expect(decisionStatus(behind, null)).toBe('재검토 필요');
});

it('양품으로 정리했지만 불량 의견이 남은 사진은 이전 검사의 근거가 아니라 남은 의견을 말한다', () => {
  const open = row(1, {
    needsReview: true,
    returnedFor: 'settlement_open',
    previousDecision: { sourceRun: 'abcdef', sourceSorting: false, decision: 'NG' },
  });
  expect(previousDecisionLine(open, 'row', false)).toBe(
    '이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다. 다시 판정합니다.',
  );
  expect(previousDecisionLine(open, 'body', false)).toContain(
    '불량 의견을 낸 사람이 철회한 뒤 다시 합격으로 판정하거나, 다른 한 사람이 양품으로 확인하면 합격이 됩니다.',
  );
  expect(decisionStatus(open, null)).toBe('재검토 필요');
});

it('첫 검사의 다른 의견은 이전 검사나 과거 판정이 없어도 재검 사유를 말한다', () => {
  const disputed = row(1, { needsReview: true, returnedForDisagreement: true });
  expect(previousDecisionLine(disputed, 'row', false)).toBe('의견이 갈려 재검 대기');
  expect(previousDecisionLine(disputed, 'body', false)).toContain(
    '이 사진에 사람들의 의견이 갈렸습니다.',
  );
});

it('원본 형식 때문에 다시 확인할 사진을 사람이 판정한 사진으로 세지 않는다', () => {
  const only = carryNotice.runLead(2, 2);
  expect(only).toContain('사진 2장을 온전히 읽지 못해');
  expect(only).toContain('불합격으로 마감');
  expect(only).not.toContain('사람이 판정한');
  expect(carryNotice.runLead(3, 2, 0, 1)).toContain('사람이 판정한 사진 1장');
  expect(carryNotice.runLead(3)).not.toContain('이전 버전');
});

it('판정 근거 변경만 확인한 경우와 의견 차이로 돌아온 경우를 목록에서 구분한다', () => {
  const current = run({ needsReviewCount: 1 });
  const photo = row(1, {
    needsReview: true,
    reasonCode: 'changed_evidence',
    previousDecision: { sourceRun: 'a', decision: 'NG' },
  });
  expect(runReviewLead(current, [photo])).toContain('판정 근거가 달라');
  expect(
    runReviewLead(run({ reviewCount: 24, needsReviewCount: 5 }), Array(5).fill(photo)),
  ).toContain('24장을 확인해야 합니다. 이 중 5장은 앞선 판정이 있어 다시 판정합니다.');
  expect(runReviewLead(run({ reviewCount: 24, needsReviewCount: 5 }), [photo])).toContain(
    '24장을 확인해야 합니다. 이 중 5장을 다시 판정해야 합니다.',
  );
  for (const rows of [
    [],
    [{ ...photo, returnedForDisagreement: true }],
    [{ ...photo, returnedFor: 'conflicting_decisions' as const }],
    [{ ...photo, previousDecision: undefined }],
  ])
    expect(runReviewLead(current, rows)).toContain('사진별 재검토 사유');
});

it('이어받은 합격이 끝난 사진은 근거가 달라졌다고 하지 않고 서버와 같은 이유를 말한다', () => {
  const said =
    '다른 기록의 합격을 이어받았던 사진입니다. 이 버전부터 합격은 이어받지 않으므로 사람이 다시 판정해야 합니다.';
  const ended = row(1, {
    needsReview: true,
    reasonCode: 'changed_evidence',
    returnedFor: 'carried_pass_ended',
    previousDecision: { sourceRun: 'abcdef', sourceSorting: false, decision: 'OK' },
  });
  expect(previousDecisionLine(ended, 'row', false)).toBe(said);
  expect(previousDecisionLine(ended, 'body', false)).toContain(said);
  // 서버가 이유를 준 다른 사진도 근거가 달라졌다는 말로 떨어지지 않는다.
  for (const returnedFor of ['source_decision_waiting', 'carried_pass_ended'] as const)
    for (const kind of ['row', 'body'] as const)
      expect(previousDecisionLine({ ...ended, returnedFor }, kind, false)).not.toContain(
        '근거가 달라',
      );
});

it('모델의 재검에서 확정을 되돌린 사진은 되돌렸다고 말한다', () => {
  const undone = row(1, {
    verdict: 'REVIEW',
    decision: null,
    decisionRevision: 2,
    undoneToRecheck: true,
  });
  expect(previousDecisionLine(undone, 'row', false)).toBe(
    '사람의 확정을 되돌린 사진이므로 다시 판정합니다.',
  );
  for (const other of [
    { undoneToRecheck: null },
    // 다른 사람의 첫 판정을 가린 응답: 기록이 여러 번이어도 되돌린 사진이 아니라 평소의 재검이다.
    { decisionRevision: 3, undoneToRecheck: undefined },
    { decision: 'OK' },
  ])
    expect(previousDecisionLine({ ...undone, ...other }, 'row', false)).toBeNull();
});

it('두 번째 사람을 기다리는 합격은 그 표시를 받은 사람에게만 기다린다고 말한다', () => {
  const waiting = row(1, {
    decision: 'REVIEW',
    recordedVerdict: 'OK',
    secondCheck: 'pending',
    decisionRevision: 1,
  });
  expect(isWaitingPass(waiting)).toBe(true);
  expect(isWaitingPass({ ...waiting, decision: null, recordedVerdict: null })).toBe(false);
  expect(isWaitingPass({ ...waiting, decision: 'NG', recordedVerdict: null })).toBe(false);
  expect(isWaitingPass({ ...waiting, secondCheck: 'agreed' })).toBe(false);
});

it('머리글의 수는 그 문장이 말하는 사진의 수다', () => {
  expect(runReviewLead(run({ needsReviewCount: 1, reviewCount: 6 }), [])).toBe(
    '6장을 확인해야 합니다. 이 중 1장을 다시 판정해야 합니다. 목록에서 사진별 재검토 사유를 확인하십시오. 다시 판정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
  );
  expect(runReviewLead(run({ needsReviewCount: 6, reviewCount: 6 }), [])).toBe(
    '사진 6장을 다시 판정해야 합니다. 목록에서 사진별 재검토 사유를 확인하십시오. 다시 판정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
  );
  const mixed = runReviewLead(
    run({ needsReviewCount: 3, invalidatedReviewCount: 1, reviewCount: 6 }),
    [],
  );
  expect(mixed).toContain('6장을 확인해야 합니다.');
  expect(mixed).toContain('사진 1장을 온전히 읽지 못해');
  expect(mixed).toContain('이 중 2장을 다시 판정해야 합니다.');
});

it('재검토 사유가 섞였거나 아직 다 읽지 않았으면 전체 사유를 단정하지 않는다', () => {
  for (const changed of [0, 1]) {
    const lead = carryNotice.runLead(2, 0, 0, changed);
    expect(lead).toContain('사진 2장을 다시 판정해야 합니다.');
    expect(lead).toContain('사진별 재검토 사유');
    expect(lead).not.toContain('이전 검사');
  }
  expect(carryNotice.runLead(2, 0, 0, 2)).toContain('이전 검사에서 사람이 판정한 사진 2장은');
});

it('사용 중지 모델의 사진은 처리 불가와 이전 판정 변경을 빼고 원본을 직접 확인한다', () => {
  const only = carryNotice.runLead(2, 0, 2);
  expect(only).toContain('사진 2장은 원본을 직접 확인');
  expect(only).not.toMatch(/불합격으로 마감|사람이 판정한/);
  const mixed = carryNotice.runLead(6, 2, 3, 1);
  expect(mixed).toContain('사진 2장을 온전히 읽지 못해');
  expect(mixed).toContain('사진 3장은 원본을 직접 확인');
  expect(mixed).toContain('사람이 판정한 사진 1장');
  const held = row(1, {
    verdict: 'REVIEW',
    needsReview: true,
    reason: 'legacy_model_inputs',
    defectScore: null,
  });
  expect(reviewReason(held)).toContain('원본을 직접 확인');
  expect(reviewReason({ ...held, decision: 'OK', needsReview: false })).toContain('작업자가 확정');
  expect(reviewReason({ ...held, decision: 'NG', needsReview: false })).not.toContain('확인해야');
  expect(reviewReason({ ...held, decision: 'NG' })).toContain('원본을 직접 확인');
  expect(canDecide(held)).toBe(true);
  expect(suspicion(held, 'goodbad', 'OK')).toBeNull();
  const rows = [
    row(2, { verdict: 'REVIEW', defectScore: 1 }),
    row(3, { verdict: 'REVIEW', defectScore: null }),
    held,
  ];
  expect(sortForReview(rows, (r) => suspicion(r, 'goodbad', 'OK')).map((r) => r.id)).toEqual([
    1, 3, 2,
  ]);
});

it('두 번째 의견은 어떤 조건에서 낸 것인지 함께 적는다', () => {
  expect(secondCheckText('agreed')).toBe('두 사람 확인 동의');
  expect(secondCheckText('agreed', 'hidden')).toContain('첫 확인자의 이름과 의견을 표시하지 않음');
  expect(secondCheckText('disagreed', 'readable')).toContain(
    '첫 확인자의 이름과 의견을 표시했거나 확인할 수 없음',
  );
  // 모르는 것은 어느 쪽으로도 적지 않는다.
  const unknown = secondCheckText('agreed', 'unknown');
  expect(unknown).toContain('기록 없음');
  expect(unknown).not.toMatch(/표시하지 않음|표시했거나/);
});

describe('기다리는 검사와 다른 사람의 불합격으로 보류한 합격', () => {
  const waitsForFile = { since: '2026-12-26T03:00:00Z', reason: 'locked' as const, message: '' };

  it('검사 중일 때만 저장 대기라고 말한다', () => {
    expect(runStateText(run({ state: 'running', waitsForFile }))).toBe('저장 대기');
    expect(runStateText(run({ state: 'running' }))).toBe('검사 중');
    expect(runStateText(run({ state: 'stopping', waitsForFile }))).toBe('중지하는 중');
    expect(runStateText(run({ state: 'paused', waitsForFile }))).toBe('멈춤');
    const watch = { folder: '1라인' } as InspectionRun['watch'];
    const live = run({ state: 'running', watch });
    expect(runStateText(live, 'receiving')).toBe('받는 중');
    expect(runStateText(live, 'silent')).toBe('사진 없음');
    expect(runStateText(live, 'checking')).toBe('수신 확인 중');
    // 새 사진이 오는지 모르면 받는 중이라고 하지 않는다.
    expect(runStateText(live)).toBe('수신 미확인');
    expect(reviewRunStatus(run({ state: 'running', waitsForFile }))?.text).toBe('저장 대기');
  });

  it('불합격을 판정한 사람에게만 다시 묻고, 모두에게 재검으로 센다', () => {
    const others = run({ reviewCount: 3, othersRejectCount: 1 });
    expect([openReviewCount(others), attentionCount(others)]).toEqual([2, 3]);
    expect(reviewQueue([others])).toMatchObject({ total: 3, waiting: 1, others: 1 });
    expect(runHeadline(run({ reviewCount: 1, othersRejectCount: 1 }))).toBe('heldReject');
    expect(runHeadline(run({ reviewCount: 1 }))).toBe('attention');
    const held = row(1, { verdict: 'REVIEW', decision: 'REVIEW', recordedVerdict: 'OK' });
    expect(isPending(held)).toBe(false);
    expect([isPending, canDecide].map((ask) => ask({ ...held, rejectIsOwn: true }))).toEqual([
      true,
      true,
    ]);
  });
});

it('모델이 준비되지 않아 판정하지 않은 사진은 사유만 있어도 처리 실패로 본다', () => {
  expect(isProcessingFailed(row(1, { verdict: 'REVIEW', reason: 'model_not_ready' }))).toBe(true);
  expect(isProcessingFailed(row(1, { verdict: 'REVIEW', reason: 'low_confidence' }))).toBe(false);
});
