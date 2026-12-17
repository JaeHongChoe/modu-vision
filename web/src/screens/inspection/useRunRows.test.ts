import { describe, expect, it } from 'vitest';
import { listTotal, reviewPosition } from './useRunRows';

describe('목록에 없는 사진을 먼저 연 경우', () => {
  it('바로 연 사진을 순서에 넣지 않고 그다음부터 실제 목록 위치를 센다', () => {
    expect(reviewPosition(0, 201, true, 523, true)).toBeNull();
    expect(reviewPosition(1, 201, true, 523, true)).toBe('1 / 523');
    expect(reviewPosition(200, 201, true, null, true)).toBe('200 / 200+');
    expect(reviewPosition(5, 6, false, 5, true)).toBe('5 / 5');
  });
  it('원래 순서에 있는 사진은 목록 위치를 그대로 쓴다', () => {
    expect(reviewPosition(0, 201, true, 523, false)).toBe('1 / 523');
    expect(reviewPosition(1, 201, true, 523, false)).toBe('2 / 523');
    expect(reviewPosition(57, 525, false, null, false)).toBe('58 / 525');
    expect(reviewPosition(3, 4, false, 3, false)).toBe('4 / 4');
  });
});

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
