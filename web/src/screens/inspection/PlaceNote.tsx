import { useEffect, useRef } from 'react';
import { lowWindow as LW } from '../../messages.lowwindow';
import { placeNoteShown } from './useConfirmGate';

/**
 * 방금 기록한 자리에서 다른 단추를 눌러 받지 않았다는 안내. 누름을 받지 않을 때마다 화면에 있다. 터치는 이 문장이 다
 * 보인 때부터 읽는 시간을 재므로(LastAct), 화면이나 스크롤 칸 밖에 있는 동안은 보인 것으로 알리지 않는다.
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
    if (!by || !ref.current || typeof IntersectionObserver === 'undefined') return;
    const watch = new IntersectionObserver(
      (seen) => placeNoteShown((seen.at(-1)?.intersectionRatio ?? 0) > 0.9),
      { threshold: [0, 0.9, 1] },
    );
    watch.observe(ref.current);
    return () => {
      watch.disconnect();
      placeNoteShown(false);
    };
  }, [by]);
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
