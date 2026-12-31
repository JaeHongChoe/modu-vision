import { useEffect, useRef, useState } from 'react';
import { useBlocker } from 'react-router-dom';
import { ConfirmDialog } from '../../components/Dialogs';
import { useToast } from '../../components/Toast';
import { saveState as S } from '../../messages.editor';
import { labelEdit as L } from '../../messages.labeledit';
import type { useBoxEdits } from './useBoxEdits';

/** 화면을 떠나기 전에 마지막 변경도 저장한다. 전송하지 못한 경우에만 버릴지 묻는다. */
export function BoxExitGuard({ edits }: { edits: ReturnType<typeof useBoxEdits> }) {
  const { hasUnsaved, flushAll } = edits;
  const toast = useToast();
  const allKept = useRef(edits.allKept);
  allKept.current = edits.allKept;
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search) &&
      hasUnsaved(),
  );
  // 취소한 이동의 차단 상태가 잠시 더 남아도 같은 저장을 다시 시도하지 않는다.
  const [failed, setFailed] = useState<typeof blocker | null>(null);
  const leaving = useRef(false);
  useEffect(() => {
    if (blocker.state !== 'blocked' || blocker === failed) return;
    let current = true;
    void flushAll().then((ok) => {
      if (!current) return;
      if (ok) blocker.proceed();
      else if (hasUnsaved() && allKept.current()) {
        // 종류가 없어 저장하지 못한 박스는 이 브라우저에 남아 있다. 버릴지 묻지 않는다.
        toast(L.boxesKept);
        blocker.proceed();
      } else if (hasUnsaved()) setFailed(blocker);
      // 충돌이면 편집기에 남아 서버에서 다시 읽은 내용을 확인한다.
      else blocker.reset();
    });
    return () => {
      current = false;
    };
  }, [blocker, failed, flushAll, hasUnsaved, toast]);

  if (blocker !== failed || blocker.state !== 'blocked') return null;
  return (
    <ConfirmDialog
      open
      title={edits.unconfirmed ? S.unknownLeave : edits.onlyEmpty ? S.unsavedEmpty : S.unsavedBoxes}
      body={
        edits.unread ? S.refusedLeaveBody : edits.unconfirmed ? S.unknownLeaveBody : S.leaveBoxes
      }
      keepLabel={S.keepEditing}
      confirmLabel={S.discardAndLeave}
      onOpenChange={(open) => {
        if (!open && !leaving.current) {
          blocker.reset();
        }
      }}
      onConfirm={() => {
        leaving.current = true;
        edits.discardUnsaved();
        blocker.proceed();
      }}
    />
  );
}
