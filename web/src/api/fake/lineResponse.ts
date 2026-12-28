import { siteZone } from '../../domain/siteTime';
import type { LineResponse, LineResponseCounts } from '../generated';
import type { LineResponseApi, LineResponseQuery } from '../lineResponse';

/**
 * 라인 응답 시간의 가짜 서버 (합성 값). 장면은 현장 장면(`field=`)을 같이 쓴다.
 *   (없음)       두 대가 겹쳐 보내 바쁨이 생긴 라인
 *   short       판정 3건뿐이라 중앙값을 낼 수 없고, 기록하지 못한 요청이 있어 전체 수와 비율이 없음
 *   empty·none  요청 없음
 */
const counts = (judged: number, late: number, busy: number, ms: number): LineResponseCounts => ({
  requests: judged + busy + (judged > 20 ? 10 : 0),
  judged: judged - late,
  late,
  timed: judged,
  busy,
  timeout: judged > 20 ? 6 : 0,
  resent: judged > 20 ? 4 : 0,
  limited: 0,
  failed: 0,
  medianMs: judged >= 5 ? ms : null,
  p95Ms: judged >= 20 ? Math.round(ms * 1.6) : null,
  maxMs: judged ? Math.round(ms * 3.1) : null,
  spacingMs: judged >= 5 ? 1500 : null,
});

export function createFakeLineResponse(scene: string): LineResponseApi {
  const read = async (_: string, q: LineResponseQuery): Promise<LineResponse> => {
    const end = Date.now();
    const none = scene === 'empty' || scene === 'none';
    const short = scene === 'short';
    // 2호 카메라의 판정 40건은 기한 없이 들어왔다. 가정한 기한은 이 요청에만 쓰인다.
    const assumedSeconds = q.assumedSeconds ?? 5;
    const late = assumedSeconds < 0.5 && !short ? 31 : 0;
    const totals = none
      ? null
      : short
        ? { ...counts(3, 0, 0, 310), requests: null }
        : counts(812, late, 178, 310);
    const at = (ago: number) => new Date(end - ago * 60_000).toISOString();
    return {
      state: none ? 'none' : 'ready',
      hours: q.hours,
      start: new Date(end - q.hours * 3_600_000).toISOString(),
      end: new Date(end).toISOString(),
      timeZone: siteZone(),
      assumedSeconds,
      withoutDeadline: none || short ? 0 : 40,
      retentionDays: 30,
      retentionRows: 100_000,
      minimumMedian: 5,
      minimumP95: 20,
      keyLimitPerMinute: 120,
      incomplete: short ? [{ start: at(30), end: at(29), reason: 'unwritten' }] : [],
      commissioning: 0,
      totals,
      lines:
        none || short
          ? []
          : [
              { ...counts(420, 0, 80, 305), keyId: 'k1', keyName: '1호 카메라', cycleMs: 1500 },
              { ...counts(392, late, 98, 315), keyId: 'k2', keyName: '2호 카메라', cycleMs: 1500 },
            ],
    };
  };
  return { read, csv: async () => new Blob(['접수 시각\n'], { type: 'text/csv' }) };
}
