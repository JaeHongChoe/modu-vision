import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpSite } from './siteHttp';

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
  return { calls, site: createHttpSite(new Http({ fetch: f }), async () => 'm1') };
}

describe('관리 · 감시 폴더와 첫 화면 요약', () => {
  it('등록·이름 변경·해제를 서버 주소로 보내고, 해제의 빈 204 응답을 받는다', async () => {
    const row = { id: 'f 1', name: '2라인 입고', input: '/srv/in', output: null, issues: {} };
    const { site, calls } = setup((key) =>
      key.startsWith('DELETE') ? new Response(null, { status: 204 }) : row,
    );
    await site.addServerFolder({ name: '2라인 입고', input: '/srv/in' });
    await site.renameServerFolder('f 1', '2라인');
    await expect(site.removeServerFolder('f 1')).resolves.toBeUndefined();
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /server/inspection-folders',
      'PATCH /server/inspection-folders/f%201',
      'DELETE /server/inspection-folders/f%201',
    ]);
    expect(calls[0]?.body).toEqual({ name: '2라인 입고', input: '/srv/in', output: null });
    expect(calls[1]?.body).toEqual({ name: '2라인' });
  });

  it('서버의 거절은 code와 문장으로 돌려준다', async () => {
    const { site } = setup(
      () =>
        new Response(
          JSON.stringify({ code: 'folder_in_use', message: '실시간 검사가 사용하는 폴더입니다.' }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
    );
    await expect(site.removeServerFolder('f1')).rejects.toMatchObject({ code: 'folder_in_use' });
  });

  it('첫 화면 요약은 items를 그대로 준다', async () => {
    const item = { projectId: 'p1', nextAction: 'review_inspection', reviewRunId: 'r1' };
    const { site, calls } = setup(() => ({ items: [item] }));
    expect(await site.getHome?.()).toEqual([item]);
    expect(calls[0]?.url).toBe('/home');
  });
});
