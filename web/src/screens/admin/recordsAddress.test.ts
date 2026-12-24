import { describe, expect, it } from 'vitest';
import { searchFrom, withConditions } from './recordsAddress';

const conditions = { from: '', to: '', newestFirst: true, search: null };

describe('결정 기록의 주소', () => {
  it('고른 판정과 기간을 주소에 적고 같은 조건으로 다시 읽습니다', () => {
    const address = withConditions(new URLSearchParams('project=p1&q=old'), {
      ...conditions,
      from: ' 2026-12-01 ',
      to: '2026-12-24',
      search: { verdict: '불합격', q: 'A-1', field: 'part' },
    });
    expect(Object.fromEntries(address)).toEqual({
      project: 'p1',
      q: 'A-1',
      field: 'part',
      verdict: '불합격',
      from: '2026-12-01',
      to: '2026-12-24',
    });
    expect(searchFrom(address)).toEqual({ q: 'A-1', field: 'part', verdict: '불합격' });
  });

  it('조건을 해제하면 주소에서도 지우고, 바뀐 것이 없으면 주소가 같습니다', () => {
    const trends = 'type=&held=1&change=c1&verdict=재검&newest=1';
    const from = new URLSearchParams(trends);
    expect(withConditions(from, { ...conditions, search: searchFrom(from) }).toString()).toBe(
      from.toString(),
    );
    expect(withConditions(from, conditions).toString()).toBe('newest=1');
    expect(
      withConditions(new URLSearchParams(), { ...conditions, newestFirst: false }).toString(),
    ).toBe('newest=0');
    expect(searchFrom(new URLSearchParams('verdict=모름&field=name'))).toBeNull();
  });
});
