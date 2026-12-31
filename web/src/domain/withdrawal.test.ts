import { describe, expect, it } from 'vitest';
import { place, shownAt, WithdrawalBook } from './withdrawal';

const COPY = { passCopyWarning: '사본' };
const NOTICE = { correctionWarning: '통보' };
const photo = place.photo('p', 'r', 3);
const run = place.run('p', 'r');

function book() {
  const kept = new WithdrawalBook();
  return {
    kept,
    said: (scope: string) => shownAt(kept.snapshot(), scope).sentences,
    read: (scope: string, answer: object, known?: boolean) =>
      kept.read(kept.begin(), [[scope, answer]], known),
  };
}

describe('합격 취소 경고', () => {
  it('쓰기의 답은 그 사진, 검사, 프로젝트에 경고를 남기고 다른 사진과 검사에는 남기지 않는다', () => {
    const { kept, said } = book();
    kept.acted(photo, { ...COPY, ...NOTICE });
    for (const scope of [photo, run, 'p']) expect(said(scope)).toEqual(['사본', '통보']);
    expect(said(place.photo('p', 'r', 31))).toEqual([]);
    expect(said(place.run('p', 'r2'))).toEqual([]);
    expect(said('p2')).toEqual([]);
  });

  it('경고가 없는 다음 쓰기는 아무것도 거두지 않는다', () => {
    const { kept, said } = book();
    kept.acted(photo, COPY);
    for (const empty of [{}, null, undefined, { passCopyWarning: null }]) kept.acted(photo, empty);
    expect(said(photo)).toEqual(['사본']);
  });

  it('쓰기가 남긴 경고는 검사가 아니라 프로젝트를 읽은 답이 거둔다: 다른 검사의 사본일 수 있다', () => {
    const { kept, said, read } = book();
    kept.acted(photo, COPY);
    read(photo, {});
    read(run, {});
    expect(said(run)).toEqual(['사본']);
    read('p', COPY);
    expect(said(run)).toEqual(['사본']);
    read('p', {});
    expect(said(run)).toEqual([]);
  });

  it('경고가 생기기 전에 시작한 읽기는 늦게 답해도 거두지 않는다', () => {
    const { kept, said, read } = book();
    const early = kept.begin();
    kept.acted(photo, COPY);
    kept.read(early, [['p', {}]]);
    expect(said(photo)).toEqual(['사본']);
    read('p', {});
    expect(said(photo)).toEqual([]);
  });

  it('읽은 경고는 같은 범위나 더 넓은 범위를 읽은 답이 거두고, 한 사진의 답은 검사의 경고를 거두지 않는다', () => {
    const { said, read } = book();
    read(run, NOTICE);
    read(photo, NOTICE);
    read(photo, {});
    expect(said(photo)).toEqual([]);
    expect(said(run)).toEqual(['통보']);
    read(photo, NOTICE);
    read(run, {});
    expect(said(run)).toEqual([]);
  });

  it('두 경고는 따로 끝난다', () => {
    const { kept, said, read } = book();
    kept.acted(photo, { ...COPY, ...NOTICE });
    read('p', NOTICE);
    expect(said(photo)).toEqual(['통보']);
  });

  it('알 수 없다는 답은 거두지 않고, 알 수 없음을 남긴다', () => {
    const { kept, said, read } = book();
    kept.acted(photo, COPY);
    read('p', {}, false);
    expect(said('p')).toEqual(['사본']);
    expect(kept.unknown('p')).toBe(true);
    read('p', {});
    expect(said('p')).toEqual([]);
    expect(kept.unknown('p')).toBe(false);
  });

  it('읽은 경고가 도착하기 전에 보낸 읽기는 거두지 않고, 도착한 뒤에 보낸 읽기만 거둔다', () => {
    const { kept, said, read } = book();
    const rows = kept.begin();
    const early = kept.begin();
    kept.read(rows, [[photo, COPY]]);
    kept.read(early, [[run, {}]]);
    expect(said(photo)).toEqual(['사본']);
    read(run, {});
    expect(said(photo)).toEqual([]);
  });

  it('더 넓은 범위의 답이 다시 확인한 경고도 그 답이 도착하기 전에 보낸 읽기가 거두지 않는다', () => {
    const { kept, said, read } = book();
    read(run, COPY);
    const early = kept.begin();
    read('p', COPY);
    kept.read(early, [[run, {}]]);
    expect(said(run)).toEqual(['사본']);
    read(run, {});
    expect(said(run)).toEqual([]);
    expect(said('p')).toEqual(['사본']);
  });

  it('알 수 없다는 안내도 그 답이 도착하기 전에 보낸 읽기가 거두지 않는다', () => {
    const { kept, read } = book();
    const early = kept.begin();
    read('p', {}, false);
    kept.read(early, [['p', {}]]);
    expect(kept.unknown('p')).toBe(true);
    read('p', {});
    expect(kept.unknown('p')).toBe(false);
  });

  it('답이 번호로 말한 사진에만 표시를 남기고, 말하지 않은 사진과 다른 종류는 거두지 않는다', () => {
    const { kept, said } = book();
    kept.read(kept.begin(), [[photo, NOTICE]]);
    kept.read(kept.begin(), [['p', { ...COPY, ...NOTICE }]], true, [
      [place.photo('p', 'r', 4), COPY],
    ]);
    expect(said(photo)).toEqual(['통보']);
    expect(said(place.photo('p', 'r', 4))).toEqual(['사본']);
  });

  it('빠진 사진이 없는 답은 말하지 않은 사진과 검사에서 읽은 사본 경고만 거둔다', () => {
    const { kept, said } = book();
    const [gone, stays] = [place.photo('p', 'gone', 1), place.photo('p', 'r', 4)];
    const list = [[stays, COPY]] as const;
    const early = kept.begin();
    for (const at of [gone, stays, photo, place.run('p', 'gone'), run])
      kept.read(kept.begin(), [[at, { ...COPY, ...NOTICE }]]);
    kept.acted(photo, COPY);
    kept.read(early, [['p', { ...COPY, ...NOTICE }]], true, list, true);
    expect(said(gone)).toEqual(['사본', '통보']);
    // 앞의 답이 다시 확인한 경고가 아니므로 그 뒤에 보낸 읽기가 거둔다.
    kept.read(kept.begin(), [['p', { ...COPY, ...NOTICE }]], true, list, true);
    expect(said(gone)).toEqual(['통보']);
    expect(said(place.run('p', 'gone'))).toEqual(['통보']);
    expect(said(stays)).toEqual(['사본', '통보']);
    expect(said(run)).toEqual(['사본', '통보']);
    // 쓰기가 남긴 경고는 다른 검사의 사본일 수 있어 목록에 없어도 남는다.
    expect(said(photo)).toEqual(['사본', '통보']);
  });

  it('같은 경고를 다시 읽으면 화면을 다시 그리지 않는다', () => {
    const { kept, read } = book();
    read(run, COPY);
    const before = kept.snapshot();
    read(run, COPY);
    expect(kept.snapshot()).toBe(before);
  });
});
