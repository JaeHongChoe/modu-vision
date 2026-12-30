import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { accountError, session, SessionError, type User } from '../api/session';
import { Button } from '../components/Button';
import { readingDraftSync as RS } from '../messages.editorFrame';
import { sso as S } from '../messages.notify';
import { account as A, ssoAdmin as SA, ssoErrors } from '../messages.team';
import { RetryNotice } from '../components/StateMessage';
import { storageWarning } from '../api/storageWarning';
import { storageText } from '../messages.lifecycle';
import { StorageLink } from './StorageReadNotice';
import { useDraftLoss } from './AccountActions';

/** 팀 서버의 로그인 방식. 사내 계정 로그인(OIDC)이 설정되지 않았으면 sso는 null */
export interface SignInOptions {
  sso: { name: string } | null;
}

export function useSignInOptions() {
  return useQuery({
    queryKey: ['sign-in-options'],
    queryFn: () => session<SignInOptions>('sign-in-options'),
    retry: false,
    staleTime: 60_000,
  });
}

const here = () => window.location.pathname + window.location.search;

/** 사내 계정 로그인으로 이동한다. 돌아오면 지금 보던 경로를 연다. */
export function startSso() {
  window.location.assign('/api/session/sso/start?next=' + encodeURIComponent(here()));
}

export interface SsoReturn {
  linked: boolean;
  error: string | null;
}

/**
 * 사내 계정 로그인에서 돌아온 결과(?sso=linked, ?sso_error=코드)를 한 번 읽고 주소에서 지운다.
 * 새로 고침해도 같은 알림이 다시 나오지 않는다.
 */
export function useSsoReturn(): [SsoReturn, () => void] {
  const [value, setValue] = useState<SsoReturn>(() => {
    const params = new URLSearchParams(window.location.search);
    return { linked: params.get('sso') === 'linked', error: params.get('sso_error') };
  });
  useEffect(() => {
    const url = new URL(window.location.href);
    if (!url.searchParams.has('sso') && !url.searchParams.has('sso_error')) return;
    url.searchParams.delete('sso');
    url.searchParams.delete('sso_error');
    window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
  }, []);
  return [value, () => setValue({ linked: false, error: null })];
}

export function ssoErrorText(code: string): string {
  return S.errors[code] ?? ssoErrors[code] ?? S.errors.sso_failed ?? '';
}

/** 로그인 화면 아래쪽: "또는" 구분선과 사내 계정 로그인 단추 */
export function SsoSignIn({ name }: { name: string }) {
  const [moving, setMoving] = useState(false);
  const loss = useDraftLoss();
  return (
    <>
      <div className="login-divider" role="separator" aria-label={S.or}>
        <span aria-hidden="true">{S.or}</span>
      </div>
      <Button
        disabled={moving}
        aria-busy={moving}
        onClick={async () => {
          if (!(await loss.ask('company'))) return;
          setMoving(true);
          startSso();
        }}
      >
        {moving ? S.redirecting : S.signIn(name)}
      </Button>
      {loss.question}
    </>
  );
}

/** 계정 메뉴: 사내 계정 연결 상태와 연결·해제 */
export function SsoMenu({
  user,
  onUnlink,
  busy,
  unlinking,
}: {
  user: User;
  onUnlink: () => void;
  busy: boolean;
  unlinking: boolean;
}) {
  const options = useSignInOptions();
  const [pending, setPending] = useState(false);
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState<{
    text: string;
    storage?: boolean;
    invalid?: boolean;
  } | null>(null);
  const name = options.data?.sso?.name;
  if (options.isError)
    return <RetryNotice message={SA.loadFailed} onRetry={() => void options.refetch()} />;
  if (!user.sso_linked && user.password_login === false)
    return <p className="small warn">{A.detached}</p>;
  if (!name) return null;
  if (user.sso_linked)
    return (
      <>
        <span className="small muted">
          {S.menuLinked(name)}
          {user.sso_identity && (
            <>
              {' · '}
              <span className="sso-identity">{user.sso_identity}</span>
            </>
          )}
        </span>
        {user.sso_pending && <span className="small warn">{A.pending}</span>}
        {user.password_login !== false && (
          <button
            type="button"
            className="btn ghost"
            aria-disabled={busy}
            aria-busy={unlinking}
            onClick={onUnlink}
          >
            {S.menuUnlink}
          </button>
        )}
      </>
    );
  if (!asking)
    return (
      <button type="button" className="btn" disabled={busy} onClick={() => setAsking(true)}>
        {S.menuLink(name)}
      </button>
    );
  // 다른 로그인 방법을 더하는 일이므로 본인이 비밀번호를 다시 입력해야 한다 (열어 둔 화면에서 남이 연결하지 못한다).
  return (
    <form
      className="account-link"
      onSubmit={async (event) => {
        event.preventDefault();
        if (pending) return;
        const form = event.currentTarget;
        const field = form.elements.namedItem('password');
        setPending(true);
        setProblem(null);
        try {
          const started = await session<{ authorization_url: string }>('sso/link', 'POST', {
            next: here(),
            password,
          });
          // 메뉴를 닫고 다시 열었다면 새 입력과 별개의 요청이다.
          if (form.isConnected) window.location.assign(started.authorization_url);
        } catch (err) {
          if (!form.isConnected) return;
          const code = err instanceof SessionError ? err.code : '';
          if (code === 'invalid_current_password' || code === 'rate_limited') {
            setProblem({ text: accountError(err), invalid: code === 'invalid_current_password' });
            if (field instanceof HTMLInputElement) field.select();
          } else if (err instanceof SessionError && code === 'sso_main_address') {
            setProblem({ text: S.linkElsewhere(String(err.details.address ?? '')) });
          } else setProblem({ text: S.linkFailed, storage: !!storageWarning(err) });
          setPending(false);
        }
      }}
    >
      <label htmlFor="link-password">{S.linkPassword}</label>
      <input
        id="link-password"
        className="input"
        name="password"
        type="password"
        autoComplete="current-password"
        autoFocus
        required
        value={password}
        readOnly={pending}
        onChange={(event) => {
          setPassword(event.target.value);
          setProblem(null);
        }}
        aria-describedby={problem ? 'link-password-note link-password-error' : 'link-password-note'}
        aria-invalid={problem?.invalid || undefined}
      />
      <p className="small muted" id="link-password-note">
        {S.linkPasswordNote(name)}
        <br />
        {RS.beforeLink}
      </p>
      {problem && (
        <p className="form-error" role="alert" id="link-password-error">
          {problem.text}{' '}
          {problem.storage && (
            <>
              {storageText(!!user.administrator)} {!!user.administrator && <StorageLink />}
            </>
          )}
        </p>
      )}
      {/* 기다리는 동안 단추를 끄지 않는다: 초점이 있는 단추가 꺼지면 초점이 사라져 계정 메뉴가 닫힌다. */}
      <Button variant="primary" type="submit" disabled={!password} aria-busy={pending}>
        {pending ? S.redirecting : S.menuLink(name)}
      </Button>
    </form>
  );
}

/** 사용자 관리 표의 로그인 방식 칸 */
export function signInMethod(user: User, name: string): string {
  if (!user.sso_linked) return user.password_login === false ? SA.none : S.signInPassword;
  return user.password_login === false ? S.signInSso(name) : S.signInBoth(name);
}
