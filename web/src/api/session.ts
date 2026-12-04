import { accounts as M } from '../messages';

export function csrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {};
  const value = document.cookie
    .split('; ')
    .find((v) => v.startsWith('__Host-mv-csrf='))
    ?.split('=')[1];
  return value ? { 'X-CSRF-Token': value } : {};
}
export function checkSession(status: number) {
  if (status === 401 && typeof window !== 'undefined')
    window.dispatchEvent(new Event('mv-expired'));
}
export interface User {
  id: string;
  username: string;
  display_name?: string;
  administrator: number;
  disabled: number;
}
export async function session<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch('/api/session/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (path !== 'login') checkSession(res.status);
  if (!res.ok) {
    let detail = '';
    let code = '';
    try {
      const body = (await res.json()) as { detail?: unknown; code?: unknown };
      if (typeof body?.detail === 'string') detail = body.detail;
      if (typeof body?.code === 'string') code = body.code;
    } catch {
      /* 본문이 없거나 JSON이 아니다 */
    }
    throw new SessionError(res.status, detail, code);
  }
  return res.json();
}

/** 계정 서버의 거절. message는 지금까지처럼 상태 번호이고, detail은 서버의 영어 설명이다 (화면이 문장으로 바꾼다). */
export class SessionError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
    readonly code = '',
  ) {
    super(String(status));
    this.name = 'SessionError';
  }
}

/** 로그인 아이디 규칙 (backend/engine/shared_accounts.py의 검증과 같다): 영문자·숫자와 _ . @ - 만, 3~80자 */
export const USERNAME_PATTERN = '[A-Za-z0-9_.@\\-]{3,80}';
export const validUsername = (name: string): boolean => /^[A-Za-z0-9_.@-]{3,80}$/.test(name);

/**
 * 계정 서버의 거절을 문장으로. 지금 서버는 {code, message, details}의 code로 정한다 (team_server.account_error).
 * code가 없는 이전 서버만 영어 설명(detail)으로 짐작한다.
 */
export function accountError(err: unknown): string {
  if (!(err instanceof SessionError)) return M.error;
  switch (err.code) {
    case 'invalid_username':
      return M.usernameInvalid;
    case 'username_taken':
      return M.usernameTaken;
    case 'invalid_account':
      return M.accountInvalid;
    case 'invalid_display_name':
      return M.displayNameInvalid;
    case 'forbidden':
      return M.forbidden;
    case 'last_administrator':
      return M.lastAdministrator;
    case 'unknown_user':
      return M.unknownUser;
    case 'invalid_credentials':
      return M.invalid;
  }
  if (err.detail.startsWith('Username must contain')) return M.usernameInvalid;
  if (err.detail === 'Username is unavailable') return M.usernameTaken;
  if (err.detail === 'Invalid account information') return M.accountInvalid;
  return M.error;
}
