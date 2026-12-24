import { expect, it } from 'vitest';
import { follow, type Place, type Watch } from './useSeenPass';

/** 처음 누른 자리에서 차례로 살핀다. 움직인 것으로 보았으면 null */
const after = (start: Place, ...looks: (Place | null)[]) =>
  looks.reduce<Watch | null>((watch, now) => watch && follow(watch, now), { start });
const at = (frame: string, place: string): Place => ({ frame, at: place });
const pressed = at('680x298', 'a');

it('칸이 그대로면 자리가 한 번만 달라져도 사람이 움직인 것이다', () => {
  expect(after(pressed, pressed, pressed)).toEqual({ start: pressed });
  expect(after(pressed, pressed, at('680x298', 'b'))).toBeNull();
});

it('칸이 달라진 뒤 사진이 늦게 다시 놓여도 움직인 것이 아니다', () => {
  const [old, placed] = [at('680x265', 'a'), at('680x265', 'b')];
  expect(after(pressed, old, placed, placed)).toEqual({ start: placed });
  expect(after(pressed, placed, placed)).toEqual({ start: placed });
  // 칸이 이어서 달라지거나 처음으로 돌아와도 같다
  const [back, settled] = [at('680x298', 'b'), at('680x298', 'c')];
  expect(after(pressed, old, back, settled, settled)).toEqual({ start: settled });
});

it('새 자리를 정한 뒤와, 정하기 전에 끌고 있는 동안의 움직임은 놓치지 않는다', () => {
  const frame = '680x265';
  expect(after(pressed, at(frame, 'b'), at(frame, 'b'), at(frame, 'c'))).toBeNull();
  expect(after(pressed, at(frame, 'b'), at(frame, 'c'), at(frame, 'd'))).toBeNull();
});

it('사진이 없는 동안에는 견줄 자리를 바꾸지 않는다', () => {
  expect(after(pressed, null, at('680x298', 'b'))).toBeNull();
});
