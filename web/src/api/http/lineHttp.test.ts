import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpLine } from './lineHttp';

function setup(respond: (key: string) => Response | unknown) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
    });
    const out = respond(`${method} ${url}`);
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, line: createHttpLine(new Http({ fetch: f }), async () => 'm1') };
}

describe('생산 라인 어댑터', () => {
  it('감시는 사용 중인 모델로 시작하고 접수한 검사를 읽어 돌려준다', async () => {
    const { line, calls } = setup((key) =>
      key.startsWith('POST') ? { id: 'run1' } : { id: 'run1', state: 'running', watch: {} },
    );
    const run = await line.startWatch('p1', { folder: 'camera', publication: 'marker' });
    expect(run.id).toBe('run1');
    expect(calls[0]).toMatchObject({
      method: 'POST',
      url: '/projects/p1/models/m1/inspections/watch',
      body: { folder: 'camera', publication: 'marker' },
    });
    expect(calls[1]?.url).toBe('/projects/p1/inspections/run1');
  });

  it('일시 정지·재개·키 회수는 서버가 정한 주소로 보낸다', async () => {
    const { line, calls } = setup(() => ({ id: 'run1' }));
    await line.controlWatch('p1', 'run1', 'pause');
    await line.controlWatch('p1', 'run1', 'resume');
    await line.revokeInferenceKey('p1', 'k 1');
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/inspections/run1/watch/pause',
      'POST /projects/p1/inspections/run1/watch/resume',
      'DELETE /projects/p1/inference-keys/k%201',
    ]);
  });

  it('결정 기록은 시간 범위와 쪽 표지를 쿼리로 보내고 내보내기는 다음 쪽 머리글을 읽는다', async () => {
    const { line, calls } = setup((key) =>
      key.includes('format=')
        ? new Response('x', { headers: { 'X-Next-Cursor': 'd9' } })
        : { items: [], nextCursor: null },
    );
    await line.listDecisions('p1', {
      start: '2026-12-01T00:00:00.000Z',
      end: '2026-12-02T00:00:00.000Z',
      after: 'd1',
      limit: 50,
    });
    expect(calls[0]?.url).toBe(
      '/projects/p1/decisions?start=2026-12-01T00%3A00%3A00.000Z&end=2026-12-02T00%3A00%3A00.000Z&after=d1&limit=50',
    );
    const out = await line.exportDecisions('p1', { limit: 1000 }, 'jsonl');
    expect(calls[1]?.url).toBe('/projects/p1/decisions?format=jsonl&limit=1000');
    expect(out).toMatchObject({ filename: 'decisions.jsonl', nextCursor: 'd9' });
  });

  it('통보 주소를 끄면 null을 보낸다', async () => {
    const { line, calls } = setup(() => ({ enabled: false }));
    await line.setWebhook('p1', null);
    expect(calls[0]).toMatchObject({ method: 'PUT', body: { url: null } });
  });

  it('영역 확인·해제는 위치와 근거 해시를 보낸다', async () => {
    const { line, calls } = setup(() => ({ id: 3 }));
    await line.reviewRegion('p1', 'run1', 3, 1, 'dismiss', 'a'.repeat(64));
    expect(calls[0]).toMatchObject({
      method: 'PUT',
      url: '/projects/p1/inspections/run1/photos/3/regions/1/decision',
      body: { decision: 'dismiss', evidenceHash: 'a'.repeat(64) },
    });
  });

  it('키 목록은 서버의 items를 그대로 읽고 통보는 상태·시험 전송을 서버 주소로 보낸다', async () => {
    const { line, calls } = setup((key) => {
      if (key === 'GET /projects/p1/inference-keys')
        return {
          items: [
            {
              id: 'k1',
              createdBy: 'admin',
              createdAt: '2026-12-02T00:00:00Z',
              scope: 'line_inference',
              lastUsedAt: null,
              useCount: 0,
              revoked: false,
            },
          ],
        };
      if (key === 'GET /projects/p1/decision-webhook')
        return { enabled: true, url: 'https://mes.example/q', pendingCount: 2, attempts: [] };
      return { deliveryId: 7 };
    });
    expect((await line.listInferenceKeys('p1'))[0]).toMatchObject({ id: 'k1', revoked: false });
    expect(await line.getWebhook('p1')).toMatchObject({ pendingCount: 2 });
    expect(await line.testWebhook('p1')).toEqual({ deliveryId: 7 });
    expect(calls.at(-1)).toMatchObject({
      method: 'POST',
      url: '/projects/p1/decision-webhook/test',
    });
  });
});
