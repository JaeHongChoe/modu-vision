import { useEffect, useLayoutEffect, useRef } from 'react';
import { lowWindow as LW } from '../../messages.lowwindow';
import { COVER_CHECK_MS, placeNoteShown } from './useConfirmGate';

/** 화면에 겹쳐 뜬 알림이 이 문장을 덮었는가 */
function covered(note: Element) {
  const a = note.getBoundingClientRect();
  return [...document.querySelectorAll('[data-over-photo]')].some((over) => {
    const b = over.getBoundingClientRect();
    return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  });
}

/**
 * 방금 기록한 자리에서 다른 단추를 눌러 받지 않았다는 안내. 누름을 받지 않을 때마다 화면에 있다. 터치는 이 문장이 다
 * 보인 때부터 읽는 시간을 재므로(LastAct), 화면이나 스크롤 칸 밖에 있거나 알림에 덮인 동안은 보인 것으로 알리지 않는다.
 */
export function PlaceNote({
  by,
  approval = false,
}: {
  by: 'mouse' | 'touch' | null;
  /** 도우미의 승인 카드: 확인할 것이 사진의 단추가 아니라 요청이다 */
  approval?: boolean;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const note = ref.current;
    if (!by || !note || typeof IntersectionObserver === 'undefined') return;
    let inside = false;
    const look = () => placeNoteShown(inside && !covered(note));
    const watch = new IntersectionObserver(
      (seen) => {
        inside = (seen.at(-1)?.intersectionRatio ?? 0) > 0.9;
        look();
      },
      { threshold: [0, 0.9, 1] },
    );
    watch.observe(note);
    // 알림이 뜨고 사라지는 일은 브라우저가 알려 주지 않는다
    const poll = window.setInterval(look, COVER_CHECK_MS);
    return () => {
      watch.disconnect();
      window.clearInterval(poll);
      placeNoteShown(false);
    };
  }, [by]);
  // 승인 카드의 단추는 도우미 창의 아래 끝에 걸쳐 있을 수 있다: 그 아래에 나온 안내를 보이는 곳까지 올린다.
  useLayoutEffect(() => {
    if (by && approval) ref.current?.scrollIntoView({ block: 'nearest' });
  }, [by, approval]);
  if (!by) return null;
  const touch = by === 'touch';
  return (
    <span className="muted place-note" ref={ref}>
      {approval
        ? touch
          ? LW.approvalSamePlaceTouch
          : LW.approvalSamePlace
        : touch
          ? LW.samePlaceTouch
          : LW.samePlace}
    </span>
  );
}
