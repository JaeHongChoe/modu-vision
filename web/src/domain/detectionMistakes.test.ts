import { describe, expect, it } from 'vitest';
import { filterMistakes, mistakeClasses, pageOf } from './detectionMistakes';

const items = [
  { id: 'a', missed: 0, false: 2, classes: ['scratch'] },
  { id: 'b', missed: 1, false: 0, classes: ['open'] },
  { id: 'c', missed: 2, false: 1, classes: ['open', 'short'] },
  { id: 'd', missed: 0, false: 1 },
];

describe('검출 오판정 사진 거르기와 쪽 나눔', () => {
  it('놓친 불량이 있는 사진을 앞에 둔다 (같은 묶음 안의 순서는 그대로)', () => {
    expect(filterMistakes(items, 'all', null).map((m) => m.id)).toEqual(['b', 'c', 'a', 'd']);
  });

  it('오류 종류로 거른다', () => {
    expect(filterMistakes(items, 'missed', null).map((m) => m.id)).toEqual(['b', 'c']);
    expect(filterMistakes(items, 'false', null).map((m) => m.id)).toEqual(['a', 'd']);
  });

  it('불량 종류로 거른다 (종류를 모르는 사진은 빠진다)', () => {
    expect(filterMistakes(items, 'all', 'open').map((m) => m.id)).toEqual(['b', 'c']);
    expect(filterMistakes(items, 'false', 'open')).toEqual([]);
    expect(mistakeClasses(items)).toEqual(['open', 'scratch', 'short']);
  });

  it('쪽 나눔은 범위를 벗어나면 마지막 쪽으로 맞춘다', () => {
    expect(pageOf(47, 0, 24)).toEqual({ page: 0, pages: 2, start: 0, end: 24 });
    expect(pageOf(47, 1, 24)).toEqual({ page: 1, pages: 2, start: 24, end: 47 });
    expect(pageOf(47, 9, 24)).toEqual({ page: 1, pages: 2, start: 24, end: 47 });
    expect(pageOf(0, 0, 24)).toEqual({ page: 0, pages: 1, start: 0, end: 0 });
  });
});
