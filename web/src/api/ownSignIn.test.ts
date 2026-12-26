import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const browser = { cookie: '' };
const token = (value: string | null) => {
  browser.cookie = value === null ? '' : `__Host-mv-csrf=${value}`;
};
const sent: string[] = [];
let who: () => Response;
const other = vi.fn();
const load = async () => {
  vi.resetModules();
  return import('./ownSignIn');
};

beforeEach(() => {
  sent.length = 0;
  other.mockClear();
  who = () => Response.json({ id: 'one' });
  vi.stubGlobal('document', browser);
  vi.stubGlobal('window', { dispatchEvent: (event: Event) => other(event.type) });
  vi.stubGlobal('fetch', async (path: string) => {
    sent.push(path);
    return path === '/api/session/me' ? who() : Response.json({});
  });
  token('a');
});
afterEach(() => vi.unstubAllGlobals());

describe('이 문서의 로그인으로만 보낸다', () => {
  it('로그인 없는 설치와 바뀌지 않은 로그인은 묻지 않고 바로 보낸다', async () => {
    const m = await load();
    token(null);
    await m.ownFetch('/one');
    expect(m.signInIsOwn()).toBe(true);
    token('a');
    m.holdSignIn('one');
    await m.ownFetch('/two');
    expect(sent).toEqual(['/one', '/two']);
  });

  it('다른 사람이 로그인했으면 보내지 않고 알리며, 그 뒤에는 묻지도 않는다', async () => {
    const m = await load();
    m.holdSignIn('one');
    token('b');
    who = () => Response.json({ id: 'two' });
    // 한꺼번에 나가려던 요청은 한 번만 묻는다
    const results = await Promise.allSettled([m.ownFetch('/one'), m.ownFetch('/two')]);
    expect(results.map((r) => r.status)).toEqual(['rejected', 'rejected']);
    expect(sent).toEqual(['/api/session/me']);
    expect(other).toHaveBeenCalledExactlyOnceWith(m.OTHER_PERSON);
    m.closeSignIn();
    await expect(m.ownFetch('/three')).rejects.toThrow();
    // 앞사람이 같은 브라우저에 돌아와도 버린 문서는 다시 보내지 않는다
    token('a');
    await expect(m.ownFetch('/four')).rejects.toThrow();
    expect(sent).toHaveLength(1);
  });

  it('같은 사람이 다른 탭에서 다시 로그인했으면 확인한 뒤 보낸다', async () => {
    const m = await load();
    m.holdSignIn('one');
    token('b');
    await m.ownFetch('/one');
    await m.ownFetch('/two');
    expect(sent).toEqual(['/api/session/me', '/one', '/two']);
    expect(other).not.toHaveBeenCalled();
  });

  it('누구인지 확인하지 못하면 보내지 않고, 끝난 로그인은 요청의 답으로 알게 한다', async () => {
    const m = await load();
    m.holdSignIn('one');
    token('b');
    who = () => new Response(null, { status: 503 });
    await expect(m.ownFetch('/one')).rejects.toThrow();
    who = () => {
      throw new TypeError('offline');
    };
    await expect(m.ownFetch('/one')).rejects.toThrow();
    who = () => new Response(null, { status: 401 });
    await m.ownFetch('/one');
    token(null);
    await m.ownFetch('/two');
    expect(sent.filter((path) => path !== '/api/session/me')).toEqual(['/one', '/two']);
  });

  it('초안은 그 계정의 문서에서만 보낼 수 있다', async () => {
    const m = await load();
    expect(m.signInIsOwn('one')).toBe(false);
    m.holdSignIn('one');
    expect(m.signInIsOwn('one')).toBe(true);
    expect(await m.ownSignIn('two')).toBe(false);
    expect(sent).toEqual([]);
  });
});

it.each([
  ['logout', 'POST'],
  ['logout?everywhere=true', 'POST'],
  ['sso/link', 'DELETE'],
  ['sso/link', 'POST'],
  ['activity', 'POST'],
  ['password', 'POST'],
  ['renew', 'POST'],
] as const)('다른 탭의 로그인으로 계정 요청을 보내지 않는다 (%s %s)', async (path, method) => {
  const m = await load();
  const { session } = await import('./session');
  m.holdSignIn('one');
  token('b');
  who = () => Response.json({ id: 'two' });
  await expect(session(path, method)).rejects.toThrow();
  expect(sent).toEqual(['/api/session/me']);
  expect(other).toHaveBeenCalledWith(m.OTHER_PERSON);
});

it('다음 사람의 첫 비밀번호와 로그아웃만 새 로그인으로 확인한다', async () => {
  const m = await load();
  const { session } = await import('./session');
  m.holdSignIn('one');
  token('b');
  m.closeSignIn('two');
  await expect(m.ownFetch('/old')).rejects.toThrow();
  await expect(session('activity', 'POST')).rejects.toThrow();
  await session('password', 'POST');
  await session('logout', 'POST');
  token('c');
  await expect(session('password', 'POST')).rejects.toThrow();
  await expect(session('logout', 'POST')).rejects.toThrow();
  expect(sent).toEqual([
    '/api/session/password',
    '/api/session/logout',
    '/api/session/me',
    '/api/session/me',
  ]);
});

it('도우미의 승인 작업 조회와 내려받기도 현재 로그인만 쓴다', async () => {
  const m = await load();
  const { readJobState } = await import('../assistant/jobCheck');
  const { assistantFile, receiveFile } = await import('../assistant/downloads');
  const file = assistantFile(
    '1234abcd',
    'decisions',
    '/api/v2/projects/1234abcd/decisions?format=csv',
  )!;
  const job = { project: '1234abcd', id: 'job_1', kind: 'training', createdAt: null } as const;
  const signal = new AbortController().signal;
  m.holdSignIn('one');
  token('b');
  who = () => Response.json({ id: 'two' });
  await expect(readJobState(job, signal)).rejects.toThrow();
  await expect(receiveFile(file, signal)).rejects.toThrow();
  expect(sent).toEqual(['/api/session/me', '/api/session/me']);
});

it('다른 계정으로 바뀌면 다음 사진 묶음을 보내지 않는다', async () => {
  const m = await load();
  const { Http } = await import('./http/client');
  const open = vi.fn();
  vi.stubGlobal(
    'XMLHttpRequest',
    class {
      upload = {};
      open = open;
      setRequestHeader = vi.fn();
      status = 200;
      responseText = '{}';
      getResponseHeader = () => null;
      onload = () => {};
      send() {
        this.onload();
      }
    },
  );
  m.holdSignIn('one');
  const http = new Http();
  const part = () => http.postFormWithProgress('/imports', new FormData(), vi.fn());
  await part();
  token('b');
  who = () => Response.json({ id: 'two' });
  await expect(part()).rejects.toThrow();
  expect(open).toHaveBeenCalledTimes(1);
  expect(other).toHaveBeenCalledExactlyOnceWith(m.OTHER_PERSON);
});
