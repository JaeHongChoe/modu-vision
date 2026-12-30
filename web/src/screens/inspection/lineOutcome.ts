import type { LineConfirmed } from '../../api/generated';
import type { LineAnswer } from '../../api/projectAccess';
import { lineReview as M } from '../../messages.review';
import { carryNotice } from '../../messages.inspect';

/** 두 사람 확인 대상이면 한 사람의 합격은 대기로, 다른 사람의 다른 판정은 갈린 의견으로 남는다.
 *  저장한 양품 의견으로 판정이 바뀌지 않는 기록은 의견(또는 부품 확인)만 남는다. */
export type Outcome = 'pending' | 'disagreed' | 'open' | 'opinion' | 'checked' | 'decided';

type Answered = Pick<LineConfirmed, 'verdict' | 'reasons' | 'reasonDetails' | 'overrideHistory'>;

/** 저장한 뒤의 말은 보낸 판정이 아니라 서버가 답한 기록에서 나온다. 답한 판정이 보낸 것과 다르면 확정했다고 하지 않는다. */
export function lineOutcome(
  result: Answered,
  sent: NonNullable<LineAnswer['verdict']>,
): { outcome: Outcome; said: string } {
  const latest = result.overrideHistory.at(-1);
  // 다른 사람의 불합격이 남아 있는 기록의 합격도 확정이 아니라 다른 의견으로 기록된다.
  if (latest?.secondCheck === 'disagreed' || latest?.event === 'disagreement')
    return { outcome: 'disagreed', said: M.savedDisagreed };
  if (sent === 'OK' && latest?.opinion === 'OK' && latest.partChecked)
    return { outcome: 'checked', said: M.savedCheck };
  if (result.reasons.includes('second_check_pending'))
    return { outcome: 'pending', said: M.savedPending };
  if (result.verdict === (sent === 'OK' ? '합격' : '불합격'))
    return { outcome: 'decided', said: M.saved(sent === 'OK') };
  // 이 기록은 사진을 다시 확인해도 합격이 되지 않는다. 서버의 사유는 확인하기 전의 사람에게 하는 말이다.
  if (result.reasons.includes('capture_unproven'))
    return { outcome: 'opinion', said: M.savedOpinion };
  const why = result.reasonDetails?.[0]?.message;
  return { outcome: 'opinion', said: why ? M.savedBecause(why) : M.savedOpinion };
}

export const settlementOpen = {
  outcome: 'open' as const,
  said: carryNotice.recheckReason.settlement_open,
};
