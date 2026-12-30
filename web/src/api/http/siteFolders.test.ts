import { describe, expect, it } from 'vitest';
import { AllowedFolderInUse, WithdrawnCopiesRemain } from '../types';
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

describe('관리 · 서버 폴더와 첫 화면 요약', () => {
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

  it('복사 폴더의 확인은 본문 없이 보낸다', async () => {
    const row = { id: 'f 1', name: '2라인', input: null, output: '/srv/out', issues: {} };
    const { site, calls } = setup(() => ({ ...row, outputMark: 'confirmed' }));
    await expect(site.confirmServerFolder('f 1', 'r1')).resolves.toMatchObject({
      outputMark: 'confirmed',
    });
    expect(calls).toEqual([
      { method: 'POST', url: '/server/inspection-folders/f%201/confirm-output' },
    ]);
    await site.confirmServerFolder('f 1', 'r1', 'actual');
    expect(calls.at(-1)?.url).toBe(
      '/server/inspection-folders/f%201/confirm-output?expectedDirectory=actual',
    );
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

  it('등록할 수 있는 경로의 추가는 다시 입력한 비밀번호를 함께 보내고, 해제는 빈 204를 받는다', async () => {
    const row = { id: 'r 1', path: '/srv/line', fixed: false, writable: true };
    const { site, calls } = setup((key) =>
      key.startsWith('DELETE') ? new Response(null, { status: 204 }) : row,
    );
    await expect(
      site.addAllowedFolder({ path: '/srv/line', password: '비밀번호', orderRevision: 'one' }),
    ).resolves.toEqual(row);
    await site.addAllowedFolder({
      path: '/srv/line',
      password: '비밀번호',
      orderRevision: 'two',
      pendingId: 'old',
    });
    await expect(site.removeAllowedFolder('r 1')).resolves.toBeUndefined();
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /server/inspection-folders/roots',
      'POST /server/inspection-folders/roots',
      'DELETE /server/inspection-folders/roots/r%201',
    ]);
    expect(calls[0]?.body).toEqual({
      path: '/srv/line',
      password: '비밀번호',
      orderRevision: 'one',
    });
    expect(calls[1]?.body).toEqual({
      path: '/srv/line',
      password: '비밀번호',
      orderRevision: 'two',
      pendingId: 'old',
    });
  });

  it('쓰는 곳이 있어 해제를 거절하면 등록 폴더와 실행 중인 검사를 목록으로 돌려준다', async () => {
    const details = {
      folders: ['2라인 입고'],
      inspections: [{ project: '외관 검사', watch: true, folders: ['2라인 입고'] }],
    };
    const { site } = setup(
      () =>
        new Response(
          JSON.stringify({
            code: 'allowed_folder_in_use',
            message: '쓰는 곳이 있습니다.',
            details,
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
    );
    const error = await site.removeAllowedFolder('r1').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(AllowedFolderInUse);
    expect(error).toMatchObject({ code: 'allowed_folder_in_use', ...details });
  });

  it('합격 사본이 남아 해제를 거절하면 목록을 돌려주고, 그 목록과 처리 내용으로 해제한다', async () => {
    const items = [
      {
        project: '외관 검사',
        projectId: 'p1',
        run: 'run-1',
        photoId: 4,
        file: 'run-1-4-part.png',
        name: 'part.png',
        folder: '2라인 입고',
        at: '2026-12-22T00:00:00+00:00',
      },
    ];
    const { site } = setup((key) =>
      key.startsWith('DELETE')
        ? new Response(
            JSON.stringify({
              code: 'withdrawn_copies_remain',
              message: '사본이 남아 있습니다.',
              details: { count: 1, items, copies: 'seen' },
            }),
            { status: 409, headers: { 'Content-Type': 'application/json' } },
          )
        : new Response(null, { status: 204 }),
    );
    const error = await site.removeServerFolder('f1').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(WithdrawnCopiesRemain);
    expect(error).toMatchObject({ code: 'withdrawn_copies_remain', items, copies: 'seen' });
    await expect(
      site.releaseServerFolder('f1', { password: 'x', statement: '꺼냈습니다.', copies: 'seen' }),
    ).resolves.toBeUndefined();
  });

  it('첫 쪽을 읽고 등록이 해제되면 빈 마지막 쪽도 대조하고 첫 쪽을 다시 읽는다', async () => {
    const items = Array.from({ length: 101 }, (_, n) => ({
      id: String(n),
      name: String(n),
      issues: n === 100 ? { output: '연결 끊김' } : {},
    }));
    const roots = ['/'];
    const path = 'GET /server/inspection-folders';
    let calls = 0;
    const { site } = setup((key) => {
      calls++;
      expect(key).toBe(path + (calls % 2 === 0 ? '?offset=100' : ''));
      return {
        roots,
        orderRevision: calls === 1 ? 'first' : 'second',
        items: calls % 2 === 0 ? [] : calls === 1 ? items.slice(0, 100) : items.slice(1),
      };
    });
    const actual = await site.listServerFolders();
    expect(actual.items).toEqual(items.slice(1));
    expect(actual.roots).toEqual(roots);
    expect(calls).toBe(4);
  });

  it('등록이 그대로면 모든 쪽과 마지막 폴더의 상태를 보인다', async () => {
    const items = Array.from({ length: 101 }, (_, n) => ({
      id: String(n),
      name: String(n),
      issues: n === 100 ? { input: '연결 끊김' } : {},
    }));
    const { site, calls } = setup((key) => ({
      roots: ['/'],
      orderRevision: 'same',
      items: key.includes('?offset=100') ? items.slice(100) : items.slice(0, 100),
    }));
    expect((await site.listServerFolders()).items).toEqual(items);
    expect(calls).toHaveLength(2);
  });

  it.each(['revision', 'duplicate', 'missing'])(
    '거듭 바뀌는 등록이나 중복된 쪽은 부분 목록을 반환하지 않는다 (%s)',
    async (kind) => {
      const items = Array.from({ length: 100 }, (_, n) => ({
        id: String(n),
        name: String(n),
        issues: {},
      }));
      let count = 0;
      const { site } = setup((key) => {
        count++;
        return {
          roots: ['/'],
          orderRevision:
            kind === 'missing' ? undefined : kind === 'revision' ? String(count) : 'same',
          items: key.includes('?offset=100') ? [items[0]] : items,
        };
      });
      await expect(site.listServerFolders()).rejects.toMatchObject({ code: 'folder_list_changed' });
      expect(count).toBe(4);
    },
  );

  it('첫 화면 요약은 items를 그대로 준다', async () => {
    const item = { projectId: 'p1', nextAction: 'review_inspection', reviewRunId: 'r1' };
    const storageWarning = {
      message: '저장 공간이 부족합니다.',
      freeBytes: 1,
      minimumFreeBytes: 10,
    };
    const { site, calls } = setup(() => ({ items: [item], storageWarning }));
    expect(await site.getHome?.()).toEqual({ items: [item], trainingDevice: null, storageWarning });
    expect(calls[0]?.url).toBe('/home?limit=500');
  });

  it('요약이 빠진 프로젝트도 한 자리로 세어 103번째 프로젝트까지 읽는다', async () => {
    const rows = Array.from({ length: 103 }, (_, id) => ({ projectId: String(id) }));
    const { site, calls } = setup((key) =>
      key.includes('offset=100')
        ? { places: 3, items: rows.slice(100) }
        : { places: 100, items: rows.slice(1, 100) },
    );
    expect((await site.getHome?.())?.items).toEqual(rows.slice(1));
    expect(calls.map((call) => call.url)).toEqual([
      '/home?limit=500',
      '/home?offset=100&limit=500',
    ]);
  });

  it('세지 못한 프로젝트를 이름과 함께 주고, 그 자리까지 세어 다음 쪽을 읽는다', async () => {
    const row = (n: number) => ({ projectId: String(n), name: String(n) });
    const busy = row(499);
    const { site, calls } = setup((key) =>
      key.includes('offset=500')
        ? { items: [row(500)], uncounted: [] }
        : { items: Array.from({ length: 499 }, (_, n) => row(n)), uncounted: [busy] },
    );
    const home = await site.getHome?.();
    expect(home?.items).toHaveLength(500);
    expect(home?.uncounted).toEqual([busy]);
    expect(calls).toHaveLength(2);
  });

  it('목록이 밀리면 뒤쪽의 집계와 미집계가 모두 앞쪽을 대체한다', async () => {
    const row = (n: number) => ({ projectId: String(n), name: String(n) });
    const { site } = setup((key) =>
      key.includes('offset=500')
        ? { items: [row(498)], uncounted: [row(0), row(499)] }
        : {
            items: Array.from({ length: 498 }, (_, n) => row(n)),
            uncounted: [row(498), row(499)],
          },
    );
    const home = await site.getHome?.();
    expect(home?.items.map((p) => p.projectId)).toEqual(
      Array.from({ length: 498 }, (_, n) => String(n + 1)),
    );
    expect(home?.uncounted).toEqual(expect.arrayContaining([row(499), row(0)]));
    expect(home?.uncounted).toHaveLength(2);
  });

  it('같은 응답의 미집계를 우선하고 다음 조회에서 집계가 돌아오면 새 수를 쓴다', async () => {
    const project = { projectId: 'p', name: '검사' };
    const counted = { ...project, awaitingReviewCount: 5 };
    const pages = [
      { items: [counted], uncounted: [project] },
      { items: [{ ...counted, awaitingReviewCount: 0 }] },
    ];
    const { site } = setup(() => pages.shift());
    const first = await site.getHome?.();
    expect(first?.items).toEqual([]);
    expect(first?.uncounted).toEqual([project]);
    const next = await site.getHome?.();
    expect(next?.items).toEqual([{ ...counted, awaitingReviewCount: 0 }]);
    expect(next?.uncounted).toBeUndefined();
  });
});
