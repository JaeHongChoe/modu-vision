import { useEffect, useLayoutEffect, useReducer, useRef, useState, type PointerEvent } from 'react';
import { Button } from '../../components/Button';
import { saveState as S } from '../../messages.editor';
import { labelEdit as L, type EarlyCause } from '../../messages.labeledit';
import { NOTHING_TOLD, sentenceOf, told, type DroppedMark } from './droppedMarks';

/**
 * 사진 옆의 문장이 확인을 누른 뒤에도 자리를 지키는 시간. 이어서 누른 둘째 누름을 받는다. 문장이 바뀐 뒤에도 이 시간
 * 동안은 확인을 누를 수 없다: 읽지 못한 문장이다.
 */
const LINE_STAYS_MS = 500;
/** 화면에서 이보다 짧게 끈 것은 박스가 되지 않는다 (편집기와 같다) */
const DRAG_PX = 3;

/** 같은 자리에 함께 보이는, 지금 사진의 다른 문장 */
interface OtherLine {
  photoId: string;
  text: string;
  /** 사람이 이 문장도 읽고 확인을 눌렀다 */
  seen: () => void;
}

/**
 * 받지 않는 동안 그린 것을 반영하지 않았다는 문장. 앞선 문장을 확인하지 않았어도 방금 버린 것의 사진을 곧바로 말하고,
 * 앞서 버린 사진의 번호를 이어 적는다. 사람이 확인을 누를 때까지 다른 사진에서도 보인다.
 */
export function useDrawnEarly(photoId?: string, other: OtherLine | null = null) {
  const [state, act] = useReducer(told, NOTHING_TOLD);
  const { phase, turn } = state;
  const [confirmed, setConfirmed] = useState<OtherLine | null>(null);
  const otherId = other?.photoId;
  useLayoutEffect(() => {
    if (otherId) act({ type: 'other' });
  }, [otherId]);
  useEffect(() => {
    if (phase === 'open') return;
    const timer = setTimeout(() => act({ type: 'time' }), LINE_STAYS_MS);
    return () => clearTimeout(timer);
  }, [phase, turn]);
  const tell = (photo: number, cause: EarlyCause, mark: DroppedMark['mark'] = 'box') =>
    act({ type: 'drop', drop: { photo, cause, mark } });
  const said = sentenceOf(state.drops);
  const beside =
    other ?? (phase === 'leaving' && confirmed?.photoId === photoId ? confirmed : null);
  const text = [
    said && L.drawnEarly(said.newest.photo, said.newest.cause, said.newest.mark === 'area'),
    said?.shown.length && L.drawnEarlier(said.shown, said.more),
    beside?.text,
  ]
    .filter(Boolean)
    .join(' ');
  const line = text ? (
    <div
      className="stored-dropped"
      data-keep-clear
      data-fresh={phase === 'fresh' || undefined}
      role="alert"
    >
      <span key={turn}>{text}</span>
      <Button
        size="sm"
        disabled={phase !== 'open'}
        onClick={() => {
          setConfirmed(other);
          other?.seen();
          act({ type: 'press' });
        }}
      >
        {S.dismissConflict}
      </Button>
    </div>
  ) : null;
  return { tell, line, turn };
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
