import { useEffect, useRef, useState } from 'react';
import { useBlocker } from 'react-router-dom';
import { ConfirmDialog } from '../../components/Dialogs';
import { readingDraftSync as RS } from '../../messages.editorFrame';

/**
 * 바꾼 내용이 이 화면에만 있는 동안(lost) 화면을 떠나기 전에 묻는다(Q14). 창을 닫거나 다시 불러올 때는 브라우저가 묻는다.
 * 이동을 묻는 동안 저장이 끝나면 더 물을 것이 없으므로 그대로 이동한다.
 */
export function DraftExitGuard({ lost }: { lost: boolean }) {
  // 한 번이라도 필요했던 화면에만 둔다. 묻는 동안 저장이 끝나도 그 이동을 이어서 처리한다
  const [needed, setNeeded] = useState(lost);
  if (lost && !needed) setNeeded(true);
  return needed ? <Guard lost={lost} /> : null;
}

function Guard({ lost }: { lost: boolean }) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      lost && currentLocation.pathname !== nextLocation.pathname,
  );
  const leaving = useRef(false);
  useEffect(() => {
    if (!lost) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [lost]);
  useEffect(() => {
    if (!lost && blocker.state === 'blocked') blocker.proceed();
  }, [lost, blocker]);

  if (!lost || blocker.state !== 'blocked') return null;
  return (
    <ConfirmDialog
      open
      title={RS.leaveTitle}
      body={RS.leaveBody}
      keepLabel={RS.leaveStay}
      confirmLabel={RS.leaveGo}
      onOpenChange={(open) => {
        if (!open && !leaving.current) blocker.reset();
      }}
      onConfirm={() => {
        leaving.current = true;
        blocker.proceed();
      }}
    />
  );
}
