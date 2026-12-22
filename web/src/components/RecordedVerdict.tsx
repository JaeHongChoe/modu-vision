import { inspection as M } from '../messages';

const WORD: Record<string, string> = {
  OK: M.verdict.OK,
  NG: M.verdict.NG,
  REVIEW: M.verdict.REVIEW,
};

/**
 * 지금은 재검인 합격이 판정 당시에 받은 판정(서버 recordedVerdict)과 재검이 된 이유. 지금의 판정이 아니므로
 * 배지로 그리지 않는다. 사유를 이미 적은 자리에서는 reason을 주지 않는다.
 */
export function RecordedVerdict({
  row,
  reason = true,
}: {
  row: { recordedVerdict?: string | null; handoutStop?: { message: string } | null };
  reason?: boolean;
}) {
  const said = row.recordedVerdict;
  if (!said) return null;
  const why = reason ? row.handoutStop?.message : undefined;
  return (
    <span className="note-line">
      <b>{M.recordedVerdict(WORD[said] ?? said)}</b>
      {why && <> · {why}</>}
    </span>
  );
}
