import { describe, expect, it } from 'vitest';
import type { QueueItem } from '../../api/projectAccess';
import { limitedHome } from '../../messages.team';
import { queue } from '../../messages.access';
import { carryNotice } from '../../messages.inspect';
import { blockedReason, firstDecision, openingRun, target } from './TodayQueue';
import { isInspectionCheck, nextCheck, checkCount } from './SecondInspectionCheck';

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
