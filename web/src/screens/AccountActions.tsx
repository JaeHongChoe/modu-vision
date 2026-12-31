import { useEffect, useRef, useState, type ReactNode } from 'react';
import { SessionError, session } from '../api/session';
import { storageWarning } from '../api/storageWarning';
import { storageText } from '../messages.lifecycle';
import { account as M } from '../messages.team';
import { sso as S } from '../messages.notify';
import { StorageLink } from './StorageReadNotice';
import { ConfirmDialog } from '../components/Dialogs';
import { readingDraftSync as RS } from '../messages.editorFrame';
import {
  lockForSignOut,
  releaseAfterSignOut,
  releaseDrafts,
  sendBeforeSignOut,
  unheldDrafts,
} from './reading/windowDraft';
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
  // 로그아웃한 뒤에는 보낼 수도 남을 수도 없다. 저장하지 못한 초안이 있으면 요청하기 전에 묻는다
  const [asked, setAsked] = useState<{ action: Action; held: boolean } | null>(null);
  const run = async (action: Action, sure = false) => {
    if (pending) return;
    setPending(action);
    report(null);
    // 누른 때부터 답이 올 때까지 초안을 고치지 못한다. 거절되면 다시 연다
    if (action !== 'unlink') lockForSignOut(true);
    const left = action === 'unlink' || sure ? null : await sendBeforeSignOut();
    if (left) {
      lockForSignOut(false);
      setPending(null);
      setAsked({ action, ...left });
      return;
    }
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
          releaseAfterSignOut();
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
    if (action !== 'unlink') lockForSignOut(false);
    setPending(null);
  };
  const question: ReactNode = asked && (
    <ConfirmDialog
      open
      title={RS.signOutTitle}
      body={asked.held ? RS.signOutHeld : RS.signOutLost}
      keepLabel={RS.signOutStay}
      confirmLabel={RS.signOutGo}
      onOpenChange={(open) => {
        if (!open) setAsked(null);
      }}
      onConfirm={() => void run(asked.action, true)}
    />
  );
  return { pending, run: (action: Action) => run(action), question };
}

/**
 * 창의 저장소가 거절한 초안은 문서와 함께 사라진다. 다른 계정으로 로그인하거나 사내 계정 로그인으로 이동하기 전에
 * 묻고, 버리기로 고른 때만 참으로 답한다. 잃을 것이 없으면 묻지 않는다.
 */
export function useDraftLoss() {
  const [asked, setAsked] = useState<{
    to: keyof typeof RS.loss;
    count: number;
    reply: (go: boolean) => void;
  } | null>(null);
  const ask = (to: keyof typeof RS.loss, same = false): Promise<boolean> => {
    const count = same ? 0 : unheldDrafts();
    if (count === 0) return Promise.resolve(true);
    return new Promise((reply) => setAsked({ to, count, reply }));
  };
  const question: ReactNode = asked && (
    <ConfirmDialog
      open
      title={RS.signOutTitle}
      body={RS.loss[asked.to].body(asked.count)}
      keepLabel={RS.loss[asked.to].stay}
      confirmLabel={RS.loss[asked.to].go}
      onOpenChange={(open) => {
        if (open) return;
        asked.reply(false);
        setAsked(null);
      }}
      onConfirm={() => {
        // 여기서 답했으므로 문서를 떠날 때 브라우저가 또 묻지 않는다
        if (asked.to === 'company') releaseDrafts();
        asked.reply(true);
      }}
    />
  );
  return { ask, question };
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
