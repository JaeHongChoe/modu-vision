import { useLocation } from 'react-router-dom';
import type { InspectionRow } from '../../api/inspection';
import { reviewFlow as RF } from '../../messages.review';

/** 두 사람 확인에서 방금 되돌린 답: 어느 사진이 어떻게 되었는지 (화면을 옮기며 넘긴다) */
export interface UndoneAnswer {
  photo: number;
  text: string;
}

/**
 * 사람을 기다리는 사진의 앞선 판정. 본인이 앞서 내린 판정은 본인에게만 말하고, 다른 사람의 불합격은 누구의 판정인지와
 * 몇 번인지 없이 있었다는 사실만 말한다 (첫 의견을 표시하지 않는 확인에서도 같다). 본인의 불합격이면 한 문장만 둔다.
 */
export function EarlierVerdict({ row }: { row: InspectionRow }) {
  const undone = (useLocation().state as { undone?: UndoneAnswer } | null)?.undone;
  const own = row.ownEarlierVerdict;
  return (
    <>
      {undone?.photo === row.id && (
        <p className="small" role="status">
          <strong>{undone.text}</strong>
        </p>
      )}
      {own && (
        <p className="small" role="note">
          {RF.ownEarlier(own === 'NG')}
        </p>
      )}
      {row.rejectedBefore && own !== 'NG' && (
        <p className="small" role="note">
          {RF.rejectedBefore}
        </p>
      )}
    </>
  );
}
