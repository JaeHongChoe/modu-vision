import { describe, expect, it } from 'vitest';
import { passReasons } from './passReasons';

const whole = { partNeverSeenAtThisScale: false, originalNotSeen: null };

describe('합격을 한 번 더 누르게 하는 사유', () => {
  it('맞춤이거나 모든 부분을 보았고 원본도 받았으면 묻지 않는다', () => {
    expect(passReasons({ view: whole, judgement: false })).toEqual([]);
  });
  it('확대한 채 보지 않은 부분이 있으면 묻는다', () => {
    const view = { ...whole, partNeverSeenAtThisScale: true };
    expect(passReasons({ view, judgement: false })).toEqual(['part']);
  });
  it.each(['loading', 'not-loaded', 'size-unknown', 'preview-only'] as const)(
    '원본을 보지 못했으면(%s) 묻는다',
    (originalNotSeen) => {
      expect(passReasons({ view: { ...whole, originalNotSeen }, judgement: false })).toEqual([
        'original',
      ]);
    },
  );
  it('사유가 여럿이면 한 번에 모두 말한다', () => {
    const view = { partNeverSeenAtThisScale: true, originalNotSeen: 'not-loaded' as const };
    expect(passReasons({ view, judgement: true })).toEqual(['part', 'original', 'judgement']);
  });
  it('사진 보기가 없는 화면은 판정의 사유만 본다', () => {
    expect(passReasons({ view: undefined, judgement: false })).toEqual([]);
    expect(passReasons({ view: undefined, judgement: true })).toEqual(['judgement']);
  });
  it('있어야 할 값을 읽지 못하면 조용히 지나치지 않는다', () => {
    expect(passReasons({ view: null, judgement: false })).toEqual(['original']);
  });
});

it('색 표시를 요청한 순간부터 확인하고 나머지 사유를 함께 알린다', () => {
  expect(passReasons({ view: whole, judgement: false, cover: true })).toEqual(['cover']);
  expect(
    passReasons({ view: { ...whole, originalNotSeen: 'loading' }, judgement: true, cover: true }),
  ).toEqual(['cover', 'original', 'judgement']);
});
