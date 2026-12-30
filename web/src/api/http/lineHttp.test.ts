import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpLine } from './lineHttp';

function setup(respond: (key: string) => Response | unknown) {
  const calls: { method: string; url: string; body?: unknown; headers: Headers }[] = [];
  const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      headers: new Headers(init.headers),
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
    const run = await line.startWatch('p1', {
      folder: 'camera',
      publication: 'marker',
      folderMark: 'input',
      copyTo: 'copies',
      copyToMark: 'output',
    });
    expect(run.id).toBe('run1');
    expect(calls[0]).toMatchObject({
      method: 'POST',
      url: '/projects/p1/models/m1/inspections/watch',
      body: {
        folder: 'camera',
        publication: 'marker',
        folderMark: 'input',
        copyTo: 'copies',
        copyToMark: 'output',
      },
    });
    expect(calls[1]?.url).toBe('/projects/p1/inspections/run1');
  });

  it('라인 키는 발급 번호와 원문을 모두 확인하며 불완전한 응답을 표시하지 않는다', async () => {
    const id = 'a'.repeat(32),
      key = '7'.repeat(41) + '_-';
    const settings = { name: '상부', monitor: false };
    const { line } = setup(() => ({ id, key }));
    await expect(line.createInferenceKey('p', settings)).resolves.toEqual({ id, key });
    for (const body of [
      null,
      {},
      [],
      { id },
      { key },
      { id: [id], key },
      { id, key: [key] },
      { id: id.slice(1), key },
      { id: 'z'.repeat(32), key },
      { id, key: key.slice(1) },
      { id, key: key + '=' },
      { id, key: key.slice(1) + ' ' },
    ]) {
      const { line } = setup(() => body);
      await expect(line.createInferenceKey('p', settings)).rejects.toMatchObject({
        code: 'line_key_unconfirmed',
      });
    }
  });

  it('키 설정은 요청한 이름과 감시 상태가 모두 일치해야 저장을 확인한다', async () => {
    const settings = { name: '상부', monitor: true };
    for (const body of [
      null,
      {},
      [],
      { name: settings.name },
      { monitor: true },
      { ...settings, monitor: 1 },
      { ...settings, monitor: false },
      { ...settings, name: '하부' },
    ]) {
      const { line } = setup(() => body);
      await expect(
        line.configureInferenceKey('p', 'target', settings, 'a'.repeat(64)),
      ).rejects.toMatchObject({ code: 'line_key_unconfirmed' });
    }
  });

  it('회수 확인에는 명시적인 성공 응답이 필요하다', async () => {
    for (const body of [
      null,
      {},
      [],
      true,
      { revoked: false },
      { revoked: 1 },
      { revoked: 'true' },
    ]) {
      const { line } = setup(() => body);
      await expect(line.revokeInferenceKey('p', 'target', 'a'.repeat(64))).rejects.toMatchObject({
        code: 'line_key_unconfirmed',
      });
    }
  });

  it('설정 저장과 회수는 대조한 버전만 머리글에 싣는다', async () => {
    const revision = '1'.repeat(64);
    const settings = { name: '수정할 이름', monitor: true };
    const { line, calls } = setup((key) => (key.startsWith('PUT') ? settings : { revoked: true }));
    await line.configureInferenceKey('p', 'target', settings, revision);
    await line.revokeInferenceKey('p', 'target', revision);
    expect(calls.map((c) => c.headers.get('X-Modu-Line-Key-Revision'))).toEqual([
      revision,
      revision,
    ]);
    expect(calls.map((c) => c.body)).toEqual([settings, undefined]);
  });

  it('라인 입력 재개는 서버가 재개했다고 응답해야 확인한다', async () => {
    const yes = setup(() => true);
    await expect(yes.line.resumeInferenceKey('p', 'key')).resolves.toBeUndefined();
    for (const value of [false, null, {}, [], 1, 'true', { resumed: true }]) {
      const { line } = setup(() => value);
      await expect(line.resumeInferenceKey('p', 'key')).rejects.toMatchObject({
        code: 'line_key_unconfirmed',
      });
    }
  });

  it('일시 정지·재개·키 회수는 서버가 정한 주소로 보낸다', async () => {
    const { line, calls } = setup((key) =>
      key.startsWith('DELETE')
        ? { revoked: true }
        : key.includes('/inference-keys/')
          ? true
          : { id: 'run1' },
    );
    await line.controlWatch('p1', 'run1', 'pause');
    await line.controlWatch('p1', 'run1', 'resume');
    await line.resumeInferenceKey('p1', 'k 1');
    await line.revokeInferenceKey('p1', 'k 1');
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/inspections/run1/watch/pause',
      'POST /projects/p1/inspections/run1/watch/resume',
      'POST /projects/p1/inference-keys/k%201/resume',
      'DELETE /projects/p1/inference-keys/k%201',
    ]);
  });

  it('하루의 시작과 다음 날 시작을 함께 보내고 결정 목록 대신 집계만 받는다', async () => {
    const { line, calls } = setup(() => ({ inspected: 10038 }));
    const result = await line.decisionSummary('p1', {
      start: '2026-11-01T04:00:00.000Z',
      end: '2026-11-02T05:00:00.000Z',
    });
    expect(result.inspected).toBe(10038);
    expect(calls.map((c) => c.url)).toEqual([
      '/projects/p1/decision-summary?start=2026-11-01T04%3A00%3A00.000Z&end=2026-11-02T05%3A00%3A00.000Z',
    ]);
  });

  it('최신순의 다음 쪽과 내보내기 모두 같은 정렬을 보낸다', async () => {
    const { line, calls } = setup((key) =>
      key.includes('format=') ? new Response('item') : { items: [], nextCursor: null },
    );
    const after = { after: 'row-3', newestFirst: true, timeZone: 'Asia/Seoul' };
    await line.listDecisions('p1', after);
    await line.exportDecisions('p1', after, 'csv');
    expect(calls.map((r) => r.headers.get('X-Modu-Timezone'))).toEqual([
      'Asia/Seoul',
      'Asia/Seoul',
    ]);
    expect(calls.map((r) => r.url)).toEqual([
      '/projects/p1/decisions?after=row-3&newestFirst=true',
      '/projects/p1/decisions?format=csv&after=row-3&newestFirst=true',
    ]);
  });

  it('사람이 판정한 사진만 쪽을 나누기 전에 요청한다', async () => {
    const { line, calls } = setup(() => ({ items: [], nextCursor: null }));
    await line.listDecisions('p1', { limit: 20, after: 'd1', reviewedOnly: true });
    expect(calls[0]?.url).toBe('/projects/p1/decisions?after=d1&reviewedOnly=true&limit=20');
  });

  it('결정 기록은 시간 범위와 쪽 표지를 쿼리로 보내고 내보내기는 다음 쪽 머리글을 읽는다', async () => {
    const { line, calls } = setup((key) =>
      key.includes('format=')
        ? new Response('x', { headers: { 'X-Next-Cursor': 'd9', 'X-Record-Count': '1000' } })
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
    expect(out).toMatchObject({ filename: 'decisions.jsonl', nextCursor: 'd9', count: 1000 });
    await line.exportDecisions(
      'p1',
      { search: { q: 'a %', field: 'name', defectType: '', held: true }, after: 'd9', limit: 200 },
      'csv',
    );
    expect(calls[2]?.url).toBe(
      '/projects/p1/decision-search?format=csv&q=a+%25&field=name&defectType=&held=true&after=d9&limit=200',
    );
  });

  it('통보 주소를 끄면 null을 보낸다', async () => {
    const { line, calls } = setup(() => ({ enabled: false }));
    await line.setWebhook('p1', null);
    expect(calls[0]).toMatchObject({ method: 'PUT', body: { url: null } });
  });

  it('영역 확인·해제는 위치와 근거 해시를 보낸다', async () => {
    const { line, calls } = setup(() => ({ id: 3 }));
    await line.reviewRegion('p1', 'run1', 3, 1, 'dismiss', 'a'.repeat(64), null);
    expect(calls[0]).toMatchObject({
      method: 'PUT',
      url: '/projects/p1/inspections/run1/photos/3/regions/1/decision',
      body: { decision: 'dismiss', evidenceHash: 'a'.repeat(64), expectedDecision: null },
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
