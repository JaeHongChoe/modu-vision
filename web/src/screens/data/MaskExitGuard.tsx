import { useEffect, useRef, type RefObject } from 'react';
import { useBlocker } from 'react-router-dom';
import { ConfirmDialog } from '../../components/Dialogs';
import { usePageToast } from '../../components/Toast';
import { saveState as S } from '../../messages.editor';
import { maskRecovery as R } from '../../messages.editorFrame';
import type { MaskCanvasHandle } from './MaskCanvas';

/** 다른 화면을 열면서 획을 잃거나, 취소한 획까지 복원하는 일을 막는다. 학습 단추는 먼저 서버에 저장한다. */
export function MaskExitGuard({
  canvas,
  toTraining,
  busy,
  unconfirmed,
  unread,
  keep,
}: {
  canvas: RefObject<MaskCanvasHandle>;
  toTraining: RefObject<boolean>;
  busy: boolean;
  /** 이 획을 보냈으나 저장되었는지 확인하지 못했다 */
  unconfirmed: boolean;
  /** 그것을 확인하는 단추가 `다시 저장`이 아니라 `다시 불러오기`다 */
  unread: boolean;
  keep: () => Promise<boolean>;
}) {
  const toast = usePageToast();
  const leaving = useRef(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !toTraining.current &&
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search) &&
      Boolean(busy || canvas.current?.drawing() || canvas.current?.strokes().length),
  );
  const blocked = blocker.state === 'blocked';
  const drawing = blocked && canvas.current?.drawing();
  const count = blocked ? (canvas.current?.strokes().length ?? 0) : 0;
  useEffect(() => {
    if (blocker.state !== 'blocked' || (!busy && !drawing && count)) return;
    blocker.reset();
    toast(drawing ? S.drawing : R.wait);
  }, [blocker, busy, count, drawing, toast]);
  if (!blocked || busy || drawing || !count) return null;
  return (
    <ConfirmDialog
      open
      title={unconfirmed ? R.unknownLeaving(count) : R.leaving(count)}
      body={unconfirmed ? (unread ? R.unreadLeaveBody : R.unknownLeaveBody) : R.leaveBody}
      keepLabel={S.keepEditing}
      confirmLabel={R.keepAndLeave}
      onOpenChange={(open) => {
        if (!open && !leaving.current) blocker.reset();
      }}
      onConfirm={() => {
        if (leaving.current) return;
        leaving.current = true;
        void keep().then((ok) => {
          if (ok) blocker.proceed();
          else {
            leaving.current = false;
            blocker.reset();
            toast(R.keepFailed);
          }
        });
      }}
    />
  );
}
