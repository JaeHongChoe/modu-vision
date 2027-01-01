import { describe, expect, it } from 'vitest';
import { frameSentences, place, shownAt, WithdrawalBook, type Copies } from './withdrawal';

const COPY = { passCopyWarning: '사본' };
const NOTICE = { correctionWarning: '통보' };
const photo = place.photo('p', 'r', 3);
const run = place.run('p', 'r');
/** 모두 실은 답: 합격 폴더에 남은 사본의 사진과, 사람이 볼 다른 종류의 사본의 사진 */
const whole = (inPass: string[], others: string[] = []): Copies => ({
  lists: null,
  count: inPass.length,
  clear: true,
  passSettled: true,
  warned: inPass.length + others.length,
  warns: [...inPass, ...others],
  warnsSettled: true,
});
/** 합격 폴더의 사본이 다음 쪽에도 있는 답 */
const partial = (count: number, inPass: string[] = []): Copies => ({
  ...whole(inPass),
  count,
  warned: count,
  passSettled: false,
  warnsSettled: false,
});

function book() {
  const kept = new WithdrawalBook();
  return {
    kept,
    said: (scope: string) => shownAt(kept.snapshot(), scope).sentences,
    read: (scope: string, answer: object, known?: boolean) =>
      kept.read(
        kept.begin(),
        [[scope, answer]],
        known,
        [],
        'passCopyWarning' in answer ? null : whole([]),
      ),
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
    kept.read(kept.begin(), [['p', COPY]], true, [], whole([photo]));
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
    kept.read(early, [['p', { ...COPY, ...NOTICE }]], true, list, whole([stays]));
    expect(said(gone)).toEqual(['사본', '통보']);
    // 앞의 답이 다시 확인한 경고가 아니므로 그 뒤에 보낸 읽기가 거둔다.
    kept.read(kept.begin(), [['p', { ...COPY, ...NOTICE }]], true, list, whole([stays]));
    expect(said(gone)).toEqual(['통보']);
    expect(said(place.run('p', 'gone'))).toEqual(['통보']);
    expect(said(stays)).toEqual(['사본', '통보']);
    expect(said(run)).toEqual(['사본', '통보']);
    // 쓰기가 남긴 경고도 그 뒤에 보낸 답의 목록에 없으면 사본이 남은 사진이 아니다.
    expect(said(photo)).toEqual(['통보']);
  });

  it('방금 취소한 사진의 표시는 그 뒤의 빠짐없는 목록에 없을 때만 거두고, 프로젝트의 경고는 남는다', () => {
    const other = place.photo('p', 'other', 1);
    const elsewhere = [[other, COPY]] as const;
    const after = (known: boolean, listed: Copies) => {
      const { kept, said } = book();
      const early = kept.begin();
      kept.acted(photo, COPY);
      kept.read(early, [['p', COPY]], true, elsewhere, whole([other]));
      expect(said(photo)).toEqual(['사본']);
      kept.read(kept.begin(), [['p', COPY]], known, elsewhere, listed);
      expect(said('p')).toEqual(['사본']);
      return said(photo).length > 0;
    };
    expect(after(true, whole([other]))).toBe(false);
    expect(after(true, whole([other, photo]))).toBe(true);
    // 다음 쪽이 있는 답과 알 수 없다고 한 답은 빠짐없다고 해도 거두지 않는다.
    expect(after(true, partial(2, [other]))).toBe(true);
    expect(after(false, whole([other]))).toBe(true);
  });

  it('프로젝트의 경고가 없는 답이라도 목록에 그 사진이 있거나 목록이 끝나지 않았으면 쓰기의 사본 표시는 남는다', () => {
    const { kept, said } = book();
    kept.acted(photo, { ...COPY, ...NOTICE });
    kept.read(kept.begin(), [['p', {}]], true, [], whole([], [photo]));
    expect(said(photo)).toEqual(['사본']);
    kept.read(kept.begin(), [['p', {}]], true, [], {
      ...whole([]),
      warnsSettled: false,
      warned: 1,
    });
    expect(said(photo)).toEqual(['사본']);
    kept.read(kept.begin(), [['p', {}]], true, [], whole([]));
    expect(said(photo)).toEqual([]);
    // 사진 목록에서 읽은 표시도 같다. 합격 폴더의 수에 들지 않아도 서버가 경고를 띄운다고 한 사본이 붙든다.
    kept.read(kept.begin(), [[photo, COPY]]);
    kept.read(kept.begin(), [['p', {}]], true, [], whole([], [photo]));
    expect(said(photo)).toEqual(['사본']);
    kept.read(kept.begin(), [['p', {}]], true, [], whole([]));
    expect(said(photo)).toEqual([]);
  });

  it('검사 전체를 취소한 표시는 목록에 그 검사의 사진이 있으면 남고, 없으면 거둔다', () => {
    const { kept, said, read } = book();
    kept.acted(run, COPY);
    kept.read(kept.begin(), [['p', COPY]], true, [[photo, COPY]], whole([photo]));
    expect(said(run)).toEqual(['사본']);
    kept.acted(place.line('p', 'd'), COPY);
    kept.read(kept.begin(), [['p', COPY]], true, [], whole([place.photo('p', 'other', 1)]));
    expect(said(run)).toEqual([]);
    // 라인 사진은 목록과 맞출 수 없어 경고가 없는 답만 거둔다.
    expect(said(place.lines('p'))).toEqual(['사본']);
    read('p', {});
    expect(said(place.lines('p'))).toEqual([]);
  });

  it('쓰기의 답만 있는 범위인지와 그 종류를 말한다', () => {
    const { kept, read } = book();
    const only = () => shownAt(kept.snapshot(), run).onlyActs;
    kept.acted(photo, NOTICE);
    expect(only()).toEqual(['correctionWarning']);
    read(photo, COPY);
    expect(only()).toBeNull();
  });

  it('범위를 읽은 답의 문장이 그 안을 대표하고, 그 뒤의 쓰기가 다른 말을 하면 다음 답까지 함께 적는다', () => {
    const { kept, said, read } = book();
    const text = (passCopyWarning: string) => ({ passCopyWarning });
    // 사진의 문장이 두 답 사이에 바뀌면 나중 것만 남는다.
    read(photo, text('옮기는 중'));
    read(photo, text('꺼내야 함'));
    expect(said(photo)).toEqual(['꺼내야 함']);
    // 프로젝트를 읽은 답이 아직 없으면 안에 있는 서로 다른 문장을 모두 적는다.
    read(place.photo('p', 'r', 4), text('옮기는 중'));
    expect(said('p')).toEqual(['꺼내야 함', '옮기는 중']);
    read('p', text('꺼내야 함'));
    expect(said('p')).toEqual(['꺼내야 함']);
    // 뒤에 읽은 사진의 문장은 프로젝트의 문장에 더하지 않는다.
    read(place.photo('p', 'r', 4), text('없었음'));
    expect(said('p')).toEqual(['꺼내야 함']);
    // 쓰기의 문장은 다음 답이 오기 전까지 함께 보인다.
    kept.acted(photo, text('없었음'));
    expect([said(photo), said('p')]).toEqual([
      ['꺼내야 함', '없었음'],
      ['꺼내야 함', '없었음'],
    ]);
    // 쓰기보다 먼저 물은 답은 쓰기의 문장을 바꾸지 않는다.
    const early = kept.begin();
    kept.acted(photo, text('없었음'));
    kept.read(early, [[photo, text('꺼내야 함')]]);
    expect(kept.snapshot().find((one) => one.from === 'act')!.text).toBe('없었음');
    read(photo, text('꺼내야 함'));
    expect(said(photo)).toEqual(['꺼내야 함']);
    // 프로젝트의 답이 말한 문장은 그 사진의 답이 말한 문장을 바꾸지 않는다.
    kept.read(
      kept.begin(),
      [['p', text('프로젝트의 말')]],
      true,
      [[photo, text('프로젝트의 말')]],
      whole([photo]),
    );
    expect([said(photo), said('p')]).toEqual([['꺼내야 함'], ['프로젝트의 말']]);
  });

  it('같은 경고를 다시 읽으면 화면을 다시 그리지 않는다', () => {
    const { kept, read } = book();
    read(run, COPY);
    const before = kept.snapshot();
    read(run, COPY);
    expect(kept.snapshot()).toBe(before);
  });

  it('수와 목록이 맞지 않는 답은 쓰기의 것이든 읽은 것이든 사본과 통보의 표시를 모두 거두지 않는다', () => {
    const { kept, said } = book();
    const other = place.photo('p', 'r', 4);
    kept.acted(photo, { ...COPY, ...NOTICE });
    kept.read(kept.begin(), [[other, { ...COPY, ...NOTICE }]]);
    kept.read(kept.begin(), [['p', {}]], true, [], { ...whole([]), clear: false });
    expect([said(photo), said(other)]).toEqual([
      ['사본', '통보'],
      ['사본', '통보'],
    ]);
    kept.read(kept.begin(), [['p', {}]], true, [], whole([]));
    expect(said('p')).toEqual([]);
  });

  it('사본의 수는 그 답을 물은 뒤에 생긴 경고가 있으면 모르고, 그 경고 뒤에 물은 답이 다시 말한다', () => {
    const { kept } = book();
    const other = place.photo('p', 'other', 1);
    const status = (began: number, count: number, named: string[]) =>
      kept.read(
        began,
        [['p', COPY]],
        true,
        named.map((at) => [at, COPY] as const),
        {
          ...partial(count),
          warns: named,
          passSettled: count === named.length,
          warnsSettled: count === named.length,
        },
      );
    kept.read(kept.begin(), [[run, COPY]]);
    // 아직 센 답이 없다.
    expect([kept.copies('p'), kept.uncounted('p')]).toEqual([0, 0]);
    status(kept.begin(), 1, [other]);
    expect(kept.copies('p')).toBe(1);
    // 그 답이 번호로 말한 사진과 검사는 이미 세었다.
    kept.read(kept.begin(), [[place.run('p', 'other'), COPY]]);
    expect(kept.copies('p')).toBe(1);
    const early = kept.begin();
    const before = kept.snapshot();
    kept.read(kept.begin(), [[photo, COPY]]);
    expect(kept.copies('p')).toBeNull();
    expect(kept.snapshot()).not.toBe(before);
    expect(kept.copies('p2')).toBe(0);
    status(early, 1, [other]);
    expect(kept.copies('p')).toBeNull();
    status(kept.begin(), 2, [other, photo]);
    expect(kept.copies('p')).toBe(2);
    // 이미 센 사진이라도 다시 취소하면 새 일이다.
    kept.acted(photo, COPY);
    expect(kept.copies('p')).toBeNull();
    status(kept.begin(), 3, [other, photo]);
    kept.acted(photo, COPY);
    expect(kept.copies('p')).toBeNull();
    status(kept.begin(), 3, [other, photo]);
    // 통보의 경고는 사본의 수를 바꾸지 않는다.
    kept.acted(photo, NOTICE);
    expect(kept.copies('p')).toBe(3);
  });

  it('사본의 수만 달라져도 화면을 다시 그린다', () => {
    const { kept } = book();
    const status = (count: number) =>
      kept.read(kept.begin(), [['p', COPY]], true, [], partial(count));
    status(1);
    const before = kept.snapshot();
    status(1);
    expect(kept.snapshot()).toBe(before);
    status(2);
    expect(kept.snapshot()).not.toBe(before);
  });
});

it('WP16 틀에는 쓰기 원문을 먼저 두고, 이전 안내는 쓰기 뒤에 물은 온전한 답만 대신한다', () => {
  const book = new WithdrawalBook();
  const old = { passCopyWarning: '이전 안내' };
  const photo = place.photo('p', 'r', 1);
  book.read(book.begin(), [['p', old]]);
  const early = book.begin();
  book.acted(photo, { passCopyWarning: '쓰기 안내' });
  book.read(early, [['p', old]]);
  book.read(book.begin(), [[photo, { passCopyWarning: '사진 안내' }]]);
  expect(frameSentences(book.snapshot(), 'p')).toEqual([
    { text: '쓰기 안내', earlier: false },
    { text: '이전 안내', earlier: true },
  ]);
  book.read(book.begin(), [['p', old]], false);
  book.read(book.begin(), [['p', old]], true, [], { ...whole([photo]), clear: false });
  // WP23 나중에 물은 답도 같은 말을 했다. 쓰기는 남아도 그 말은 이전 안내가 아니다.
  expect(frameSentences(book.snapshot(), 'p')).toEqual([
    { text: '쓰기 안내', earlier: false },
    { text: '이전 안내', earlier: false },
  ]);
  book.read(book.begin(), [['p', old]], true, [], whole([photo]));
  expect(frameSentences(book.snapshot(), 'p')).toEqual([{ text: '이전 안내', earlier: false }]);
});

describe('WP22 한 검사에서 마지막에 물은 답', () => {
  const run = place.run('p', 'r');
  const old = { passCopyWarning: '먼저 물은 답' };
  const fresh = { passCopyWarning: '나중에 물은 답' };
  it('늦은 답이 다른 문장과 시각을 덮지 않고 이후 조회의 해제도 막지 않는다', () => {
    const book = new WithdrawalBook();
    const first = book.begin();
    book.read(book.begin(), [[run, fresh]]);
    const before = book.snapshot();
    const end = book.begin();
    book.read(first, [[run, old]]);
    expect(book.snapshot()).toBe(before);
    book.read(end, [['p', {}]]);
    expect(book.snapshot()).toEqual([]);
  });
  it('먼저 물은 빈 답이 표시를 거두거나 지난 경고가 끝난 표시를 되살리지 않는다', () => {
    const book = new WithdrawalBook();
    const early = book.begin();
    const again = book.begin();
    book.read(book.begin(), [[run, fresh]]);
    book.read(early, [[run, {}]]);
    expect(shownAt(book.snapshot(), run).sentences).toEqual([fresh.passCopyWarning]);
    book.read(book.begin(), [[run, {}]]);
    book.read(again, [[run, old]]);
    expect(book.snapshot()).toEqual([]);
  });
  it('두 조회 사이 쓰기와 새 조회의 말은 늦은 답으로 바뀌지 않는다', () => {
    const book = new WithdrawalBook();
    const early = book.begin();
    book.acted(run, { passCopyWarning: '쓰기' });
    book.read(book.begin(), [[run, fresh]]);
    book.read(early, [[run, old]]);
    expect(frameSentences(book.snapshot(), 'p')).toEqual([
      { text: '쓰기', earlier: false },
      { text: fresh.passCopyWarning, earlier: false },
    ]);
    book.read(book.begin(), [['p', {}]]);
    expect(book.snapshot()).toEqual([]);
  });
});

it('WP22 현황이 따로 지목한 사진은 빈 사진 답이 앞서 도착해도 표시하고 사진의 새 문장은 덮지 않는다', () => {
  for (const text of ['', '사진의 새 안내']) {
    const kept = new WithdrawalBook();
    const early = kept.begin();
    kept.read(kept.begin(), [[photo, { passCopyWarning: text }]]);
    const end = kept.begin();
    kept.read(early, [['p', COPY]], true, [[photo, COPY]], whole([photo]));
    expect(shownAt(kept.snapshot(), photo).sentences).toEqual([text || '사본']);
    kept.read(end, [['p', {}]], true, [], whole([]));
    expect(shownAt(kept.snapshot(), photo).sentences).toEqual(text ? [] : ['사본']);
  }
});
