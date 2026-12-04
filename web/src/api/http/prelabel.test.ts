import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { createHttpApi } from './index';

type Call = { method: string; url: string; body?: unknown };

function server(handler: (key: string, body: unknown) => unknown | Response) {
  const calls: Call[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    const body = typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined;
    calls.push({ method, url, ...(body === undefined ? {} : { body }) });
    const out = handler(`${method} ${url}`, body);
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, api: createHttpApi({ fetch: fetchImpl }) };
}

const job = {
  id: 'prelabel_1',
  state: 'queued',
  stage: 'queued',
  modelId: 'm1',
  budget: 3,
  completedPhotos: 0,
  totalPhotos: 5,
  error: null,
  cancellation: { requested: false, exitConfirmed: false },
};

describe('사전 박스 어댑터', () => {
  it('예산 없이 시작하면 보정 작업, 예산을 주면 그 예산으로 만든다', async () => {
    const { api, calls } = server(() => ({ ...job, budget: null }));
    const prelabel = api.prelabel!;
    const first = await prelabel.startPrelabel('p1', { modelId: 'm1' });
    expect(first.budget).toBeNull();
    expect(calls[0]).toMatchObject({
      method: 'POST',
      url: '/projects/p1/prelabel-jobs',
      body: { modelId: 'm1' },
    });
    await prelabel.startPrelabel('p1', { modelId: 'm1', budget: 5 });
    expect(calls[1]?.body).toEqual({ modelId: 'm1', budget: 5 });
  });

  it('진행 단계 이름이 state로 와도 진행 중으로 읽는다', async () => {
    const { api } = server(() => ({ ...job, state: 'proposing' }));
    expect((await api.prelabel!.getPrelabelJob('p1', 'prelabel_1')).state).toBe('running');
  });

  it('검수 요청은 서버 계약의 필드만 담고 활성 시간을 정수 ms로 보낸다', async () => {
    const { api, calls } = server(() => ({ photo: {}, batch: null, warnings: [] }));
    await api.prelabel!.reviewPrelabel('p1', 'ph1', 'prelabel_1', {
      action: 'edit_accept',
      operationId: 'op-1',
      proposalId: 'prelabel_1-0',
      box: { id: 'prelabel_1-0', cls: '긁힘', x: 1, y: 2, w: 3, h: 4 },
      photoVersion: 'a'.repeat(64),
      revision: 3,
      activeMs: 1234.6,
    });
    expect(calls[0]).toMatchObject({
      method: 'POST',
      url: '/projects/p1/photos/ph1/prelabel/prelabel_1/review',
      body: {
        action: 'edit_accept',
        operationId: 'op-1',
        proposalId: 'prelabel_1-0',
        revision: 3,
        activeMs: 1235,
      },
    });
  });

  it('오래된 화면의 409를 서버 code와 합니다체 문장으로 알린다', async () => {
    const { api } = server(
      () =>
        new Response(
          JSON.stringify({ code: 'prelabel_stale', message: '사진 또는 라벨이 바뀌었습니다.' }),
          {
            status: 409,
          },
        ),
    );
    const error = await api
      .prelabel!.reviewPrelabel('p1', 'ph1', 'j', {
        action: 'confirm',
        operationId: 'o',
        photoVersion: 'b'.repeat(64),
        revision: 1,
      })
      .catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('prelabel_stale');
    expect((error as ApiError).message).toMatch(/다시 불러왔습니다/);
  });
});
