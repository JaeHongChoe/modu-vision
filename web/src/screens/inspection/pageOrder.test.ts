import { describe, expect, it } from 'vitest';
import { keepOrder } from './pageOrder';

const rows = (...ids: number[]) => ids.map((id) => ({ id }));

describe('쪽으로 나눈 목록의 순서', () => {
  it('이미 놓인 행은 자리를 지키고, 새로 읽은 행은 뒤에 붙는다', () => {
    // 다음 쪽을 읽자 재검 대기 7, 8이 정렬상 앞으로 왔다
    const next = keepOrder([1, 2, 3, 4], rows(7, 8, 1, 2, 3, 4, 9));
    expect(next.map((r) => r.id)).toEqual([1, 2, 3, 4, 7, 8, 9]);
  });
  it('사라진 행은 빼고 같은 행을 두 번 넣지 않는다', () => {
    expect(keepOrder([1, 2, 3], rows(3, 1, 5)).map((r) => r.id)).toEqual([1, 3, 5]);
  });
  it('처음에는 주어진 순서 그대로다', () => {
    expect(keepOrder([], rows(5, 2, 9)).map((r) => r.id)).toEqual([5, 2, 9]);
  });
  it('갱신된 행(확정)은 새 값으로 바꾸되 자리는 그대로다', () => {
    const next = keepOrder(
      [1, 2],
      [
        { id: 2, v: 'new' },
        { id: 1, v: 'x' },
      ],
    );
    expect(next).toEqual([
      { id: 1, v: 'x' },
      { id: 2, v: 'new' },
    ]);
  });
});
