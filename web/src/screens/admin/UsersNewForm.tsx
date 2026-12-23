import { useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useApi, useProjects } from '../../api';
import { SessionError, USERNAME_PATTERN, session, type User } from '../../api/session';
import { Button } from '../../components/Button';
import { ReadFailure } from '../StorageReadNotice';
import { addedUser, changeProblem, type UserNotice } from './accountUpdates';
import { accounts as M } from '../../messages';
import { permission } from '../../messages.access';
import { newUser as N, userList as U } from '../../messages.team';
import { userForm as F } from '../../messages.signin';
import { helpPath } from '../help/manual';
import {
  changes,
  projectDigest,
  projectReview,
  reviewedRoles,
  roleLimit,
  roleRequest,
  type NewUserRole,
  type ProjectReview,
} from './newUserAccess';
import { NewUserRoles } from './NewUserRoles';
import { useAccountName } from './AccountNames';
import { temporaryPassword } from './temporaryPassword';

/** 추가한 사람에게 전달할 임시 비밀번호. 이 화면의 메모리에만 있고, 지우거나 화면을 떠나면 사라진다. */
function Handover({
  username,
  password,
  onClear,
}: {
  username: string;
  password: string;
  onClear: () => void;
}) {
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="team-handover" role="group" aria-label={F.handover(username)}>
      <p>
        <b>{F.handover(username)}</b> <span className="mono">{password}</span>
      </p>
      <p className="small muted">{F.handoverNote}</p>
      <div className="row">
        <Button size="sm" onClick={() => void copy()}>
          {F.copy}
        </Button>
        <Button size="sm" onClick={onClear}>
          {F.clear}
        </Button>
        <span className="small" role="status">
          {copied !== null && (copied ? F.copied : F.copyFailed)}
        </span>
      </div>
    </div>
  );
}

/**
 * 사용자 관리의 새 사용자 양식. 계정과 함께 프로젝트마다 역할을 정한다.
 * 계정과 역할을 한 요청으로 보낸다: 서버가 역할을 모두 저장한 뒤에 계정을 만들고, 하나라도 저장하지 못하면
 * 계정을 만들지 않는다. 그래서 정한 역할의 일부만 가진 계정은 생기지 않는다.
 */
export function NewUserForm({
  onDone,
  disabled,
  users,
  onClear,
  onSaving,
}: {
  disabled: boolean;
  users: User[];
  onClear: () => void;
  onSaving: (active: boolean) => void;
  /** 결과 문장과 성공 여부. 목록을 다시 읽는 일은 부르는 쪽이 한다. */
  onDone: (result: UserNotice & { created: boolean }) => Promise<void> | void;
}) {
  const access = useApi().projectAccess;
  const projects = useProjects();
  const cache = useQueryClient();
  const [chosen, setChosen] = useState<Record<string, NewUserRole>>({});
  const [pending, setPending] = useState(false);
  const [unverified, setUnverified] = useState('');
  const found = !!unverified && users.some((user) => user.username === unverified);
  const holdDraft = !!unverified && (disabled || found);
  const [rejected, setRejected] = useState(false);
  const [lastAdded, setLastAdded] = useState<string>();
  const [handover, setHandover] = useState<{ username: string; password: string } | null>(null);
  const [generated, setGenerated] = useState(false);
  const passwordInput = useRef<HTMLInputElement>(null);
  const [reviewed, accept] = useState<ProjectReview>();
  const review = useMemo(() => projects.data && projectReview(projects.data), [projects.data]);
  const ready = projects.isSuccess && !projects.isFetching && !!review;
  useEffect(() => {
    if (!reviewed && ready) accept(review);
  }, [reviewed, ready, review]);
  const list = projects.data ?? [];
  const stale = rejected || (!!reviewed && reviewed.content !== review?.content);
  const difference = review && changes(reviewed, review);
  const secure = !!globalThis.crypto?.subtle;
  const count = Object.keys(chosen).length;
  const available = new Set(list.map((p) => p.id));
  const missing = projects.isSuccess
    ? Object.keys(chosen).filter((id) => !available.has(id)).length
    : 0;
  const removed = missing > 0;
  const limitMessage = roleLimit(count - missing);
  const username = useAccountName('username', 'new-user-help');
  const displayName = useAccountName('optionalDisplay', 'new-display-name-help');
  const blocked =
    found ||
    pending ||
    disabled ||
    !access ||
    !ready ||
    !secure ||
    removed ||
    !!limitMessage ||
    stale ||
    !!username.error ||
    !!displayName.error;

  function generate() {
    const input = passwordInput.current;
    if (!input) return;
    const name = input.form?.elements.namedItem('username');
    input.value = temporaryPassword(name instanceof HTMLInputElement ? name.value : '');
    // 앞선 제출에서 남은 형식 안내를 지운다.
    input.dispatchEvent(new Event('input', { bubbles: true }));
    setGenerated(true);
    input.focus();
    input.select();
  }

  function acknowledge() {
    accept(review);
    setRejected(false);
  }

  function dropRemoved() {
    setChosen((current) =>
      Object.fromEntries(Object.entries(current).filter(([id]) => available.has(id))),
    );
    // 사라진 선택만 확인했다. 다른 프로젝트의 권한이 함께 바뀌었으면 따로 확인한다.
    if (difference?.deleted === missing && !difference.changed.size) acknowledge();
  }

  async function submit(form: HTMLFormElement) {
    if (blocked || !review) return;
    // 표시 이름을 비우면 보내지 않는다 (서버가 로그인 아이디를 표시 이름으로 쓴다).
    const data = new FormData(form);
    const body = {
      username: String(data.get('username') ?? ''),
      password: String(data.get('password') ?? ''),
    };
    const display = String(data.get('display_name') ?? '').trim();
    const receipt = reviewedRoles(review, chosen);
    function problem(error?: unknown) {
      const notice = changeProblem('create', body.username, error);
      if (notice.review) setUnverified(body.username);
      return onDone({ ...notice, created: false });
    }
    setPending(true);
    setHandover(null);
    onSaving(true);
    try {
      let request;
      try {
        request = roleRequest(review, chosen, {
          ...body,
          ...(display ? { display_name: display } : {}),
          projectReview: await projectDigest(review.content),
        });
      } catch {
        await onDone({ ok: false, text: N.unavailable, created: false });
        return;
      }
      let added: unknown;
      try {
        added = await session('users', 'POST', request);
      } catch (err) {
        const code = err instanceof SessionError ? err.code : '';
        if (code === 'new_user_projects_changed') {
          setRejected(true);
          await cache.invalidateQueries({ queryKey: ['projects'] });
          return;
        }
        let text;
        if (err instanceof SessionError && err.status === 413) text = N.requestSize;
        else if (
          err instanceof SessionError &&
          code === 'invalid_account' &&
          String(err.details.field).startsWith('projectRoleIndices')
        )
          text = N.roleFormat;
        else if (code === 'roles_not_saved') text = N.rolesNotSaved;
        else if (code === 'unknown_project') {
          await cache.invalidateQueries({ queryKey: ['projects'] });
          text = N.unknownProject;
        }
        if (text) await onDone({ ok: false, text, created: false });
        else await problem(err);
        return;
      }
      if (!addedUser(added, body.username, display)) {
        await problem();
        return;
      }
      setUnverified('');
      if (count) await cache.invalidateQueries({ queryKey: ['access'] });
      form.reset();
      setGenerated(false);
      setHandover({ username: added.username, password: body.password });
      setChosen({});
      setLastAdded(added.id);
      await onDone({
        ok: true,
        text: N.done(count) + '\n' + N.accessReceipt(added.username, receipt),
        created: true,
      });
    } finally {
      setPending(false);
      onSaving(false);
    }
  }

  return (
    <form
      className="card pad team-add"
      onSubmit={(e) => {
        e.preventDefault();
        void submit(e.currentTarget);
      }}
    >
      <h2>{M.addTitle}</h2>
      {handover && <Handover key={lastAdded} {...handover} onClear={() => setHandover(null)} />}
      <div className="team-add-fields">
        <div className="field">
          <label htmlFor="new-user">{M.username}</label>
          <input
            id="new-user"
            className="input"
            disabled={pending}
            name="username"
            readOnly={!!unverified}
            required
            minLength={3}
            pattern={USERNAME_PATTERN}
            title={F.usernameHint}
            autoComplete="off"
            spellCheck={false}
            {...username.props}
          />
          {username.notice}
          <p className="small muted" id="new-user-help">
            {F.usernameHint}
          </p>
        </div>
        <div className="field">
          <label htmlFor="new-display-name">{M.displayName}</label>
          <input
            id="new-display-name"
            className="input"
            disabled={pending}
            name="display_name"
            readOnly={holdDraft}
            autoComplete="off"
            {...displayName.props}
          />
          {displayName.notice}
          <p className="small muted" id="new-display-name-help">
            {F.displayNameHint}
          </p>
        </div>
        <div className="field">
          <label htmlFor="new-password">{M.password}</label>
          {/* 다른 사람의 비밀번호다. 암호 칸(type=password)이면 브라우저가 관리자의 비밀번호로 저장하겠느냐고 묻는다.
              전달하려면 어차피 읽어야 하므로 보이는 글자 칸으로 두고, 입력 기억과 맞춤법 전송도 끈다. */}
          <input
            ref={passwordInput}
            id="new-password"
            className="input mono"
            disabled={pending}
            name="password"
            readOnly={holdDraft}
            type="text"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            required
            minLength={12}
            aria-describedby="new-password-help"
            onChange={() => setGenerated(false)}
          />
          <div className="row">
            <Button size="sm" disabled={pending || holdDraft} onClick={generate}>
              {F.generate}
            </Button>
            <span className="small" role="status">
              {generated && F.generated}
            </span>
          </div>
          <p className="small muted" id="new-password-help">
            {F.passwordHint}
          </p>
        </div>
      </div>
      <fieldset className="team-add-roles">
        <legend>{N.rolesTitle}</legend>
        <p className="small">{F.roleLine}</p>
        <p className="small muted">
          {N.rolesLead} {permission.viewerDownload}{' '}
          <a
            className="link"
            target="_blank"
            rel="noopener"
            href={helpPath('administrator', '역할별-권한')}
          >
            {N.guide}
          </a>
        </p>
        {projects.isPending ? (
          <p className="team-role-status small muted" role="status">
            {N.rolesLoading}
          </p>
        ) : projects.isError ? (
          <ReadFailure
            standalone
            error={projects.error}
            message={N.rolesFailed}
            onRetry={() => void projects.refetch()}
          />
        ) : !access ? (
          <p role="alert">{N.noRoleSetup}</p>
        ) : !secure ? (
          <p role="alert">{permission.secureReview}</p>
        ) : !review || !difference ? (
          <ReadFailure
            standalone
            error={null}
            message={N.unavailable}
            onRetry={() => void projects.refetch()}
          />
        ) : list.length === 0 ? (
          <p className="team-role-status small muted">{N.rolesNone}</p>
        ) : (
          <NewUserRoles
            key={lastAdded}
            review={review}
            chosen={chosen}
            changed={difference.changed}
            stale={stale}
            pending={pending}
            readOnly={holdDraft}
            choose={(id, value) =>
              setChosen((current) => {
                const next = { ...current };
                if (value) next[id] = value;
                else delete next[id];
                return next;
              })
            }
          />
        )}
      </fieldset>
      {removed && (
        <div className="warn row" role="alert">
          <span>{N.removed}</span>
          <Button size="sm" disabled={holdDraft || pending || !ready} onClick={dropRemoved}>
            {N.dropRemoved}
          </Button>
        </div>
      )}
      {stale && !removed && ready && (
        <div className="warn row" role="alert">
          <span>
            {N.changedLead}
            {!!difference?.changed.size && ' ' + N.changesFirst(difference.changed.size)}
            {!!difference?.deleted && ' ' + N.lost(difference.deleted)}
          </span>
          <Button size="sm" disabled={holdDraft || pending} onClick={acknowledge}>
            {N.checked}
          </Button>
        </div>
      )}
      {limitMessage && (
        <div className="warn" role="alert">
          {limitMessage}
        </div>
      )}
      {unverified && (
        <div className="row small">
          <span>{found ? U.registered : U.draft}</span>
          <Button size="sm" onClick={onClear} disabled={disabled || pending}>
            {U.clearDraft}
          </Button>
        </div>
      )}
      <div className="team-add-submit">
        <Button type="submit" variant="primary" disabled={blocked} aria-busy={pending}>
          {M.add}
        </Button>
        {count > 0 && projects.isSuccess && (
          <span className="small muted">
            {removed ? N.remaining(count - missing, missing) : N.chosen(count)}
          </span>
        )}
      </div>
    </form>
  );
}
