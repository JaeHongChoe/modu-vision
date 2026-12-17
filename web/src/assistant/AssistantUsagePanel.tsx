import { useId, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button } from '../components/Button';
import { ReadFailure } from '../screens/StorageReadNotice';
import { assistant as M } from '../messages';
import { formatDateTime, formatShortId } from '../domain/format';
import { useAccount, usePersonName } from '../screens/TeamSession';
import { useUserList } from '../screens/admin/useUserList';
import { useProjects } from '../api';
import { storageWarning } from '../api/storageWarning';
import { useAssistantApi } from './context';
import { usageTable, UsagePageError, type UsageTableRow } from './usage';
import type { UsageRow } from './types';
import { assistantLocal as L } from '../messages.assistantLocal';

const visibleRows = 10;

/** 이름을 따로 읽는다. 이름 조회 실패는 실행 수와 프로젝트의 존재 여부를 바꾸지 않는다. */
export function AssistantUsagePanel() {
  const title = useId();
  const api = useAssistantApi();
  const user = useAccount();
  const person = usePersonName();
  const usage = useQuery({
    queryKey: ['assistant', 'usage', user?.id],
    queryFn: () => api.usage(),
    retry: false,
  });
  const data = usage.isError ? undefined : usage.data;
  const users = useUserList(data?.byUser.length ? user : null);
  const projects = useProjects();
  const needUsers = !!user && !!data?.byUser.length;
  const needProjects = data?.byProject.some((row) => row.project !== null);
  const namesBusy = (needUsers && users.isFetching) || (needProjects && projects.isFetching);
  const failedUsers = needUsers && users.isError;
  const failedProjects = needProjects && projects.isError;
  const shortage = storageWarning(failedUsers && users.error)
    ? users.error
    : failedProjects && projects.error;
  const nameError =
    failedUsers && failedProjects
      ? M.settings.usageNamesFailed
      : failedUsers
        ? M.settings.usageUsersFailed
        : failedProjects
          ? M.settings.usageProjectsFailed
          : null;
  const readNames = (all: boolean) => {
    if (needUsers && (all || failedUsers)) void users.refetch();
    if (needProjects && (all || failedProjects)) void projects.refetch();
  };
  const refresh = () => {
    void usage.refetch();
    readNames(true);
  };
  const stamp = usage.dataUpdatedAt
    ? formatDateTime(new Date(usage.dataUpdatedAt).toISOString())
    : null;
  const userNames = new Map(users.data?.users.map((row) => [row.id, row.username]));
  const projectNames = new Map(projects.data?.map((row) => [row.id, row.name]));
  const fallback = (id: string) => M.settings.usageMissing(formatShortId(id));
  const table = data
    ? usageTable(data, {
        user(id) {
          const username = user?.id === id ? user.username : userNames.get(id);
          return username ? person(username) : fallback(id);
        },
        project: (id) =>
          id === null ? M.settings.usageNoProject : (projectNames.get(id) ?? fallback(id)),
      })
    : null;

  return (
    <section className="as-usage card pad" aria-labelledby={title}>
      <div className="as-usage-head">
        <h2 id={title}>{M.settings.usageTitle}</h2>
        {table && (
          <Button size="sm" onClick={refresh} disabled={usage.isFetching || namesBusy}>
            {M.settings.usageRefresh}
          </Button>
        )}
      </div>
      <p className="small muted">{M.settings.usageLead}</p>
      <details className="as-count-note">
        <summary>{M.settings.usageDetails}</summary>
        <p className="small muted">{M.settings.usageHow}</p>
      </details>
      {usage.isFetching && (
        <p role="status" className="small">
          {M.settings.usageLoading}
        </p>
      )}
      {usage.isError && !usage.isFetching && (
        <ReadFailure
          standalone
          error={usage.error}
          message={
            usage.error instanceof UsagePageError
              ? M.settings.usageInconsistent
              : M.settings.usageFailed
          }
          onRetry={() => void usage.refetch()}
        />
      )}
      {table && (
        <>
          <div className="as-usage-head" role="status">
            {table.runs === 0 ? (
              <span>{M.settings.usageEmpty}</span>
            ) : (
              <div>
                <strong>
                  {M.settings.usageTotal(
                    table.runs,
                    table.missingRuns === table.runs ? null : table.tokens,
                  )}
                </strong>
                {table.missingRuns !== table.runs && <UsageNote row={table} />}
              </div>
            )}
            {stamp && <span className="small muted">{M.settings.usageAsOf(stamp)}</span>}
          </div>
          {nameError && !namesBusy && (
            <ReadFailure
              standalone
              error={shortage}
              message={nameError}
              onRetry={() => readNames(false)}
            />
          )}
          {namesBusy && (
            <p className="small muted" role="status">
              {M.settings.usageNamesLoading}
            </p>
          )}
          {table.runs > 0 && (
            <div className="as-usage-tables">
              <UsageList
                title={M.settings.usageByUser}
                column={M.settings.usageColUser}
                rows={table.users}
              />
              <UsageList
                title={M.settings.usageByProject}
                column={M.settings.usageColProject}
                rows={table.projects}
              />
            </div>
          )}
        </>
      )}
    </section>
  );
}

function UsageNote({ row }: { row: UsageRow }) {
  const note = L.usageNote(row.missingRuns, row.estimatedRuns, row.legacyRuns);
  if (!note) return null;
  return (
    <span className={row.missingRuns === row.runs ? 'as-block' : 'as-block small muted'}>
      {note}
    </span>
  );
}

function UsageList({
  title,
  column,
  rows,
}: {
  title: string;
  column: string;
  rows: UsageTableRow[];
}) {
  const id = useId();
  const [expanded, setExpanded] = useState(false);
  return (
    <div>
      <table className="data-table" id={id}>
        <caption>{title}</caption>
        <thead>
          <tr>
            <th scope="col">{column}</th>
            <th scope="col" className="num">
              {M.settings.usageColRuns}
            </th>
            <th scope="col" className="num">
              {M.settings.usageColTokens}
            </th>
          </tr>
        </thead>
        <tbody>
          {(expanded ? rows : rows.slice(0, visibleRows)).map((r) => (
            <tr key={r.key || '-'}>
              <th scope="row">{r.name}</th>
              <td className="num">{r.runs.toLocaleString('ko-KR')}</td>
              <td className="num">
                {r.missingRuns !== r.runs && r.tokens.toLocaleString('ko-KR')}
                <UsageNote row={r} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > visibleRows && (
        <Button
          variant="ghost"
          size="sm"
          aria-controls={id}
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? M.settings.usageLess(title) : M.settings.usageMore(title, rows.length)}
        </Button>
      )}
    </div>
  );
}
