import { beforeAll, expect, it, vi } from 'vitest';
import type * as Query from '@tanstack/react-query';
import type * as React from 'react';
import { planUpload } from './domain/uploadPlan';
import { useUpload as openUpload } from './screens/data/useUpload';
import { upload } from './messages';
import { emptyDraft, loadDraft, loadUnsent } from './domain/reading';
import { SAVE_DELAY_MS, useDraft as openDraft } from './screens/reading/useDraft';

// Run the hook's initial effects and apply functional updates synchronously. The test
// discards the first page while the server has not yet answered the first save.
const { getRegionDraft, putRegionDraft, importPhotos, slots } = vi.hoisted(() => ({
  getRegionDraft: vi.fn(),
  putRegionDraft: vi.fn(),
  importPhotos: vi.fn(),
  slots: { at: 0, cells: [] as { current: unknown }[] },
}));
vi.mock('./components/Toast', () => ({ usePageToast: () => vi.fn() }));
vi.mock('@tanstack/react-query', async (load) => ({
  ...(await load<typeof Query>()),
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));
vi.mock('./api', () => ({
  useApi: () => ({ site: { getRegionDraft, putRegionDraft }, importPhotos }),
  keys: { dataset: vi.fn(), project: vi.fn(), projects: [] },
  ApiError: class extends Error {},
}));
vi.mock('./screens/TeamSession', () => ({ useAccount: () => undefined }));
vi.mock('react', async (load) => ({
  ...(await load<typeof React>()),
  useState(initial: unknown) {
    const cell = (slots.cells[slots.at++] ??= {
      current: typeof initial === 'function' ? initial() : initial,
    });
    return [
      cell.current,
      (next: unknown) => {
        cell.current = typeof next === 'function' ? next(cell.current) : next;
      },
    ];
  },
  useRef: (current: unknown) => (slots.cells[slots.at++] ??= { current }),
  useMemo: (create: () => unknown) => create(),
  useCallback: (action: unknown) => action,
  useEffect: (mount: () => void) => mount(),
}));

let asked: ReturnType<typeof openUpload>['choice'];
let sent = 0;
let restored = '';
beforeAll(async () => {
  const drop = (folder: string) => {
    const file = new File(['photo'], 'a.png', { lastModified: 1 });
    Object.defineProperty(file, 'webkitRelativePath', { value: folder + '/a.png' });
    return [file];
  };
  const first = drop('양품');
  const next = drop('불량');
  expect(planUpload(first).batches.flat()[0]?.path).toBe('양품/a.png');
  expect(planUpload(next).batches.flat()[0]?.path).toBe('불량/a.png');
  vi.useFakeTimers();
  try {
    importPhotos
      .mockRejectedValueOnce(new TypeError('offline'))
      .mockReturnValue(new Promise(() => {}));
    openUpload('p').start(first);
    await vi.advanceTimersByTimeAsync(0);
    slots.at = 0;
    const again = openUpload('p');
    expect(again.state.phase).toBe('error');
    again.start(next);
    await vi.advanceTimersByTimeAsync(0);
    sent = importPhotos.mock.calls.length;
    slots.at = 0;
    asked = openUpload('p').choice;

    const data = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => data.set(key, value),
    });
    const page = new EventTarget();
    vi.stubGlobal('window', Object.assign(page, { setTimeout, clearTimeout }));
    getRegionDraft.mockResolvedValue({
      revision: 'r1',
      draft: { ...emptyDraft(), referencePhotoId: 'before' },
    });
    putRegionDraft.mockReturnValue(new Promise(() => {}));
    const [, edit] = openDraft('p');
    await vi.advanceTimersByTimeAsync(0);
    edit({ referencePhotoId: 'first' });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    expect(putRegionDraft).toHaveBeenCalledTimes(1);
    expect(loadUnsent('p', localStorage)?.draft.referencePhotoId).toBe('first');
    edit({ referencePhotoId: 'second' });
    page.dispatchEvent(new Event('pagehide'));
    expect(loadDraft('p', localStorage).referencePhotoId).toBe('second');
    vi.stubGlobal('window', Object.assign(new EventTarget(), { setTimeout, clearTimeout }));
    openDraft('p');
    await vi.advanceTimersByTimeAsync(0);
    restored = loadDraft('p', localStorage).referencePhotoId ?? '';
  } finally {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

// 다른 폴더를 놓으면 다시 시도하지 않고, 앞서 정한 이름표와 새 이름표를 보이고 묻는다(uploadTarget.ts).
it('양품 폴더를 불량으로 바꾸어 다시 놓으면 앞서 정한 양품으로 보내지 않고 묻습니다', () => {
  expect(sent).toBe(1);
  expect(asked).toMatchObject({ old: upload.toLabel('양품'), destination: upload.toLabel('불량') });
});

it('저장 응답을 기다리며 바꾼 두 번째 기준 사진이 다시 열어도 남습니다', () => {
  expect(restored).toBe('second');
});
