import { useLayoutEffect, useRef, type RefObject } from 'react';

/** Radix Trigger 없이 연 창은 초점을 옮기기 전에 연 곳을 기록합니다. */
export function useDialogReturnFocus(open: boolean, origin?: RefObject<HTMLElement>) {
  const opener = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (!open) return;
    const active = document.activeElement;
    opener.current = origin?.current ?? (active instanceof HTMLElement ? active : null);
  }, [open, origin]);

  return (event: Event) => {
    const previous = opener.current;
    opener.current = null;
    if (!previous?.isConnected || previous === document.body) return;
    // 다음 창이나 결과가 이미 초점을 잡았다면 이전 동작으로 되돌리지 않습니다.
    if (document.activeElement !== document.body && document.activeElement !== null) return;
    event.preventDefault();
    previous.focus();
  };
}
