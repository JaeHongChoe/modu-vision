import { admin as adminMessages } from '../messages.admin';
import { localizeAccountInputs } from './accountValidation';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type MutableRefObject,
} from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useQuery } from '../api/cacheWrite';
import { accounts as M, app, common } from '../messages';
import { operation } from '../messages.operation';
import { storageText } from '../messages.lifecycle';
import {
  accountError,
  readUnsaved,
  session,
  SessionError,
  type ExpiredDetail,
  type SessionEnd,
  type SessionInfo,
  type UnsavedAction,
  type User,
} from '../api/session';
import { OTHER_PERSON, closeSignIn, holdSignIn, ownSignIn, signInToken } from '../api/ownSignIn';
import {
  PasswordChangeForm,
  SessionWarning,
  UnsavedNotice,
  endedMessage,
  unsavedTime,
} from './AccountSecurity';
import { Button } from '../components/Button';
import {
  AccountActionNotice,
  useAccountAction,
  useDraftLoss,
  type AccountFailure,
} from './AccountActions';
import { BrandMark } from '../components/icons';
import { LoadingBlock, RetryNotice } from '../components/StateMessage';
import { Handover, type HandoverPassword } from './admin/Handover';
import { ResetPassword } from './admin/ResetPassword';
import { useUserList } from './admin/useUserList';
import { storageWarning } from '../api/storageWarning';
import { ReadFailure, StorageLink } from './StorageReadNotice';
import { helpPath } from './help/manual';
import { setupKeys } from '../api/setupHooks';
import { PageHead } from '../components/PageHeading';
import { usePageTitle } from '../usePageTitle';
import { sso as S } from '../messages.notify';
import {
  account as accountText,
  firstLogin as F,
  ssoAdmin as SA,
  userList as U,
} from '../messages.team';
import { admin as A } from '../messages.admin';
import { stopUser as Stop, userForm as UF } from '../messages.signin';
import { formatDateTime } from '../domain/format';
import { useApi } from '../api/context';
import { ConfirmDialog } from '../components/Dialogs';
import { NewUserForm } from './admin/UsersNewForm';
import { DisplayNameForm } from './admin/AccountNames';
import {
  changeProblem,
  changeRequest,
  confirmedChange,
  type UserChange,
  type UserNotice,
} from './admin/accountUpdates';
import {
  SsoMenu,
  SsoSignIn,
  signInMethod,
  ssoErrorText,
  startSso,
  useSignInOptions,
  useSsoReturn,
} from './SignIn';

import { OtherPerson } from './OtherPerson';
import { OwnPages } from './OwnPages';
import { draftsHeld, releaseDrafts } from './reading/windowDraft';
import { dropAnswers, onOtherTab, openToday, tellOtherTabs } from './signInKeeping';

import './team.css';

const Context = createContext<User | null>(null);
const HeaderNotices = createContext<ReactNode>(null);

export function AccountNotices() {
  return useContext(HeaderNotices);
}

const OwnReset = createContext<() => void>(() => {});
const LateNotice = createContext<(problem: AccountFailure | null) => void>(() => {});

/** 로그인한 사용자. 팀 로그인이 없는 구성(가짜 어댑터)에서는 null */
export const useAccount = (): User | null => useContext(Context);

const People = createContext<Record<string, string> | undefined>(undefined);
const peopleKey = ['session-people'];

/**
 * 기록에 남은 사용자 이름을 화면에 보일 이름으로. 표시 이름만 보이고, 같은 이름을 쓰는 사람이 또 있을 때와
 * `withId`(사용자 관리와 기록)에서만 로그인 아이디를 괄호로 붙인다.
 */
export function personLabel(
  username: string | null | undefined,
  people: Record<string, string> | undefined,
  withId = false,
): string {
  // 로그인 없는 단일 사용자 구성은 서버가 'process-token'으로 기록한다. 내부 이름 대신 화면 용어로 보인다.
  // 서버가 스스로 한 일은 'server'로 남는다. 이전 버전에서 같은 아이디로 만든 계정이 있으면 그 사람의 이름을 보인다.
  if (username === 'server' && !(people && Object.hasOwn(people, username))) return U.serverAction;
  if (username === 'process-token') return operation.history.localOperator;
  const display = username && people && Object.hasOwn(people, username) ? people[username] : null;
  if (!display || display === username) return username ?? '';
  const shared =
    withId ||
    Object.entries(people!).some(
      ([id, name]) => id !== username && (name.trim() || id) === display.trim(),
    );
  return shared ? `${display} (${username})` : display;
}

/** `withId`: 누구였는지 나중에 따지는 기록에서는 로그인 아이디를 늘 함께 보인다. */
export function usePersonName(withId = false) {
  const people = useContext(People);
  return (username: string | null | undefined) => personLabel(username, people, withId);
}

function PeopleProvider({ children }: { children: ReactNode }) {
  const { data } = useQuery({
    queryKey: peopleKey,
    queryFn: () => session<{ people: Record<string, string> }>('people'),
    refetchInterval: 60000,
  });
  return <People.Provider value={data?.people}>{children}</People.Provider>;
}

/** 로그인하지 않은 동안에는 탭 제목에도 앞사람의 화면과 프로젝트 이름을 두지 않는다. */
function DoorTitle({ title }: { title: string }) {
  usePageTitle(title);
  return null;
}

/** 이전 로그인에서 시작한 저장·로그아웃 요청의 진행 상태는 이번 로그인과 분리한다. */
function FirstPassword({
  user,
  carried,
  onDone,
}: {
  user: User;
  carried: MutableRefObject<string | undefined>;
  onDone: () => void;
}) {
  const [firstNotice, setFirstNotice] = useState<AccountFailure | null>(null);
  const firstExit = useAccountAction(setFirstNotice);
  const retryExit = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (firstNotice) retryExit.current?.focus();
  }, [firstNotice]);
  const [changing, setChanging] = useState(false);
  return (
    <main id="main" className="login-page login-update">
      <DoorTitle title={M.temporaryTitle} />
      <div className="card pad login-card">
        <div className="login-brand">
          <BrandMark />
          <span>{app.brandName}</span>
        </div>
        <h1>{M.temporaryTitle}</h1>
        <p className="muted">
          {firstNotice ? F.resume : carried.current ? F.carriedLead : M.temporaryLead}
        </p>
        {firstExit.pending ? (
          <LoadingBlock text={accountText.signingOut} />
        ) : (
          <PasswordChangeForm
            forced
            carried={carried.current}
            user={user}
            onSaving={setChanging}
            onDone={onDone}
          />
        )}
        {firstNotice && (
          <AccountActionNotice problem={firstNotice} admin={!!user.administrator} forced />
        )}
        <Button
          variant="ghost"
          ref={retryExit}
          disabled={changing || !!firstExit.pending}
          aria-busy={!!firstExit.pending}
          onClick={() => {
            carried.current = undefined;
            void firstExit.run('logout');
          }}
        >
          {M.logout}
        </Button>
        {firstExit.question}
      </div>
    </main>
  );
}

/** 관리자가 아닌 사람이 관리 화면의 주소에서 로그인했다. 거절 화면 대신 오늘을 연다. */
const refusedAddress = (user: User) =>
  !user.administrator &&
  /^\/(admin|users|assistant\/settings)(\/|$)/.test(window.location.pathname);

export function TeamSession({ children }: { children: ReactNode }) {
  useEffect(localizeAccountInputs, []);
  const [user, setUser] = useState<User | null>();
  const [lateNotice, setLateNotice] = useState<AccountFailure | null>(null);
  const [readFailure, setReadFailure] = useState('');
  const [readAttempt, setReadAttempt] = useState(0);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  // 로그인이 끝난 까닭과, 그 순간 저장되지 않은 작업. 같은 사람이 다시 로그인하면 보던 경로는 그대로다.
  const [ended, setEnded] = useState<SessionEnd | 'own-reset' | null>(null);
  const [unsaved, setUnsaved] = useState<UnsavedAction | null>(() => readUnsaved());
  const signedIn = useRef(false);
  /** 이 문서가 화면을 보여 준 마지막 계정. 다른 사람이 로그인하면 문서를 버리고 오늘을 새로 연다. */
  const holder = useRef<string | null>(null);
  const holderName = useRef<string | null>(null);
  const loss = useDraftLoss();
  /** 이 탭의 사람이 아닌 사람이 로그인했는데, 저장하지 않은 편집 때문에 탭을 떠나지 않았다 */
  const [taken, setTaken] = useState(false);
  const leaving = useRef(false);
  const [info, setInfo] = useState<SessionInfo | undefined>();
  const absoluteSeconds = useRef<number | undefined>(undefined);
  const cache = useQueryClient();
  const signInQuery = useSignInOptions();
  const signIn = signInQuery.isSuccess ? signInQuery.data : undefined;
  const [ssoReturn, clearSsoReturn] = useSsoReturn();
  const ssoName = signIn?.sso?.name;
  const ssoFailed = !!ssoReturn.error && !ssoInformational(ssoReturn.error);
  // 로그인 양식에서 방금 입력한 비밀번호. 임시 비밀번호를 바꾸는 화면이 다시 묻지 않도록 메모리에만 잠시 둔다.
  const carried = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (user) {
      signedIn.current = true;
      if (!user.password_change_required) {
        holder.current = user.id;
        holderName.current = user.username;
      }
      if (user.session) absoluteSeconds.current = user.session.absolute_seconds;
    }
  }, [user]);
  const afterOwnReset = useCallback(() => {
    setEnded('own-reset');
    setInfo(undefined);
    setUser(null);
    dropAnswers(cache);
  }, [cache]);
  const verifyNow = useCallback(() => {
    void session<User>('me').catch(() => {});
  }, []);
  // 다른 사람이 로그인했다. 앞사람의 화면을 먼저 가리고 요청을 막은 뒤 오늘을 연다. 저장하지 않은 편집이 있으면
  // 브라우저가 떠날지 묻고, 묻는 동안에는 타이머가 멈춘다. 남기로 하면 그 뒤에 앞사람의 화면을 문서에서 지운다.
  const giveUp = useCallback(() => {
    if (leaving.current) return;
    leaving.current = true;
    closeSignIn();
    document.documentElement.style.visibility = 'hidden';
    window.addEventListener('beforeunload', () => window.setTimeout(() => setTaken(true)), {
      once: true,
    });
    openToday();
  }, []);
  useEffect(() => {
    let active = true;
    const expired = (event: Event) => {
      const detail = (event as CustomEvent<ExpiredDetail>).detail as ExpiredDetail | undefined;
      const reason = detail?.reason ?? 'ended';
      // 처음 접속에서 쿠키가 없는 경우는 알릴 것이 없다. 만료된 로그인은 새로 고침 뒤에도 까닭을 보인다.
      if (signedIn.current || reason === 'idle' || reason === 'absolute')
        setEnded((current) => (current === 'own-reset' ? current : reason));
      if (detail?.unsaved) setUnsaved(detail.unsaved);
      carried.current = undefined;
      setInfo(undefined);
      setUser(null);
      dropAnswers(cache);
    };
    const unsavedEarlier = (event: Event) =>
      setUnsaved((event as CustomEvent<UnsavedAction>).detail);
    window.addEventListener('mv-unsaved', unsavedEarlier);
    window.addEventListener('mv-expired', expired);
    const token = signInToken();
    session<User | null>('me?optional=1')
      .then((u) => {
        if (!active) return;
        if (u?.sso_linked && !u.password_change_required && refusedAddress(u)) {
          openToday();
          return;
        }
        if (u) holdSignIn(u.id, token);
        setUser(u);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof SessionError && err.status === 401) setUser(null);
        else
          setReadFailure(
            storageWarning(err) ? accountText.sessionSpace : accountText.sessionUnknown,
          );
      });
    return () => {
      active = false;
      window.removeEventListener('mv-unsaved', unsavedEarlier);
      window.removeEventListener('mv-expired', expired);
    };
  }, [cache, readAttempt]);
  useEffect(() => {
    if (!user || taken) return;
    let active = true;
    const verify = () => {
      const token = signInToken();
      void session<User>('me')
        .then((current) => {
          if (!active) return;
          if (current.id !== user.id) giveUp();
          else {
            holdSignIn(current.id, token);
            document.documentElement.style.visibility = '';
            setInfo(current.session);
            if (
              user.sso_linked !== current.sso_linked ||
              user.sso_pending !== current.sso_pending ||
              user.sso_identity !== current.sso_identity ||
              user.password_login !== current.password_login
            ) {
              setUser((previous) => (previous?.id === current.id ? current : previous));
            }
          }
        })
        .catch(() => {
          // 되살린 화면의 주인을 확인하지 못했으면 가린 채 두지 않고 처음부터 다시 읽는다.
          if (active && document.documentElement.style.visibility) location.reload();
        });
    };
    // 브라우저가 통째로 되살리는 화면(뒤로 가기)은 누구의 로그인인지 확인할 때까지 가린다.
    const hide = (event: PageTransitionEvent) => {
      if (event.persisted) document.documentElement.style.visibility = 'hidden';
    };
    const timer = window.setInterval(verify, 60000);
    const forget = onOtherTab(verify);
    window.addEventListener(OTHER_PERSON, giveUp);
    window.addEventListener('focus', verify);
    window.addEventListener('pageshow', verify);
    window.addEventListener('pagehide', hide);
    return () => {
      active = false;
      window.clearInterval(timer);
      forget();
      window.removeEventListener(OTHER_PERSON, giveUp);
      window.removeEventListener('focus', verify);
      window.removeEventListener('pageshow', verify);
      window.removeEventListener('pagehide', hide);
      document.documentElement.style.visibility = '';
    };
  }, [user, taken, giveUp]);
  if (taken) return <OtherPerson />;
  if (user === undefined && readFailure)
    return (
      <main id="main" className="login-page">
        <div className="card pad login-card">
          <div className="login-brand">
            <BrandMark />
            <span>{app.brandName}</span>
          </div>
          <h1>{accountText.checkSession}</h1>
          <RetryNotice
            message={readFailure}
            onRetry={() => {
              setReadFailure('');
              setReadAttempt((previous) => previous + 1);
            }}
          />
        </div>
      </main>
    );
  if (user === undefined)
    return (
      <main id="main">
        <LoadingBlock text={M.loading} />
      </main>
    );
  if (user?.password_change_required)
    return (
      <FirstPassword
        key={user.id}
        user={user}
        carried={carried}
        onDone={() => {
          carried.current = undefined;
          const another = !!holder.current && holder.current !== user.id;
          if (another || refusedAddress(user)) {
            if (another || draftsHeld()) releaseDrafts();
            openToday();
            return;
          }
          setUser((previous) =>
            previous?.id === user.id ? { ...previous, password_change_required: false } : previous,
          );
        }}
      />
    );
  if (user) {
    const notices = (
      <div className="session-bars">
        {lateNotice && (
          <div className="session-bar fail" role="alert">
            <AccountActionNotice problem={lateNotice} banner admin={!!user.administrator} />
            <Button size="sm" onClick={() => setLateNotice(null)}>
              {S.dismiss}
            </Button>
          </div>
        )}
        {unsaved && <UnsavedNotice action={unsaved} onDismiss={() => setUnsaved(null)} />}
        {(ssoReturn.linked || ssoReturn.error) && (
          <div
            className={ssoFailed ? 'session-bar fail' : 'session-bar'}
            role={ssoFailed ? 'alert' : 'status'}
          >
            <p>
              {ssoReturn.error === 'disk_nearly_full' ? (
                <>
                  {S.checkResult} {storageText(!!user.administrator)}{' '}
                  {!!user.administrator && <StorageLink />}
                </>
              ) : ssoReturn.error ? (
                ssoErrorText(ssoReturn.error)
              ) : (
                S.linked
              )}
            </p>
            <Button size="sm" onClick={clearSsoReturn}>
              {S.dismiss}
            </Button>
          </div>
        )}
        <SessionWarning
          initial={info ?? user.session}
          onExpired={verifyNow}
          reauthenticate={
            user.password_login !== false
              ? undefined
              : user.sso_pending
                ? { note: accountText.pending }
                : !user.sso_linked
                  ? { note: accountText.detached }
                  : ssoName
                    ? {
                        label: S.renew(ssoName),
                        note: S.renewNote,
                        onClick: () => void loss.ask('company').then((go) => go && startSso()),
                      }
                    : {
                        label: common.retry,
                        note: SA.loadFailed,
                        onClick: () => void signInQuery.refetch(),
                      }
          }
        />
      </div>
    );
    return (
      <Context.Provider value={user}>
        <HeaderNotices.Provider value={notices}>
          <LateNotice.Provider value={setLateNotice}>
            <OwnReset.Provider value={afterOwnReset}>
              {loss.question}
              <OwnPages person={user.id}>
                <PeopleProvider>{children}</PeopleProvider>
              </OwnPages>
            </OwnReset.Provider>
          </LateNotice.Provider>
        </HeaderNotices.Provider>
      </Context.Provider>
    );
  }
  return (
    <main id="main" className="login-page">
      <DoorTitle title={M.login} />
      <form
        className="card pad login-card"
        onSubmit={async (e) => {
          e.preventDefault();
          if (pending) return;
          const data = Object.fromEntries(new FormData(e.currentTarget));
          // 앞사람과 글자까지 같은 아이디가 아니면 잃을 초안이 있을 때 먼저 묻는다
          if (!(await loss.ask('account', data.username === holderName.current))) return;
          setPending(true);
          try {
            const result = await session<{ user: User; session: User['session'] }>(
              'login',
              'POST',
              data,
            );
            tellOtherTabs();
            // 다른 사람이 쓰던 문서다. 받아 둔 답, 입력과 보던 주소를 버리고 오늘을 새로 연다.
            const another = holder.current !== null && holder.current !== result.user.id;
            // 앞사람의 화면에서 아직 끝나지 않은 저장이 새 로그인으로 이어지지 않게 한다.
            if (another)
              closeSignIn(result.user.password_change_required ? result.user.id : undefined);
            else holdSignIn(result.user.id);
            if ((another || refusedAddress(result.user)) && !result.user.password_change_required) {
              // 앞사람의 읽기 초안을 두고 떠날지 다음 사람에게 묻지 않는다. 창의 저장소에 있으면 본인에게 돌아간다.
              if (another || draftsHeld()) releaseDrafts();
              openToday();
              return;
            }
            // 자리를 비운 동안 서버의 판정 안내가 바뀌었을 수 있다. 같은 주소에서 새 화면과 새 세션을 읽는다.
            // 임시 비밀번호나 저장소에 남길 수 없던 미저장 알림은 메모리에서 계속 전달한다.
            // 창의 저장소에 남길 수 없던 읽기 초안도 문서와 함께 사라지므로, 그때는 다시 읽지 않고 이어서 저장한다.
            if (
              ended &&
              !result.user.password_change_required &&
              (!unsaved || readUnsaved()) &&
              draftsHeld()
            ) {
              releaseDrafts();
              location.reload();
              return;
            }
            setError('');
            setInfo(result.session);
            setEnded(null);
            clearSsoReturn();
            setLateNotice(null);
            carried.current = result.user.password_change_required
              ? String(data.password ?? '')
              : undefined;
            setUser({ ...result.user, session: result.session });
          } catch (err) {
            setError(accountError(err, 'login'));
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
        <p className="muted">{ssoName ? S.loginLead(ssoName) : M.loginLead}</p>
        {ended && (
          <p className="login-notice" role="status">
            {ended === 'own-reset' ? U.resetDone : endedMessage(ended, absoluteSeconds.current)}
          </p>
        )}
        {unsaved && (
          <p className="login-notice fail" role="alert">
            {M.unsaved(unsaved.label, unsavedTime(unsaved))}
          </p>
        )}
        {ssoReturn.error && (
          <p className={ssoFailed ? 'login-notice fail' : 'login-notice'} role="alert">
            {ssoErrorText(ssoReturn.error)}
          </p>
        )}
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
        {signInQuery.isError && (
          <RetryNotice message={SA.loadFailed} onRetry={() => void signInQuery.refetch()} />
        )}
        {ssoName && <SsoSignIn name={ssoName} />}
        <p className="small muted">{U.browsers}</p>
      </form>
      {loss.question}
    </main>
  );
}

/** 사내 계정 로그인에서 돌아온 알림 중 실패가 아닌 것(신청 접수, 본인 취소) */
const ssoInformational = (code: string) =>
  code === 'sso_pending_approval' || code === 'sso_cancelled';

export function AccountHeader() {
  const user = useContext(Context);
  // 본인이 어느 계정으로 로그인했는지는 표시 이름만으로 알 수 없다.
  const person = usePersonName(true);
  const people = useContext(People);
  const menu = useRef<HTMLDetailsElement>(null);
  const trigger = useRef<HTMLElement>(null);
  const [error, setError] = useState<AccountFailure | null>(null);
  const showLateNotice = useContext(LateNotice);
  const [expanded, setExpanded] = useState(false);
  const close = () => {
    setExpanded(false);
    setError(null);
  };
  const { pending, run, question } = useAccountAction((problem) => {
    if (!menu.current) return;
    if (!problem || menu.current.open) setError(problem);
    if (!problem || !menu.current.open) showLateNotice(problem);
  });
  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node)) close();
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, []);
  if (!user) return null;
  const options = (
    <details
      ref={menu}
      className="account-menu"
      open={expanded}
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
        onClick={(event) => {
          event.preventDefault();
          if (expanded) close();
          else setExpanded(true);
        }}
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
        {/* 머리글에는 표시 이름만 둔다. 로그인 아이디는 메뉴 첫 줄과 접근성 이름에 있다. */}
        <span>
          {(people && Object.hasOwn(people, user.username) && people[user.username]) ||
            user.username}
        </span>
      </summary>
      <div className="card account-options">
        <strong>{person(user.username)}</strong>
        {!!user.administrator && (
          <Link className="btn" to="/admin" onClick={close}>
            {adminMessages.link}
          </Link>
        )}
        {user.password_login !== false && (
          <Link className="btn" to="/account/password" onClick={close}>
            {M.changePassword}
          </Link>
        )}
        {/* 본인 확인 입력을 다음에 메뉴를 여는 사람에게 남기지 않는다. */}
        {expanded && (
          <SsoMenu
            key={pending && !user.sso_linked ? 'closing' : 'ready'}
            user={user}
            onUnlink={() => void run('unlink')}
            unlinking={pending === 'unlink'}
            busy={!!pending}
          />
        )}
        {pending === 'unlink' && (
          <span className="small muted" role="status">
            {accountText.unlinking}
          </span>
        )}
        {error?.action === 'unlink' && (
          <AccountActionNotice problem={error} admin={!!user.administrator} />
        )}
        <button
          type="button"
          className="btn"
          aria-disabled={!!pending}
          aria-busy={pending === 'logout'}
          onClick={() => void run('logout')}
        >
          {M.logout}
        </button>
        {/* 이 계정의 모든 세션을 끝낸다 (잃어버린 기기, 공용 PC). 다시 로그인하면 되므로 확인 상자는 두지 않는다. */}
        <button
          type="button"
          className="btn"
          aria-disabled={!!pending}
          aria-busy={pending === 'everywhere'}
          title={M.logoutEverywhereNote}
          aria-describedby="logout-everywhere-note"
          onClick={() => void run('everywhere')}
        >
          {M.logoutEverywhere}
        </button>
        <span id="logout-everywhere-note" className="small muted">
          {M.logoutEverywhereNote}
        </span>
        {pending && pending !== 'unlink' && (
          <span className="small muted" role="status">
            {pending === 'everywhere' ? accountText.signingOutEverywhere : accountText.signingOut}
          </span>
        )}
        {error && error.action !== 'unlink' && (
          <AccountActionNotice problem={error} admin={!!user.administrator} />
        )}
      </div>
    </details>
  );
  return (
    <>
      {options}
      {question}
    </>
  );
}

const nameOf = (user: User) =>
  personLabel(
    user.username,
    user.display_name ? { [user.username]: user.display_name } : undefined,
    true,
  );

export function UsersScreen() {
  const actor = useContext(Context);
  const cache = useQueryClient();
  const afterOwnReset = useContext(OwnReset);
  const directory = useUserList(actor);
  const sso = directory.data?.sso;
  const ssoName = sso?.name;
  usePageTitle(M.users, A.title);
  const [filter, setFilter] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<UserNotice | null>(null);
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  function clearRow(id: string) {
    setErrors((previous) => (previous[id] ? { ...previous, [id]: undefined } : previous));
  }
  const [draft, setDraft] = useState(0);
  // 양식은 처음 열 때 만들고, 닫아도 입력한 내용을 지우지 않는다.
  const [form, setForm] = useState<'unopened' | 'open' | 'closed'>('unopened');
  const [managed, setManaged] = useState<ReadonlySet<string>>(new Set());
  const [unlinking, setUnlinking] = useState<User | null>(null);
  const [stopping, setStopping] = useState<User | null>(null);
  const site = useApi().site;
  const held = useQuery({
    queryKey: ['held-work', stopping?.id],
    queryFn: () => (site as NonNullable<typeof site>).getHeldWork(stopping?.id ?? ''),
    enabled: stopping !== null && Boolean(site),
    retry: false,
    gcTime: 0,
    staleTime: 0,
  });
  const [handover, setHandover] = useState<HandoverPassword | null>(null);
  const busy = saving || !directory.isSuccess || directory.isFetching;
  const blocked = busy || !!message?.review;
  const all = directory.data?.users ?? [];
  const showMethods = Boolean(ssoName) || all.some((u) => u.password_login === false);
  const search = filter.trim().normalize().toLocaleLowerCase('ko-KR');
  const rows = search
    ? all.filter((user) =>
        [user.display_name, user.username].some((name) =>
          name?.normalize().toLocaleLowerCase('ko-KR').includes(search),
        ),
      )
    : all;
  const refresh = async () => {
    const result = await directory.refetch();
    // 사용자를 다시 읽어도 변경 요청의 성공 여부는 확정할 수 없다.
    if (result.isSuccess && message?.review) {
      const { action, username } = message.review;
      const text = U.refreshed(username) + '\n' + U.review[action];
      setMessage((current) => (current === message ? { ok: null, text } : current));
      void cache.invalidateQueries({ queryKey: peopleKey });
      void cache.invalidateQueries({ queryKey: setupKeys.summary });
      if (action === 'create') void cache.invalidateQueries({ queryKey: ['access'] });
    }
    return result.data?.users;
  };
  const afterWrite = async () => {
    const [users] = await Promise.all([
      refresh(),
      cache.invalidateQueries({ queryKey: peopleKey }),
      cache.invalidateQueries({ queryKey: setupKeys.summary }),
    ]);
    return users;
  };
  async function save(user: User, change: UserChange, onChanged?: (current: User) => void) {
    if (blocked) return;
    setSaving(true);
    setMessage(null);
    clearRow(user.id);
    const { path, method, body } = changeRequest(user, change);
    const action = change.kind === 'reset' && actor?.id === user.id ? 'selfReset' : change.kind;
    try {
      if (!(await ownSignIn())) {
        setErrors((previous) => ({
          ...previous,
          [user.id]: U.target(user.username) + ' ' + U.identityFailed,
        }));
        return false;
      }
      let result: unknown;
      try {
        result = await session(path, method, body);
      } catch (err) {
        if (err instanceof SessionError && err.code === 'display_name_changed') {
          setFilter('');
          const current = (await afterWrite())?.find((row) => row.id === user.id);
          if (current) onChanged?.(current);
        }
        const problem = changeProblem(action, user.username, err);
        if (problem.review) setMessage(problem);
        else setErrors((previous) => ({ ...previous, [user.id]: problem.text }));
        return;
      }
      if (!confirmedChange(result, user, change)) {
        setMessage(changeProblem(action, user.username));
        return;
      }
      if (action === 'selfReset') {
        // session은 다른 로그인에서 시작된 응답을 버린다. 화면만 옮겼다면 로그인 종료를 계속 알린다.
        afterOwnReset();
        return;
      }
      let text: string = M.done;
      if (change.kind === 'reset') {
        text = M.doneTemporary;
        setHandover({ username: user.username, password: change.password });
      }
      if (action === 'unlink') text = S.unlinkDone;
      if (change.kind === 'access' && !change.disabled && !user.sso_pending) text = M.resumed;
      if (change.kind === 'access' && change.disabled) text = Stop.done(nameOf(user));
      else text = user.username + ' · ' + text;
      setMessage({ ok: true, text });
      await afterWrite();
      return true;
    } finally {
      setSaving(false);
    }
  }
  const refreshFailed = !!message?.review && directory.isError;
  const readSpace = refreshFailed && storageWarning(directory.error);
  const reload = (
    <Button size="sm" disabled={saving || directory.isFetching} onClick={() => void refresh()}>
      {U.reload}
    </Button>
  );
  const reviewRow =
    message?.review && message.review.action !== 'create'
      ? rows.find((user) => user.username === message.review?.username)
      : undefined;
  const result = message && (
    <div className="team-user-result">
      <p
        role={message.ok === false ? 'alert' : 'status'}
        className={message.ok === null ? 'small' : message.ok ? 'form-ok' : 'form-error'}
      >
        {message.text}
        {refreshFailed && '\n' + U.failed}
        {readSpace && !message.storage && ' ' + storageText(true, readSpace)}
        {(message.storage || readSpace) && (
          <>
            {' '}
            <StorageLink />
          </>
        )}
      </p>
      {message.review && reload}
      {message.ok && !message.review && (
        <Button size="sm" onClick={() => setMessage(null)}>
          {M.dismiss}
        </Button>
      )}
    </div>
  );
  if (!actor?.administrator)
    return (
      <section className="screen">
        <PageHead title={M.users} lead={M.forbidden} />
        <div>
          <Link className="btn primary" to="/">
            {adminMessages.home}
          </Link>
        </div>
      </section>
    );
  return (
    <section
      className="screen team-account"
      onInput={() => setMessage((current) => (current?.review ? current : null))}
    >
      <div className="row between">
        <PageHead above={A.title} title={M.users} />
        <Button
          variant={form === 'open' ? 'default' : 'primary'}
          aria-expanded={form === 'open'}
          aria-controls={form === 'unopened' ? undefined : 'new-user-form'}
          onClick={() => setForm(form === 'open' ? 'closed' : 'open')}
        >
          {form === 'open' ? UF.close : M.add}
        </Button>
      </div>
      {directory.isPending && <p role="status">{U.loading}</p>}
      {(directory.isError ||
        saving ||
        directory.isRefetching ||
        (message && !reviewRow) ||
        handover) && (
        <div className="team-user-update">
          {saving ? (
            <p role="status">{U.saving}</p>
          ) : (
            directory.isRefetching && <p role="status">{U.refreshing}</p>
          )}
          {!reviewRow && result}
          {handover && (
            <Handover
              key={handover.username + handover.password}
              {...handover}
              onClear={() => setHandover(null)}
            />
          )}
          {directory.isError && !message?.review && (
            <ReadFailure
              block={!storageWarning(directory.error)}
              standalone
              error={directory.error}
              message={U.failed}
              onRetry={() => void refresh()}
            />
          )}
        </div>
      )}
      {form !== 'unopened' && (
        <div id="new-user-form" hidden={form === 'closed'}>
          <NewUserForm
            key={draft}
            users={all}
            disabled={blocked}
            onClear={() => {
              setDraft((previous) => previous + 1);
              setMessage(null);
            }}
            onSaving={(active) => {
              setSaving(active);
              if (active) setMessage(null);
            }}
            onDone={async ({ created, handover: added, ...result }) => {
              setMessage(result);
              if (added) setHandover(added);
              if (created) {
                setFilter('');
                await afterWrite();
              }
            }}
          />
        </div>
      )}
      {ssoName && all.some((u) => u.sso_pending && !!u.disabled) && (
        <p className="small muted">{S.pendingNote}</p>
      )}
      {ssoName && all.some((u) => u.sso_pending && !u.disabled) && (
        <p className="small warn">{SA.enabledNote}</p>
      )}
      {directory.data && (
        <>
          <div className="row between">
            <label className="row small">
              <b>{U.search}</b>
              <input
                disabled={!!message?.review || saving}
                type="search"
                className="input search-input"
                placeholder={U.filter}
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
            </label>
            {directory.isSuccess && (
              <span className="small muted">{U.count(all.length, rows.length)}</span>
            )}
            {!message?.review && !directory.isError && reload}
          </div>
          {search && rows.length === 0 && (
            <p role="status" className="small muted">
              {U.empty}
            </p>
          )}
          <fieldset className="card pad table-scroll team-user-list" aria-label={M.listTitle}>
            <table className="data-table min-wide">
              <caption>{M.listTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">{M.colName}</th>
                  <th scope="col" className="cell-fit">
                    {M.colRole}
                  </th>
                  {showMethods && (
                    <th scope="col" className="cell-fit">
                      {S.colSignIn}
                    </th>
                  )}
                  <th scope="col" className="cell-fit">
                    {M.colState}
                  </th>
                  <th scope="col" className="team-user-manage">
                    {M.colActions}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((u) => {
                  const open = managed.has(u.id);
                  return (
                    <tr key={u.id} onInput={() => clearRow(u.id)}>
                      <th scope="row" className="team-user-name">
                        <div className="team-user-line" title={u.display_name ?? u.username}>
                          {u.display_name ?? u.username}
                        </div>
                        {u.display_name && u.display_name !== u.username && (
                          <div className="small muted team-user-line" title={u.username}>
                            {u.username}
                          </div>
                        )}
                      </th>
                      <td className="cell-fit">{u.administrator ? M.roleAdmin : M.roleMember}</td>
                      {showMethods && (
                        <td className="cell-fit">
                          <div
                            className="team-user-line"
                            title={signInMethod(u, ssoName ?? SA.title)}
                          >
                            {signInMethod(u, ssoName ?? SA.title)}
                          </div>
                          {u.sso_linked && (
                            <div
                              className="small muted sso-identity team-user-line"
                              title={u.sso_identity ?? undefined}
                            >
                              {u.sso_identity ? SA.identity(u.sso_identity) : SA.identityUnknown}
                            </div>
                          )}
                        </td>
                      )}
                      <td className={u.disabled ? 'team-user-state muted' : 'team-user-state'}>
                        {u.sso_pending && !u.disabled ? (
                          <>
                            <div>{SA.enabled}</div>
                            <div className="small warn">{SA.pending}</div>
                            {u.password_change_required && (
                              <div className="small">{M.stateTemporary}</div>
                            )}
                          </>
                        ) : u.sso_pending ? (
                          S.statePending
                        ) : u.disabled ? (
                          M.stateDisabled
                        ) : u.password_login === false && !u.sso_linked ? (
                          SA.resetRequired
                        ) : u.password_change_required ? (
                          M.stateTemporary
                        ) : (
                          M.stateActive
                        )}
                      </td>
                      <td>
                        {errors[u.id] && (
                          <p className="form-error" role="alert">
                            {errors[u.id]}
                          </p>
                        )}
                        {reviewRow === u && <div className="team-user-update">{result}</div>}
                        <div className="row">
                          <Button
                            size="sm"
                            aria-expanded={open}
                            aria-label={UF.manageFor(nameOf(u))}
                            onClick={() =>
                              setManaged((previous) => {
                                const next = new Set(previous);
                                if (!next.delete(u.id)) next.add(u.id);
                                return next;
                              })
                            }
                          >
                            {M.colActions}
                          </Button>
                          {u.id !== actor.id && u.sso_pending && (
                            <Button
                              size="sm"
                              disabled={blocked}
                              onClick={() => void save(u, { kind: 'access', disabled: false })}
                            >
                              {S.approve}
                            </Button>
                          )}
                        </div>
                        {open && (
                          <>
                            <fieldset className="row user-actions" disabled={blocked}>
                              <DisplayNameForm
                                user={u}
                                onSave={(seen, display_name, onChanged) =>
                                  save(seen, { kind: 'rename', display_name }, onChanged)
                                }
                              />
                              <ResetPassword
                                blocked={blocked}
                                user={u}
                                own={u.id === actor.id}
                                onSave={(password) => save(u, { kind: 'reset', password })}
                              />
                            </fieldset>
                            <fieldset
                              className="row user-actions account-access"
                              disabled={blocked}
                            >
                              {u.id !== actor.id && (!u.sso_pending || !u.disabled) && (
                                <Button
                                  size="sm"
                                  variant={u.disabled ? 'default' : 'danger'}
                                  onClick={() => {
                                    if (u.disabled)
                                      void save(u, { kind: 'access', disabled: false });
                                    else setStopping(u);
                                  }}
                                >
                                  {u.disabled ? M.enable : M.disable}
                                </Button>
                              )}
                              {ssoName && u.sso_linked && (
                                <Button size="sm" variant="ghost" onClick={() => setUnlinking(u)}>
                                  {S.unlink(ssoName)}
                                </Button>
                              )}
                            </fieldset>
                          </>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </fieldset>
        </>
      )}
      {directory.isSuccess && (
        <div className="row between small">
          <span>
            <b>{SA.title}</b> ·{' '}
            {sso
              ? SA.provider(sso.name) + ' · ' + SA[sso.newAccounts]
              : sso === null
                ? SA.inactive
                : SA.settingsUnknown}
          </span>
          <a
            className="link"
            target="_blank"
            rel="noopener"
            href={helpPath('administrator', '사내-계정-로그인')}
          >
            {SA.help}
          </a>
        </div>
      )}
      {!blocked && (
        <ConfirmDialog
          open={stopping !== null}
          onOpenChange={(open) => {
            if (!open) setStopping(null);
          }}
          title={Stop.title(stopping ? nameOf(stopping) : '')}
          body={
            <>
              <span className="team-stop-line">{Stop.effect}</span>
              <span className="team-stop-line" aria-live="polite">
                {held.isError
                  ? Stop.heldUnknown + ' ' + Stop.claims
                  : !held.data
                    ? Stop.heldReading
                    : Stop.held(held.data, formatDateTime(held.data.freeAt))}
              </span>
            </>
          }
          keepLabel={Stop.keep}
          confirmLabel={Stop.confirm}
          onConfirm={() => {
            if (stopping) void save(stopping, { kind: 'access', disabled: true });
          }}
        />
      )}
      {ssoName && !blocked && (
        <ConfirmDialog
          open={unlinking !== null}
          onOpenChange={(open) => {
            if (!open) setUnlinking(null);
          }}
          title={SA.confirmTitle(ssoName, unlinking?.display_name ?? unlinking?.username ?? '')}
          body={
            SA.confirmBody(ssoName, unlinking?.sso_identity) +
            (unlinking?.password_login === false ? ' ' + SA.confirmBodyNoPassword : '')
          }
          keepLabel={SA.keep}
          confirmLabel={SA.confirm}
          onConfirm={() => {
            const target = unlinking;
            if (target) void save(target, { kind: 'unlink' });
          }}
        />
      )}
    </section>
  );
}
