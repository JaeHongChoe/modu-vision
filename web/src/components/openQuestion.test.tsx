import type * as React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** 화면 없이 물음의 훅을 돌린다. 확대 화면이 알리는 값만 시험이 정하고, 시계와 누름은 가짜로 둔다. */
const h = vi.hoisted(() => ({
  slots: [] as { value?: unknown; deps?: readonly unknown[]; undo?: unknown }[],
  at: 0,
  effects: [] as (() => void)[],
  act: { at: 0, released: true, presses: 1 },
}));
vi.mock('react', async (load) => {
  const slot = () => (h.slots[h.at++] ??= {});
  const same = (a?: readonly unknown[], b?: readonly unknown[]) =>
    !!a && !!b && a.length === b.length && a.every((v, i) => Object.is(v, b[i]));
  const useEffect = (run: () => unknown, deps?: readonly unknown[]) => {
    const s = slot();
    if (same(s.deps, deps)) return;
    s.deps = deps;
    h.effects.push(() => {
      if (typeof s.undo === 'function') s.undo();
      s.undo = run();
    });
  };
  return {
    ...(await load<typeof React>()),
    useState: (first: unknown) => {
      const s = slot();
      if (!('value' in s)) s.value = first;
      return [
        s.value,
        (next: unknown) => {
          s.value = typeof next === 'function' ? next(s.value) : next;
        },
      ];
    },
    useRef: (first: unknown) => {
      const s = slot();
      s.value ??= { current: first };
      return s.value;
    },
    useCallback: (call: unknown, deps: readonly unknown[]) => {
      const s = slot();
      if (!same(s.deps, deps)) Object.assign(s, { value: call, deps });
      return s.value;
    },
    useEffect,
    useLayoutEffect: useEffect,
  };
});
vi.mock('../api/smallestDefect', () => ({ useSmallestDefect: () => ({ data: undefined }) }));
vi.mock('./personAct', () => ({ personAct: () => h.act }));

import { REREAD_LIMIT_MS } from '../domain/within';
import { labelEdit as M } from '../messages.labeledit';
import { QUESTION_READ_MS, useReducedPhoto as hook, type Asked } from './useReducedPhoto';

type Facts = {
  scaleBrowserPixels: number | null;
  enlarged?: boolean;
  originalNotSeen?: 'not-loaded' | 'loading' | 'size-unknown' | 'preview-only' | null;
  nothingSharper?: boolean;
  /** 원본을 청한 때 */
  asked?: number | null;
};
let now: Facts;
let seen = false;

/** 화면에 나올 수 있는 상태마다 확대 화면이 알리는 값 */
const views = {
  reduced: () => ({ scaleBrowserPixels: 0.45 }),
  partial: () => ({ scaleBrowserPixels: 1, enlarged: true, originalNotSeen: 'not-loaded' }),
  waiting: () => ({
    scaleBrowserPixels: 2,
    originalNotSeen: 'loading',
    asked: performance.now(),
  }),
  late: () => ({
    scaleBrowserPixels: 2,
    originalNotSeen: 'loading',
    asked: performance.now() - REREAD_LIMIT_MS,
  }),
  uncounted: () => ({ scaleBrowserPixels: 2 }),
  lost: () => ({ scaleBrowserPixels: 2, originalNotSeen: 'not-loaded' }),
  coarse: () => ({ scaleBrowserPixels: 2, nothingSharper: true }),
  unsized: () => ({ scaleBrowserPixels: null, originalNotSeen: 'size-unknown' }),
  /** 확대한 일부를 아직 표시하는 중 */
  showingPart: () => ({
    scaleBrowserPixels: 1,
    enlarged: true,
    originalNotSeen: 'loading',
    asked: performance.now(),
  }),
} satisfies Record<string, () => Facts>;
type View = keyof typeof views;

const says: Record<Asked, string> = {
  reduced: M.reduced('45%', '100%'),
  partial: M.partial,
  waiting: M.notShownYet,
  late: M.originalLate,
  uncounted: M.notCounted,
  lost: M.originalLost,
  coarse: M.nothingSharper,
  unsized: M.sizeUnknown,
};

const stage = {
  values: () => ({
    originalNotSeen: null,
    enlarged: false,
    ...now,
    shareSeenAtAskedScale: seen ? { share: 1 } : null,
  }),
  nothingSharper: () => now.nothingSharper ?? false,
  originalAskedAt: () => now.asked ?? null,
  goTo: () => true,
  fit: () => undefined,
};

function draw() {
  for (;;) {
    h.at = 0;
    const page = hook({ projectId: 'p', photoId: 'a', ready: true });
    (page.stageProps.stageRef as { current: unknown }).current = stage;
    const before = h.slots.map((s) => s.value);
    for (const run of h.effects.splice(0)) run();
    if (h.slots.every((s, i) => Object.is(s.value, before[i]))) return page;
  }
}
const text = () => {
  const { notice } = draw();
  return (
    notice &&
    (notice.props as { children: [{ props: { children: string } }] }).children[0].props.children
  );
};
/** 화면의 값이 바뀌었다고 알린다 */
const show = (view: View) => {
  now = views[view]();
  draw().stageProps.onValues();
  draw();
};
/** 따로 누른 한 번 */
const press = () => {
  h.act = { at: performance.now(), released: true, presses: 1 };
  const passed = draw().pass();
  draw();
  return passed;
};
const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms);

/** 그 상태의 물음을 띄우고 읽을 시간이 지났다 */
async function ask(view: View) {
  h.slots = [];
  h.effects = [];
  seen = false;
  now = views[view]();
  draw();
  await wait(0);
  if (view === 'showingPart') {
    // 줄여 본 물음에서 확대했다
    now = views.reduced();
    expect(press()).toBe(false);
    show('showingPart');
  } else expect(press()).toBe(false);
  if (view === 'uncounted') await wait(REREAD_LIMIT_MS);
  draw();
  await wait(QUESTION_READ_MS);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('window', { setTimeout, clearTimeout });
  vi.stubGlobal('document', { hidden: false, addEventListener() {}, removeEventListener() {} });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/**
 * 열린 물음(왼쪽)에서 보는 상태가 바뀐 뒤(위) 하는 말. 세지 못했다는 것(uncounted)은 기다린 뒤에만 아는 것이어서,
 * 그 상태로 바뀌면 먼저 표시를 기다린다고 말한다.
 */
const to = [
  'reduced',
  'partial',
  'waiting',
  'late',
  'uncounted',
  'lost',
  'coarse',
  'unsized',
  'showingPart',
] as const;
const TABLE: Record<View, readonly Asked[]> = {
  //            reduced    partial    waiting    late    uncounted    lost    coarse    unsized    showingPart
  reduced: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  partial: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'partial',
  ],
  waiting: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  late: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  uncounted: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'uncounted',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  lost: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  coarse: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  unsized: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
  showingPart: [
    'reduced',
    'partial',
    'waiting',
    'late',
    'waiting',
    'lost',
    'coarse',
    'unsized',
    'waiting',
  ],
};

describe('열린 물음은 지금 보는 상태를 말하고, 바뀐 말을 읽을 시간을 새로 센다', () => {
  for (const from of Object.keys(TABLE) as View[])
    it.each(to.map((view, i) => [view, TABLE[from][i]!] as const))(
      `${from}에서 %s로 바뀌면 %s의 말을 한다`,
      async (view, sentence) => {
        await ask(from);
        const before = text();
        expect(before).toBe(says[from === 'showingPart' ? 'waiting' : from]);
        show(view);
        expect(text()).toBe(says[sentence]);
        if (text() !== before) {
          // 앞의 말을 읽은 시간은 세지 않는다.
          expect(press()).toBe(false);
          await wait(QUESTION_READ_MS - 1);
          expect(press()).toBe(false);
          expect(text()).toBe(says[sentence]);
          await wait(1);
        }
        // 기다리라는 말에는 답할 수 없다. 나머지는 읽은 뒤의 누름이 확인이다.
        expect(press()).toBe(sentence !== 'waiting');
      },
    );

  it('배율이 달라지면 말에 적힌 배율도 바뀌고, 읽을 시간을 새로 센다', async () => {
    await ask('reduced');
    now = { scaleBrowserPixels: 0.6 };
    draw().stageProps.onValues();
    expect(text()).toBe(M.reduced('60%', '100%'));
    expect(press()).toBe(false);
    await wait(QUESTION_READ_MS);
    expect(press()).toBe(true);
  });

  it('누르는 때에 말이 화면과 다르면 확인하지 않고 말부터 바꾼다', async () => {
    await ask('partial');
    // 화면이 아직 알리지 않았다
    now = views.reduced();
    expect(press()).toBe(false);
    expect(text()).toBe(says.reduced);
  });

  it('본 것으로 세면 물음이 끝나고, 다음 한 번이 확인이다', async () => {
    await ask('late');
    seen = true;
    now = views.uncounted();
    draw().stageProps.onValues();
    expect(text()).toBeNull();
    expect(press()).toBe(true);
  });
});
