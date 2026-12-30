import { Fragment } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useApi, type Project } from '../../api';
import type { OperationsStatus } from '../../api/generated';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { rateText } from '../access/criteriaDraft';
import { overview as M } from '../../messages.operation';

/**
 * 업데이트가 끈 자동 합격 설정, 되돌린 놓친 불량 비율 목표, 올린 최소 불량 장수의 알림과, 내용이 손상되어 보내지 못한 통보.
 * 담당자나 관리자가 읽었다고 기록할 때까지 운영 모델이 바뀌어도 남는다.
 */
export function UpgradeAcknowledgement({
  project,
  status,
  onChanged,
}: {
  project: Project;
  status: OperationsStatus | undefined;
  onChanged: () => unknown;
}) {
  const api = useApi();
  const canAcknowledge = project.access?.actions.includes('manage') ?? true;
  const acknowledge = useMutation({
    mutationFn: (items: NonNullable<OperationsStatus['unreadNotices']>['items']) =>
      api.acknowledgeUpgradeNotices(
        project.id,
        items.map(({ channel, deliveryId, foundAt }) => ({ channel, deliveryId, foundAt })),
      ),
    onSettled: () => onChanged(),
  });
  const unread = status?.unreadNotices;
  return (
    <div className="row">
      {canAcknowledge ? (
        <Button
          size="sm"
          disabled={acknowledge.isPending}
          onClick={() => acknowledge.mutate(unread?.items ?? [])}
        >
          {M.upgradeNotices.acknowledge}
        </Button>
      ) : (
        <p className="small muted">{M.upgradeNotices.askManager}</p>
      )}
      {acknowledge.isError && (
        <span className="form-error" role="alert">
          {M.upgradeNotices.failed}
        </span>
      )}
    </div>
  );
}

export function upgradeNotices(status: OperationsStatus | undefined) {
  const withdrawal = status?.exceptionWithdrawal;
  const target = status?.missTargetReset;
  const minimum = status?.minimumReset;
  const unread = status?.unreadNotices;
  return {
    withdrawal: withdrawal && {
      title: M.exceptionWithdrawn.title,
      count: withdrawal.releasesWithdrawn || 1,
      render: (compact: boolean) => (
        <WarningBox
          tone="warn"
          title={compact ? '' : M.exceptionWithdrawn.title}
          body={[
            withdrawal.message,
            M.exceptionWithdrawn.releases(withdrawal.releasesWithdrawn ?? 0),
            withdrawal.modelId ? M.exceptionWithdrawn.held(withdrawal.heldOpenCount ?? 0) : '',
          ]
            .filter(Boolean)
            .join(' ')}
        />
      ),
    },
    target: target && {
      title: M.missTargetReset.title,
      count: 1,
      render: (compact: boolean) => (
        <WarningBox
          tone="warn"
          title={compact ? '' : M.missTargetReset.title}
          body={[
            target.message,
            M.missTargetReset.values(rateText(target.previousTarget), rateText(target.target)),
            M.passedEarlier(target.passedEarlier ?? 0),
          ]
            .filter(Boolean)
            .join(' ')}
        />
      ),
    },
    minimum: minimum && {
      title: M.minimumReset.title,
      count: 1,
      render: (compact: boolean) => (
        <WarningBox
          tone="warn"
          title={compact ? '' : M.minimumReset.title}
          body={[
            minimum.message,
            M.minimumReset.values(minimum.previousMinimum, minimum.minimum),
            M.passedEarlier(minimum.passedEarlier ?? 0),
          ]
            .filter(Boolean)
            .join(' ')}
        />
      ),
    },
    unread: unread && {
      title: M.unreadNotices.title,
      count: unread.count,
      render: (compact: boolean) => (
        <div className="warn" role="group" aria-label={M.unreadNotices.title}>
          {!compact && <b>{M.unreadNotices.title}</b>}
          <p>{M.unreadNotices.body(unread.count)}</p>
          <ul aria-label={M.unreadNotices.listLabel}>
            {unread.items.map((n) => (
              <li key={`${n.channel}-${n.deliveryId}`}>
                {M.unreadNotices.item(
                  n.channel,
                  n.deliveryId,
                  n.decisionId
                    ? M.unreadNotices.decision(n.decisionId)
                    : n.type
                      ? M.deliveryFailures.types[n.type]
                      : M.unreadNotices.unknown,
                  formatDateTime(n.foundAt) ?? '',
                )}
              </li>
            ))}
          </ul>
          {unread.count > unread.items.length && (
            <p className="small">{M.unreadNotices.more(unread.count - unread.items.length)}</p>
          )}
        </div>
      ),
    },
  };
}

export function UpgradeNotices(props: Parameters<typeof UpgradeAcknowledgement>[0]) {
  const items = Object.entries(upgradeNotices(props.status)).filter(([, item]) => item);
  if (!items.length) return null;
  return (
    <>
      {items.map(([key, item]) => (
        <Fragment key={key}>{item?.render(false)}</Fragment>
      ))}
      <UpgradeAcknowledgement {...props} />
    </>
  );
}
