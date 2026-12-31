import { useRefreshCopies } from '../../api/withdrawalHooks';
import { RestoredPasses } from './RestoredPasses';
import { LedgerLossNotice } from './LedgerLossNotice';
import { ModelInputHold } from '../result/ModelInputHold';
import { useRejectSafetyNotice } from './RejectSafetyNotice';
import { UnlinkedRejectNotice } from './UnlinkedRejectNotice';
import { PassCopyNotice, passCopyTitle, passCopyCount, usePassFolderLine } from './PassCopyNotice';
import { useLineOriginalsNotice } from './LineOriginalsNotice';
import {
  DisplacedRejectNotice,
  ReturnedNotice,
  UnmatchedNotice,
  WaitingNotice,
} from './RecordNotices';
import { StoppedNotice } from './StoppedNotice';
import { UpgradeAcknowledgement, upgradeNotices } from './UpgradeNotices';
import { useFilesChangedNotice } from './FilesChangedNotice';
import { useDeliveryFailures } from './DeliveryFailures';
import { useFailedMailAlerts } from './FailedMailAlerts';
import { type ReactNode } from 'react';
import { type UseQueryResult } from '@tanstack/react-query';
import { useMutation } from '../../api/cacheWrite';
import { Link } from 'react-router-dom';
import { ApiError, useApi, type Project } from '../../api';
import { useLineOriginalStatus } from '../../api/lineOriginalsHooks';
import type { OperationsStatus } from '../../api/generated';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatUnix } from '../../domain/format';
import { result } from '../../messages';
import { overview as M } from '../../messages.operation';
import { ReadFailure } from '../StorageReadNotice';
import { useTellsStatusFailure } from '../statusFailure';
import { operatePath } from './paths';
import { PassChanges, changeTitle } from './PassChanges';
import { NoticeGroup, type Notice } from './NoticeGroup';

function warning(
  key: string,
  title: string,
  count: number,
  body: string,
  children?: ReactNode,
  tone: 'info' | 'warn' = 'warn',
): Notice {
  return {
    key,
    title,
    count,
    render: (compact) => (
      <WarningBox tone={tone} title={compact ? '' : title} body={body}>
        {children}
      </WarningBox>
    ),
  };
}

export function OperationalNotices({
  held,
  project,
  activeId,
  status,
}: {
  project: Project;
  activeId: string | null | undefined;
  held?: boolean;
  status: UseQueryResult<OperationsStatus>;
}) {
  const api = useApi();
  const copy = M.deliveryFailures;
  useTellsStatusFailure(project.id, status.isError);
  const retry = useMutation({
    mutationFn: (id: number) => api.retryOperationalAlert(project.id, id),
    onSettled: () => status.refetch(),
  });
  const current = status.isSuccess ? status.data : undefined;
  const alerts = current?.failedAlerts ?? [];
  const admin = project.access?.actions.includes('admin') ?? true;

  const safety = useRejectSafetyNotice({
    projectId: project.id,
    activeModelId: activeId,
    activeRejectStop: current?.activeRejectStop,
    canDesignate: project.access?.canDesignate ?? true,
  });
  const files = useFilesChangedNotice({
    project: { ...project, activeModelId: activeId },
    changedAt: current?.modelFilesChangedAt,
    onClose: () => void status.refetch(),
  });
  const originals = useLineOriginalsNotice({ projectId: project.id, admin });
  const originalsLoading = useLineOriginalStatus(project.id).isLoading;
  const webhook = useDeliveryFailures({
    projectId: project.id,
    admin,
    channel: 'webhook',
    items: alerts,
    retrying: status.data?.webhookBlocked ? status.data.heldAlerts : status.data?.retryingAlerts,
    blocked: status.data?.webhookBlocked ? 'webhook' : null,
    unavailable: status.isError,
    retry,
  });
  const mail = useFailedMailAlerts({ project });
  const upgrade = upgradeNotices(current);
  const changes = current?.passesChanged;
  const copies = current?.passCopyIssues;
  const recounting = useRefreshCopies(api, project.id, copies, status.dataUpdatedAt);
  const passFolderLine = usePassFolderLine(project.id, copies);
  const previous = current?.upgradedPassCopies;
  const line = current?.upgradedLinePasses;
  const legacy = current?.legacyHistoryHeld;
  const loss = current?.ledgerLoss;
  const reentry = current?.receiverReentry;
  const failures = current?.backgroundFailures ?? [];
  const restored = current?.restoredPasses;
  const heldNotices = status.data?.heldNotices;
  const inspect = operatePath(project.id, 'inspect');

  // 위에서부터 합격 중단·불합격 유출 위험(urgent), 사람의 확인이 필요한 일, 지난 변경 순이다. 새 종류는 해당 위치에 한 항목만 넣는다.
  const entries: (Notice | false | null | undefined | 0)[] = [
    safety?.render && { key: 'safety', urgent: true, ...safety },
    files && { key: 'files', urgent: true, ...files },
    loss && {
      key: 'ledgerLoss',
      urgent: loss.hadAddress,
      title: M.ledgerLoss.title(loss.hadAddress),
      count: 1,
      render: (compact) => (
        <LedgerLossNotice
          project={project}
          loss={loss}
          compact={compact}
          onChanged={() => status.refetch()}
        />
      ),
    },
    current?.unlinkedRejects && {
      key: 'unlinked',
      urgent: true,
      title: M.unlinkedReject.title,
      count: current.unlinkedRejects.count,
      render: (compact) => (
        <UnlinkedRejectNotice
          hideTitle={compact}
          projectId={project.id}
          rejects={current.unlinkedRejects!}
        />
      ),
    },
    current?.displacedRejects && {
      key: 'displaced',
      urgent: true,
      title: M.displacedReject.title,
      count: current.displacedRejects.count,
      render: (compact) => (
        <DisplacedRejectNotice
          hideTitle={compact}
          projectId={project.id}
          {...current.displacedRejects!}
          closedAccount
        />
      ),
    },
    current?.withdrawnLinePasses && {
      key: 'withdrawnLine',
      urgent: true,
      title: M.withdrawnLine.title,
      count: current.withdrawnLinePasses.count,
      render: (compact) => (
        <div className="warn" role="group" aria-label={M.withdrawnLine.title}>
          {!compact && <b>{M.withdrawnLine.title}</b>}
          <p>{M.withdrawnLine.body(current.withdrawnLinePasses!.count)}</p>
          <ul aria-label={M.withdrawnLine.listLabel}>
            {current.withdrawnLinePasses!.items.map((item) => (
              <li key={item.decisionId}>
                {item.reason && <b>{M.withdrawnLine.reasons[item.reason] ?? item.reason}</b>}
                {item.reason && ' · '}
                {M.withdrawnLine.item(
                  item.name ?? null,
                  item.partId ?? null,
                  formatDateTime(item.at ?? null) || null,
                )}{' '}
                {item.reviewable === false && (
                  <span className="small">{M.withdrawnLine.noPhoto} </span>
                )}
                <Link
                  className="link"
                  to={operatePath(
                    project.id,
                    `inspect/line/${encodeURIComponent(item.decisionId)}`,
                  )}
                >
                  {M.withdrawnLine.link}
                </Link>
              </li>
            ))}
          </ul>
          {current.withdrawnLinePasses!.count > current.withdrawnLinePasses!.items.length && (
            <p className="small">
              {M.withdrawnLine.more(
                current.withdrawnLinePasses!.count - current.withdrawnLinePasses!.items.length,
              )}
            </p>
          )}
        </div>
      ),
    },

    ...(current?.waitingInspections ?? []).map((waits) => ({
      key: 'waiting-' + waits.reason,
      title: M.waits.title[waits.reason],
      count: waits.inspections.length || 1,
      render: (compact: boolean) => (
        <WaitingNotice hideTitle={compact} waits={waits} inspections={waits.inspections} />
      ),
    })),
    current?.stopped && {
      key: 'stopped',
      title: M.stopped.title[current.stopped.reason],
      count: current.stopped.inspections.length || 1,
      render: (compact) => <StoppedNotice hideTitle={compact} stopped={current.stopped!} />,
    },
    held
      ? {
          key: 'input',
          title: result.inputHold.title,
          count: 1,
          render: (compact) => (
            <ModelInputHold
              hideTitle={compact}
              project={project}
              retirement={current?.designationRemoval}
            />
          ),
        }
      : current?.designationRemoval
        ? warning('removal', copy.types.designation_removed, 1, current.designationRemoval)
        : null,
    current?.omittedInspectionCount &&
      warning(
        'omitted',
        M.omittedTitle,
        current.omittedInspectionCount,
        M.omittedInspections(current.omittedInspectionCount),
      ),
    copies && {
      key: 'copies',
      title: passCopyTitle(copies),
      count: recounting ? null : passCopyCount(copies) || 1,
      lead: passFolderLine,
      render: (compact) => (
        <PassCopyNotice
          hideTitle={compact}
          project={project}
          issues={copies}
          onChanged={() => status.refetch()}
        />
      ),
    },
    current?.secondCheckWithoutAccounts &&
      warning(
        'secondCheckAccounts',
        M.checkWithoutAccounts.title,
        1,
        M.checkWithoutAccounts.body,
        <Link className="link" to={`/p/${project.id}/settings#second-check`}>
          {M.checkWithoutAccounts.link}
        </Link>,
      ),
    current?.pendingInheritedReturns &&
      warning(
        'pending',
        M.pendingReturns.title,
        current.pendingInheritedReturns,
        M.pendingReturns.body(current.pendingInheritedReturns),
      ),
    current?.singlePersonLinePasses && {
      key: 'singleLine',
      title: M.singleLine.title,
      count: current.singlePersonLinePasses.count,
      render: (compact) => (
        <div className="warn" role="group" aria-label={M.singleLine.title}>
          {!compact && <b>{M.singleLine.title}</b>}
          <p>
            {M.singleLine.body(
              current.singlePersonLinePasses!.count,
              formatDateTime(current.singlePersonLinePasses!.at ?? null) || null,
            )}
          </p>
          <ul aria-label={M.singleLine.listLabel}>
            {current.singlePersonLinePasses!.items.map((item) => (
              <li key={item.decisionId}>
                {M.singleLine.item(
                  item.name ?? null,
                  item.partId ?? null,
                  item.reviewer ?? null,
                  formatDateTime(item.at ?? null) || null,
                )}
              </li>
            ))}
          </ul>
          {current.singlePersonLinePasses!.count > current.singlePersonLinePasses!.items.length && (
            <p className="small">
              {M.singleLine.more(
                current.singlePersonLinePasses!.count -
                  current.singlePersonLinePasses!.items.length,
              )}
            </p>
          )}
        </div>
      ),
    },

    current?.unmatchedPasses && {
      key: 'unmatched',
      title: M.unmatchedPass.title,
      count: current.unmatchedPasses.count,
      render: (compact) => (
        <UnmatchedNotice hideTitle={compact} projectId={project.id} {...current.unmatchedPasses!} />
      ),
    },

    current?.returnedInheritedDecisions && {
      key: 'returned',
      title: M.returnedInherited.title,
      count: current.returnedInheritedDecisions.count,
      render: (compact) => (
        <ReturnedNotice
          hideTitle={compact}
          projectId={project.id}
          returned={current.returnedInheritedDecisions!}
        />
      ),
    },
    admin &&
      current?.inspectionFallback &&
      warning(
        'inspectionFallback',
        M.inspectionFallback.title,
        1,
        M.inspectionFallback.body(
          formatDateTime(current.inspectionFallback.since) ?? current.inspectionFallback.since,
          current.inspectionFallback.message,
        ),
      ),
    originals && { key: 'originals', ...originals },
    admin &&
      current?.backupScheduleRequired &&
      warning(
        'backup',
        current.backupScheduleOff ? M.backupSchedule.off : M.backupSchedule.title,
        1,
        current.backupScheduleOff ? M.backupSchedule.offAdmin : M.backupSchedule.admin,
        <Link className="link" to="/admin/storage#backup-title">
          {M.backupSchedule.link}
        </Link>,
      ),
    reentry &&
      warning(
        'receiverReentry',
        M.receiverReentry.title,
        reentry.heldCount,
        M.receiverReentry.body(reentry.message, reentry.heldCount, admin),
        admin && (
          <Link
            className="link"
            to={`/admin/line-keys?project=${encodeURIComponent(project.id)}#webhook-title`}
          >
            {M.receiverReentry.link}
          </Link>
        ),
      ),
    failures.length > 0 &&
      warning(
        'backgroundFailures',
        M.backgroundFailures.title,
        failures.length,
        M.backgroundFailures.retry,
        <ul>
          {failures.map(({ step, since, cause }) => (
            <li key={step}>
              <strong>{step}</strong> · {M.backgroundFailures.since(formatDateTime(since) ?? since)}{' '}
              · {cause}
            </li>
          ))}
        </ul>,
      ),
    restored && {
      key: 'restored',
      title: M.restoredPasses.title,
      count: restored.count,
      render: (compact) => (
        <RestoredPasses projectId={project.id} held={restored} compact={compact} />
      ),
    },
    heldNotices && {
      key: 'held',
      title: copy.heldTitle,
      count: heldNotices.count,
      render: (compact) => (
        <WarningBox
          tone="warn"
          title={compact ? '' : copy.heldNotices(heldNotices.count)}
          body={heldNotices.message}
        />
      ),
    },
    webhook && { key: 'webhook', ...webhook },
    mail.notice && { key: 'mail', ...mail.notice },
    upgrade.unread && { key: 'unread', ...upgrade.unread, acknowledge: true },
    upgrade.withdrawal && { key: 'withdrawal', ...upgrade.withdrawal, acknowledge: true },
    upgrade.target && { key: 'target', ...upgrade.target, acknowledge: true },
    upgrade.minimum && { key: 'minimum', ...upgrade.minimum, acknowledge: true },
    current?.lineCommissioning &&
      warning(
        'commissioning',
        M.lineCommissioning.title,
        1,
        M.lineCommissioning.body(
          current.lineCommissioning.keyName ?? null,
          formatUnix(current.lineCommissioning.expiresAt),
        ),
        null,
        'info',
      ),
    current?.fieldEvidenceRecount &&
      warning(
        'recount',
        M.fieldRecount.title,
        current.fieldEvidenceRecount.units,
        [
          current.fieldEvidenceRecount.message,
          M.fieldRecount.units(current.fieldEvidenceRecount.units),
        ].join(' '),
      ),
    line &&
      warning(
        'line',
        M.upgradedLine.title,
        line.withdrawn + line.unverified + line.tracked,
        M.upgradedLine.body(
          line.withdrawn,
          line.unverified,
          line.tracked,
          formatDateTime(line.at ?? null) || null,
        ),
      ),
    legacy &&
      warning(
        'legacy',
        M.legacyHistory.title,
        legacy.photos + legacy.lines,
        M.legacyHistory.body(
          legacy.photos,
          legacy.lines,
          formatDateTime(legacy.at ?? null) || null,
        ),
        <Link className="link" to={inspect}>
          {M.legacyHistory.link}
        </Link>,
      ),
    previous &&
      warning(
        'previous',
        M.upgradedCopies.title,
        previous.moved + previous.missing + previous.waiting,
        M.upgradedCopies.body(previous, formatDateTime(previous.at) || null),
        null,
        previous.missing + previous.waiting > 0 ? 'warn' : 'info',
      ),
    changes?.length && {
      key: 'changes',
      title: changeTitle(changes),
      count: changes.reduce((sum, change) => sum + change.ended + change.standing, 0),
      render: (compact) => (
        <PassChanges projectId={project.id} changes={changes} hideTitle={compact} />
      ),
    },
  ];
  return (
    <>
      {safety?.loading}
      {mail.loading}
      {status.isLoading && (
        <p className="small muted" aria-live="polite">
          {M.statusLoading}
        </p>
      )}
      {status.isError && (
        <ReadFailure
          error={status.error}
          message={
            status.error instanceof ApiError && status.error.code === 'record_file_in_use'
              ? status.error.message
              : M.statusFailed
          }
          retryLabel={M.reloadStatus}
          onRetry={() => void status.refetch()}
        />
      )}

      <NoticeGroup
        notices={entries
          .filter((item): item is Notice => !!item)
          .sort((a, b) => Number(!!b.urgent) - Number(!!a.urgent))}
        settled={!status.isLoading && !safety?.loading && !mail.loading && !originalsLoading}
        acknowledgement={
          <UpgradeAcknowledgement
            project={project}
            status={current}
            onChanged={() => status.refetch()}
          />
        }
      />
    </>
  );
}
