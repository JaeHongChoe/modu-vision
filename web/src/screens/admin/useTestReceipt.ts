import { useEffect, useState } from 'react';
import type { DeliveryAttempt } from '../../api/line';
import type { MailAttempt } from '../../api/alertMail';
import { formatEventTime } from '../../domain/format';

type Attempt = DeliveryAttempt | MailAttempt;

/** 두 회차가 한 표에 보일 때만 같은 번호의 시도 횟수가 달라진 이유를 밝힌다. */
export function hasNewRound(attempts: readonly Attempt[]): boolean {
  const first = new Set<number>();
  // 시각이 아니라 서버가 저장한 순서(최근 항목부터)로 비교한다.
  for (const row of attempts) {
    if (first.has(row.deliveryId)) return true;
    if (row.attempt === 1) first.add(row.deliveryId);
  }
  return false;
}

/** 재시도 간격이 1분보다 짧아도 수신 기록의 초와 대조할 수 있게 한다. */
export function attemptTime(iso: string): string {
  return formatEventTime(iso) ?? iso;
}

export function accepted(a: DeliveryAttempt): boolean {
  return a.status !== null && a.status >= 200 && a.status < 300 && !a.error;
}

/** 최근 20건이 바뀌어도 이 화면에서 직접 확인한 최종 결과 하나만 유지한다.
 * 시험 메일은 한 번만 시도한다. 웹훅은 실패하면 재시도하므로 수신 성공만 최종 결과다.
 */
export function useTestReceipt<T extends Attempt>(
  projectId: string,
  revision: string | undefined,
  delivery: number | undefined,
  attempts: readonly T[] | undefined,
) {
  const current = attempts?.find((a) => a.deliveryId === delivery && a.type === 'test');
  const [saved, setSaved] = useState<{
    projectId: string;
    revision: string | undefined;
    attempt: T;
  }>();
  useEffect(() => {
    if (delivery === undefined) setSaved(undefined);
    else if (current && ('result' in current || accepted(current)))
      setSaved({ projectId, revision, attempt: current });
  }, [current, delivery, projectId, revision]);
  const previous =
    saved?.projectId === projectId &&
    saved.revision === revision &&
    saved.attempt.deliveryId === delivery
      ? saved.attempt
      : undefined;
  const result = current ?? previous;
  const unmatched =
    delivery !== undefined && !result && attempts?.some((a) => a.deliveryId === delivery);
  const outside =
    delivery !== undefined &&
    !result &&
    attempts !== undefined &&
    (unmatched || (attempts.length >= 20 && attempts.some((a) => a.deliveryId > delivery)));
  return { result, outside, unmatched };
}
