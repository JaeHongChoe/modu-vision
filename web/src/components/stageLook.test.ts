import { afterEach, describe, expect, it, vi } from 'vitest';
import { PROBE_TURNS, probeGap, type Box } from '../domain/stageView';
import { lookAt, newNet, type Look, type Net } from './stageLook';

/**
 * 찾은 것의 상자에 가려진 곳이 들지 않는 것. 첫 자리는 web/e2e/stage.spec.ts의 "상자 밖으로 흐른 글"에서 잰 것이다:
 * 1366 × 768 창의 보기 창과, 289 × 166 px의 글과, 글을 담은 300 × 4 px의 문단.
 */
const STAGE: Box = { x: 0, y: 0, w: 972, h: 590 };
const WIDE: Box = { x: 0, y: 0, w: 1526, h: 902 };
const TEXT: Box = { x: 405, y: 136, w: 289, h: 166 };
const paragraphOf = (text: Box): Box => ({ x: text.x, y: text.y + 3, w: 300, h: 4 });

const rect = (b: Box) => ({ left: b.x, top: b.y, width: b.w, height: b.h });
const node = (box: Box) => ({
  getBoundingClientRect: () => rect(box),
  contains(other: unknown) {
    return other === this;
  },
  closest: () => null,
  parentElement: null,
  isConnected: true,
});
const inside = (b: Box, x: number, y: number) =>
  x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h;

/** 보기 창 위에 drawn을 그리는 것이 있고, 그것의 상자는 own이다 */
function page(stage: Box) {
  const el = node(stage);
  const state = { drawn: null as Box | null, own: stage, asked: 0 };
  const thing = { ...node(stage), getBoundingClientRect: () => rect(state.own) };
  vi.stubGlobal('window', { visualViewport: null });
  vi.stubGlobal('getComputedStyle', () => ({ position: 'fixed', visibility: 'visible' }));
  vi.stubGlobal('document', {
    visibilityState: 'visible',
    querySelectorAll: () => [],
    elementFromPoint: (x: number, y: number) => {
      state.asked += 1;
      return state.drawn && inside(state.drawn, x, y) ? thing : el;
    },
  });
  const look = (net: Net, shown: Box = stage): Look =>
    lookAt(
      el as unknown as HTMLElement,
      {
        isIntersecting: true,
        intersectionRect: rect(shown),
        boundingClientRect: rect(stage),
      } as unknown as IntersectionObserverEntry,
      [],
      net,
    )!;
  const put = (drawn: Box | null, own: Box = stage) => Object.assign(state, { drawn, own });
  return { look, put, state };
}

/** 드러난 부분에서 가려졌는데 빠지지 않은 넓이 (px²) */
function missed(hidden: Box, shown: Box, covers: readonly Box[]): number {
  const [left, top] = [Math.max(hidden.x, shown.x), Math.max(hidden.y, shown.y)];
  const right = Math.min(hidden.x + hidden.w, shown.x + shown.w);
  const bottom = Math.min(hidden.y + hidden.h, shown.y + shown.h);
  const cuts = (from: number, to: number, at: number[]) =>
    [...new Set([from, to, ...at.filter((v) => v > from && v < to)])].sort((a, b) => a - b);
  const xs = cuts(
    left,
    right,
    covers.flatMap((b) => [b.x, b.x + b.w]),
  );
  const ys = cuts(
    top,
    bottom,
    covers.flatMap((b) => [b.y, b.y + b.h]),
  );
  let area = 0;
  for (let i = 1; i < xs.length; i++)
    for (let j = 1; j < ys.length; j++) {
      const [x, y] = [(xs[i - 1]! + xs[i]!) / 2, (ys[j - 1]! + ys[j]!) / 2];
      if (!covers.some((b) => inside(b, x, y)))
        area += (xs[i]! - xs[i - 1]!) * (ys[j]! - ys[j - 1]!);
    }
  return area;
}

const from = (turn: number): Net => ({ ...newNet(), turn });
/** 점이 모든 자리를 한 바퀴 돈 뒤에 뺀 곳 */
function round(look: () => Look): Box[] {
  let covers: Box[] = [];
  for (let n = 0; n < PROBE_TURNS; n++) covers = look().covers;
  return covers;
}

afterEach(() => vi.unstubAllGlobals());

describe('찾은 것의 상자에 가려진 곳이 들지 않을 때', () => {
  it('어느 자리부터 점을 찍기 시작해도 가려진 곳이 모두 빠진다', () => {
    const { look, put } = page(STAGE);
    put(TEXT, paragraphOf(TEXT));
    const left = Array.from({ length: PROBE_TURNS }, (_, turn) => {
      const net = from(turn);
      return missed(
        TEXT,
        STAGE,
        round(() => look(net)),
      );
    });
    expect(left).toEqual(left.map(() => 0));
  });

  it('덮은 것이 점 사이의 어디에 놓여도 모두 빠진다', () => {
    for (const stage of [STAGE, WIDE]) {
      const { look, put } = page(stage);
      const gap = probeGap(stage);
      let worst = 0;
      for (let i = 0; i < 16; i++)
        for (let j = 0; j < 16; j++) {
          const text = { ...TEXT, x: 300 + (i * gap.w) / 16, y: 136 + (j * gap.h) / 16 };
          put(text, paragraphOf(text));
          const net = from((i + j) % PROBE_TURNS);
          worst = Math.max(
            worst,
            missed(
              text,
              stage,
              round(() => look(net)),
            ),
          );
        }
      expect(worst, `${stage.w}`).toBe(0);
    }
  });

  it('드러난 부분의 끝이 덮은 것을 어디에서 잘라도 모두 빠진다', () => {
    for (const stage of [STAGE, WIDE]) {
      const { look, put } = page(stage);
      const gap = probeGap(stage);
      put(TEXT, paragraphOf(TEXT));
      let worst = 0;
      for (let i = 0; i < 16; i++)
        for (let j = 0; j < 16; j++) {
          // 덮은 것이 점 사이의 거리의 반은 드러난 데서 시작한다. 그보다 조금 보이는 것은 점이 닿지 않을 수 있다.
          const shown = {
            x: 0,
            y: 0,
            w: TEXT.x + gap.w / 2 + (i * gap.w) / 16,
            h: TEXT.y + gap.h / 2 + (j * gap.h) / 16,
          };
          const net = from((i + j) % PROBE_TURNS);
          worst = Math.max(
            worst,
            missed(
              TEXT,
              shown,
              round(() => look(net, shown)),
            ),
          );
        }
      expect(worst, `${stage.w}`).toBe(0);
    }
  });

  it('같은 점을 두 번 기억하지 않고, 덮은 것이 떠나면 잊는다', () => {
    const { look, put } = page(STAGE);
    put(STAGE, { x: 0, y: 0, w: 0, h: 0 });
    const net = newNet();
    round(() => look(net));
    const kept = net.places.size;
    expect(kept).toBeGreaterThan(PROBE_TURNS * 40);
    round(() => look(net));
    expect(net.places.size).toBe(kept);
    put(null);
    expect(look(net).covers).toEqual([]);
    expect(net.places.size).toBe(0);
  });

  it('드러난 부분이 달라지면 새 자리의 점을 모두 물을 때까지 전체를 가려진 것으로 본다', () => {
    const { look, put } = page(STAGE);
    put(TEXT, paragraphOf(TEXT));
    const net = newNet();
    round(() => look(net));
    // 스크롤하는 동안처럼 셀 때마다 달라진다: 전체가 빠져 있고 기억하는 점은 늘지 않는다
    let shown = STAGE;
    for (let n = 1; n <= 40; n++) {
      shown = { ...STAGE, h: STAGE.h - n * 3 };
      expect(look(net, shown).covers).toContainEqual(shown);
      expect(net.places.size).toBeLessThanOrEqual(80);
    }
    for (let n = 1; n < PROBE_TURNS; n++) expect(look(net, shown).covers).toContainEqual(shown);
    const { covers } = look(net, shown);
    expect(covers).not.toContainEqual(shown);
    expect(missed(TEXT, shown, covers)).toBe(0);
  });
});

describe('가린 것이 없거나 제 상자 안에 있을 때', () => {
  it('덮은 것이 없으면 아무것도 빼지 않고, 드러난 부분이 달라져도 그렇다', () => {
    const { look } = page(STAGE);
    const net = newNet();
    for (let n = 0; n < 20; n++)
      expect(look(net, { ...STAGE, h: STAGE.h - n }).covers).toEqual([]);
  });

  it('제 상자가 담는 것은 그 상자만큼만 빠진다', () => {
    const { look, put } = page(STAGE);
    put(TEXT, TEXT);
    const net = newNet();
    expect(round(() => look(net))).toEqual([TEXT]);
    expect(look(net, { ...STAGE, h: 500 }).covers).toEqual([TEXT]);
    expect(net.places.size).toBe(0);
  });
});
