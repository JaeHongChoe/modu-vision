import { useQueryClient } from '@tanstack/react-query';
import { useMutation } from '../../api/cacheWrite';
import { Link } from 'react-router-dom';
import { useApi, useRelease, type Project } from '../../api';
import type { LedgerLoss } from '../../api/generated';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { formatEventTime } from '../../domain/format';
import { overview } from '../../messages.operation';

const copy = overview.ledgerLoss;

export function LedgerLossNotice({
  project,
  loss,
  compact,
  onChanged,
}: {
  project: Project;
  loss: LedgerLoss;
  compact: boolean;
  onChanged: () => unknown;
}) {
  const api = useApi();
  const { line } = useRelease();
  const cache = useQueryClient();
  const manage = project.access?.actions.includes('manage') ?? true;
  const admin = project.access?.actions.includes('admin') ?? true;
  const id = encodeURIComponent(project.id);
  const acknowledge = useMutation({
    mutationFn: () => api.acknowledgeLedgerLoss(project.id, loss),
    onSettled: () => {
      void cache.invalidateQueries({ queryKey: ['home'] });
      void onChanged();
    },
  });
  const since = loss.missingSince ?? loss.foundAt;
  return (
    <WarningBox
      tone="warn"
      title={compact ? '' : copy.title(loss.hadAddress)}
      body={copy.body(formatEventTime(loss.foundAt, true) ?? loss.foundAt, line)}
    >
      {loss.hadAddress && (
        <p>
          {copy.address(formatEventTime(since, true) ?? since)}{' '}
          {manage && (
            <Link
              className="link"
              to={
                admin
                  ? '/admin/line-keys?project=' + id + '#webhook-title'
                  : '/p/' + id + '/settings#webhook-title'
              }
            >
              {copy.settings}
            </Link>
          )}
        </p>
      )}
      {manage ? (
        <Button size="sm" disabled={acknowledge.isPending} onClick={() => acknowledge.mutate()}>
          {copy.acknowledge}
        </Button>
      ) : (
        <p>{overview.upgradeNotices.askManager}</p>
      )}
      {acknowledge.isError && <p role="alert">{overview.upgradeNotices.failed}</p>}
    </WarningBox>
  );
}
