import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  SessionError,
  accountError,
  checkSession,
  clearUnsaved,
  describeWrite,
  readUnsaved,
  session,
  type ExpiredDetail,
  type UnsavedAction,
} from './session';
import { Http } from './http/client';
import { accounts as M } from '../messages';

class MemoryStorage {
  private values = new Map<string, string>();
  getItem(key: string) {
    return this.values.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    this.values.set(key, value);
  }
  removeItem(key: string) {
    this.values.delete(key);
  }
}

describe('로그인 만료', () => {
  let events: ExpiredDetail[];
  beforeEach(() => {
    events = [];
    const target = new EventTarget();
    target.addEventListener('mv-expired', (e) =>
      events.push((e as CustomEvent<ExpiredDetail>).detail),
    );
    vi.stubGlobal('window', target);
    vi.stubGlobal('sessionStorage', new MemoryStorage());
  });
  afterEach(() => vi.unstubAllGlobals());

  it('읽기 요청의 401은 까닭만 알리고 저장되지 않은 작업을 남기지 않습니다', () => {
    checkSession(401, 'idle', { method: 'GET', path: '/projects' });
    expect(events).toEqual([{ reason: 'idle', unsaved: null }]);
    expect(readUnsaved()).toBeNull();
  });

  it.each(['photo-search', 'photo-organize/summary', 'training/estimate', 'photos/verify'])(
    '읽기만 하는 POST %s가 실패해도 저장 실패로 알리지 않습니다',
    (path) => {
      checkSession(401, 'idle', { method: 'POST', path: '/projects/abc/' + path + '?x=1' });
      expect(events).toEqual([{ reason: 'idle', unsaved: null }]);
      expect(readUnsaved()).toBeNull();
    },
  );

  it('요약을 동시에 요청해도 거절된 사진 정보 변경을 덮어쓰지 않습니다', () => {
    const base = '/projects/abc/photo-organize/';
    checkSession(401, 'absolute', { method: 'POST', path: base + 'apply' });
    checkSession(401, 'absolute', { method: 'POST', path: base + 'summary' });
    expect(events[0]?.unsaved?.label).toBe('사진 정보 변경');
    expect(readUnsaved()?.label).toBe('사진 정보 변경');
    checkSession(401, 'absolute', { method: 'PUT', path: '/projects/abc/photos/p/mask' });
    expect(readUnsaved()?.label).toBe('마스크 변경');
  });

  it('만료 순간의 판정은 저장되지 않았다고 남깁니다', () => {
    checkSession(401, 'absolute', {
      method: 'PUT',
      path: '/projects/abc/inspections/run/photos/3/decision',
    });
    expect(events[0]?.reason).toBe('absolute');
    expect(events[0]?.unsaved?.label).toBe(M.unsavedKinds.decision);
    expect(readUnsaved()?.label).toBe(M.unsavedKinds.decision);
    clearUnsaved();
    expect(readUnsaved()).toBeNull();
  });

  it('변경에 필요한 쿠키가 없다는 403은 로그인이 끝난 것으로, 권한이 없다는 403은 그대로 둡니다', () => {
    checkSession(403, null, { method: 'POST', path: '/projects' });
    expect(events).toEqual([]);
    checkSession(403, 'missing', { method: 'POST', path: '/projects' });
    expect(events).toEqual([
      { reason: 'missing', unsaved: { label: M.unsavedKinds.other, at: expect.any(Number) } },
    ]);
  });

  it('계정 요청과 성공한 응답은 남기지 않고, 모르는 까닭은 ended로 봅니다', () => {
    checkSession(200, null, { method: 'POST', path: '/projects' });
    checkSession(401, 'strange', { method: 'POST', path: '/api/session/activity' });
    expect(events).toEqual([{ reason: 'ended', unsaved: null }]);
  });

  it.each([200, 401])(
    '다시 로그인하기 전에 시작한 계정 요청의 %i 응답은 새 로그인에 적용하지 않습니다',
    async (status) => {
      let complete!: (res: Response) => void;
      const late = new Promise<Response>((resolve) => {
        complete = resolve;
      });
      const current = () =>
        Response.json({}, { status: 401, headers: { 'X-Session-End': 'idle' } });
      vi.stubGlobal(
        'fetch',
        vi
          .fn()
          .mockReturnValueOnce(late)
          .mockResolvedValueOnce(Response.json({}))
          .mockResolvedValueOnce(current()),
      );
      const sent = session('password', 'POST');
      await session('login', 'POST');
      complete(Response.json({}, { status }));
      await expect(sent).rejects.toMatchObject({ name: 'AbortError' });
      expect(events).toEqual([]);
      await expect(session('me')).rejects.toMatchObject({ status: 401 });
      expect(events).toEqual([{ reason: 'idle', unsaved: null }]);
    },
  );

  it('응답 본문을 읽는 중에 로그인해도 이전 계정 정보는 반환하지 않습니다', async () => {
    let finish!: () => void;
    const body = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const json = vi.fn(async () => {
      await body;
      return { id: 'old' };
    });
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce({ ok: true, status: 200, headers: new Headers(), json })
        .mockResolvedValueOnce(Response.json({})),
    );
    const previous = session('me');
    await vi.waitFor(() => expect(json).toHaveBeenCalledOnce());
    await session('login', 'POST');
    finish();
    await expect(previous).rejects.toMatchObject({ name: 'AbortError' });
    expect(events).toEqual([]);
  });

  it('새 로그인을 거절한 경우 기존 로그인 만료를 그대로 알립니다', async () => {
    let complete!: (res: Response) => void;
    const previous = new Promise<Response>((resolve) => {
      complete = resolve;
    });
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockReturnValueOnce(previous)
        .mockResolvedValueOnce(Response.json({}, { status: 401 })),
    );
    const sent = session('me');
    await expect(session('login', 'POST')).rejects.toMatchObject({ status: 401 });
    expect(events).toEqual([]);
    complete(Response.json({}, { status: 401 }));
    await expect(sent).rejects.toMatchObject({ status: 401 });
    expect(events).toEqual([{ reason: 'ended', unsaved: null }]);
  });

  it.each(['GET', 'POST'])(
    '이전 로그인 중 %s로 보낸 요청의 거절은 새 로그인을 끝내지 않습니다',
    async (method) => {
      let complete!: (res: Response) => void;
      const late = new Promise<Response>((resolve) => {
        complete = resolve;
      });
      const current = () =>
        Response.json({}, { status: 401, headers: { 'X-Session-End': 'idle' } });
      const http = new Http({
        fetch: vi.fn().mockReturnValueOnce(late).mockResolvedValueOnce(current()),
      });
      const missed: UnsavedAction[] = [];
      window.addEventListener('mv-unsaved', (e) =>
        missed.push((e as CustomEvent<UnsavedAction>).detail),
      );
      const sent = http.json('/server/queue', { method });
      vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(Response.json({})));
      await session('login', 'POST');
      complete(current());
      await expect(sent).rejects.toMatchObject({ code: 'http-401' });
      expect(events).toEqual([]);
      if (method === 'POST') {
        expect(missed).toHaveLength(1);
        expect(missed[0]?.label).toBe(M.unsavedKinds.other);
        expect(readUnsaved()).toEqual(missed[0]);
      } else {
        expect(missed).toEqual([]);
        expect(readUnsaved()).toBeNull();
      }
      await expect(http.get('/server/queue')).rejects.toMatchObject({ code: 'http-401' });
      expect(events).toEqual([{ reason: 'idle', unsaved: null }]);
    },
  );

  it('이전 로그인 중 보낸 파일도 거절 결과를 알리되 새 로그인은 유지합니다', async () => {
    let finish!: () => void;
    class RejectedUpload {
      upload = {};
      status = 401;
      responseText = '{}';
      onload!: () => void;
      getResponseHeader() {
        return 'ended';
      }
      open = vi.fn();
      setRequestHeader = vi.fn();
      send() {
        finish = () => this.onload();
      }
    }
    vi.stubGlobal('XMLHttpRequest', RejectedUpload);
    const notice = vi.fn();
    window.addEventListener('mv-unsaved', notice);
    const sent = new Http().postFormWithProgress('/projects/p/imports', new FormData(), () => {});
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(Response.json({})));
    await session('login', 'POST');
    finish();
    await expect(sent).rejects.toMatchObject({ code: 'http-401' });
    expect(events).toEqual([]);
    expect(notice).toHaveBeenCalledOnce();
    expect(readUnsaved()?.label).toBe(M.unsavedKinds.imports);
  });

  it('경로마다 작업 이름을 정합니다', () => {
    expect(describeWrite('/projects/a/photos/p/annotation')).toBe(M.unsavedKinds.annotation);
    expect(describeWrite('/projects/a/training')).toBe(M.unsavedKinds.training);
    expect(describeWrite('/projects/a/imports/reserve')).toBe(M.unsavedKinds.imports);
    expect(describeWrite('/projects/a/labels?label=x')).toBe(M.unsavedKinds.labels);
    expect(describeWrite('/projects/a/models/m/designation')).toBe(M.unsavedKinds.designation);
    expect(describeWrite('/projects/a/models/m/active')).toBe(M.unsavedKinds.designation);
    expect(describeWrite('/projects/a/inspection-region')).toBe(M.unsavedKinds.region);
    expect(describeWrite('/projects/a/pass-criterion')).toBe(M.unsavedKinds.passCriterion);
    expect(describeWrite('/projects/a/models/m/calibration')).toBe(M.unsavedKinds.calibration);
    expect(describeWrite('/projects/a/models/m/calibration/rollback')).toBe(
      M.unsavedKinds.rollback,
    );
    expect(describeWrite('/projects/a')).toBe(M.unsavedKinds.other);
  });
});

describe('비밀번호 거절 문장', () => {
  it('로그인 거절 사유를 추측하지 않고 반복 입력 후 대기와 관리자 재설정을 안내합니다', () => {
    const refusal = (detail: string) =>
      accountError(new SessionError(401, detail, 'invalid_credentials'), 'login');
    const message = refusal('');
    expect(message).toContain('로그인 아이디와 비밀번호를 확인하십시오.');
    expect(message).toContain('여러 번 잘못 입력했다면 15분 뒤');
    expect(message).toContain('관리자에게 비밀번호 재설정');
    expect(refusal('계정 상태')).toBe(message);
  });
  it('로그인 요청이 몰린 경우에는 비밀번호 오류나 15분 차단을 단정하지 않습니다', () => {
    const busy = accountError(new SessionError(429, '', 'rate_limited'), 'login');
    expect(busy).toContain('로그인 요청이 많습니다.');
    expect(busy).toContain('잠시 뒤');
    expect(busy).not.toMatch(/비밀번호|15분/);
  });
  it('계정 변경과 로그인은 공간 부족 안내가 다르며 본문이 없어도 구별합니다', () => {
    for (const error of [
      new SessionError(507, ''),
      new SessionError(507, '', 'disk_nearly_full'),
      new SessionError(503, '', 'disk_nearly_full'),
    ]) {
      expect(accountError(error, 'login')).toBe(M.diskFull);
      expect(accountError(error, 'login')).toContain('로그인할 수 없습니다');
      expect(accountError(error)).toBe(M.changeSpace);
      expect(accountError(error)).toContain('계정 변경');
      expect(accountError(error)).not.toContain('로그인');
    }
    expect(accountError(new SessionError(503, '서버'))).toBe(M.error);
  });
  it('비밀번호 입력의 최대 길이 오류만 짧은 입력과 구별합니다', () => {
    const rejected = (field: string, reason = 'string_too_long') =>
      accountError(new SessionError(422, '', 'invalid_account', { field, reason }));
    for (const field of ['password', 'new_password', 'current_password']) {
      expect(rejected(field)).toBe(M.weak.too_long);
      expect(rejected(field, 'missing')).toBe(M.accountInvalid);
    }
    expect(rejected('username')).toBe(M.accountInvalid);
  });
  it('서버가 알려 준 규칙을 문장으로 바꿉니다', () => {
    const weak = (reason: string) =>
      accountError(new SessionError(422, '', 'weak_password', { reason }));
    expect(weak('repeated')).toBe(M.weak.repeated);
    expect(weak('sequential')).toBe(M.weak.sequential);
    expect(weak('contains_username')).toBe(M.weak.contains_username);
    expect(weak('common')).toBe(M.weak.common);
    expect(weak('too_short')).toBe(M.weak.too_short);
    expect(weak('unknown')).toBe(M.weakOther);
    expect(accountError(new SessionError(422, '', 'invalid_current_password'))).toBe(
      M.currentWrong,
    );
    expect(accountError(new SessionError(429, '', 'rate_limited'))).toBe(M.tooManyAttempts);
  });
});
