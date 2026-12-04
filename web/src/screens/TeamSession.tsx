import { admin as adminMessages } from '../messages.admin';
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { accounts as M, app } from '../messages';
import { USERNAME_PATTERN, accountError, session, type User } from '../api/session';
import { Button } from '../components/Button';
import { BrandMark } from '../components/icons';
import { LoadingBlock } from '../components/StateMessage';
import { PageHeading } from '../components/PageHeading';
import { usePageTitle } from '../usePageTitle';

import './team.css';

const Context = createContext<User | null>(null);

/** 로그인한 사용자. 팀 로그인이 없는 구성(가짜 어댑터)에서는 null */
export const useAccount = (): User | null => useContext(Context);

const People = createContext<Record<string, string> | undefined>(undefined);
const peopleKey = ['session-people'];

export function usePersonName() {
  const people = useContext(People);
  return (username: string | null | undefined) => {
    const display = username && people && Object.hasOwn(people, username) ? people[username] : null;
    return display && display !== username ? `${display} (${username})` : (username ?? '');
  };
}

function PeopleProvider({ children }: { children: ReactNode }) {
  const { data } = useQuery({
    queryKey: peopleKey,
    queryFn: () => session<{ people: Record<string, string> }>('people'),
    refetchInterval: 60000,
  });
  return <People.Provider value={data?.people}>{children}</People.Provider>;
}

export function TeamSession({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>();
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const cache = useQueryClient();
  useEffect(() => {
    let active = true;
    const expired = () => {
      setUser(null);
      cache.clear();
    };
    window.addEventListener('mv-expired', expired);
    session<User>('me')
      .then((u) => active && setUser(u))
      .catch(() => active && setUser(null));
    return () => {
      active = false;
      window.removeEventListener('mv-expired', expired);
    };
  }, [cache]);
  useEffect(() => {
    if (!user) return;
    const verify = () => {
      void session<User>('me')
        .then((current) => {
          if (current.id !== user.id) location.reload();
        })
        .catch(() => {});
    };
    const timer = window.setInterval(verify, 60000);
    window.addEventListener('focus', verify);
    window.addEventListener('pageshow', verify);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', verify);
      window.removeEventListener('pageshow', verify);
    };
  }, [user]);
  if (user === undefined)
    return (
      <main id="main">
        <LoadingBlock text={M.loading} />
      </main>
    );
  if (user)
    return (
      <Context.Provider value={user}>
        <PeopleProvider>{children}</PeopleProvider>
      </Context.Provider>
    );
  return (
    <main id="main" className="login-page">
      <form
        className="card pad login-card"
        onSubmit={async (e) => {
          e.preventDefault();
          const data = Object.fromEntries(new FormData(e.currentTarget));
          setPending(true);
          try {
            const result = await session<{ user: User }>('login', 'POST', data);
            setError('');
            setUser(result.user);
          } catch {
            setError(M.invalid);
          } finally {
            setPending(false);
          }
        }}
      >
        <div className="login-brand">
          <BrandMark />
          <span>{app.brandName}</span>
        </div>
        <h1>{M.login}</h1>
        <p className="muted">{M.loginLead}</p>
        <div className="field">
          <label htmlFor="login-user">{M.username}</label>
          <input
            id="login-user"
            className="input"
            name="username"
            autoComplete="username"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="login-password">{M.password}</label>
          <input
            id="login-password"
            className="input"
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
        </div>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" disabled={pending} aria-busy={pending}>
          {M.login}
        </Button>
      </form>
    </main>
  );
}

export function AccountHeader() {
  const user = useContext(Context);
  const person = usePersonName();
  const menu = useRef<HTMLDetailsElement>(null);
  const trigger = useRef<HTMLElement>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const close = () => menu.current?.removeAttribute('open');
  const end = async (everywhere: boolean) => {
    setPending(true);
    setError('');
    try {
      await session(everywhere ? 'logout?everywhere=true' : 'logout', 'POST');
      location.reload();
    } catch {
      setError(M.error);
      setPending(false);
    }
  };
  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node)) close();
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, []);
  if (!user) return null;
  return (
    <details
      ref={menu}
      className="account-menu"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && menu.current?.open) {
          event.stopPropagation();
          close();
          trigger.current?.focus();
        }
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) close();
      }}
    >
      <summary
        ref={trigger}
        className="btn account-trigger"
        aria-label={app.accountMenu(person(user.username))}
      >
        <svg
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <circle cx="12" cy="8" r="3" />
          <path d="M5 20v-2a7 5 0 0 1 14 0v2" />
        </svg>
        <span>{person(user.username)}</span>
      </summary>
      <div className="card account-options">
        <strong>{person(user.username)}</strong>
        {!!user.administrator && (
          <Link className="btn" to="/admin" onClick={close}>
            {adminMessages.link}
          </Link>
        )}
        <button type="button" className="btn" disabled={pending} onClick={() => void end(false)}>
          {M.logout}
        </button>
        {/* 이 계정의 모든 세션을 끝낸다 (잃어버린 기기, 공용 PC). 다시 로그인하면 되므로 확인 상자는 두지 않는다. */}
        <button
          type="button"
          className="btn ghost"
          disabled={pending}
          title={M.logoutEverywhereNote}
          aria-describedby="logout-everywhere-note"
          onClick={() => void end(true)}
        >
          {M.logoutEverywhere}
        </button>
        <span id="logout-everywhere-note" className="small muted">
          {M.logoutEverywhereNote}
        </span>
        {error && <span role="alert">{error}</span>}
      </div>
    </details>
  );
}

export function UsersScreen() {
  const actor = useContext(Context);
  const cache = useQueryClient();
  usePageTitle(M.users);
  const [rows, setRows] = useState<User[]>([]);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const refresh = async () => setRows((await session<{ users: User[] }>('users')).users);
  useEffect(() => {
    if (actor?.administrator) refresh().catch(() => setMessage({ ok: false, text: M.error }));
  }, [actor]);
  async function save(path: string, method: string, body: unknown): Promise<boolean> {
    try {
      await session(path, method, body);
      await refresh();
      await cache.invalidateQueries({ queryKey: peopleKey });
      setMessage({ ok: true, text: M.done });
      return true;
    } catch (err) {
      setMessage({ ok: false, text: accountError(err) });
      return false;
    }
  }
  if (!actor?.administrator)
    return (
      <section className="screen">
        <PageHeading>{M.users}</PageHeading>
        <p className="lead">{M.forbidden}</p>
        <div>
          <Link className="btn primary" to="/">
            {adminMessages.home}
          </Link>
        </div>
      </section>
    );
  return (
    <section className="screen team-account">
      <div>
        <PageHeading>{M.users}</PageHeading>
        <p className="lead">{M.usersLead}</p>
      </div>
      <form
        className="card pad team-add"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          // 거절되면 입력을 지우지 않는다 (무엇이 틀렸는지 보고 고친다).
          // 표시 이름을 비우면 보내지 않는다 (서버가 로그인 아이디를 표시 이름으로 쓴다).
          const body = Object.fromEntries(
            [...new FormData(form)].filter(
              ([k, v]) => !(k === 'display_name' && !String(v).trim()),
            ),
          );
          void save('users', 'POST', body).then((ok) => ok && form.reset());
        }}
      >
        <h2>{M.addTitle}</h2>
        <div className="team-add-fields">
          <div className="field">
            <label htmlFor="new-user">{M.username}</label>
            <input
              id="new-user"
              className="input"
              name="username"
              required
              minLength={3}
              maxLength={80}
              pattern={USERNAME_PATTERN}
              title={M.usernameHelp}
              autoComplete="off"
              spellCheck={false}
              aria-describedby="new-user-help"
            />
          </div>
          <div className="field">
            <label htmlFor="new-display-name">{M.displayName}</label>
            <input
              id="new-display-name"
              className="input"
              name="display_name"
              maxLength={80}
              autoComplete="off"
              aria-describedby="new-display-name-help"
            />
          </div>
          <div className="field">
            <label htmlFor="new-password">{M.password}</label>
            <input
              id="new-password"
              className="input"
              name="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={12}
              aria-describedby="new-password-help"
            />
          </div>
          <Button type="submit" variant="primary">
            {M.add}
          </Button>
        </div>
        <p className="small muted" id="new-user-help">
          {M.usernameHelp}
        </p>
        <p className="small muted" id="new-display-name-help">
          {M.displayNameHelp}
        </p>
        <p className="small muted" id="new-password-help">
          {M.passwordHelp}
        </p>
      </form>
      {message && (
        <p role={message.ok ? 'status' : 'alert'} className={message.ok ? 'form-ok' : 'form-error'}>
          {message.text}
        </p>
      )}
      <div className="card pad table-scroll">
        <table className="data-table">
          <caption>{M.listTitle}</caption>
          <thead>
            <tr>
              <th scope="col">{M.colName}</th>
              <th scope="col">{M.colRole}</th>
              <th scope="col">{M.colState}</th>
              <th scope="col">{M.colActions}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((u) => (
              <tr key={u.id}>
                <th scope="row">
                  {u.display_name ?? u.username}
                  {u.display_name && u.display_name !== u.username && (
                    <div className="small muted">{u.username}</div>
                  )}
                </th>
                <td>{u.administrator ? M.roleAdmin : M.roleMember}</td>
                <td className={u.disabled ? 'muted' : undefined}>
                  {u.disabled ? M.stateDisabled : M.stateActive}
                </td>
                <td>
                  <div className="row">
                    <form
                      className="row"
                      onSubmit={(e) => {
                        e.preventDefault();
                        void save(
                          'users/' + u.id,
                          'PATCH',
                          Object.fromEntries(new FormData(e.currentTarget)),
                        );
                      }}
                    >
                      <input
                        className="input sm"
                        name="display_name"
                        required
                        maxLength={80}
                        key={u.display_name}
                        defaultValue={u.display_name ?? u.username}
                        aria-label={`${M.displayName} (${u.username})`}
                      />
                      <Button size="sm" type="submit">
                        {M.saveDisplayName}
                      </Button>
                    </form>
                    <form
                      className="row"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const form = e.currentTarget;
                        void save(
                          'users/' + u.id + '/password',
                          'PUT',
                          Object.fromEntries(new FormData(form)),
                        );
                        form.reset();
                      }}
                    >
                      <input
                        className="input sm"
                        name="password"
                        type="password"
                        required
                        minLength={12}
                        autoComplete="new-password"
                        aria-label={M.resetAria(u.username)}
                        placeholder={M.newPassword}
                      />
                      <Button size="sm" type="submit">
                        {M.reset}
                      </Button>
                    </form>
                    {u.id !== actor.id && (
                      <Button
                        size="sm"
                        variant={u.disabled ? 'default' : 'danger'}
                        onClick={() =>
                          void save('users/' + u.id, 'PATCH', { disabled: !u.disabled })
                        }
                      >
                        {u.disabled ? M.enable : M.disable}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
