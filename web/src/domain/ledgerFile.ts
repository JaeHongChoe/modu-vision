import { papers } from '../messages.papers';
import { exportFileName } from './download';
import { operationStamp } from './operationTime';

/**
 * 결정 기록 파일의 이름: "프로젝트 이름_결정 기록 2026-12-01~2026-12-05_2026-12-24_0701.csv".
 * 기간은 서버에 요청한 그대로다. 끝은 마지막 날의 다음 순간이므로 그 직전의 날짜를 적는다.
 */
export function ledgerFileName(
  project: string,
  query: { start?: string; end?: string; timeZone?: string; search?: object },
  ext: string,
  at: Date = new Date(),
): string {
  const zone = query.timeZone ?? 'UTC';
  const day = (iso: string | undefined, back = 0) =>
    iso
      ? (operationStamp(new Date(Date.parse(iso) - back).toISOString(), zone)?.slice(0, 10) ?? null)
      : null;
  const span = papers.span(day(query.start), day(query.end, 1));
  return exportFileName(project, papers.ledger(span, Boolean(query.search)), ext, at);
}
