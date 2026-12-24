import { useEffect, useRef, useState, type PointerEvent } from 'react';
import { Button } from '../../components/Button';
import { saveState as S } from '../../messages.editor';
import { labelEdit as L, type EarlyCause } from '../../messages.labeledit';

/** 사진 옆의 문장이 확인을 누른 뒤에도 자리를 지키는 시간. 이어서 누른 둘째 누름을 받는다. */
export const LINE_STAYS_MS = 500;
/** 화면에서 이보다 짧게 끈 것은 박스가 되지 않는다 (편집기와 같다) */
const DRAG_PX = 3;

interface Early {
  photo: number;
  cause: EarlyCause;
  mark: 'box' | 'area';
}

const same = (a: Early, b: Early) =>
  a.photo === b.photo && a.cause === b.cause && a.mark === b.mark;

/**
 * 받지 않는 동안 그린 것을 반영하지 않았다는 문장. 사람이 확인을 누를 때까지 다른 사진에서도 보이고, 볼 것이 여럿이면
 * 하나씩 보인다.
 */
export function useDrawnEarly() {
  const [told, setTold] = useState<Early[]>([]);
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    if (!leaving) return;
    const timer = setTimeout(() => {
      setTold((list) => list.slice(1));
      setLeaving(false);
    }, LINE_STAYS_MS);
    return () => clearTimeout(timer);
  }, [leaving]);
  const tell = (photo: number, cause: EarlyCause, mark: Early['mark'] = 'box') => {
    const next = { photo, cause, mark };
    setTold((list) =>
      // 이미 확인을 눌러 사라지는 중인 문장은 새로 말한 것을 대신하지 않는다.
      list.some((e, i) => same(e, next) && !(leaving && i === 0)) ? list : [...list, next],
    );
  };
  const first = told[0];
  const line = first ? (
    <div
      key={`${first.photo}:${first.cause}:${first.mark}`}
      className="stored-dropped"
      data-keep-clear
      role="alert"
    >
      <span>{L.drawnEarly(first.photo, first.cause, first.mark === 'area')}</span>
      <Button size="sm" disabled={leaving} onClick={() => setLeaving(true)}>
        {S.dismissConflict}
      </Button>
    </div>
  ) : null;
  return { tell, line };
}

/**
 * 받지 않은 끌기를 알아차린다. 누를 때 받지 않는 이유가 있었거나, 받은 끌기가 놓을 때는 막혀 있으면 그 이유를 말한다.
 * 이유가 null이면 받는 때이거나, 그리지 못하는 까닭이 화면에 이미 있는 때다.
 */
export function useRefusedDrag<Cause extends string = EarlyCause>(tell: (cause: Cause) => void) {
  const pressed = useRef<{
    x: number;
    y: number;
    cause: Cause | null;
    tell: (cause: Cause) => void;
  } | null>(null);
  return {
    press(e: PointerEvent<HTMLElement>, cause: Cause | null) {
      if (!e.isPrimary || e.button !== 0) return;
      // 말하는 사진은 누른 때의 사진이다.
      pressed.current = { x: e.clientX, y: e.clientY, cause, tell };
      // 사진 밖에서 놓아도 안다.
      if (cause) e.currentTarget.setPointerCapture(e.pointerId);
    },
    release(e: PointerEvent<HTMLElement>, now: Cause | null) {
      const from = e.isPrimary ? pressed.current : null;
      if (!from) return;
      pressed.current = null;
      const cause = from.cause ?? now;
      const far = Math.min(Math.abs(e.clientX - from.x), Math.abs(e.clientY - from.y));
      if (cause && far >= DRAG_PX) from.tell(cause);
    },
    cancel() {
      pressed.current = null;
    },
  };
}
