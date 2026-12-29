import type { InspectionRow } from '../api/inspection';
import { opinionsDiffer, recheckReason } from './inspection';

/** 서버의 문장에서 사유를 말하는 첫 문장. 할 일을 적은 뒤의 문장은 '당시 판정' 줄에 그대로 있다. */
const firstSentence = (text: string): string => text.trim().split(/(?<=다)\.(?:\s|$)/)[0]!;

/**
 * 합격이었던 사진을 재검으로 돌려보낸 사유: 서버가 기록에서 찾아 준 것(양품 이름표나 모델 파일의 변경, 사람의 불합격,
 * 자동 합격의 보류 등)만 말한다. 기록에 없으면 null이며, 화면은 사유가 기록에 없다고 적는다.
 */
export function returnedCause(row: InspectionRow): string | null {
  const said = row.handoutStop?.message || recheckReason(row);
  return said ? firstSentence(said) : null;
}

/** 당시에는 합격이었는데 지금 재검인 사유를 서버가 주지 않은 사진. 두 사람 확인이 남은 합격은 그 상태가 사유다. */
export const returnedWithoutCause = (row: InspectionRow): boolean =>
  row.recordedVerdict === 'OK' &&
  !row.secondCheck &&
  row.reasonCode !== 'second_check_pending' &&
  !opinionsDiffer(row) &&
  returnedCause(row) === null;
