import { useEffect, useRef, useState } from 'react';
import { SessionError, session } from '../api/session';
import { storageWarning } from '../api/storageWarning';
import { storageText } from '../messages.lifecycle';
import { account as M } from '../messages.team';
import { sso as S } from '../messages.notify';
import { StorageLink } from './StorageReadNotice';
import { leave, openToday, tellOtherTabs } from './signInKeeping';

type Action = 'logout' | 'everywhere' | 'unlink';
export type AccountFailure = { action: Action; message: string; storage: boolean };

function failure(action: Action, error: unknown): AccountFailure {
  const storage = !!storageWarning(error);
  if (action !== 'unlink')
    return { action, message: M.logoutUnknown(action === 'everywhere'), storage };
  if (!storage && error instanceof SessionError && error.status === 409) {
    if (error.code === 'password_required') return { action, message: S.unlinkNoPassword, storage };
    if (error.code === 'sso_not_linked') return { action, message: S.alreadyUnlinked, storage };
  }
  return { action, message: S.unlinkUnknown, storage };
}

/** 메뉴를 닫아도 해제·종료 요청은 계속된다. 서버가 결과를 확인한 뒤에만 화면을 다시 읽는다. */
export function useAccountAction(report: (problem: AccountFailure | null) => void) {
  const [pending, setPending] = useState<Action | null>(null);
  const run = async (action: Action) => {
    if (pending) return;
    setPending(action);
    report(null);
    try {
      const confirmed =
        action === 'unlink'
          ? (await session<{ unlinked: boolean }>('sso/link', 'DELETE'))?.unlinked
          : (
              await session<{ logged_out: boolean }>(
                action === 'everywhere' ? 'logout?everywhere=true' : 'logout',
                'POST',
              )
            )?.logged_out;
      if (confirmed === true) {
        if (action === 'unlink') window.location.reload();
        else {
          leave();
          tellOtherTabs();
          openToday();
        }
        return;
      }
      report(failure(action, null));
    } catch (error) {
      report(failure(action, error));
    }
    setPending(null);
  };
  return { pending, run };
}

export function AccountActionNotice({
  problem,
  admin = false,
  forced = false,
  banner = false,
}: {
  problem: AccountFailure;
  admin?: boolean;
  forced?: boolean;
  banner?: boolean;
}) {
  const notice = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    notice.current?.scrollIntoView({ block: 'nearest' });
  }, [problem]);
  return (
    <p
      ref={notice}
      role={banner ? undefined : 'alert'}
      className={banner ? undefined : 'login-notice fail'}
    >
      {problem.message}{' '}
      {problem.storage ? (
        <>
          {storageText(admin)} {problem.action !== 'unlink' && M.signOutWhenReady}{' '}
          {admin && !forced && <StorageLink />}
        </>
      ) : null}
      {!problem.storage && problem.action !== 'unlink' && M.trySignOut}
      {forced && <> {M.loggedOutInput}</>}
    </p>
  );
}
