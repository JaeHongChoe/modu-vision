import { useEffect, type RefObject } from 'react';

const DIALOG = '[role="dialog"], [role="alertdialog"]';

/** 초점을 가진 것이 사라졌거나 쓸 수 없게 되었는가. */
function lost(active: Element | null): boolean {
  return (
    !active ||
    active === document.body ||
    active.matches(':disabled') ||
    !active.checkVisibility({ contentVisibilityAuto: false })
  );
}

/**
 * 도우미에서 한 일 때문에 초점이 화면으로 나가지 않게 한다. 보내기, 승인, 새 요청처럼 누른 단추가 사라지는 일 뒤에는
 * 초점이 문서 전체로 가고, 그때 누른 키는 뒤의 화면이 받는다 (한 장씩 확인에서는 판정이 된다).
 *
 * 도우미 안에 있던 초점이 사라지면 요청 칸으로, 실행 중이라 요청 칸이 없으면 패널 자체로 옮긴다. 요청 칸이 다시
 * 생기면 그때 옮긴다. 승인하는 단추로는 옮기지 않는다. 사용자가 화면을 누르거나 화면으로 옮겨 가면 아무것도 하지 않는다.
 */
export function useKeepFocus(panel: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const root = panel.current;
    if (!root) return;
    let mine = root.contains(document.activeElement);
    let waiting = false; // 요청 칸이 없어 패널에 둔 초점
    let frame = 0;
    const check = () => {
      if (!mine) return;
      const active = document.activeElement;
      if (!lost(active) && !(waiting && active === root)) return;
      const input = root.querySelector<HTMLElement>('.cmp-text:not(:disabled)');
      if (!input && active === root) return;
      (input ?? root).focus({ preventScroll: true });
      waiting = !input;
    };
    // 접힌 목록처럼 그린 뒤에야 초점을 잃는 것도 있어 한 번 더 본다.
    const settle = () => {
      check();
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(check);
      });
    };
    const moved = (e: FocusEvent) => {
      const to = e.target as Element;
      if (root.contains(to)) {
        mine = true;
        if (to !== root) waiting = false;
      } else if (!to.closest(DIALOG)) mine = false; // 도우미가 연 창은 닫히면 돌아온다
    };
    const pressed = (e: PointerEvent) => {
      const to = e.target as Element;
      if (root.contains(to)) waiting = false;
      else if (!to.closest(DIALOG)) mine = false;
    };
    const inside = new MutationObserver(settle);
    inside.observe(root, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['disabled', 'open', 'hidden'],
    });
    const windows = new MutationObserver(settle);
    windows.observe(document.body, { childList: true });
    document.addEventListener('focusin', moved);
    document.addEventListener('pointerdown', pressed, true);
    return () => {
      cancelAnimationFrame(frame);
      inside.disconnect();
      windows.disconnect();
      document.removeEventListener('focusin', moved);
      document.removeEventListener('pointerdown', pressed, true);
    };
  }, [panel]);
}
