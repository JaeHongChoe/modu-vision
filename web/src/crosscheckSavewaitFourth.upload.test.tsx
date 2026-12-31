import type * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// 화면 없이 훅 하나만 돌린다. 상태와 ref는 순서대로 칸에 남고, 다음 render()가 그 값을 읽는다.
const h = vi.hoisted(() => ({
  slots: [] as unknown[],
  at: 0,
  importPhotos: vi.fn(),
  toast: vi.fn(),
  api: {} as object,
  leave: [] as (() => void)[],
}));
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  const slot = (first: () => unknown) => {
    const i = h.at++;
    if (!(i in h.slots)) h.slots[i] = first();
    return i;
  };
  return {
    ...react,
    useState: (first: unknown) => {
      const i = slot(() => first);
      return [
        h.slots[i],
        (next: unknown) => {
          h.slots[i] = typeof next === 'function' ? next(h.slots[i]) : next;
        },
      ];
    },
    useRef: (first: unknown) => h.slots[slot(() => ({ current: first }))],
    useCallback: (call: unknown) => call,
    useMemo: (make: () => unknown) => make(),
    useEffect: (run: () => unknown) => {
      const i = slot(() => null);
      if (h.slots[i]) return;
      const undo = run();
      h.slots[i] = true;
      if (typeof undo === 'function') h.leave.push(undo as () => void);
    },
  };
});
vi.mock('@tanstack/react-query', async (load) => ({
  ...(await load<object>()),
  useQueryClient: () => ({ invalidateQueries: async () => undefined }),
}));
vi.mock('./components/Toast', () => ({ usePageToast: () => h.toast }));
vi.mock('./api', async (load) => ({
  ...(await load<object>()),
  useApi: () => h.api,
}));

import type { ImportInput } from './api/types';
import { useUpload as hook } from './screens/data/useUpload';

const render = () => {
  h.at = 0;
  return hook('p');
};
const settled = () => new Promise((done) => setTimeout(done));
const photos = ['a.png', 'b.png'].map((name) => new File([name], name, { lastModified: 1 }));

beforeEach(() => {
  h.slots.length = 0;
  h.leave.length = 0;
  h.api = { importPhotos: h.importPhotos };
  h.importPhotos.mockReset();
  h.toast.mockReset();
});

describe('SV30 두 번째 묶음의 답을 두 번 잃은 뒤 접수 내역을 모두 읽었을 때', () => {
  let choice: ReturnType<typeof hook>['choice'];
  beforeEach(async () => {
    // http/index.ts처럼 접수 내역을 읽는 함수가 자기 전송의 onStoredFiles로 파일을 알린다.
    h.importPhotos.mockImplementation(async (_: string, input: ImportInput) => {
      input.onStoredFiles?.(0, [photos[0]!]);
      input.onReceipt?.(0, ['a.png']);
      input.onReceipt?.(1, async () => {
        input.onStoredFiles?.(1, [photos[1]!]);
        return ['b.png'];
      });
      return { added: 1, failed: [{ file: photos[1], name: 'b.png' }], retryOriginal: true };
    });
    render().start(photos, 'ok');
    await settled();
    render().retryFailed();
    await settled();
    expect(h.importPhotos).toHaveBeenCalledTimes(2);
    render().start(photos, 'ng');
    await vi.waitFor(() => expect(render().choice?.checking).toBe(false));
    choice = render().choice;
    expect(choice?.uncertain).toBe(false);
  });
  it('둘 다 저장된 것을 알고, 비교하지 못했다며 다시 보내라고 하지 않는다', () => {
    expect({ incomparable: choice?.incomparable, again: choice?.next.files?.length }).toEqual({
      incomparable: false,
      again: 0,
    });
  });
});
