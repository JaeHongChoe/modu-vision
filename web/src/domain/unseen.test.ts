import { expect, it } from 'vitest';
import { conclusion } from './unseen';

const sample = { good: 5, defects: 5, minimum: 5 };
const calls = (missed: number, missedPlaces: number) => ({
  missed,
  missedPlaces,
  rejected: 0,
  review: 0,
  bound: null,
});
const result = (photos: number, places: number) => ({
  counts: { a: calls(1, 2), b: calls(photos, places) },
  differences: [],
});

it('양품이나 불량이 부족하면 놓친 수가 달라도 판단을 보류한다', () => {
  for (const key of ['good', 'defects'])
    expect(conclusion(['a', 'b'], result(2, 4), { ...sample, [key]: 4 })).toContain('5장 이상');
});
it('놓친 사진과 위치가 엇갈리거나 양쪽이 같으면 더 낫다고 하지 않는다', () => {
  expect(conclusion(['a', 'b'], result(2, 1), sample)).toContain('판단할 수 없습니다');
  expect(conclusion(['a', 'b'], result(1, 2), sample)).toContain('같아');
});
it('사진을 똑같이 놓치면 위치 차이를 말하고 두 모델 순서에 무관하다', () => {
  for (const order of [
    ['a', 'b'],
    ['b', 'a'],
  ])
    expect(conclusion(order, result(1, 4), sample)).toMatch(/모델 번호 a.*위치 2곳/);
  expect(conclusion(['a', 'b'], result(0, 1), sample)).toMatch(/모델 번호 b.*사진 1장.*위치 1곳/);
});
