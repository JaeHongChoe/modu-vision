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
