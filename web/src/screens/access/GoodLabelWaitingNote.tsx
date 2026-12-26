import { useEffect, useRef } from 'react';
import type { GoodLabelWaiting } from '../../api';
import { Button } from '../../components/Button';
import { goodLabel as M } from '../../messages.secondlabel';
import { QUESTION_READ_MS } from '../../components/useReducedPhoto';

/**
 * 서버가 양품 이름표의 지정을 거절했을 때의 안내. 열린 확인 요청은 먼저 끝내야 하고, 확정하지 않은 놓친 불량은
 * 장수를 읽고 확정할 수 있다. 줄여 본 사진의 안내와 같이, 읽을 시간이 지난 누르기만 받는다.
 */
export function GoodLabelWaitingNote({
  waiting,
  label,
  onConfirm,
}: {
  waiting: GoodLabelWaiting;
  label: string;
  onConfirm: (unsettledMisses: number) => void;
}) {
  const { openRequests, unsettledMisses } = waiting;
  const shownAt = useRef(Infinity);
  useEffect(() => {
    shownAt.current = performance.now();
  }, [waiting]);
  return (
    <div className="lq-reduced" role="alert">
      {openRequests > 0 && <p>{M.requests(label, openRequests)}</p>}
      {unsettledMisses > 0 && (
        <p>
          {openRequests > 0 ? M.missesLater(unsettledMisses) : M.misses(label, unsettledMisses)}
        </p>
      )}
      {openRequests === 0 && (
        <Button
          size="sm"
          onClick={() => {
            if (performance.now() - shownAt.current >= QUESTION_READ_MS) onConfirm(unsettledMisses);
          }}
          // Enter를 누르고 있는 동안 이어지는 누르기는 확정이 아니다
          onKeyDown={(e) => e.repeat && e.preventDefault()}
        >
          {M.confirm(unsettledMisses)}
        </Button>
      )}
    </div>
  );
}
