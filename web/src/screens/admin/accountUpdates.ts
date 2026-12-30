import { accountError, SessionError, type User } from '../../api/session';
import { storageWarning } from '../../api/storageWarning';
import { userList as U } from '../../messages.team';

export type UserChange =
  | { kind: 'rename'; display_name: string }
  | { kind: 'access'; disabled: boolean }
  | { kind: 'reset'; password: string }
  | { kind: 'unlink' };

type Action = UserChange['kind'] | 'create' | 'selfReset';
export type UserNotice = {
  ok: boolean | null;
  text: string;
  storage?: boolean;
  review?: { action: Action; username: string };
};

function fields(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
}

// 추가한 팀원의 로그인 아이디와 권한, 임시 비밀번호 여부를 확인한 뒤에만 입력을 지운다.
export function addedUser(value: unknown, username: string, display: string): value is User {
  const row = fields(value);
  return (
    !!row &&
    typeof row.id === 'string' &&
    /^[a-f0-9]{32}$/.test(row.id) &&
    row.username === username &&
    row.display_name === (display.trim() || username) &&
    row.disabled === 0 &&
    row.administrator === 0 &&
    row.password_change_required === true
  );
}

export function confirmedChange(value: unknown, user: User, change: UserChange) {
  const row = fields(value);
  if (!row) return false;
  if (change.kind === 'reset') return row.user_id === user.id && row.updated === true;
  if (change.kind === 'unlink') return row.user_id === user.id && row.unlinked === true;
  if (
    row.id !== user.id ||
    row.username !== user.username ||
    row.administrator !== user.administrator
  )
    return false;
  if (change.kind === 'rename') return row.display_name === change.display_name.trim();
  if (row.disabled !== Number(change.disabled)) return false;
  return (
    change.disabled || !user.sso_pending || (row.sso_linked === true && row.sso_pending === false)
  );
}

export function changeRequest(user: User, change: UserChange) {
  const path = 'users/' + user.id;
  switch (change.kind) {
    case 'rename':
      return {
        path,
        method: 'PATCH',
        body: {
          display_name: change.display_name,
          expected_display_name: user.display_name ?? null,
        },
      };
    case 'access':
      return { path, method: 'PATCH', body: { disabled: change.disabled } };
    case 'reset':
      return { path: path + '/password', method: 'PUT', body: { password: change.password } };
    case 'unlink':
      return { path: path + '/sso', method: 'DELETE', body: undefined };
  }
}

/** 명시적인 거절과 서버에 도착했을 수 있는 변경을 구별한다. */
export function changeProblem(action: Action, username: string, error?: unknown): UserNotice {
  const storage = !!storageWarning(error);
  if (
    !storage &&
    error instanceof SessionError &&
    error.status >= 400 &&
    error.status < 500 &&
    error.status !== 408
  ) {
    return {
      ok: false,
      text:
        U.target(username) +
        ' ' +
        (error.code === 'sso_not_linked' ? U.alreadyDetached : accountError(error)),
    };
  }
  const message = storage ? U.changeSpace : U.unknown;
  return {
    ok: false,
    text: message + ' ' + U.target(username) + '\n' + U.review[action],
    storage,
    review: { action, username },
  };
}
