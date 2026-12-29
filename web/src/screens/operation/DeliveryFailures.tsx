import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { UseMutationResult } from '@tanstack/react-query';
import type {
  DeliveryAttempt,
  FailedAlert,
  FailedMailList,
  MailAttempt,
  RetryingAlert,
} from '../../api/generated';
import { useAlertMail } from '../../api/alertMailHooks';
import { useWebhook } from '../../api/lineHooks';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ReadFailure } from '../StorageReadNotice';
import { formatEventTime } from '../../domain/format';
import { siteZone } from '../../domain/siteTime';
import { line } from '../../messages.line';
import { deliveryHistory, mail } from '../../messages.notify';
import { overview } from '../../messages.operation';
import { accepted } from '../admin/useTestReceipt';

type Channel = 'webhook' | 'mail';
type Attempt = DeliveryAttempt | MailAttempt;
const M = overview.retryReceipts;

function receiptText(attempt: Attempt): string {
  if ('result' in attempt) {
    if ((attempt.result === 'sent' || attempt.result === 'already_accepted') && attempt.error)
      return M.unknown;
    const result =
      attempt.result === 'sent'
        ? M.relayed
        : mail.result(attempt.result, attempt.error, attempt.reply);
    return [result, mail.coverage(attempt.coverage)].filter(Boolean).join(' · ');
  }
  const text = line.webhook.attemptText(attempt.status, attempt.error);
  return accepted(attempt) ? text + ' ' + M.received : text;
}

/** 회차마다 같은 번호를 쓴다. 종류가 없는 이전 기록이나 다른 알림의 성공은 이번 요청의 근거가 아니다. */
function Receipt({
  item,
  attempts,
  readError,
  channel,
}: {
  item: FailedAlert;
  attempts: readonly Attempt[] | undefined;
  readError: boolean;
  channel: Channel;
}) {
  const failedAt = Date.parse(item.failedAt);
  const latest = attempts?.find(
    (a) =>
      a.deliveryId === item.deliveryId &&
      a.type === item.type &&
      Date.parse(a.attemptedAt) > failedAt,
  );
  // 한 번이라도 중계 서버가 일부 주소를 수락했다면 뒤이은 재시도 결과까지 함께 대조한다.
  const [saved, setSaved] = useState<Attempt>();
  useEffect(() => {
    if (!latest) return;
    if ('result' in latest) {
      if (latest.result !== 'failed' || latest.coverage?.acceptedEarlier) setSaved(latest);
      else setSaved(undefined);
    } else if (accepted(latest)) setSaved(latest);
  }, [latest]);
  const seen = latest ?? saved;
  const isMail = channel === 'mail';
  const labels = isMail ? mail : line.webhook;
  const types = isMail ? mail.types : overview.deliveryFailures.types;
  const title =
    types[item.type] ?? (isMail ? mail.failures.unknown : overview.deliveryFailures.unknown);
  const unmatched =
    !seen &&
    !readError &&
    attempts?.some(
      (a) =>
        a.deliveryId === item.deliveryId &&
        Date.parse(a.attemptedAt) > failedAt &&
        a.type !== item.type,
    );
  const outside =
    attempts &&
    attempts.length >= 20 &&
    attempts.every((a) => Date.parse(a.attemptedAt) > failedAt);
  const warning =
    seen &&
    ('result' in seen
      ? seen.result === 'failed' || seen.result === 'partial' || seen.error
      : !accepted(seen));
  const pending = readError
    ? M.unknown
    : !attempts
      ? M.loading
      : outside
        ? labels.testUnknown
        : M.waiting;
  return (
    <div className={warning || unmatched ? 'warn small' : 'small'}>
      <strong>{title}</strong> ·{' '}
      {seen ? labels.attemptLabel(item.deliveryId, seen.attempt) : M.number(item.deliveryId)}
      {seen && <> · {formatEventTime(seen.attemptedAt, true)}</>}
      <p>
        {seen ? receiptText(seen) : pending}
        {unmatched && ' ' + deliveryHistory.unknownRetry}
      </p>
    </div>
  );
}

/** 관리자가 실제로 다시 보내기를 접수한 경로만 조회한다. */
function Receipts({
  projectId,
  channel,
  items,
}: {
  projectId: string;
  channel: Channel;
  items: readonly FailedAlert[];
}) {
  const hook = useWebhook(channel === 'webhook' ? projectId : undefined);
  const email = useAlertMail(channel === 'mail' ? projectId : undefined);
  const history = channel === 'mail' ? email : hook;
  return (
    <div className="stack" aria-live="polite">
      {history.isError && (
        <ReadFailure
          error={history.error}
          message={M.unreadable}
          onRetry={() => void history.refetch()}
        />
      )}
      {items.map((item) => (
        <Receipt
          key={item.deliveryId + '-' + item.failedAt}
          item={item}
          channel={channel}
          readError={history.isError}
          attempts={history.data?.attempts}
        />
      ))}
    </div>
  );
}

/** 재전송이 시작되면 실패 목록에서 빠진다. 다시 열어도 같은 번호로 확인할 수 있어야 한다. */
function RetryQueue({
  items,
  channel,
  label,
}: {
  items: readonly RetryingAlert[];
  channel: Channel;
  label: string;
}) {
  const isMail = channel === 'mail';
  const copy = isMail ? mail.failures : overview.deliveryFailures;
  const types = isMail ? mail.types : overview.deliveryFailures.types;
  // 중지 알림은 시도 횟수나 번호와 관계없이 앞에서 확인한다.
  const sorted = [...items].sort(
    (a, b) => Number(b.type === 'reject_suspended') - Number(a.type === 'reject_suspended'),
  );
  const row = (item: RetryingAlert) => (
    <div className="warn" key={item.deliveryId}>
      <strong>{(item.type && types[item.type]) || copy.unknown}</strong> ·{' '}
      {copy.delivery(item.deliveryId)} · {M.attempts(item.attempts)}
      {isMail && item.partial && <p className="small">{mail.failures.partial}</p>}
    </div>
  );
  return (
    <div className="stack">
      <p className="small muted">{label}</p>
      {sorted.slice(0, 3).map(row)}
      {sorted.length > 3 && (
        <details>
          <summary>{M.more(sorted.length - 3)}</summary>
          <div className="stack">{sorted.slice(3).map(row)}</div>
        </details>
      )}
    </div>
  );
}

export function useDeliveryFailures({
  projectId,
  admin,
  channel,
  items,
  retrying = [],
  blocked,
  unavailable,
  readError: readFailure,
  onRetryRead,
  retry,
}: {
  projectId: string;
  admin: boolean;
  channel: Channel;
  items: readonly FailedAlert[];
  retrying?: readonly RetryingAlert[] | undefined;
  blocked?: FailedMailList['blocked'] | 'webhook';
  unavailable: boolean;
  readError?: unknown;
  onRetryRead?: () => void;
  retry: UseMutationResult<void, Error, number>;
}) {
  const isMail = channel === 'mail';
  const copy = isMail ? mail.failures : overview.deliveryFailures;
  const heading = isMail ? 'failed-mail' : 'failed-deliveries';
  const types = isMail ? mail.types : overview.deliveryFailures.types;
  const hash = isMail ? '#alert-mail-title' : '#webhook-title';
  const [requested, setRequested] = useState<FailedAlert[]>([]);
  // 직전 실패가 갱신 전 목록에 남아 있어도 같은 요청을 중복 접수하지 않는다.
  // 새 회차의 실패가 확인되면 그 번호는 다시 실패 목록에서 처리한다.
  const tracked = useMemo(() => {
    if (!admin) return [];
    const last = new Map(items.map((i) => [i.deliveryId, i.failedAt]));
    return requested.filter(
      (r) => !last.has(r.deliveryId) || last.get(r.deliveryId) === r.failedAt,
    );
  }, [admin, items, requested]);
  useEffect(() => {
    if (tracked.length !== requested.length) setRequested(tracked);
  }, [requested.length, tracked]);
  // 설정이 꺼지면 접수한 전송도 보류된다. 시도 기록만 기다리게 하지 않는다.
  const webhookOff = blocked === 'webhook';
  const held = webhookOff ? new Set(retrying.map((r) => r.deliveryId)) : null;
  const receipts = held ? tracked.filter((r) => !held.has(r.deliveryId)) : tracked;
  const retried = new Set(receipts.map((r) => r.deliveryId));
  const failures = items.filter((i) => !retried.has(i.deliveryId));
  const pending = retrying.filter((i) => !retried.has(i.deliveryId));
  const queueLabel = webhookOff ? M.held : receipts.length ? M.others : M.pending;
  const reason =
    blocked &&
    {
      relay: mail.failures.relay,
      recipients: admin ? mail.failures.recipients : mail.failures.disabled,
      webhook: admin ? overview.deliveryFailures.configure : overview.deliveryFailures.disabled,
    }[blocked];
  const readError =
    unavailable && onRetryRead ? (
      <ReadFailure error={readFailure} message={mail.failures.unavailable} onRetry={onRetryRead} />
    ) : null;
  if (
    !failures.length &&
    !tracked.length &&
    !pending.length &&
    !reason &&
    !(admin && retry.isError)
  )
    return readError
      ? { title: mail.failures.unavailable, count: 1, render: () => readError }
      : null;
  const title = failures.length
    ? copy.title
    : reason
      ? copy.blocked
      : receipts.length
        ? copy.retried
        : pending.length
          ? copy.retrying
          : copy.title;
  return {
    title,
    count: failures.length + receipts.length + pending.length || 1,
    render: (compact: boolean) => (
      <Card
        pad
        className="stack"
        role="region"
        aria-labelledby={compact ? undefined : heading}
        aria-label={compact ? title : undefined}
      >
        {!compact && (
          <h2 id={heading} className="h3">
            {title}
          </h2>
        )}
        {readError}
        {unavailable && <p className="small muted">{M.lastKnown}</p>}
        {reason && <p className="warn">{reason}</p>}
        <p className="small">
          {!reason && failures.length > 0 && (admin ? copy.lead : copy.request)}{' '}
          {!reason && pending.length > 0 && (admin ? M.check : M.report)}{' '}
          {admin && (
            <Link
              className="link"
              to={'/admin/line-keys?project=' + encodeURIComponent(projectId) + hash}
            >
              {copy.settings}
            </Link>
          )}
        </p>
        {admin && retry.isError && (
          <p role="alert">
            {copy.retryFailed} {retry.error.message}
          </p>
        )}
        {failures.map((item) => (
          <div key={item.deliveryId} className="warn stack">
            <p>
              <strong>{types[item.type] ?? copy.unknown}</strong> · {copy.delivery(item.deliveryId)}
            </p>
            <p className="small">
              {copy.detail(
                formatEventTime(item.failedAt) ?? item.failedAt,
                item.attempts,
                siteZone(),
              )}
            </p>
            {isMail && 'partial' in item && item.partial === true && (
              <p className="small">{mail.failures.partial}</p>
            )}
            {admin && (
              <div>
                <Button
                  size="sm"
                  disabled={retry.isPending || unavailable || !!blocked}
                  onClick={() =>
                    retry.mutate(item.deliveryId, {
                      onSuccess: () =>
                        setRequested((previous) => [
                          item,
                          ...previous.filter((r) => r.deliveryId !== item.deliveryId),
                        ]),
                    })
                  }
                >
                  {copy.retry}
                </Button>
              </div>
            )}
          </div>
        ))}
        {retry.isSuccess && receipts.some((item) => item.deliveryId === retry.variables) && (
          <p role="status">{copy.queued}</p>
        )}
        {receipts.length > 0 && (
          <Receipts projectId={projectId} channel={channel} items={receipts} />
        )}
        {pending.length > 0 && (
          <RetryQueue items={pending} channel={channel} label={queueLabel(pending.length)} />
        )}
      </Card>
    ),
  };
}
