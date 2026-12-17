import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';

/** 카드 조회가 끝나면 링크로 요청한 제목을 고정 메뉴 아래에 보이고 키보드 초점도 옮긴다. */
export function useSettingsAnchor(
  id: string,
  ready: boolean,
  block: ScrollLogicalPosition = 'center',
) {
  const { hash, key } = useLocation();
  useEffect(() => {
    if (!ready || hash !== '#' + id) return;
    let cleanup: (() => void) | undefined;
    const frame = requestAnimationFrame(() => {
      const heading = document.getElementById(id);
      // 프로젝트 담당자는 ‘라인 키’를 펼친 뒤에만 제목으로 이동할 수 있다.
      const disclosure = heading?.closest('details');
      if (disclosure) disclosure.open = true;
      heading?.focus({ preventScroll: true });
      heading?.scrollIntoView({ block });
      const panel = heading?.closest('[data-storage-panel]');
      if (!heading || !panel) return;
      // 저장 공간 표와 백업 이력은 따로 도착한다. 사용자가 직접 이동한 곳은 바꾸지 않는다.
      const observer = new ResizeObserver(() => {
        if (document.activeElement === heading) heading.scrollIntoView({ block });
      });
      const stop = () => observer.disconnect();
      const events = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const;
      observer.observe(panel);
      heading.addEventListener('blur', stop);
      events.forEach((event) => window.addEventListener(event, stop, { passive: true }));
      cleanup = () => {
        stop();
        heading.removeEventListener('blur', stop);
        events.forEach((event) => window.removeEventListener(event, stop));
      };
    });
    return () => {
      cancelAnimationFrame(frame);
      cleanup?.();
    };
  }, [id, ready, hash, key, block]);
}
