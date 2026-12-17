import { expect, it } from 'vitest';
import { Http } from './client';
import { createHttpApi } from './index';

it('keeps existing filters and reads the remainder of a project collection', async () => {
  const calls: string[] = [];
  const http = new Http({
    fetch: async (input) => {
      const url = new URL(String(input), 'https://team.test');
      calls.push(url.search);
      const offset = Number(url.searchParams.get('offset') ?? 0);
      return Response.json({
        items: Array.from({ length: offset ? 1 : 100 }, (_, i) => i + offset),
      });
    },
  });
  const result = await http.collection<{ items: number[] }>('/projects?filter=active');
  expect(result.items).toEqual(Array.from({ length: 101 }, (_, i) => i));
  expect(calls).toEqual(['?filter=active', '?filter=active&offset=100']);
});

it.each([
  { total: 262, maximum: 500, offsets: [0, 100] },
  { total: 601, maximum: 500, offsets: [0, 100, 600] },
  { total: 262, maximum: 100, offsets: [0, 100, 200] },
])(
  '오늘 목록을 빠짐없이 읽습니다 (전체 $total, 한 번에 최대 $maximum)',
  async ({ total, maximum, offsets }) => {
    const ids = Array.from({ length: total }, (_, i) => String(i));
    const calls: number[] = [];
    const api = createHttpApi({
      fetch: async (input) => {
        const [path, query] = String(input).split('?');
        const params = new URLSearchParams(query);
        const offset = Number(params.get('offset') ?? 0);
        const limit = Math.min(maximum, Number(params.get('limit') ?? 100));
        calls.push(offset);
        const items = ids
          .slice(offset, offset + limit)
          .map((id) =>
            path?.endsWith('/home')
              ? { projectId: id }
              : { id, name: id, task: 'classification', photoCount: 0, labels: [] },
          );
        return Response.json({ items });
      },
    });
    expect((await api.listProjects()).map((p) => p.id)).toEqual(ids);
    expect(calls).toEqual(offsets);
    calls.length = 0;
    expect((await api.site?.getHome?.())?.items.map((p) => p.projectId)).toEqual(ids);
    expect(calls).toEqual(offsets);
  },
);
