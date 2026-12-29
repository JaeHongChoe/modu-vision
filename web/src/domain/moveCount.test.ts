import { expect, it } from 'vitest';
import { MoveCount } from './moveCount';

const at = (x: number, y = 0, scale = 1) => ({ x, y, scale });

it('자리나 배율이 달라지면 새 번호가 되고, 끝에 닿아 그대로면 같은 번호다', () => {
  const count = new MoveCount();
  const seen = new Set([count.value]);
  for (const [from, to] of [
    [at(0), at(1)],
    [at(1), at(1, 1)],
    [at(1, 1), at(1, 1, 2)],
    // 제자리로 돌아와도 움직인 것이다
    [at(1, 1, 2), at(0)],
  ] as const) {
    count.acted(from, to);
    expect(seen).not.toContain(count.value);
    seen.add(count.value);
  }
  const { value } = count;
  count.acted(at(3), at(3));
  expect(count.value).toBe(value);
});

it('새로 열린 사진 보기의 번호는 앞의 어느 보기에도 없던 번호다', () => {
  const [first, other] = [new MoveCount(), new MoveCount()];
  const seen = [first.value, other.value];
  first.acted(at(0), at(1));
  seen.push(first.value);
  other.acted(at(0), at(1));
  seen.push(other.value, new MoveCount().value);
  expect(new Set(seen).size).toBe(seen.length);
});
