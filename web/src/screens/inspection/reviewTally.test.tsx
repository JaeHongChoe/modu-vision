import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { InspectionRow, InspectionRun } from '../../api';
import { canUndo, isRecheck, runHeadline } from '../../domain/inspection';
import { RunStatus } from './RunStatus';
import { passConfirmation } from '../../domain/reviewOpinion';
import { reviewLeft as RL } from '../../messages.reviewleft';
import { ReviewWaits } from './ReviewWaits';
import { rejectsClosing, rejectsLeft, reviewClosing, reviewTally } from './reviewTally';
import { pendingReason } from './SecondCheckNotice';

const row = (id: number, over: Partial<InspectionRow> = {}): InspectionRow => ({
  id,
  name: `${id}.png`,
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});
/** 한 사람이 합격으로 확정해 두 번째 확인을 기다리는 사진 (서버의 답) */
const passed = (id: number, over: Partial<InspectionRow> = {}) =>
  row(id, {
    decision: 'REVIEW',
    recordedVerdict: 'OK',
    secondCheck: 'pending',
    undoRecords: 'undo',
    decisionRevision: 1,
    ...over,
  });
const disputed = (id: number) =>
  row(id, { needsReview: true, returnedForDisagreement: true, decisionRevision: 2 });
const answered = (...rows: InspectionRow[]) => new Map(rows.map((r) => [r.id, r]));

type Input = Parameters<typeof reviewTally>[0];
const tally = (rows: InspectionRow[], over: Partial<Input> = {}) =>
  reviewTally({
    rows,
    sorting: false,
    answered: new Map(),
    leaving: new Set(),
    otherClaims: new Set(),
    hasMore: false,
    run: { reviewCount: 0 },
    summaryAt: 1000,
    sending: [],
    events: [],
    ...over,
  });
const run = (over: Partial<InspectionRun> = {}) =>
  ({ state: 'completed', total: 6, processed: 6, reviewCount: 0, ...over }) as InspectionRun;

describe('머리의 확인 대기 수', () => {
  it('두 번째 확인을 기다리는 합격과 의견이 갈린 사진을 빼지 않는다', () => {
    const mine = [passed(1), passed(2), disputed(3)];
    const all = tally([...mine, row(4), row(5, { decision: 'NG', secondCheck: 'pending' })], {
      answered: answered(...mine),
    });
    expect(all).toEqual({
      total: 4,
      second: 2,
      disputed: 1,
      kept: 0,
      stopped: 0,
      others: 0,
      mine: 1,
    });
    expect(RL.waiting(all.second, all.total)).toBe('이 중 2장은 두 번째 사람의 확인을 기다립니다');
    expect(RL.waiting(2, 2)).toBe('모두 두 번째 사람의 확인을 기다립니다');
  });

  it('재검을 끝내는 판정은 저장 중에만 빠지고, 합격은 응답 전에도 센다', () => {
    expect(tally([row(1), row(2)], { leaving: new Set([1]) }).total).toBe(1);
    expect(tally([row(1), row(2)]).total).toBe(2);
  });

  it('다른 사람이 맡은 사진과 다시 확정할 수 없는 합격도 센다', () => {
    const stop = { code: 'x', message: '이유' };
    const held = passed(2, { secondCheck: undefined, handoutStop: stop });
    expect(tally([row(1), held], { otherClaims: new Set([1]) })).toMatchObject({
      total: 2,
      others: 1,
      stopped: 1,
      mine: 0,
    });
  });

  it('사진 없이 남아 처리 완료로 닫은 기록은 확인 대기도, 합격 뒤 재검도 아니다', () => {
    const closed = row(1, { handled: { note: '원본 분실', by: 'a', at: '2026-12-24T00:00:00Z' } });
    expect(isRecheck(closed, false)).toBe(false);
    expect(canUndo(closed)).toBe(false);
    expect(tally([closed, row(2)])).toMatchObject({ total: 1, mine: 1, stopped: 0 });
    expect(tally([closed], { answered: answered(closed) })).toMatchObject({
      total: 0,
      kept: 0,
      stopped: 0,
    });
  });

  it('다 읽지 않은 목록에서는 서버가 센 재검 전체를 쓰고, 기다리는 합격을 따로 빼지 않는다', () => {
    const rows = [passed(1), row(2)];
    const server = { reviewCount: 23, unconfirmedPassCount: 3 };
    expect(tally(rows, { hasMore: true, run: server })).toMatchObject({
      total: 23,
      second: 3,
      mine: 20,
    });
    // 검사자에게는 서버가 몇 장이 기다리는지 알리지 않는다: 전체는 같고 자기 합격만 말한다
    expect(tally(rows, { hasMore: true, run: { reviewCount: 23 } })).toMatchObject({
      total: 23,
      second: 1,
    });
  });
});

describe('마침 안내', () => {
  const done = [{ at: 1, delta: 0 }];
  const left = tally([passed(1), disputed(2)], { answered: answered(passed(1), disputed(2)) });

  it('확정할 수 있는 사진을 다 본 뒤 재검이 남으면 누구를 기다리는지 말한다', () => {
    expect(reviewClosing(run({ reviewCount: 2 }), left, 0, done)).toBe(true);
    expect(reviewClosing(run({ state: 'needs_review', reviewCount: 2 }), left, 0, done)).toBe(true);
    const html = renderToStaticMarkup(<ReviewWaits tally={left} manager={false} />);
    expect(html).toContain('재검 사진 2장이 남아 있습니다.');
    expect(html).toContain('두 번째 사람의 확인을 기다리는 사진 1장');
    expect(html).toContain('의견이 갈린 사진 1장: 프로젝트 담당자가');
    expect(renderToStaticMarkup(<ReviewWaits tally={left} manager />)).toContain(
      '‘이견 정리’에서 남길 판정을 기록하십시오.',
    );
  });

  it('검사를 마쳐도 두 번째 확인이 남으면 제목과 목록과 마침 안내가 함께 기다린다', () => {
    const finished = run({
      reviewCount: 1,
      unconfirmedPassCount: 1,
      secondChecks: { pending: 1, agreed: 0, disagreed: 0, unmatched: 0 },
    });
    const waiting = tally([passed(1)], { answered: answered(passed(1)) });
    expect(runHeadline(finished)).toBe('secondCheck');
    expect(renderToStaticMarkup(<RunStatus run={finished} />)).toContain('두 사람 확인 대기');
    expect(reviewClosing(finished, waiting, 0, done)).toBe(true);
    expect(waiting.total).toBe(1);
    expect(renderToStaticMarkup(<ReviewWaits tally={waiting} manager />)).toContain(
      '두 번째 사람의 확인을 기다리는 사진 1장',
    );
  });

  it('확정할 사진, 저장 중인 판정, 처리 중인 검사가 있거나 판정한 것이 없으면 보이지 않는다', () => {
    expect(reviewClosing(run(), tally([row(1)]), 0, done)).toBe(false);
    expect(reviewClosing(run(), left, 1, done)).toBe(false);
    expect(reviewClosing(run(), left, 0, [])).toBe(false);
    expect(reviewClosing(run({ state: 'running', reviewCount: 2 }), left, 0, done)).toBe(false);
    expect(reviewClosing(run({ processed: 5, reviewCount: 2 }), left, 0, done)).toBe(false);
  });

  it('검사 요약이 목록보다 많은 재검을 세면 목록을 다시 읽을 때까지 보이지 않는다', () => {
    expect(left.total).toBe(2);
    expect(reviewClosing(run({ reviewCount: 3 }), left, 0, done)).toBe(false);
    expect(reviewClosing(run({ reviewCount: 2 }), left, 0, done)).toBe(true);
  });

  it('재검이 없다는 안내는 검사 요약도 그렇다고 할 때만 한다', () => {
    expect(reviewClosing(run({ reviewCount: 1 }), tally([]), 0, done)).toBe(false);
    expect(reviewClosing(run(), tally([]), 0, done)).toBe(true);
  });
});

describe('불합격 사진을 확인한 뒤의 마침 안내', () => {
  const reject = (id: number, over: Partial<InspectionRow> = {}) =>
    row(id, { verdict: 'NG', ...over });
  const none = { mine: 0, others: 0 };
  const closing = (over: Partial<Parameters<typeof rejectsClosing>[0]> = {}) =>
    rejectsClosing({
      run: run(),
      tally: tally([]),
      left: none,
      decided: true,
      storing: false,
      hasMore: false,
      includesPending: true,
      ...over,
    });

  it('이 화면에서 확정하지 않은 불합격 사진만 세고 다른 사람이 맡은 사진을 나눈다', () => {
    const rows = [reject(1), reject(2), reject(3), reject(4, { decision: 'NG' }), row(5)];
    expect(rejectsLeft(rows, new Set([1]), new Set([3]))).toEqual({ mine: 1, others: 1 });
  });

  it('이 목록에서 확정할 사진을 모두 확정하면 보인다', () => {
    expect(closing()).toBe(true);
    // 재검이 없는 목록에서는 다른 곳에 재검이 남아도 불합격 사진의 확인은 끝났다
    expect(closing({ run: run({ reviewCount: 3 }), includesPending: false })).toBe(true);
    expect(closing({ left: { mine: 0, others: 2 } })).toBe(true);
  });

  it('확정할 사진, 읽지 않은 쪽, 저장 중인 판정, 처리하지 못한 사진이 있으면 보이지 않는다', () => {
    expect(closing({ decided: false })).toBe(false);
    expect(closing({ left: { mine: 1, others: 0 } })).toBe(false);
    expect(closing({ tally: tally([row(1)]), run: run({ reviewCount: 1 }) })).toBe(false);
    expect(closing({ hasMore: true })).toBe(false);
    expect(closing({ storing: true })).toBe(false);
    expect(closing({ run: run({ state: 'running' }) })).toBe(false);
    expect(closing({ run: run({ processed: 5 }) })).toBe(false);
  });

  it('검사 요약이 목록보다 많이 세면 다시 읽을 때까지 보이지 않는다', () => {
    expect(closing({ run: run({ reviewCount: 1 }) })).toBe(false);
    const uncheckedRejects = { count: 1, first: 9 };
    expect(closing({ run: run({ uncheckedRejects }) })).toBe(false);
    expect(closing({ run: run({ uncheckedRejects }), left: { mine: 0, others: 1 } })).toBe(true);
  });
});

describe('다시 확정할 수 없는 이유와 자신의 불량 확인', () => {
  it('자신의 합격은 자신이 두 번째로 확인할 수 없다고 말한다', () => {
    expect(pendingReason(passed(1))).toBe(RL.ownPass);
    expect(pendingReason(passed(1, { undoRecords: 'disagreement' }))).toBe(RL.othersPass);
    expect(pendingReason(row(1, { decision: 'NG' }))).not.toContain('합격으로 확정한');
  });

  it('직접 불량으로 확인한 영역이 있으면 합격 확정 전의 안내가 그 확인을 말한다', () => {
    const region = (ownDefect: boolean, defectStands: boolean) =>
      ({ decision: 'confirm', ownDefect, defectStands }) as never;
    const say = (regions: never[]) =>
      passConfirmation(
        row(1, { needsReview: true, regionDecisions: regions }),
        null,
        undefined,
        null,
      );
    const own = say([region(true, true), region(false, true)]);
    expect(own).toContain('이 사진에서 직접 불량으로 확인하신 영역이 1곳 있습니다.');
    expect(own).toContain('한 번 더 누르십시오.');
    expect(say([region(false, true)])).not.toContain('직접 불량으로');
    expect(say([region(true, false)])).not.toContain('직접 불량으로');
  });
});
