import { reviewLeft as RL } from '../../messages.reviewleft';
import type { ReviewTally } from './reviewTally';

/** 재검으로 남은 사진이 누구를 기다리고 어디에서 정리되는지 한 줄씩 */
export function ReviewWaits({ tally, manager }: { tally: ReviewTally; manager: boolean }) {
  const lines = [
    tally.second > 0 && RL.second(tally.second),
    tally.disputed > 0 && RL.disputed(tally.disputed, manager),
    tally.kept > 0 && RL.kept(tally.kept),
    tally.stopped > 0 && RL.stopped(tally.stopped),
    tally.others > 0 && RL.others(tally.others),
  ].filter((line): line is string => !!line);
  return (
    <>
      <p className="small">{RL.closeLead(tally.total)}</p>
      <ul className="small keylist">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </>
  );
}
