import { inspection as M } from '../messages';

/**
 * 합격으로 답한 기록이지만 지금 내보내면 재검이 되는 까닭 (서버 handoutStop). 판정은 답한 그대로 두고
 * 그 옆에 알린다. 내보내는 데 막힘이 없으면 아무것도 표시하지 않는다.
 */
export function HandoutStop({ stop }: { stop?: { message: string } | null }) {
  if (!stop) return null;
  return (
    <span className="note-line">
      <b>{M.handoutStop}</b> {stop.message}
    </span>
  );
}
