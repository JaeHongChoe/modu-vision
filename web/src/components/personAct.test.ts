import { describe, expect, it } from 'vitest';
import { ActTracker, DOUBLE_CLICK_MS } from './personAct';
import { QUESTION_READ_MS, answers } from './useReducedPhoto';

/** 단추를 한 번 누르고 뗀다. clicks는 브라우저가 세는 이어 누른 횟수 */
function click(t: ActTracker, at: number, clicks = 1, place?: { x: number; y: number }) {
  t.pointerDown(clicks, at, place);
  t.up('pointer');
  t.click(clicks, at);
  return t.current;
}

describe('사람의 동작 하나', () => {
  it('누르고 있는 키의 되풀이는 처음 누른 동작이고, 뗀 뒤에 누르면 새 동작이다', () => {
    const t = new ActTracker();
    t.keyDown('Enter', false, 0);
    const first = t.current;
    for (let at = 500; at < 3000; at += 30) {
      t.keyDown('Enter', true, at);
      t.click(0, at);
      expect(t.current).toBe(first);
    }
    expect(first.released).toBe(false);
    t.up('Enter');
    expect(first.released).toBe(true);
    t.keyDown('Enter', false, 3100);
    expect(t.current).not.toBe(first);
  });

  it('두 번 클릭의 둘째 클릭은 같은 동작이다', () => {
    const t = new ActTracker();
    const first = click(t, 0);
    expect(click(t, 700, 2)).toBe(first);
    expect(click(t, 1400, 3)).toBe(first);
    expect(click(t, 1400 + DOUBLE_CLICK_MS)).not.toBe(first);
  });

  it('브라우저가 횟수를 세지 않아도 곧바로 이은 누름은 같은 동작이다 (터치)', () => {
    const t = new ActTracker();
    const first = click(t, 0);
    expect(click(t, DOUBLE_CLICK_MS - 1)).toBe(first);
  });

  it('곧바로 눌러도 다른 자리면 다른 동작이다 (작은 사진을 고르고 단추를 누르는 빠른 사람)', () => {
    const t = new ActTracker();
    const [strip, button] = [
      { x: 90, y: 400 },
      { x: 1200, y: 400 },
    ];
    const acts = [strip, button, strip, button].map((p, i) => click(t, i * 200, 1, p));
    expect(new Set(acts).size).toBe(4);
    // 손가락이 조금 흔들린 것은 같은 자리다.
    expect(click(t, 700, 1, { x: 1210, y: 405 })).toBe(acts[3]);
  });

  it('클릭과 클릭 사이에 키를 눌렀으면 셋 모두 다른 동작이다', () => {
    const t = new ActTracker();
    const first = click(t, 0);
    t.keyDown('KeyN', false, 100);
    const key = t.current;
    t.up('KeyN');
    const last = click(t, 200);
    expect(new Set([first, key, last]).size).toBe(3);
  });

  it('누름 없이 온 click(화면 읽기 프로그램)은 저마다 새 동작이다', () => {
    const t = new ActTracker();
    t.click(0, 0);
    const first = t.current;
    t.click(0, 2000);
    expect(t.current).not.toBe(first);
    expect(t.current.released).toBe(true);
  });

  it('창을 떠나면 뗀 것으로 본다', () => {
    const t = new ActTracker();
    t.keyDown('KeyN', false, 0);
    t.releaseAll();
    expect(t.current.released).toBe(true);
  });
});

describe('줄여 본 사진의 물음에 대한 답', () => {
  const by = { at: 0, released: true };
  const later = { at: 10 + QUESTION_READ_MS, released: false };
  it('물음이 나온 뒤 읽을 시간이 지나 따로 누른 것만 답이다', () => {
    expect(answers(later, { by, shownAt: 10 })).toBe(true);
    expect(answers({ ...later, at: later.at - 1 }, { by, shownAt: 10 })).toBe(false);
  });
  it('물은 동작 자체, 물은 키를 떼기 전의 누름, 물음이 나오기 전의 누름은 답이 아니다', () => {
    expect(answers(by, { by, shownAt: -QUESTION_READ_MS })).toBe(false);
    expect(answers(later, { by: { at: 0, released: false }, shownAt: 10 })).toBe(false);
    expect(answers(later, { by, shownAt: null })).toBe(false);
  });
});
