import { expect, it } from 'vitest';
import { Http } from './client';
import { createHttpApi } from './index';

it('오늘 요약을 중지하면 남은 쪽도 중지하고 일부 장수를 합계로 반환하지 않는다', async () => {
  const controller = new AbortController();
  const pages: number[] = [];
  const api = createHttpApi({
    fetch: async (input, options) => {
      const offset = Number(new URLSearchParams(String(input).split('?')[1]).get('offset') ?? 0);
      pages.push(offset);
      if (offset) {
        controller.abort();
        if (options?.signal?.aborted) throw new Error('중지');
        return Response.json({ items: [] });
      }
      return Response.json({
        items: Array.from({ length: 100 }, (_, id) => ({ projectId: String(id) })),
      });
    },
  });
  await expect(api.site?.getHome?.(controller.signal)).rejects.toThrow();
  expect(pages).toEqual([0, 100]);
});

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

it('오늘은 첫 다섯 프로젝트로 열기를 준비하고 마지막 쪽까지 이어 받는다', async () => {
  const controller = new AbortController();
  const steps: string[] = [];
  const items = Array.from({ length: 511 }, (_, i) => ({
    id: String(i),
    name: String(i),
    task: 'classification',
    photoCount: 0,
    labels: [],
  }));
  const api = createHttpApi({
    fetch: async (input, options) => {
      const params = new URLSearchParams(String(input).split('?')[1]);
      const offset = Number(params.get('offset') ?? 0);
      const limit = Number(params.get('limit') ?? 100);
      steps.push(`읽기 ${offset} ${limit}`);
      expect(options?.signal).toBe(controller.signal);
      return Response.json({ items: items.slice(offset, offset + limit) });
    },
  });
  const projects = await api.listProjects({
    signal: controller.signal,
    first: (page) => steps.push('열기 ' + page.map((p) => p.id).join(' ')),
  });
  expect(steps).toEqual(['읽기 0 5', '열기 0 1 2 3 4', '읽기 5 500', '읽기 505 500']);
  expect(projects.map((p) => p.id)).toEqual(items.map((p) => p.id));
});

it.each([
  { total: 200, maximum: 500, offsets: [0, 100, 200], summary: [0] },
  { total: 262, maximum: 500, offsets: [0, 100], summary: [0] },
  { total: 601, maximum: 500, offsets: [0, 100, 600], summary: [0, 500] },
  { total: 262, maximum: 100, offsets: [0, 100, 200], summary: [0, 100, 200] },
])(
  '오늘 목록을 빠짐없이 읽습니다 (전체 $total, 한 번에 최대 $maximum)',
  async ({ total, maximum, offsets, summary }) => {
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
    expect(calls).toEqual(summary);
  },
);

const notice = (projectId: string | null, noticeKey = `알림 ${projectId}`) => ({
  noticeKey,
  projectId,
  name: projectId && `${projectId} 검사`,
  since: '2026-12-23T08:00:00Z',
  reason: 'project_settings_unreadable',
  message: '관리자가 백업에서 프로젝트 설정을 복원해야 합니다.',
  inspections: [],
});
const homeOf = async (...pages: { size: number; stoppedProjects?: unknown[] }[]) => {
  const offsets: number[] = [];
  const api = createHttpApi({
    fetch: async (input) => {
      const offset = Number(new URLSearchParams(String(input).split('?')[1]).get('offset') ?? 0);
      const { size, ...rest } = pages[offsets.length]!;
      offsets.push(offset);
      const items = Array.from({ length: size }, (_, i) => ({ projectId: String(offset + i) }));
      return Response.json({ items, ...rest });
    },
  });
  const home = await api.site!.getHome!();
  expect(offsets).toHaveLength(pages.length);
  return home.stoppedProjects;
};

it('오늘 요약은 멈춘 프로젝트의 알림을 함께 준다', async () => {
  expect(await homeOf({ size: 1, stoppedProjects: [notice('멈춤')] })).toEqual([notice('멈춤')]);
});

it('오늘 요약은 뒤쪽에만 있는 멈춘 프로젝트의 알림도 준다', async () => {
  expect(
    await homeOf(
      { size: 100, stoppedProjects: [] },
      { size: 0, stoppedProjects: [notice('멈춤')] },
    ),
  ).toEqual([notice('멈춤')]);
});

it('쪽을 읽는 사이에 멈춘 프로젝트가 돌아와 목록이 밀려도 프로젝트는 한 번씩만 준다', async () => {
  const ids = Array.from({ length: 105 }, (_, i) => String(i));
  const read = [ids.slice(1, 101), ids.slice(100)];
  const api = createHttpApi({
    fetch: async () => Response.json({ items: read.shift()!.map((projectId) => ({ projectId })) }),
  });
  const { items } = await api.site!.getHome!();
  expect(items.map((p) => p.projectId)).toEqual(ids.slice(1));
});

it('여러 쪽에 온 한 프로젝트의 알림은 이름을 알 수 없어도 한 번만, 다른 프로젝트의 알림은 내용이 같아도 따로 준다', async () => {
  const [a, b] = [notice(null, 'a'), notice(null, 'b')];
  const later = { ...a, since: '2026-12-23T09:00:00Z' };
  expect(
    await homeOf(
      { size: 100, stoppedProjects: [notice('가'), a] },
      { size: 3, stoppedProjects: [b, later, notice('가'), notice('나')] },
    ),
  ).toEqual([notice('가'), later, b, notice('나')]);
});

it('읽지 못한 번호도 다음 검사 목록을 요청할 때 한 줄로 센다', async () => {
  const offsets: number[] = [];
  const numbers = Array.from({ length: 220 }, (_, i) => String(i + 1));
  const broken = ['30', '190'];
  const api = createHttpApi({
    fetch: async (input) => {
      const offset = Number(new URLSearchParams(String(input).split('?')[1]).get('offset') ?? 0);
      offsets.push(offset);
      const page = numbers.slice(offset, offset + 100);
      return Response.json({
        items: page.filter((id) => !broken.includes(id)).map((id) => ({ id })),
        unreadable: page.filter((id) => broken.includes(id)),
      });
    },
  });
  const missing: string[] = [];
  const runs = await api.listInspections('p', 'available', (ids) => missing.push(...ids));
  expect(offsets).toEqual([0, 100, 200]);
  expect(missing).toEqual(broken);
  expect(runs.map((run) => run.id)).toEqual(numbers.filter((id) => !broken.includes(id)));
});
