import type * as React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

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
vi.mock('../../components/Toast', () => ({ usePageToast: () => h.toast }));
vi.mock('../../api', async (load) => ({
  ...(await load<object>()),
  useApi: () => h.api,
}));

import { ApiError } from '../../api';
import { REREAD_LIMIT_MS } from '../../domain/within';
import { upload } from '../../messages';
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
  h.leave.length = 0;
  h.api = { importPhotos: h.importPhotos };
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
  // 취소한 묶음이 들어갔는지 모르는 동안에는 묻고, 새로 보내겠다고 하면 보낸다.
  expect(sentLabels()).toEqual(['ng']);
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().choice).toMatchObject({ checking: false, uncertain: true });
  render().replace();
  expect(sentLabels()).toEqual(['ng', 'ok']);
  first.answer!({ added: 1, cancelled: true });
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().state).toMatchObject({ phase: 'running', labelId: 'ok' });
  second.answer!({ added: 2 });
  await vi.advanceTimersByTimeAsync(0);
  expect(render().state).toMatchObject({ phase: 'finished', result: { added: 2 } });
});

const keysSent = () =>
  h.importPhotos.mock.calls.map((call) => (call[1] as { idempotencyKey: string }).idempotencyKey);

it.each([
  ['취소한 뒤', () => render().cancel()],
  [
    '취소하고 안내를 닫은 뒤',
    () => {
      render().cancel();
      render().dismiss();
    },
  ],
  [
    '올리는 중에 다른 화면으로 갔다 온 뒤',
    () => {
      for (const undo of h.leave.splice(0)) undo();
      h.slots.length = 0;
    },
  ],
])(
  '%s 같은 사진을 다시 고르면 저장 여부를 모르는 동안 경고하고, 이어서 보내면 같은 번호를 쓴다',
  async (_, end) => {
    vi.useFakeTimers();
    held();
    render().start(photos, 'ng');
    end();
    h.importPhotos.mockResolvedValue({ added: 2 });
    render().start(photos, 'ng');
    expect(render().choice).toMatchObject({ checking: true });
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
    expect(render().choice).toMatchObject({
      reason: upload.cancelledAgain,
      checking: false,
      uncertain: true,
      remaining: 2,
    });
    expect(keysSent()).toHaveLength(1);
    render().resume();
    await vi.advanceTimersByTimeAsync(0);
    expect(new Set(keysSent()).size).toBe(1);
    expect(keysSent()).toHaveLength(2);
    expect(render().choice).toBeUndefined();
  },
);

it.each([
  ['하나도 들어가지 않은 것을 알면 묻지 않고 새 번호로 보낸다', 0],
  ['들어간 사진이 있으면 그 수를 말하고 고르게 한다', 1],
])('취소한 묶음의 결과를 비교하는 동안 듣고 %s', async (_, added) => {
  vi.useFakeTimers();
  const first = held();
  render().start(photos, 'ng');
  render().cancel();
  h.importPhotos.mockResolvedValue({ added: 2 });
  render().start(photos, 'ng');
  first.answer!({ added, cancelled: true });
  await vi.advanceTimersByTimeAsync(0);
  if (added) {
    expect(render().choice).toMatchObject({ checking: false, uncertain: false, remaining: 1 });
    expect(keysSent()).toHaveLength(1);
  } else expect(new Set(keysSent()).size).toBe(2);
});

it('취소한 뒤 접수 내역에서 확인된 사진은 0장이라고도, 모른다고도 하지 않는다', async () => {
  vi.useFakeTimers();
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, ['a.png']);
    return new Promise(() => undefined);
  });
  render().start(photos, 'ng');
  render().cancel();
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().state).toMatchObject({ count: 'unknown', result: { added: 1 } });
});

it('이어서 보내다 답이 없으면 실패했다고 하지 않고 앞의 안내로 돌아간다', async () => {
  const before = {
    added: 0,
    failed: [{ file: photos[1] }],
    interrupted: true,
    retryOriginal: true,
  };
  h.importPhotos
    .mockResolvedValueOnce(before)
    .mockRejectedValueOnce(new ApiError('unreachable', '끊김'));
  render().start(photos, 'ng');
  await settled();
  render().retryFailed();
  await settled();
  expect(render().state).toMatchObject({ phase: 'finished', result: before });
  expect(new Set(keysSent()).size).toBe(1);
});

/** 이름과 크기, 시각은 같고 내용은 다를 수 있는 사진 */
const shot = (body: string) => new File([body], 'part.png', { lastModified: 1 });

it('이름과 크기, 시각이 같아도 내용이 다른 사진은 저장되었다고 하지 않고 새로 보낸다', async () => {
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, async () => ['part.png']);
    return interrupted();
  });
  h.importPhotos.mockResolvedValueOnce({ added: 1 });
  const other = shot('two');
  render().start([shot('one')], 'ng');
  await settled();
  render().start([other], 'ng');
  await vi.waitFor(() => expect(render().choice).toMatchObject({ checking: false }));
  expect(h.importPhotos).toHaveBeenCalledTimes(1);
  expect(h.toast).not.toHaveBeenCalledWith(upload.continuing);
  expect(render().choice?.next.files).toEqual([other]);
  render().replace();
  await settled();
  expect(h.importPhotos.mock.calls[1]?.[1].files).toEqual([other]);
});

it('같은 내용을 다시 고르면 묻지 않고 처음 번호로 이어서 보낸다', async () => {
  h.importPhotos.mockImplementationOnce(interrupted).mockResolvedValue({ added: 1 });
  render().start([shot('one')], 'ng');
  await settled();
  render().start([shot('one')], 'ng');
  await vi.waitFor(() => expect(h.importPhotos).toHaveBeenCalledTimes(2));
  expect(h.toast).toHaveBeenCalledWith(upload.continuing);
  expect(new Set(keysSent()).size).toBe(1);
});

it('답을 듣지 못한 전송이 있으면 이어서 보내기가 거절되어도 처음 번호를 지키고, 거절된 것은 나중 전송이라고 말한다', async () => {
  const before = {
    added: 0,
    failed: [{ file: photos[1] }],
    interrupted: true,
    retryOriginal: true,
  };
  h.importPhotos
    .mockResolvedValueOnce(before)
    .mockRejectedValueOnce(new ApiError('disk_nearly_full', '공간 부족'))
    .mockResolvedValueOnce({ added: 2 });
  render().start(photos, 'ng');
  await settled();
  render().retryFailed();
  await settled();
  expect(render().state).toMatchObject({
    phase: 'finished',
    result: { ...before, refused: '공간 부족' },
  });
  render().retryFailed();
  await settled();
  expect(new Set(keysSent()).size).toBe(1);
  expect(h.importPhotos.mock.calls[2]?.[1].files).toEqual(photos);
});

it('SV30 앞선 묶음과 일부만 겹쳐도 접수된 파일은 새 전송에서 뺀다', async () => {
  const first = shot('one');
  const other = new File(['more'], 'other.png');
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, async () => {
      input.onStoredFiles(0, [first]);
      return ['part.png'];
    });
    return interrupted();
  });
  render().start([first, shot('two')], 'ng');
  await settled();
  render().start([shot('one'), other], 'ok');
  await vi.waitFor(() => expect(render().choice?.checking).toBe(false));
  expect(render().choice?.next.files).toEqual([other]);
  expect(render().choice?.remaining).toBe(1);
});

it('SV29 실패한 파일만 다시 보내다 취소해도 앞서 저장한 사진을 남은 수에서 또 빼지 않는다', async () => {
  vi.useFakeTimers();
  h.importPhotos.mockResolvedValueOnce({
    added: 1,
    failed: [{ file: photos[1], name: 'b.png' }],
  });
  const second = held();
  render().start(photos, 'ng');
  await vi.advanceTimersByTimeAsync(0);
  render().retryFailed();
  render().cancel();
  render().start(photos, 'ok');
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
  expect(render().choice).toMatchObject({ remaining: 1, uncertain: true });
  h.importPhotos.mockResolvedValueOnce({ added: 1 });
  render().resume();
  expect(keysSent()[2]).toBe(keysSent()[1]);
  expect(h.importPhotos.mock.calls[2]?.[1].files).toEqual([photos[1]]);
  second.answer!({ added: 0, cancelled: true });
  await vi.advanceTimersByTimeAsync(0);
});

it('SV29 일부 저장을 확인한 취소 뒤 다른 사진을 골라도 보내지 않은 사진은 앞선 번호로 잇는다', async () => {
  h.importPhotos.mockImplementationOnce((_, input) => {
    input.onReceipt(0, ['a.png']);
    return Promise.resolve({ added: 1, cancelled: true });
  });
  h.importPhotos.mockResolvedValueOnce({ added: 2 });
  render().start([...photos, new File([], 'b.json')], 'ng');
  await settled();
  render().start([shot('new')], 'ok');
  await settled();
  expect(render().choice).toMatchObject({ remaining: 1, uncertain: false, photos: 1 });
  expect(keysSent()).toHaveLength(1);
  render().resume();
  await settled();
  expect(keysSent()[1]).toBe(keysSent()[0]);
  expect(sentLabels()).toEqual(['ng', 'ng']);
});
