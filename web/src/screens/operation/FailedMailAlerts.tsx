import type { Project } from '../../api';
import { useFailedAlertMail, useRetryAlertMail } from '../../api/alertMailHooks';
import { mail as M } from '../../messages.notify';
import { DeliveryFailures } from './DeliveryFailures';

/** 운영 현황에서 메일 실패 목록은 웹훅과 별도로 읽는다. */
export function FailedMailAlerts({ project }: { project: Project }) {
  const failed = useFailedAlertMail(project.id);
  const retry = useRetryAlertMail(project.id);
  if (failed.isLoading)
    return (
      <p className="small muted" aria-live="polite">
        {M.failures.loading}
      </p>
    );
  return (
    <DeliveryFailures
      projectId={project.id}
      admin={project.access?.actions.includes('admin') ?? true}
      channel="mail"
      items={failed.data?.failed ?? []}
      blocked={failed.data?.blocked}
      retrying={failed.data?.retrying}
      unavailable={failed.isError}
      readError={failed.error}
      onRetryRead={() => void failed.refetch()}
      retry={retry}
    />
  );
}
