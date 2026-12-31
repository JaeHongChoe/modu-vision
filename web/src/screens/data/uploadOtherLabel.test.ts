import type * as React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

// 화면 없이 훅 하나만 돌린다. 상태와 ref는 순서대로 칸에 남고, 다음 render()가 그 값을 읽는다.
const h = vi.hoisted(() => ({
  slots: [] as unknown[],
  at: 0,
  importPhotos: vi.fn(),
  toast: vi.fn(),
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
    useEffect: () => undefined,
  };
});
vi.mock('@tanstack/react-query', async (load) => ({
  ...(await load<object>()),
  useQueryClient: () => ({ invalidateQueries: async () => undefined }),
}));
vi.mock('../../components/Toast', () => ({ usePageToast: () => h.toast }));
vi.mock('../../api', async (load) => ({
  ...(await load<object>()),
  useApi: () => ({ importPhotos: h.importPhotos }),
}));

import { ApiError } from '../../api';
import { REREAD_LIMIT_MS } from '../../domain/within';
import { useUpload as hook } from './useUpload';

const render = () => {
  h.at = 0;
  return hook('p');
};
const settled = () => new Promise((done) => setTimeout(done));
const photos = ['a.png', 'b.png'].map(
  (name) => ({ name, size: 10, lastModified: 1 }) as unknown as File,
);
const sentLabels = () =>
  h.importPhotos.mock.calls.map((call) => (call[1] as { labelId?: string }).labelId);

beforeEach(() => {
  h.slots.length = 0;
  h.importPhotos.mockReset();
  h.toast.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

const interrupted = () => Promise.reject(new ApiError('upload_interrupted', '끊김'));
const partly = () => Promise.resolve({ failed: [{ file: photos[1], reason: '끊김' }] });

it.each([
  ['연결이 끊긴 뒤', interrupted],
  ['일부를 보내지 못한 뒤', partly],
])('%s 같은 이름표에 다시 놓으면 그 이름표로 이어서 보낸다', async (_, first) => {
  h.importPhotos.mockImplementationOnce(first).mockResolvedValue({});
  render().start(photos, 'ng');
  await settled();
  render().start(photos, 'ng');
  await settled();
  expect(sentLabels()).toEqual(['ng', 'ng']);
});

// 사람이 보는 것: 불량 사진을 실수로 ‘양품’에 놓았다가 연결이 끊겨 ‘불량’에 다시 놓았는데,
// 화면은 이어서 보낸다고만 하고 사진은 ‘양품’으로 저장된다.
it.each([
  ['연결이 끊긴 뒤', interrupted],
  ['일부를 보내지 못한 뒤', partly],
])('%s 다른 이름표에 놓은 사진을 처음 이름표로 보내지 않는다', async (_, first) => {
  h.importPhotos.mockImplementationOnce(first).mockResolvedValue({});
  render().start(photos, 'ok');
  await settled();
  render().start(photos, 'ng');
  await settled();
  expect(sentLabels()).toEqual(['ok']);
  expect(render().choice?.destination).toContain('ng');
  render().replace();
  await settled();
  expect(sentLabels()).toEqual(['ok', 'ng']);
});

it('실패한 파일을 다시 보낸 뒤 응답이 끊겨도 이미 정한 경로와 전송 번호를 유지한다', async () => {
  const pinned = { ...photos[1], webkitRelativePath: 'b.png' } as File;
  h.importPhotos
    .mockResolvedValueOnce({ added: 1, failed: [{ file: pinned, name: 'b.png' }] })
    .mockImplementationOnce(interrupted)
    .mockResolvedValueOnce({ added: 1 });
  const paths = new Set(['품목/흠/b.png']);
  render().start(photos, undefined, paths);
  await settled();
  render().retryFailed();
  await settled();
  render().start(photos, undefined, paths);
  await settled();
  const calls = h.importPhotos.mock.calls.map(([, input]) => input);
  expect(calls).toHaveLength(3);
  expect(calls[1].idempotencyKey).not.toBe(calls[0].idempotencyKey);
  expect(calls[2].idempotencyKey).toBe(calls[1].idempotencyKey);
  expect(calls[2].files).toEqual([pinned]);
  expect(calls[2].unlabeledPaths).toBeUndefined();
});

it('이름표가 바뀌면 접수 내역만 확인하고 전체 중 아직 저장하지 않은 사진만 새로 보낸다', async () => {
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, async () => ['a.png']);
    return interrupted();
  });
  h.importPhotos.mockResolvedValueOnce({ added: 1 });
  render().start(photos, '양품');
  await settled();
  render().start(photos, '불량');
  await settled();
  expect(sentLabels()).toEqual(['양품']);
  expect(render().choice?.remaining).toBe(1);
  render().replace();
  await settled();
  expect(sentLabels()).toEqual(['양품', '불량']);
  expect(h.importPhotos.mock.calls[1]?.[1].files).toEqual([photos[1]]);
});

it('접수 내역의 답이 없으면 정한 시간 뒤에 확인하지 못했다고 말하고 바꿔 보낼 수 있다', async () => {
  vi.useFakeTimers();
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, () => new Promise(() => undefined));
    return interrupted();
  });
  h.importPhotos.mockResolvedValue({ added: 2 });
  render().start(photos, '양품');
  await vi.advanceTimersByTimeAsync(0);
  render().start(photos, '불량');
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
  expect(render().choice).toMatchObject({ checking: true });
  await vi.advanceTimersByTimeAsync(1);
  expect(render().choice).toMatchObject({ checking: false, uncertain: true });
  render().replace();
  await vi.advanceTimersByTimeAsync(0);
  expect(sentLabels()).toEqual(['양품', '불량']);
});

type Answer = (result: object) => void;
/** 취소해도 답이 오지 않는 올리기 */
function held() {
  const at: { signal?: AbortSignal; answer?: Answer } = {};
  h.importPhotos.mockImplementationOnce((_, input: { signal: AbortSignal }) => {
    at.signal = input.signal;
    return new Promise((done) => (at.answer = done));
  });
  return at;
}

it('취소는 누른 때에 끝나고, 들어간 사진 수를 알 수 없으면 정한 시간 뒤에 그렇게 말한다', async () => {
  vi.useFakeTimers();
  const first = held();
  render().start(photos, 'ng');
  expect(render().busy).toBe(true);
  render().cancel();
  expect(first.signal!.aborted).toBe(true);
  expect(render().busy).toBe(false);
  expect(render().state).toMatchObject({ phase: 'finished', count: 'checking' });
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().state).toMatchObject({ phase: 'finished', count: 'unknown' });
  // 늦게 들은 수는 그대로 보인다.
  first.answer!({ added: 1, cancelled: true });
  await vi.advanceTimersByTimeAsync(0);
  expect(render().state).toEqual({
    phase: 'finished',
    labelId: 'ng',
    result: { added: 1, cancelled: true },
  });
});

it('취소한 올리기의 늦은 답은 그 뒤에 시작한 올리기를 덮지 않는다', async () => {
  vi.useFakeTimers();
  const first = held();
  const second = held();
  render().start(photos, 'ng');
  render().cancel();
  render().start(photos, 'ok');
  expect(sentLabels()).toEqual(['ng', 'ok']);
  first.answer!({ added: 1, cancelled: true });
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().state).toMatchObject({ phase: 'running', labelId: 'ok' });
  second.answer!({ added: 2 });
  await vi.advanceTimersByTimeAsync(0);
  expect(render().state).toMatchObject({ phase: 'finished', result: { added: 2 } });
});
