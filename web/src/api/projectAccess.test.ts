import { describe, expect, it } from 'vitest';
import { projectAccessHttp, type Snapshot } from './projectAccess';
import { Http } from './http/client';

function fixture(change?: (later: Snapshot) => void) {
  const sent: (string | null)[] = [];
  const people = Array.from({ length: 101 }, (_, index) => ({
    username: '작업자 ' + index,
    userId: String(index),
    role: 'viewer' as const,
    usesDefault: true,
  }));
  const fetch = (async (path, init) => {
    if (init?.method === 'PUT') {
      sent.push(new Headers(init.headers).get('X-MV-Access-Review'));
      return Response.json({});
    }
    const offset = String(path).includes('offset=100') ? 100 : 0;
    const page: Snapshot = {
      mode: 'team',
      owner: null,
      defaultRole: 'viewer',
      users: people.slice(offset, offset + 100),
      losingAccess: people.slice(offset, offset + 100).map((u) => u.userId),
    };
    if (offset) change?.(page);
    return Response.json(page);
  }) as typeof globalThis.fetch;
  return { api: projectAccessHttp(new Http({ fetch })), sent };
}

describe('합격 사본 확인 이력', () => {
  it('사람 수와 관계없이 이력의 마지막 쪽까지 읽고 사본 기록만 최신순으로 보여 준다', async () => {
    const sent: string[] = [];
    const record = {
      event: 'pass_copy_acknowledged',
      actor: '담당자',
      at: '2026-12-01T14:50:00Z',
      note: '다음 공정에서 회수했습니다.',
      items: [{ run: 'inspection', photoId: 2 }],
    };
    const fetch = (async (path) => {
      sent.push(String(path));
      const history = String(path).includes('offset=500')
        ? [{ ...record, at: '2026-12-01T15:10:00Z', items: [{ run: 'inspection', photoId: 7 }] }]
        : [record, ...Array.from({ length: 499 }, () => ({ event: 'assign' }))];
      return Response.json({ users: [], history });
    }) as typeof globalThis.fetch;
    const api = projectAccessHttp(new Http({ fetch }));
    const rows = await api.passCopyHistory!('p');
    expect(sent).toHaveLength(2);
    expect(rows.map((r) => r.items[0]?.photoId)).toEqual([7, 2]);
    expect(rows[1]).toMatchObject(record);
  });

  it('이력을 받지 못했거나 사본 번호가 없으면 확인 기록이 없는 것으로 표시하지 않는다', async () => {
    for (const page of [{ users: [] }, { history: [{ event: 'pass_copy_acknowledged' }] }]) {
      const fetch = async () => Response.json(page);
      const api = projectAccessHttp(new Http({ fetch }));
      await expect(api.passCopyHistory!('p')).rejects.toThrow(/확인 이력/);
    }
  });
});

describe('프로젝트 설정의 명단 대조', () => {
  it('첫 쪽 이후의 권한도 대조해 기본 역할과 개별 역할, 소유권 이전에 보낸다', async () => {
    const { api, sent } = fixture();
    const s = await api.members('p');
    expect(s.users).toHaveLength(101);
    expect(s.losingAccess).toHaveLength(101);
    expect(s.revision).toMatch(/^[a-f0-9]{64}$/);
    await api.change('p', { mode: 'team', defaultRole: 'inspector' }, s.revision);
    await api.assign('p', { userId: '100', role: 'inspector' }, s.revision);
    await api.transferOwnership!('p', '100', s.revision);
    expect(sent).toEqual([s.revision, s.revision, s.revision]);
    const later = fixture((page) => {
      page.users[0]!.usesDefault = false;
    });
    expect((await later.api.members('p')).revision).not.toBe(s.revision);
    await expect(api.transferOwnership!('p', '100', undefined)).rejects.toMatchObject({
      code: 'revision_changed',
    });
    expect(sent).toHaveLength(3);
  });
  it('페이지 사이에 사용자가 중복되거나 소유자가 바뀌면 명단을 확정하지 않는다', async () => {
    const repeated = fixture((page) => {
      page.users[0]!.userId = '99';
    });
    const changed = fixture((page) => {
      page.owner = '바뀐 소유자';
    });
    for (const { api, sent } of [repeated, changed]) {
      await expect(api.members('p')).rejects.toMatchObject({ code: 'revision_changed' });
      expect(sent).toHaveLength(0);
    }
  });
});

it('현재 비율의 누락이나 형식 오류를 두 번째 확인 해제로 간주하지 않는다', async () => {
  const rate = (body: unknown) => {
    const fetch = async () => Response.json(body);
    return projectAccessHttp(new Http({ fetch })).checkSettings!('p');
  };
  for (const secondCheckPercent of [0, 35, 100]) {
    await expect(rate({ secondCheckPercent })).resolves.toEqual({ secondCheckPercent });
  }
  for (const invalid of [
    null,
    {},
    ...[null, '0', false, -1, 101, 3.4].map((secondCheckPercent) => ({ secondCheckPercent })),
  ]) {
    await expect(rate(invalid)).rejects.toMatchObject({ code: 'invalid_second_check' });
  }
});

it('오늘은 프로젝트 수와 관계없이 한 번만 읽고 빈 목록과 실패를 나눈다', async () => {
  const ids = Array.from({ length: 610 }, (_, i) => 'p' + i);
  const sent: string[] = [];
  const first = { id: 'photo/a', kind: 'photo', group: { total: 240 } };
  const last = { id: 'photo/b', kind: 'photo', group: { total: 7 } };
  const fetch = (async (path) => {
    sent.push(String(path));
    return Response.json({
      items: [first],
      counts: { photo: 240 },
      otherProjects: { p1: [], p609: [last] },
      unavailable: { p2: 'review_origin_missing' },
    });
  }) as typeof globalThis.fetch;
  const api = projectAccessHttp(new Http({ fetch }));
  await expect(api.today([])).resolves.toEqual({ groups: {}, unavailable: {} });
  const today = await api.today(ids);
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatch(/\/projects\/p0\/review\?summary=true&includeOtherProjects=true$/);
  expect(today.groups).toEqual({ p0: [first], p1: [], p609: [last] });
  expect(today.unavailable).toEqual({ p2: 'review_origin_missing' });
});

it('오늘과 작업 목록의 요약과 쪽에서 사유별 보류를 그대로 받고 이전 응답도 읽는다', async () => {
  const modelStops = [{ projectId: 'p', reason: 'model_not_designated', count: 7, page: 'model' }];
  const modelWarnings = { p: 'model_files_unconfirmed' };
  for (const reply of [{ items: [], modelStops }, { items: [], modelWarnings }, { items: [] }]) {
    const api = projectAccessHttp(new Http({ fetch: async () => Response.json(reply) }));
    const today = await api.today(['p']);
    expect(today.groups).toEqual({ p: [] });
    expect(today.modelStops).toEqual(reply.modelStops);
    expect(today.modelWarnings).toEqual(reply.modelWarnings);
    for (const options of [{ summary: true }, { page: { offset: 0, limit: 10 } }]) {
      const queue = await api.queue('p', options);
      expect(queue.items).toEqual([]);
      expect(queue.modelStops).toEqual(reply.modelStops);
      expect(queue.modelWarnings).toEqual(reply.modelWarnings);
    }
  }
});
