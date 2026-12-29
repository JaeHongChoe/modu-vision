import { describe, expect, it } from 'vitest';
import type { WatchProgress } from '../api/generated';
import { limitText, watchProgress as M } from '../messages.watchProgress';
import {
  behindSentences,
  behindText,
  elapsed,
  limitSeconds,
  paceSentences,
  waitedSeconds,
  waitingPhotos,
} from './watchProgress';

const at = '2026-12-01T05:00:00Z';
const now = Date.parse(at) + 25 * 60_000;
const progress = (more: Partial<WatchProgress> = {}): WatchProgress => ({
  seen: 100,
  unsecured: 12,
  unjudged: 30,
  oldestWaitingAt: at,
  lastLookAt: at,
  receivedPerMinute: 60,
  finishedPerMinute: 20,
  lost: 0,
  behindLimitSeconds: 600,
  behind: true,
  ...more,
});

describe('감시가 뒤처졌다는 문장', () => {
  it('뒤처지지 않았으면 말하지 않는다', () => {
    expect(behindSentences(progress({ behind: false }), now)).toBeNull();
  });

  it('두 곳에서 기다리는 사진을 합한 수, 언제부터인지, 아직 검사하지 않았다는 것을 말한다', () => {
    const said = behindSentences(progress(), now)!;
    expect(waitingPhotos(progress())).toBe(42);
    expect(said[0]).toBe('사진 42장은 아직 검사하지 않았습니다. 판정이 없습니다.');
    expect(said[1]).toContain('25분째 판정을 받지 못했습니다.');
    expect(said.at(-1)).toBe(M.hold);
  });

  it('들어오는 사진이 더 많으면 늘어난다고 하고 걸릴 시간은 말하지 않는다', () => {
    const said = behindSentences(progress(), now)!;
    expect(said).toContain(M.grows);
    expect(said.join(' ')).not.toContain('지금 속도가 이어지면');
  });

  it('끝내는 사진이 더 많으면 두 수의 차이로 걸릴 시간을 말한다', () => {
    // 42장 ÷ (분당 41 − 20) = 2분
    expect(paceSentences({ waiting: 42, receivedPerMinute: 20, finishedPerMinute: 41 })).toEqual([
      '최근 1분당 20장이 들어오고 41장을 끝냈습니다.',
      '지금 속도가 이어지면 기다리는 사진을 모두 검사하는 데 약 2분 걸립니다.',
    ]);
  });

  it('두 수가 같으면 줄지 않는다고만 한다. 0장도 잰 값이다', () => {
    for (const n of [0, 7])
      expect(paceSentences({ waiting: 42, receivedPerMinute: n, finishedPerMinute: n })).toEqual([
        M.pace(n, n),
        M.steady,
      ]);
  });

  it('한쪽 속도라도 모르면 속도에 대해 아무 말도 하지 않는다', () => {
    for (const [receivedPerMinute, finishedPerMinute] of [
      [null, 20],
      [20, null],
      [null, null],
      [undefined, 20],
    ]) {
      const said = behindSentences(progress({ receivedPerMinute, finishedPerMinute }), now)!;
      expect(said).toHaveLength(3);
      expect(said.join(' ')).not.toMatch(/1분당|속도|늘어/);
    }
  });

  it('가장 오래된 사진의 시각을 모르면 그 문장을 빼고 나머지는 말한다', () => {
    const said = behindText({ waiting: 3, oldestWaitingAt: null, seconds: null });
    expect(said).toEqual([M.waiting(3), M.hold]);
  });

  it('이 컴퓨터의 시계가 서버의 답과 맞지 않으면 시간을 지어내지 않는다', () => {
    expect(waitedSeconds(progress(), Date.parse(at) + 60_000)).toBeNull();
    expect(waitedSeconds(progress({ behind: false }), Date.parse(at) + 60_000)).toBe(60);
    expect(elapsed(at, Date.parse(at) - 1000)).toBeNull();
    expect(elapsed(null, now)).toBeNull();
    const said = behindSentences(progress(), Date.parse(at) + 60_000)!;
    expect(said[1]).toMatch(/아직 판정을 받지 못했습니다\.$/);
  });

  it('어느 문장도 기다리는 사진이나 잃은 사진이 합격했다고 읽히지 않는다', () => {
    const all = [
      ...behindSentences(progress(), now)!,
      ...behindSentences(progress({ receivedPerMinute: 1 }), now)!,
      M.summary(3),
      M.behindTitle,
    ].join(' ');
    expect(all).not.toMatch(/합격|정상|양품|이상 없/);
    expect(M.lost(3)).toContain('검사하지 못했습니다. 합격으로 세지 않습니다.');
  });
});

describe('알지 못하는 값', () => {
  it('재지 않은 속도와 세지 않은 장수를 0으로 적지 않는다', () => {
    expect(M.paceValue(null, 4)).toBe('들어옴 측정 전 · 끝냄 4장');
    expect(M.paceValue(0, null)).toBe('들어옴 0장 · 끝냄 측정 전');
    expect(M.seenUnknown).not.toMatch(/0장/);
  });

  it('오늘: 한 건이면 그 이름만, 여럿이면 수와 가장 오래 기다린 것을 말하고 없는 이름은 지어내지 않는다', () => {
    expect(M.homeWhich(1, '교대')).toBe('실시간 검사 ‘교대’에서 지연되고 있습니다.');
    expect(M.homeWhich(1, null)).toBe('');
    expect(M.homeWhich(3, '교대')).toBe(
      '지연 중인 실시간 검사가 3건입니다. 가장 오래 기다린 검사는 ‘교대’입니다.',
    );
    expect(M.homeWhich(2, null)).toBe(
      '지연 중인 실시간 검사가 2건입니다. 아래는 그중 가장 오래 기다린 검사의 내용입니다.',
    );
  });
});

describe('지연으로 알리는 기준', () => {
  it('분으로 받아 초로 보내고, 서버가 받는 범위 밖은 보내지 않는다', () => {
    expect(limitSeconds('10')).toBe(600);
    expect(limitSeconds(' 1.5 ')).toBe(90);
    expect(limitSeconds('1,440')).toBe(86_400);
    for (const bad of ['', '0.5', '0', '-3', '1441', '열', '1e3'])
      expect(limitSeconds(bad)).toBeNull();
  });

  it('정한 값 그대로 적는다', () => {
    expect([60, 90, 600, 3_660, 86_400].map(limitText)).toEqual([
      '1분',
      '1분 30초',
      '10분',
      '1시간 1분',
      '24시간',
    ]);
  });

  it('그사이 바뀌었으면 다시 읽은 지금 값을 말하고, 읽는 동안에는 값을 말하지 않는다', () => {
    expect(M.limitChanged(1_200)).toContain('현재 기준은 20분입니다.');
    expect(M.limitChanged(null)).not.toMatch(/\d/);
  });
});
