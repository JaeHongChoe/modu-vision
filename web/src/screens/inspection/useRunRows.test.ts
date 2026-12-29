import { describe, expect, it } from 'vitest';
import { listTotal } from './useRunRows';

const q = (total: number | null | undefined, more: boolean) => ({
  data: { pages: [{ total }] },
  hasNextPage: more,
});
const off = { data: undefined, hasNextPage: false };

describe('검사 결과 목록 전체의 장수', () => {
  it('모두 읽었으면 읽은 장수다', () => {
    expect(listTotal(36, [q(30, false), q(6, false), off], false, true)).toBe(36);
  });
  it('남은 쪽이 있으면 판정마다 서버가 준 장수를 더한다', () => {
    expect(listTotal(158, [q(292, true), q(158, false), off], false, false)).toBe(450);
  });
  it('재검토가 필요한 사진이 양쪽에 겹칠 수 있으면 모른다', () => {
    expect(listTotal(158, [q(292, true), q(158, false)], false, true)).toBeNull();
    // 한 판정만 읽으면 겹치지 않는다
    expect(listTotal(100, [q(292, true), off], false, true)).toBe(292);
  });
  it('전체 목록(종류 분류)을 받으면 그 장수가 전체다', () => {
    expect(listTotal(100, [q(40, false), q(500, true)], true, false)).toBe(500);
  });
  it('첫 쪽에 장수가 없으면(예전 서버) 모른다', () => {
    expect(listTotal(100, [q(undefined, true)], false, false)).toBeNull();
  });
});
