import { sbStart } from '../messages.sbStart';
import { learnSiteZone } from '../domain/siteTime';
import { accounts as M } from '../messages';
import { account as A } from '../messages.team';
import { accountFetch, csrfHeaders } from './ownSignIn';

export { csrfHeaders };
/** 로그인이 끝난 까닭 (팀 서버의 X-Session-End). idle: 오래 쓰지 않음, absolute: 최대 사용 시간, ended: 로그아웃·회수, missing: 쿠키 없음 */
export type SessionEnd = 'idle' | 'absolute' | 'ended' | 'missing';
const ENDS: readonly string[] = ['idle', 'absolute', 'ended', 'missing'];

/** 로그인이 끝난 순간에 거절된 변경 요청. 다시 로그인한 뒤 저장되지 않았다고 알린다. */
export interface UnsavedAction {
  label: string;
  at: number;
}
export interface ExpiredDetail {
  reason: SessionEnd;
  unsaved: UnsavedAction | null;
}
const UNSAVED_KEY = 'mv-unsaved-action';

/** 거절된 쓰기 요청의 경로로 무엇이 저장되지 않았는지 이름을 정한다. */
export function describeWrite(path: string): string {
  const p = path.split('?')[0] ?? path;
  if (/\/decision$/.test(p) || /line-decisions/.test(p)) return M.unsavedKinds.decision;
  if (/\/annotation$/.test(p)) return M.unsavedKinds.annotation;
  if (/\/photos\/[^/]+\/mask$/.test(p)) return M.unsavedKinds.mask;
  if (/\/photo-organize\/(apply|csv)$/.test(p)) return M.unsavedKinds.photoInfo;
  if (/\/photo-organize\/assign$/.test(p)) return M.unsavedKinds.assignment;
  if (/\/labels(\/|$)|label-imports/.test(p)) return M.unsavedKinds.labels;
  if (/\/imports(\/|$)/.test(p)) return M.unsavedKinds.imports;
  if (/\/training(\/|$)/.test(p)) return M.unsavedKinds.training;
  if (/\/inspections(\/|$)|inspection-folders/.test(p)) return M.unsavedKinds.inspection;
  if (/\/inspection-region$/.test(p)) return M.unsavedKinds.region;
  if (/\/pass-criterion$/.test(p)) return M.unsavedKinds.passCriterion;
  if (/\/models\/[^/]+\/calibration\/rollback$/.test(p)) return M.unsavedKinds.rollback;
  if (/\/models\/[^/]+\/calibration$/.test(p)) return M.unsavedKinds.calibration;
  if (/designat|\/models\/[^/]+\/active$/.test(p)) return M.unsavedKinds.designation;
  return M.unsavedKinds.other;
}

export function readUnsaved(): UnsavedAction | null {
  try {
    const raw = sessionStorage.getItem(UNSAVED_KEY);
    const value = raw ? (JSON.parse(raw) as UnsavedAction) : null;
    return value && typeof value.label === 'string' && typeof value.at === 'number' ? value : null;
  } catch {
    return null;
  }
}

export function clearUnsaved() {
  try {
    sessionStorage.removeItem(UNSAVED_KEY);
  } catch {
    /* 저장소를 쓸 수 없는 브라우저 */
  }
}

// 본문으로 조회 조건을 받는 프로젝트 요청이다. 서버가 읽기로 분류한 경로만 명시한다.
const READ_POST =
  /^\/projects\/[^/]+\/(photo-search|photo-organize\/summary|training\/estimate|photos\/verify)(?:\?|$)/;

type SessionRequest = { method?: string; path: string };
let loginRevision = 0;

/** 요청을 보낼 때의 로그인을 기억한다. 응답이 늦어도 다음 사람의 로그인을 끝내지 않는다. */
export function sessionCheck(request: SessionRequest) {
  const sent = loginRevision;
  return (status: number, end: string | null) => checkSession(status, end, request, sent);
}

/**
 * 현재 로그인의 401이거나 서버가 로그인이 끝난 까닭(X-Session-End)을 보내면 로그인 화면으로 돌려보낸다.
 * 까닭이 있는 403은 변경에 필요한 쿠키가 없거나 다른 로그인의 것일 때다. 변경 요청이 거절되었으면 그 사실을 남겨
 * 다시 로그인한 뒤 "저장되지 않았습니다"를 보인다. 조용히 사라지는 작업이 없게 한다.
 */
export function checkSession(
  status: number,
  end?: string | null,
  request?: SessionRequest,
  sent = loginRevision,
) {
  if ((status !== 401 && !(status === 403 && end)) || typeof window === 'undefined') return;
  const reason: SessionEnd = end && ENDS.includes(end) ? (end as SessionEnd) : 'ended';
  let unsaved: UnsavedAction | null = null;
  const method = (request?.method ?? 'GET').toUpperCase();
  // 계정 요청(활동 알림·로그인 연장·로그아웃)은 사용자의 작업이 아니므로 남기지 않는다.
  if (
    request &&
    method !== 'GET' &&
    method !== 'HEAD' &&
    !(method === 'POST' && READ_POST.test(request.path)) &&
    !request.path.startsWith('/api/session/')
  ) {
    unsaved = { label: describeWrite(request.path), at: Date.now() };
    try {
      sessionStorage.setItem(UNSAVED_KEY, JSON.stringify(unsaved));
    } catch {
      /* 저장소가 없어도 이번 화면에서는 알린다 */
    }
  }
  if (sent !== loginRevision) {
    if (unsaved)
      window.dispatchEvent(new CustomEvent<UnsavedAction>('mv-unsaved', { detail: unsaved }));
    return;
  }
  window.dispatchEvent(
    new CustomEvent<ExpiredDetail>('mv-expired', { detail: { reason, unsaved } }),
  );
}

/** 서버 기준 만료 시각 (초). now는 응답 시점의 서버 시각이며 브라우저 시계와의 차이를 맞추는 데 쓴다. */
export interface SessionInfo {
  now: number;
  expires_at: number;
  absolute_expires_at: number;
  idle_seconds: number;
  absolute_seconds: number;
}
export interface User {
  id: string;
  username: string;
  display_name?: string;
  administrator: number;
  disabled: number;
  /** 관리자가 정한 임시 비밀번호. 바꾸기 전에는 다른 화면을 쓸 수 없다. */
  password_change_required?: boolean;
  /** 사내 계정(OIDC)이 연결되었는지, 관리자 승인을 기다리는 신청 계정인지, 비밀번호로 로그인할 수 있는지 */
  sso_linked?: boolean;
  sso_pending?: boolean;
  password_login?: boolean;
  /** 연결된 사내 계정을 사람이 알아볼 이름 (확인된 메일, 로그인 이름, 이름 순). 연결이 없으면 null */
  sso_identity?: string | null;
  session?: SessionInfo;
}
// 같은 창에서 다시 로그인하면 이전 계정 요청은 만료 알림이나 성공 결과를 새 로그인에 전하지 않는다.
function ensureCurrent(revision: number) {
  if (revision !== loginRevision) throw new DOMException('로그인이 바뀌었습니다.', 'AbortError');
}
export async function session<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const revision = loginRevision;
  const send = method === 'GET' || path === 'login' ? fetch : accountFetch(path);
  const res = await send('/api/session/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  learnSiteZone(res.headers.get('X-Modu-Site-Zone'));
  // 본문은 끝까지 읽되 만료 알림과 계정 정보는 요청을 보낸 로그인에서만 처리한다.
  if (path !== 'login' && revision === loginRevision)
    checkSession(res.status, res.headers.get('X-Session-End'), {
      method,
      path: '/api/session/' + path,
    });
  if (!res.ok) {
    let detail = '';
    let code = '';
    let details: Record<string, unknown> = {};
    try {
      const body = (await res.json()) as { detail?: unknown; code?: unknown; details?: unknown };
      if (typeof body?.detail === 'string') detail = body.detail;
      if (typeof body?.code === 'string') code = body.code;
      if (body?.details && typeof body.details === 'object')
        details = body.details as Record<string, unknown>;
    } catch {
      /* 본문이 없거나 JSON이 아니다 */
    }
    ensureCurrent(revision);
    throw new SessionError(res.status, detail, code, details);
  }
  const result = (await res.json()) as T;
  ensureCurrent(revision);
  if (path === 'login') loginRevision++;
  return result;
}

/** 계정 서버의 거절. message는 지금까지처럼 상태 번호이고, detail은 서버의 영어 설명이다 (화면이 문장으로 바꾼다). */
export class SessionError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
    readonly code = '',
    readonly details: Record<string, unknown> = {},
  ) {
    super(String(status));
    this.name = 'SessionError';
  }
}

/** 로그인 아이디 규칙 (backend/engine/shared_accounts.py의 검증과 같다): 영문자·숫자와 _ . @ - 만, 3~80자 */
export const USERNAME_PATTERN = '[A-Za-z0-9_.@\\-]{3,80}';
export const validUsername = (name: string): boolean => /^[A-Za-z0-9_.@-]{3,80}$/.test(name);

/** 관리자가 정한 접속 주소. 주소가 아닌 값은 화면에 옮기지 않는다. */
const addressesOf = (err: SessionError): string[] =>
  (Array.isArray(err.details.addresses) ? err.details.addresses : []).filter(
    (address): address is string => typeof address === 'string' && /^https:\/\/\S+$/.test(address),
  );

/**
 * 계정 서버의 거절을 문장으로. 지금 서버는 {code, message, details}의 code로 정한다 (team_server.account_error).
 * code가 없는 이전 서버만 영어 설명(detail)으로 짐작한다.
 */
export function accountError(err: unknown, action?: 'login'): string {
  if (!(err instanceof SessionError)) return M.error;
  if (err.status === 507 || err.code === 'disk_nearly_full')
    return action === 'login' ? M.diskFull : M.changeSpace;
  switch (err.code) {
    case 'invalid_username':
      return M.usernameInvalid;
    case 'username_taken':
      return M.usernameTaken;
    case 'invalid_account':
      if (
        err.details.reason === 'string_too_long' &&
        ['password', 'new_password', 'current_password'].includes(String(err.details.field))
      )
        return M.weak.too_long;
      return M.accountInvalid;
    case 'display_name_changed':
      return '표시 이름이 바뀌었으므로 현재 이름을 다시 확인하십시오.';
    case 'invalid_display_name':
      return M.displayNameInvalid;
    case 'address_not_allowed':
      return M.addressNotAllowed(addressesOf(err));
    case 'address_unconfirmed':
      return M.addressUnconfirmed;
    case 'forbidden':
      return M.forbidden;
    case 'last_administrator':
      return M.lastAdministrator;
    case 'unknown_user':
      return M.unknownUser;
    case 'invalid_credentials':
      return action === 'login' ? `${M.invalid} ${sbStart.account}` : M.invalid;
    case 'weak_password': {
      const reason = String(err.details.reason ?? '');
      return Object.hasOwn(M.weak, reason) ? M.weak[reason as keyof typeof M.weak] : M.weakOther;
    }
    case 'invalid_current_password':
      return M.currentWrong;
    case 'same_password':
      return M.samePassword;
    case 'rate_limited':
      // 로그인은 잘못된 입력과 차단을 모두 같은 401로 알린다. 로그인 전 429는 요청량 제한이다.
      return action === 'login' ? M.loginBusy : M.tooManyAttempts;
    case 'password_change_required':
      return M.temporaryLead;
    case 'password_not_set':
      return A.passwordNotSet;
  }
  if (err.detail.startsWith('Username must contain')) return M.usernameInvalid;
  if (err.detail === 'Username is unavailable') return M.usernameTaken;
  if (err.detail === 'Invalid account information') return M.accountInvalid;
  return M.error;
}
