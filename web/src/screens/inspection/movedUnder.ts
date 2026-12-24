import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { MIN_DWELL_MS } from './confirmGate';

const CONTROLS = 'button, a, input, select, textarea, label, summary';
const controlOf = (at: Element | null) => at?.closest(CONTROLS) ?? null;

/**
 * 안내 한 줄(`line`)의 높이가 바뀌면 그 아래의 단추가 모두 움직인다. 그 순간 멈춰 있던 포인터 밑으로 온 단추는
 * 사람이 고른 단추가 아니다. 포인터가 그 단추를 벗어나거나, 바뀐 화면이 보인 지 0.4초가 지날 때까지 누름을 받지 않는다.
 * 손이 떨려 같은 단추 안에서 조금 움직인 것은 벗어난 것이 아니다. 터치는 멈춰 있는 자리가 없으므로 0.4초만 기다린다.
 * 키와 보조 기술의 누름은 자리와 관계없으므로 그대로 받는다.
 */
export function usePressAfterMove(line: RefObject<HTMLElement>) {
  const height = useRef(0);
  const pointer = useRef<{ x: number; y: number } | null>(null);
  /** 움직인 뒤 기다리는 중: 포인터 밑으로 온 단추와 바뀐 화면이 보인 때 */
  const moved = useRef<{ under: Element | null | undefined; since: number | null } | null>(null);
  const frame = useRef(0);

  useLayoutEffect(() => {
    const now = line.current?.offsetHeight ?? 0;
    if (now === height.current) return;
    height.current = now;
    const at = pointer.current;
    const wait: NonNullable<typeof moved.current> = {
      under: at ? controlOf(document.elementFromPoint(at.x, at.y)) : undefined,
      since: null,
    };
    moved.current = wait;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      frame.current = requestAnimationFrame(() => {
        wait.since = performance.now();
      });
    });
  });

  useEffect(() => {
    /** 받지 않은 누름의 click도 받지 않는다 */
    let refused = false;
    const move = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      pointer.current = { x: e.clientX, y: e.clientY };
      const wait = moved.current;
      if (wait?.under !== undefined && controlOf(e.target as Element) !== wait?.under)
        moved.current = null;
    };
    const down = (e: PointerEvent) => {
      const wait = moved.current;
      if (wait?.since != null && performance.now() - wait.since >= MIN_DWELL_MS)
        moved.current = null;
      const below =
        !!line.current &&
        !!(
          line.current.compareDocumentPosition(e.target as Node) & Node.DOCUMENT_POSITION_FOLLOWING
        ) &&
        !line.current.contains(e.target as Node);
      refused = moved.current !== null && below;
      if (refused) e.stopPropagation();
    };
    const click = (e: MouseEvent) => {
      if (refused && e.detail > 0) {
        e.preventDefault();
        e.stopPropagation();
      }
      refused = false;
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerdown', down, true);
    window.addEventListener('click', click, true);
    return () => {
      cancelAnimationFrame(frame.current);
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerdown', down, true);
      window.removeEventListener('click', click, true);
    };
  }, [line]);
}
