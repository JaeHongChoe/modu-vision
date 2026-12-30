import { describe, expect, it } from 'vitest';
import type { QueueItem } from '../../api/projectAccess';
import { limitedHome } from '../../messages.team';
import { queue } from '../../messages.access';
import { blockedReason, firstDecision, openingRun, target } from './TodayQueue';
import {
  answerAct,
  answeredNo,
  isInspectionCheck,
  nextCheck,
  checkCount,
  recordsPass,
  recordsReject,
  reopenItems,
} from './SecondInspectionCheck';
import { carryNotice, secondCheck } from '../../messages.inspect';
import { inspection } from '../../messages';
import { holds } from '../inspection/SettlePanel';

const item = (id: string, over: Partial<QueueItem> = {}): QueueItem => ({
  id,
  kind: 'second',
  source: 'inspection',
  claimedBy: null,
  ...over,
});

it('혼자 쓰는 오늘 화면의 확인 시작 단추를 작업과 함께 한 번만 읽는다', () => {
  for (const kind of Object.values(queue.kinds)) {
    const label = limitedHome.startAria(kind, '표면');
    expect(label).toContain('‘표면’ ' + kind);
    expect(label.endsWith('확인 시작')).toBe(true);
    expect(label).not.toContain('확인 확인');
  }
});

it('다시 확인할 사진은 검사 목록과 같은 이유를 말하고, 이유가 섞인 묶음은 첫 사진의 이유라고 한다', () => {
  const why = carryNotice.recheckReason.carried_pass_ended;
  const group = { total: 3, mine: 0, rejected: 0 };
  const blocked = item('inspection/r-1', { kind: 'blocked', source: undefined, reasonText: why });
  expect(blockedReason(blocked, 1)).toBe(why);
  expect(blockedReason({ ...blocked, group: { ...group, sameReason: true } }, 3)).toBe(why);
  expect(blockedReason({ ...blocked, group: { ...group, sameReason: false } }, 3)).toBe(
    `첫 사진 · ${why}`,
  );
  // 이유 없이 근거만 달라진 사진과 이전 서버의 응답
  expect(blockedReason({ ...blocked, reasonText: undefined }, 3)).toBe(queue.blockedWhy);
});

it('라인 재검에는 같은 프로젝트의 결정 번호만 쓰고 원본 경로나 검사 번호를 따라가지 않는다', () => {
  const line = item('line/part_6-a', {
    kind: 'line',
    source: undefined,
    run: 'other',
    photoId: '3',
    originalUrl: '/different',
  });
  expect(target('p', line)?.path).toBe('/p/p/operate/inspect/line/part_6-a');
  for (const id of ['line/', 'line/../other', 'line/%2Fother', 'inspection/1']) {
    expect(target('p', { ...line, id })).toBeNull();
  }
});

describe('두 사람 확인의 답', () => {
  it('직접 고른 합격과 표시된 합격에 대한 동의만 합격을 기록한다', () => {
    expect(recordsPass({ decision: undefined }, 'OK')).toBe(true);
    expect(recordsPass({ decision: 'OK' }, 'agree')).toBe(true);
    expect(recordsPass({ decision: 'NG' }, 'agree')).toBe(false);
    expect(recordsPass({ decision: 'OK', sorting: true }, 'agree')).toBe(false);
    for (const choice of ['NG', 'disagree'] as const)
      expect(recordsPass({ decision: 'OK' }, choice)).toBe(false);
  });
  it('동의는 기록하는 판정의 일이고, 다른 의견은 늘 한 가지 일이다', () => {
    const pass = { decision: 'OK' };
    const reject = { decision: 'NG' };
    expect(answerAct(pass, 'agree')).toBe(answerAct({ decision: undefined }, 'OK'));
    expect(answerAct(reject, 'agree')).toBe(answerAct({ decision: undefined }, 'NG'));
    expect(answerAct(pass, 'agree')).not.toBe(answerAct(reject, 'agree'));
    expect(answerAct(pass, 'disagree')).toBe('dispute');
    expect(answerAct(reject, 'disagree')).toBe('dispute');
    // 종류를 고르는 검사: 종류의 이름이 OK여도 합격과 섞이지 않는다
    const kind = (decision: string) => answerAct({ decision, sorting: true }, 'agree');
    expect(kind('긁힘')).not.toBe(kind('찍힘'));
    expect(kind('OK')).not.toBe('OK');
  });
  it('방금 기록한 답은 사진 번호와 본인의 답만 말한다', () => {
    const lines = (['OK', 'NG', 'agree', 'disagree'] as const).map((choice) =>
      secondCheck.recorded(inspection.rowNo(39), choice),
    );
    expect(lines).toEqual([
      'No. 39 · 합격으로 기록했습니다',
      'No. 39 · 불합격으로 기록했습니다',
      'No. 39 · 동의로 기록했습니다',
      'No. 39 · 다른 의견으로 기록했습니다',
    ]);
  });
  it('다른 검사의 같은 번호가 열려 있으면 방금 답한 사진을 열린 사진과 구별해 부른다', () => {
    expect(answeredNo({ run: 'a', id: 7 }, { run: 'a' })).toBe('No. 7');
    expect(answeredNo({ run: 'a', id: 7 }, { run: 'b' })).toBe('다른 검사의 No. 7');
    expect(answeredNo({ run: 'a', id: 7 }, null)).toBe('No. 7');
  });
  it('되돌린 사진은 같은 두 사람 확인으로, 아니면 일반 재검으로 다시 연다', () => {
    const [again, blocked, recheck] = reopenItems(
      item('second/inspection/run-1-7/2', { run: 'run-1' }),
      {
        run: 'run-1',
        id: 7,
      },
    );
    expect(again?.id).toBe('second/inspection/run-1-7/2');
    for (const one of [blocked, recheck])
      expect(target('p', one!)).toMatchObject({
        path: '/p/p/operate/inspect/run-1',
        state: { photoId: '7' },
      });
    expect(blocked?.id).toBe('blocked/run-1-7');
    expect(recheck?.id).toBe('inspection/run-1-7');
  });
  it('이견 정리를 막는 맡기는 그 사진의 재검과 두 사람 확인이다', () => {
    for (const id of ['inspection/r-7', 'blocked/r-7', 'second/inspection/r-7/2'])
      expect(holds({ id }, 'r-7')).toBe(true);
    for (const id of ['inspection/r-71', 'second/inspection/r-71/2', 'photo/r-7'])
      expect(holds({ id }, 'r-7')).toBe(false);
  });
  it('맡긴 사진의 안내는 풀리는 시각과 넘겨받는 곳을 한 문장으로 말한다', () => {
    const text = inspection.settle.held('15:20');
    expect(text).toContain('늦어도 15:20까지는');
    expect(text).toContain('프로젝트 설정의 ‘맡은 확인’');
    expect(text.match(/[.]/g)).toHaveLength(1);
    expect(inspection.settle.passArmed(2)).toContain('불합격 의견 2건이 있는 이 사진을 합격으로');
  });
});

describe('다음 두 사람 확인', () => {
  it('여러 검사 중 실제로 여는 검사의 사진 수만 따로 표시한다', () => {
    const a = item('a', { run: '01234567' });
    const mine = item('b', { run: 'abc123xy', claimedBy: 'me' });
    const rows = [a, mine, item('c', { run: a.run })];
    expect(openingRun(rows, mine)).toBe('이 중 1장이 있는 검사부터 확인 (번호 abc123)');
    const summary = { ...mine, group: { total: 180, mine: 2, rejected: 0, runCount: 12 } };
    expect(openingRun([summary], summary)).toBe('이 중 12장이 있는 검사부터 확인 (번호 abc123)');
    expect(openingRun(rows, a)).toBe('이 중 2장이 있는 검사부터 확인 (번호 012345)');
    expect(openingRun([a], a)).toBe('');
    expect(openingRun([a, item('d')], a)).toBe('');
  });
  it.each(['OK', 'NG', 'constructor', '__proto__', 'confirmed'])(
    '종류 %s를 판정으로 바꾸지 않는다',
    (decision) => {
      expect(firstDecision({ decision, source: 'inspection', sorting: true })).toBe(
        '분류 · ' + decision,
      );
    },
  );
  it('일반 판정과 같은 이름의 이름표를 구분한다', () => {
    expect(firstDecision({ decision: 'NG', source: 'inspection' })).toBe('불합격');
    expect(firstDecision({ decision: 'NG', source: 'photo' })).toBe('NG');
    expect(firstDecision({ decision: '__proto__', source: 'photo' })).toBe('__proto__');
    expect(firstDecision({ decision: 'constructor', source: 'inspection' })).toBe('constructor');
  });
  it('끝낸 항목을 빼고, 이미 맡은 것부터, 그다음 아무도 맡지 않은 것을 고른다', () => {
    const items = [item('a'), item('b'), item('c', { claimedBy: 'me' })];
    expect(nextCheck(items, 'a')?.id).toBe('c');
    expect(nextCheck([item('a'), item('b')], 'a')?.id).toBe('b');
  });
  it('검사 사진의 두 사람 확인만 고른다 (이름표 확인·재검은 다른 화면이다)', () => {
    const items = [
      item('p', { source: 'photo' }),
      item('r', { kind: 'inspection', source: undefined }),
      item('x'),
    ];
    expect(nextCheck(items, 'done')?.id).toBe('x');
    expect(isInspectionCheck(items[0])).toBe(false);
  });
  it('검사 사진의 두 사람 확인만 세고 실제와 비운영 검사 묶음을 합칩니다', () => {
    const group = (total: number) => ({ total, mine: 0, rejected: 0 });
    expect(
      checkCount([
        item('a', { group: group(77) }),
        item('b', { trial: true, group: group(80) }),
        item('c', { source: 'photo', group: group(100) }),
      ]),
    ).toBe(157);
    expect(
      checkCount([item('a'), item('b'), item('r', { kind: 'inspection', source: undefined })]),
    ).toBe(2);
    expect(checkCount([])).toBe(0);
  });
  it('남은 것이 없으면 없다', () => {
    expect(nextCheck([item('a')], 'a')).toBeUndefined();
  });
});

it('불합격만 기록하는 답: 직접 고른 불합격, 첫 불합격에 대한 동의, 첫 합격에 대한 다른 의견', () => {
  const ng = item('a', { decision: 'NG' });
  const ok = item('b', { decision: 'OK' });
  expect(recordsReject(ng, 'NG')).toBe(true);
  expect(recordsReject(ok, 'NG')).toBe(true);
  expect(recordsReject(ng, 'agree')).toBe(true);
  expect(recordsReject(ok, 'disagree')).toBe(true);
  // 합격을 기록하거나 첫 불합격을 거두는 답은 사진 칸 전체가 보여야 받는다
  expect(recordsReject(ok, 'OK')).toBe(false);
  expect(recordsReject(ok, 'agree')).toBe(false);
  expect(recordsReject(ng, 'disagree')).toBe(false);
  // 종류를 고르는 검사에서는 동의와 다른 의견을 불합격으로 보지 않는다
  expect(recordsReject(item('c', { decision: 'NG', sorting: true }), 'agree')).toBe(false);
});
