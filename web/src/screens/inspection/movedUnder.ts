import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { fitNow } from '../data/useFitHeight';
import { MIN_DWELL_MS } from './confirmGate';

/**
 * 안내 한 줄(`line`)의 높이가 바뀌면 그 아래의 단추가 모두 움직인다. 그 순간 누르려던 자리에는 다른 단추가 있다.
 * 포인터가 멈춰 있었는지, 그 자리로 오던 중이었는지는 구별하지 않는다: 바뀐 화면이 보인 지 0.4초가 지날 때까지 움직인
 * 부분(줄과 같은 부모 안에서 줄보다 뒤에 있는 것)의 누름을 받지 않는다. 키와 보조 기술의 누름은 자리와 관계없으므로 그대로 받는다.
 * `inPlace`는 줄이 화면과 함께 놓이는 곳이 준다: 화면이 처음 열릴 때의 높이는 움직인 것이 아니므로 그때는 기다리지 않는다.
 * 읽기 오류처럼 줄이 나중에 나타나는 곳은 주지 않는다: 나타난 것이 곧 움직인 것이다.
 * 사진 칸이 창에 맞춰 서는 배치에서는 칸이 그만큼 줄어 확정 단추가 제자리에 남는다. 그 단추도 구별하지 않고 0.4초를 기다린다.
 */
export function usePressAfterMove(line: RefObject<HTMLElement>, inPlace = false) {
  const height = useRef<number | null>(inPlace ? null : 0);
  /** 움직인 뒤 기다리는 중: 바뀐 화면이 보인 때 */
  const moved = useRef<{ since: number | null } | null>(null);
  const frame = useRef(0);

  useLayoutEffect(() => {
    const now = line.current?.offsetHeight ?? 0;
    if (now === height.current) return;
    const opened = height.current === null;
    height.current = now;
    if (opened) return;
    fitNow();
    const wait: NonNullable<typeof moved.current> = { since: null };
    moved.current = wait;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      frame.current = requestAnimationFrame(() => {
        wait.since = performance.now();
      });
    });
  });

  useEffect(() => {
    /** 줄과 함께 움직인 부분인가. 줄보다 앞에 있거나 부모 밖에 있는 것(도우미 칸)은 제자리에 있다. */
    const movedWith = (at: Node) => {
      const own = line.current;
      return (
        !!own?.parentElement?.contains(at) &&
        !own.contains(at) &&
        !!(own.compareDocumentPosition(at) & Node.DOCUMENT_POSITION_FOLLOWING)
      );
    };
    /** 받지 않은 누름의 click도 받지 않는다 */
    let refused = false;
    const down = (e: PointerEvent) => {
      const wait = moved.current;
      if (wait?.since != null && performance.now() - wait.since >= MIN_DWELL_MS)
        moved.current = null;
      refused = moved.current !== null && movedWith(e.target as Node);
      if (refused) e.stopPropagation();
    };
    const click = (e: MouseEvent) => {
      if (refused && e.detail > 0) {
        e.preventDefault();
        e.stopPropagation();
      }
      refused = false;
    };
    window.addEventListener('pointerdown', down, true);
    window.addEventListener('click', click, true);
    return () => {
      cancelAnimationFrame(frame.current);
      window.removeEventListener('pointerdown', down, true);
      window.removeEventListener('click', click, true);
    };
  }, [line]);
}
