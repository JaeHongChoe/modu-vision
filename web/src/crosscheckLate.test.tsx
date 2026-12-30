import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import type * as React from 'react';
import type * as Api from './api';
import { ApiError } from './api';
import { emptyDraft, loadDraft, type ReadingDraft } from './domain/reading';
import { DraftSaveLine } from './screens/reading/DraftSaveLine';
import {
  SAVE_DELAY_MS,
  toServer,
  useDraft as openDraft,
  type DraftSync,
} from './screens/reading/useDraft';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

// 훅의 첫 효과를 바로 실행하고 상태를 칸에 둔다. 저장 형식, 저장소 키, 상태 전이는 제품 코드를 쓴다.
const { slots, site } = vi.hoisted(() => ({
  slots: { on: false, at: 0, cells: [] as { current: unknown }[], close: [] as unknown[] },
  site: { getRegionDraft: vi.fn(), putRegionDraft: vi.fn() },
}));
vi.mock('./api', async (load) => ({
  ...(await load<typeof Api>()),
  useApi: () => ({ site }),
}));
vi.mock('./screens/TeamSession', () => ({ useAccount: () => undefined }));
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  const cell = (initial: unknown) => (slots.cells[slots.at++] ??= { current: initial });
  return {
    ...react,
    useState(initial: unknown) {
      if (!slots.on) return react.useState(initial);
      const own = cell(typeof initial === 'function' ? initial() : initial);
      return [
        own.current,
        (v: unknown) => {
          own.current = typeof v === 'function' ? v(own.current) : v;
        },
      ];
    },
    useRef: (initial: unknown) => (slots.on ? cell(initial) : react.useRef(initial)),
    useCallback: (fn: () => void, deps: unknown[]) => (slots.on ? fn : react.useCallback(fn, deps)),
    useEffect(effect: () => unknown, deps: unknown[]) {
      if (slots.on) slots.close.push(effect());
      else react.useEffect(effect as () => void, deps);
    },
  };
});

/** 서버 하나, 브라우저 하나. 화면은 여러 번 열고 닫는다. */
const world = {
  data: new Map<string, string>(),
  full: false,
  down: false,
  server: null as { revision: string; draft: ReturnType<typeof toServer> } | null,
  n: 0,
};
const storage = {
  getItem: (key: string) => world.data.get(key) ?? null,
  setItem(key: string, value: string) {
    if (world.full) throw new Error('QuotaExceededError');
    world.data.set(key, value);
  },
};
const write = (draft: ReturnType<typeof toServer>) =>
  (world.server = { revision: `r${++world.n}`, draft });

const region = (id: string) => ({ id, rule: {}, box: null });
const first: ReadingDraft = { ...emptyDraft(), referencePhotoId: 'p', regions: [region('first')] };
const ids = (d: { regions?: { id: string }[] } | null | undefined) =>
  (d?.regions ?? []).map((r) => r.id).join(' ');

function open() {
  slots.cells = [];
  slots.close = [];
  const page = new EventTarget();
  vi.stubGlobal('window', Object.assign(page, { setTimeout, clearTimeout }));
  const hook = () => {
    slots.at = 0;
    slots.on = true;
    try {
      return openDraft('p');
    } finally {
      slots.on = false;
    }
  };
  const [, update, actions] = hook();
  const cells = slots.cells;
  const close = [...slots.close];
  return {
    ...actions,
    draw: (id: string) => update((d) => ({ ...d, regions: [...d.regions, region(id)] })),
    clear: () => update({ regions: [] }),
    draft: () => cells[0]!.current as ReadingDraft,
    sync: () => cells[1]!.current as DraftSync,
    close: () => {
      page.dispatchEvent(new Event('pagehide'));
      close.forEach((f) => (f as (() => void) | undefined)?.());
    },
  };
}
const soon = () => vi.advanceTimersByTimeAsync(0);
const later = () => vi.advanceTimersByTimeAsync(SAVE_DELAY_MS * 4);
const words = (page: ReturnType<typeof open>) =>
  renderToStaticMarkup(
    createElement(DraftSaveLine, {
      draft: page.draft(),
      sync: page.sync(),
      retry: page.retry,
      choose: page.choose,
    }),
  );

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal('localStorage', storage);
  Object.assign(world, { data: new Map(), full: false, down: false, server: null });
  site.getRegionDraft.mockReset().mockImplementation(async () => {
    if (world.down) throw new ApiError('http-503', '연결 안 됨');
    return { revision: null, draft: null, ...world.server };
  });
  site.putRegionDraft.mockReset().mockImplementation(async (_, revision, draft) => {
    if (world.down) throw new ApiError('unreachable', '연결 안 됨');
    if (revision !== (world.server?.revision ?? null))
      throw new ApiError('revision_conflict', '초안이 바뀌었습니다.');
    return write(draft);
  });
  // 영역 하나가 서버와 이 브라우저에 있다
  write(toServer(first));
  const page = open();
  await soon();
  expect(page.sync().state).toBe('saved');
  page.close();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// The hook harness follows useDraft.cases.test.ts. Each open owns its own hooks and window.
it.fails('Q13 두 탭이 오프라인에서 함께 그린 영역은 둘 다 남아야 한다', async () => {
  world.down = true;
  const a = open();
  const b = open();
  await soon();
  a.draw('left');
  b.draw('right');
  const shown = [words(a), words(b)];
  a.close();
  b.close();
  world.down = false;
  const again = open();
  await later();
  const both = [ids(again.draft()), ids(world.server?.draft), ...world.data.values()].join(' ');
  console.info(
    'Q13 tabs',
    shown.map((line) => line.includes('저장됨')),
    ids(again.draft()),
  );
  expect({ left: both.includes('left'), right: both.includes('right'), shown }).toMatchObject({
    left: true,
    right: true,
  });
});

it.fails('Q13 닫은 탭의 저장 답이 다른 탭의 보내지 않은 영역을 덮지 않는다', async () => {
  const a = open();
  const b = open();
  await soon();
  let finish!: () => void;
  site.putRegionDraft.mockImplementationOnce(async (_, _rev, draft) => {
    const saved = write(draft);
    await new Promise<void>((resolve) => {
      finish = resolve;
    });
    return saved;
  });
  a.draw('first-save');
  await later();
  a.close();
  world.down = true;
  b.draw('later');
  await later();
  b.close();
  await soon();
  finish();
  await soon();
  console.info('Q13 reply', ids(loadDraft('p', storage)));
  expect(ids(loadDraft('p', storage))).toContain('later');
});

it.fails('Q14 브라우저가 가득 차고 저장 중 떠나면 사라질 영역은 미리 알린다', async () => {
  const page = open();
  await soon();
  world.full = world.down = true;
  page.draw('lost');
  const shown = words(page);
  page.close();
  await later();
  world.full = world.down = false;
  const again = open();
  await later();
  console.info('Q14', shown, ids(again.draft()));
  expect([shown, ids(again.draft())].join(' ')).toMatch(/사라집니다|lost/);
});

it.fails('Q15 전송하지 못한 내용과 같은 새 서버 판도 덮기 전에 묻는다', async () => {
  const page = open();
  await soon();
  world.down = true;
  page.clear();
  const shared = toServer(page.draft());
  await later();
  page.draw('mine');
  await later();
  page.close();
  await soon();
  // No PUT reached the server. Another device saved the same first change.
  write(shared);
  world.down = false;
  const again = open();
  await later();
  console.info('Q15', again.sync().state, ids(world.server?.draft));
  expect([again.sync().state, ids(world.server?.draft)]).toEqual(['choose', '']);
});

it('서버가 다른 내용으로 바뀌면 선택을 기다린다', async () => {
  world.down = true;
  const page = open();
  await soon();
  page.draw('mine');
  page.close();
  write(toServer({ ...first, regions: [region('other')] }));
  world.down = false;
  const again = open();
  await later();
  expect([again.sync().state, ids(world.server?.draft)]).toEqual(['choose', 'other']);
  again.choose('server');
  expect(ids(again.draft())).toBe('other');
});
