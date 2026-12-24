import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { accounts as M } from '../messages';
import { account as loginHelp, firstLogin as F } from '../messages.team';
import { formatUnix } from '../domain/format';
import {
  accountError,
  clearUnsaved,
  session,
  SessionError,
  type SessionEnd,
  type SessionInfo,
  type UnsavedAction,
  type User,
} from '../api/session';
import { Button } from '../components/Button';
import { storageWarning } from '../api/storageWarning';
import { storageText } from '../messages.lifecycle';
import { StorageLink } from './StorageReadNotice';

/** 만료 몇 분 전부터 알리는가 */
export const WARN_SECONDS = 10 * 60;
/** 화면을 쓰는 동안 활동을 알리는 최소 간격 */
const ACTIVITY_SECONDS = 5 * 60;

const hours = (seconds: number) => Math.round((seconds / 3600) * 10) / 10;

/** 로그인 화면 위에 보이는 "왜 로그인이 끝났는가" 문장 */
export function endedMessage(reason: SessionEnd, absoluteSeconds: number | undefined): string {
  if (reason === 'absolute') return M.ended.absolute(hours(absoluteSeconds ?? 12 * 3600));
  return M.ended[reason];
}

export function unsavedTime(action: UnsavedAction): string {
  return formatUnix(action.at / 1000) ?? '';
}

/**
 * 만료까지 남은 시간(초)과 원인. 서버 시각과 브라우저 시각의 차이(skew)를 뺀다.
 * absolute: 활동해도 늘어나지 않는 최대 시간에 닿은 경우 (비밀번호를 다시 입력해야 이어 쓴다).
 */
export function remaining(
  info: SessionInfo,
  skew: number,
  nowMs: number,
): { seconds: number; absolute: boolean } {
  const now = nowMs / 1000 + skew;
  return {
    seconds: info.expires_at - now,
    absolute: info.expires_at >= info.absolute_expires_at - 1,
  };
}

// 브라우저의 maxlength는 붙여 넣은 끝부분을 잘라 내며 서버와 글자 수를 다르게 센다.
// 폼에 있는 원문을 보존하고 초과한 칸의 이름만 상태에 둔다.
function overLimit(form: HTMLFormElement) {
  return Array.from(form.querySelectorAll<HTMLInputElement>('input[type=password]'))
    .filter(
      ({ value }) =>
        value.length > 1024 && (value.length > 2048 || Array.from(value).length > 1024),
    )
    .map(({ name }) => name);
}

/**
 * 비밀번호 변경 양식. forced이면 관리자가 정한 임시 비밀번호를 바꾸는 첫 로그인 화면이다.
 * carried는 같은 화면에서 방금 로그인할 때 입력한 비밀번호다(메모리에만 있고 저장하지 않는다).
 * 있으면 임시 비밀번호 칸을 두지 않고 그 값으로 확인한다. 서버가 거절하면 칸을 다시 보인다.
 */
export function PasswordChangeForm({
  forced = false,
  carried,
  user,
  onSaving,
  onDone,
}: {
  forced?: boolean;
  carried?: string;
  user: User | null;
  onSaving?: (saving: boolean) => void;
  onDone: () => void;
}) {
  const [error, setError] = useState('');
  const [uncertain, setUncertain] = useState<'storage' | 'unknown' | null>(null);
  const [invalid, setInvalid] = useState<string[]>([]);
  const [ok, setOk] = useState('');
  const [pending, setPending] = useState(false);
  const [carriedRefused, setCarriedRefused] = useState(false);
  const useCarried = forced && !!carried && !carriedRefused;
  const username = user?.username;
  const admin = !!user?.administrator;
  const currentLabel = forced ? M.temporaryCurrent : M.currentPassword;
  const label = (name: string) => {
    if (name === 'new_password') return M.newPassword;
    if (name === 'confirm_password') return M.confirmPassword;
    return currentLabel;
  };
  const check = (form: HTMLFormElement) => {
    setOk('');
    setError('');
    setUncertain(null);
    const fields = overLimit(form);
    setInvalid(fields);
    return fields.length === 0;
  };
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (pending || !check(form)) return;
    const data = new FormData(form);
    const next = String(data.get('new_password') ?? '');
    if (next !== String(data.get('confirm_password') ?? '')) {
      setError(M.confirmMismatch);
      return;
    }
    setPending(true);
    onSaving?.(true);
    try {
      const result = await session<{ updated: boolean; user: User }>('password', 'POST', {
        current_password: useCarried ? carried : String(data.get('current_password') ?? ''),
        new_password: next,
      });
      if (!form.isConnected) return;
      if (
        !user ||
        result?.updated !== true ||
        result.user?.id !== user.id ||
        result.user.username !== user.username ||
        result.user.password_change_required !== false
      ) {
        setUncertain('unknown');
        return;
      }
      form.reset();
      if (!forced) setOk(M.passwordChanged);
      onDone();
    } catch (err) {
      if (useCarried && err instanceof SessionError && err.code === 'invalid_current_password') {
        setCarriedRefused(true);
        setError(F.carriedRefused);
      } else if (storageWarning(err)) {
        setUncertain('storage');
      } else if (err instanceof SessionError && err.status === 413) {
        setError(loginHelp.passwordSize);
      } else if (!(err instanceof SessionError) || err.status >= 500) {
        setUncertain('unknown');
      } else setError(accountError(err));
    } finally {
      setPending(false);
      onSaving?.(false);
    }
  };
  const field = (name: string, help?: string) => {
    const blocked = invalid.includes(name);
    return {
      name,
      readOnly: pending,
      'aria-invalid': blocked || undefined,
      'aria-describedby': blocked ? 'own-password-limit' : help,
    };
  };
  return (
    <form
      className="password-form"
      onInput={(event) => check(event.currentTarget)}
      onSubmit={(e) => void submit(e)}
    >
      {useCarried ? (
        // 비밀번호 관리자가 계정을 알아보도록 아이디는 숨은 칸으로 둔다. 비밀번호 값은 칸에 넣지 않는다.
        <>
          <input type="hidden" name="username" autoComplete="username" value={username ?? ''} />
          {username && <p className="small muted">{F.carriedNote(username)}</p>}
        </>
      ) : (
        <div className="field">
          <label htmlFor="current-password">{currentLabel}</label>
          <input
            id="current-password"
            className="input"
            {...field('current_password')}
            type="password"
            autoComplete="current-password"
            required
            autoFocus={carriedRefused}
          />
        </div>
      )}
      <div className="field">
        <label htmlFor="new-own-password">{M.newPassword}</label>
        <input
          id="new-own-password"
          className="input"
          {...field('new_password', 'own-password-help')}
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
        />
      </div>
      <div className="field">
        <label htmlFor="confirm-own-password">{M.confirmPassword}</label>
        <input
          id="confirm-own-password"
          className="input"
          {...field('confirm_password', 'own-password-help')}
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
        />
      </div>
      <p className="small muted" id="own-password-help">
        {M.ownPasswordHelp}
      </p>
      {invalid.length > 0 && (
        <p className="form-error" role="alert" id="own-password-limit">
          {loginHelp.passwordOver(invalid.map(label))}
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {uncertain && (
        <p className="form-error" role="alert">
          {loginHelp.passwordUnknown}{' '}
          {uncertain === 'storage' ? (
            <>
              {storageText(admin)} {loginHelp.passwordCheckAfterSpace}{' '}
              {admin && !forced && <StorageLink />}
            </>
          ) : (
            loginHelp.passwordCheck
          )}
        </p>
      )}
      {ok && (
        <p className="form-ok" role="status">
          {ok}
        </p>
      )}
      <div>
        <Button
          type="submit"
          variant="primary"
          disabled={pending || invalid.length > 0}
          aria-busy={pending}
        >
          {M.savePassword}
        </Button>
      </div>
    </form>
  );
}

/** 다시 로그인한 뒤에도 남겨 두는 "저장되지 않은 작업" 알림 */
export function UnsavedNotice({
  action,
  onDismiss,
}: {
  action: UnsavedAction;
  onDismiss: () => void;
}) {
  return (
    <div className="session-bar fail" role="alert">
      <p>{M.unsavedAfter(action.label, unsavedTime(action))}</p>
      <Button
        size="sm"
        onClick={() => {
          clearUnsaved();
          onDismiss();
        }}
      >
        {M.dismiss}
      </Button>
    </div>
  );
}

/**
 * 만료 10분 전 알림. 화면을 쓰는 동안(누르기·입력)은 5분마다 활동을 알려 유휴 만료를 늦춘다.
 * 최대 시간에 닿으면 비밀번호를 다시 입력해 같은 화면에서 이어 쓴다. 만료 시각이 지나면 서버에 확인하고,
 * 서버가 401을 돌려주면 로그인 화면이 까닭과 함께 나온다.
 */
export function SessionWarning({
  initial,
  onExpired,
  reauthenticate,
}: {
  initial: SessionInfo | undefined;
  onExpired: () => void;
  /** 비밀번호가 없는 계정(사내 계정 로그인 전용): 최대 한도 전에 사내 계정으로 다시 로그인한다 */
  reauthenticate?:
    { note: string; label?: never } | { label: string; note: string; onClick: () => void };
}) {
  const [info, setInfo] = useState(initial);
  const [skew, setSkew] = useState(() => (initial ? initial.now - Date.now() / 1000 : 0));
  const [now, setNow] = useState(() => Date.now());
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const lastActivity = useRef(Date.now());
  const accept = useCallback((next: SessionInfo | undefined) => {
    if (!next) return;
    setInfo(next);
    const receivedAt = Date.now();
    setNow(receivedAt);
    setSkew(next.now - receivedAt / 1000);
  }, []);
  const ping = useCallback(async () => {
    lastActivity.current = Date.now();
    try {
      accept((await session<{ session: SessionInfo }>('activity', 'POST')).session);
    } catch {
      /* 401이면 mv-expired가 로그인 화면으로 보낸다 */
    }
  }, [accept]);
  useEffect(() => {
    accept(initial);
  }, [initial, accept]);
  useEffect(() => {
    const active = () => {
      if (Date.now() - lastActivity.current >= ACTIVITY_SECONDS * 1000) void ping();
    };
    window.addEventListener('pointerdown', active);
    // 도우미에서 누른 키도 사용이다. 도우미는 자기 키를 화면에 넘기지 않으므로(activity.ts) 먼저 듣는다.
    window.addEventListener('keydown', active, true);
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => {
      window.removeEventListener('pointerdown', active);
      window.removeEventListener('keydown', active, true);
      window.clearInterval(timer);
    };
  }, [ping]);
  const left = info ? remaining(info, skew, now) : null;
  const over = left !== null && left.seconds <= 0;
  useEffect(() => {
    if (over) onExpired();
  }, [over, onExpired]);
  if (!info || !left || left.seconds > WARN_SECONDS || over) return null;
  const minutes = Math.max(1, Math.ceil(left.seconds / 60));
  if (!left.absolute)
    return (
      <div className="session-bar" role="alert">
        <p>{M.warnIdle(minutes)}</p>
        <Button size="sm" variant="primary" onClick={() => void ping()}>
          {M.stay}
        </Button>
      </div>
    );
  if (reauthenticate)
    return (
      <div className="session-bar" role="alert">
        <p>
          {loginHelp.expires(minutes, hours(info.absolute_seconds))} {reauthenticate.note}
        </p>
        {reauthenticate.label && (
          <Button size="sm" variant="primary" onClick={reauthenticate.onClick}>
            {reauthenticate.label}
          </Button>
        )}
      </div>
    );
  return (
    <form
      className="session-bar"
      role="alert"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        setPending(true);
        try {
          const result = await session<{ session: SessionInfo }>('renew', 'POST', {
            password: String(new FormData(form).get('password') ?? ''),
          });
          setError('');
          form.reset();
          accept(result.session);
        } catch (err) {
          setError(accountError(err));
        } finally {
          setPending(false);
        }
      }}
    >
      <p>{M.warnAbsolute(minutes, hours(info.absolute_seconds))}</p>
      <input
        className="input sm"
        name="password"
        type="password"
        autoComplete="current-password"
        required
        aria-label={M.password}
        placeholder={M.password}
      />
      <Button size="sm" type="submit" variant="primary" disabled={pending} aria-busy={pending}>
        {M.renew}
      </Button>
      {error && <span className="form-error">{error}</span>}
    </form>
  );
}
