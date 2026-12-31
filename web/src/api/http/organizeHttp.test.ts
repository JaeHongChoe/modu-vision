import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpOrganize } from './organizeHttp';

function setup(respond: (key: string, body: unknown) => Response | unknown) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    const body = typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined;
    calls.push({ method, url, ...(body === undefined ? {} : { body }) });
    const out = respond(`${method} ${url}`, body);
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, organize: createHttpOrganize(new Http({ fetch: f })) };
}

const item = (id: string, label: string | null) => ({
  id,
  name: `${id}.png`,
  thumbnailUrl: `/api/v2/projects/p1/photos/${id}/thumbnail`,
  label,
  split: null,
  revision: 2,
});

describe('자료 정리 어댑터', () => {
  it('맡김 되돌리기는 여러 명의 이전 맡김을 작업 번호로 한 번에 요청한다', async () => {
    const { organize, calls } = setup(() => ({ photos: 2, previous: [] }));
    await organize.assign('p1', { ids: ['a', 'b'] }, 'u1', true);
    await organize.undoAssignment('p1', '1'.repeat(32));
    expect(calls).toEqual([
      {
        method: 'POST',
        url: '/projects/p1/photo-organize/assign?prepareUndo=true',
        body: { selection: { ids: ['a', 'b'] }, person: 'u1' },
      },
      {
        method: 'POST',
        url: '/projects/p1/photo-organize/assign',
        body: { undoRevision: '1'.repeat(32) },
      },
    ]);
  });
  it('칸 방식은 맞는 사진을 쪽마다 이어 받고, 모든 id와 이름표는 첫 쪽에서만 받는다', async () => {
    const { organize, calls } = setup((_, body) => {
      const cursor = (body as { cursor: string | null }).cursor;
      return cursor
        ? {
            total: 9,
            matched: 3,
            ids: null,
            labels: null,
            items: [item('p3', null)],
            nextCursor: null,
          }
        : {
            total: 9,
            matched: 3,
            ids: ['p1', 'p2', 'p3'],
            labels: ['양품', '불량', null],
            items: [item('p1', '양품'), item('p2', '불량')],
            nextCursor: 'c1',
          };
    });
    const match = await organize.search('p1', { tags: ['긁힘'] }, { withPhotos: true });
    expect(match).toMatchObject({ total: 9, matched: 3, ids: ['p1', 'p2', 'p3'] });
    expect(match.labelOf).toEqual({ p1: '양품', p2: '불량', p3: null });
    expect(Object.keys(match.photos)).toEqual(['p1', 'p2', 'p3']);
    expect(match.photos.p1).toMatchObject({ file: 'p1.png', revision: 2 });
    expect(calls.map((c) => c.body)).toEqual([
      { order: 'name', filter: { tags: ['긁힘'] }, cursor: null, limit: 500, withIds: true },
      { order: 'name', filter: { tags: ['긁힘'] }, cursor: 'c1', limit: 500, withIds: false },
    ]);
  });

  it('검출·분할은 id만 받는다 (사진은 편집기가 이미 받아 둔다)', async () => {
    const { organize, calls } = setup(() => ({
      total: 4,
      matched: 1,
      ids: ['p4'],
      labels: [null],
      items: [],
      nextCursor: null,
    }));
    const match = await organize.search('p1', { q: 'x' }, { withPhotos: false });
    expect(match.ids).toEqual(['p4']);
    expect(match.photos).toEqual({});
    expect(calls).toHaveLength(1);
    expect(calls[0]?.body).toMatchObject({ order: 'name', limit: 0, withIds: true });
  });

  it('편집·저장한 시점·CSV는 서버가 정한 주소로 보내고 내려받은 파일 이름을 머리글에서 읽는다', async () => {
    const { organize, calls } = setup((key) =>
      key.endsWith('/export')
        ? new Response('x', {
            headers: {
              'Content-Disposition': `attachment; filename="snapshot.csv"; filename*=UTF-8''${encodeURIComponent('1차_검토')}.csv`,
            },
          })
        : key.startsWith('DELETE')
          ? new Response(null, { status: 204 })
          : key.endsWith('/snapshots') && key.startsWith('GET')
            ? { items: [] }
            : { photos: 2 },
    );
    await organize.applyInfo('p1', { selection: { ids: ['a'] }, addTags: ['긁힘'] });
    await organize.summary('p1', { filter: { lot: 'L1' } });
    expect(await organize.listSnapshots('p1')).toEqual([]);
    await organize.deleteSnapshot('p1', 's 1');
    const file = await organize.exportSnapshot('p1', 's1');
    expect(file.filename).toBe('1차_검토.csv');
    await organize.importInfoCsv('p1', new File(['파일,LOT\n'], 'info.csv'), false);
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/photo-organize/apply',
      'POST /projects/p1/photo-organize/summary',
      'GET /projects/p1/snapshots',
      'DELETE /projects/p1/snapshots/s%201',
      'GET /projects/p1/snapshots/s1/export',
      'POST /projects/p1/photo-organize/csv?apply=false',
    ]);
    expect(calls[1]?.body).toEqual({ selection: { filter: { lot: 'L1' } } });
  });

  it('칸 방식의 수·쪽·번호는 칸을 서버 이름표 이름으로 보내고, 단일 설치의 맡길 사람은 null이다', async () => {
    const { organize, calls } = setup((key, body) => {
      if (key.startsWith('GET ') && key.includes('/people'))
        return new Response(
          JSON.stringify({ code: 'team_required', message: '팀 서버에서만 씁니다.' }),
          { status: 409 },
        );
      const b = body as { bin?: string; withIds?: boolean; bins?: boolean };
      if (b.bins) return { total: 9, matched: 4, binCounts: { 양품: 3, '': 1 }, items: [] };
      if (b.withIds) return { total: 9, matched: 1, ids: ['p9'], items: [] };
      return { total: 9, matched: 3, items: [item('p1', '양품')], nextCursor: null };
    });
    expect(await organize.countBins('p1', { q: 'a' })).toEqual({
      total: 9,
      matched: 4,
      bins: { 양품: 3, '': 1 },
    });
    expect((await organize.binPhotos('p1', { q: 'a' }, 'l:양품', 60)).map((p) => p.id)).toEqual([
      'p1',
    ]);
    expect(await organize.binIds('p1', { q: 'a' }, 'unlabeled')).toEqual(['p9']);
    expect(calls.map((c) => c.body)).toEqual([
      { order: 'name', filter: { q: 'a' }, limit: 0, bins: true },
      { order: 'name', filter: { q: 'a' }, bin: '양품', cursor: null, limit: 60 },
      { order: 'name', filter: { q: 'a' }, bin: '', limit: 0, withIds: true },
    ]);
    expect(await organize.people('p1')).toBeNull();
  });
});
