import { describe, expect, it } from 'vitest';
import { thumbMoveIndex } from './thumbKeys';

describe('사진 보드 방향키', () => {
  it('오른쪽·왼쪽은 같은 줄의 다음·이전 섬네일로 간다', () => {
    expect(thumbMoveIndex(0, 6, 3, 'right')).toBe(1);
    expect(thumbMoveIndex(1, 6, 3, 'left')).toBe(0);
    expect(thumbMoveIndex(2, 6, 3, 'right')).toBe(null);
    expect(thumbMoveIndex(3, 6, 3, 'left')).toBe(null);
  });

  it('위·아래는 한 줄만큼 옮기고 칸 밖에서는 멈춘다', () => {
    expect(thumbMoveIndex(1, 6, 3, 'down')).toBe(4);
    expect(thumbMoveIndex(4, 6, 3, 'up')).toBe(1);
    expect(thumbMoveIndex(0, 6, 3, 'up')).toBe(null);
    expect(thumbMoveIndex(5, 6, 3, 'down')).toBe(null);
  });

  it('한 줄이면 위·아래는 움직이지 않는다', () => {
    expect(thumbMoveIndex(1, 4, 1, 'down')).toBe(2);
    expect(thumbMoveIndex(0, 4, 1, 'left')).toBe(null);
    expect(thumbMoveIndex(0, 4, 1, 'right')).toBe(1);
  });
});
