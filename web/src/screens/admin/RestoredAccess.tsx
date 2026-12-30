import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useRelease } from '../../api/release';
import type { BackupOverview } from '../../api/setup';
import { formatEventTime } from '../../domain/format';
import { roles, type RoleKey } from '../../messages.access';
import { backups as M } from '../../messages.adminSetup';

type Access = NonNullable<BackupOverview['lastRestore']>['access'];

const roleName = (role: string) => roles[role as RoleKey]?.name ?? role;

function Listed({
  title,
  count,
  listed,
  children,
}: {
  title: string;
  count: number | null;
  listed: boolean;
  children: ReactNode;
}) {
  if (!count) return <p className="small">{title}</p>;
  return (
    <details className="backup-file small">
      <summary>{title}</summary>
      {listed ? <ul className="small">{children}</ul> : <p>{M.accessTooLong}</p>}
    </details>
  );
}

/** 복원하면 백업 뒤에 회수한 라인 키, 중지한 계정, 이전 비밀번호와 역할이 다시 통한다. 읽지 못한 목록을 없음으로 보이지 않는다. */
export function RestoredAccess({ access }: { access: Access }) {
  const { line } = useRelease();
  return (
    <div role="status" className="prelabel-note warn stack-sm">
      <strong>{M.accessTitle}</strong>
      <p className="small">
        {M.accessLead(access?.backedUpAt ? formatEventTime(access.backedUpAt) : null, line)}
      </p>
      {access ? (
        <>
          <p className="small">{M.accessScope}</p>
          <Listed
            title={M.accessKeys(access.lineKeysCount, line)}
            count={access.lineKeysCount}
            listed={access.listed}
          >
            {access.lineKeys?.map((key) => (
              <li key={key.id}>
                <bdi>{key.name ?? M.accessUnnamed(key.id)}</bdi> ·{' '}
                {M.accessKey(key.project, formatEventTime(key.issuedAt))}
              </li>
            ))}
          </Listed>
          <Listed
            title={M.accessAccounts(access.accountsCount)}
            count={access.accountsCount}
            listed={access.listed}
          >
            {access.accounts?.map((person) => (
              <li key={person.username}>
                <bdi>{person.username}</bdi> · {M.accessState(person.disabled)} ·{' '}
                {person.administrator
                  ? roles.admin.name
                  : person.roles == null
                    ? M.accessRoleUnknown
                    : person.roles
                        .map((item) => `${item.project} ${roleName(item.role)}`)
                        .join(', ') || M.accessNoRole}
              </li>
            ))}
          </Listed>
          <Listed
            title={M.accessOpen(access.openProjectsCount)}
            count={access.openProjectsCount}
            listed={access.listed}
          >
            {access.openProjects?.map((item, index) => (
              <li key={index}>
                <bdi>{item.project}</bdi> · {M.accessDefault(roleName(item.role))}
              </li>
            ))}
          </Listed>
        </>
      ) : (
        <p className="small">{M.accessMissing(line)}</p>
      )}
      <p className="small">
        <Link to="/admin/line-keys" className="link">
          {M.accessKeysLink}
        </Link>{' '}
        ·{' '}
        <Link to="/admin/users" className="link">
          {M.accessUsersLink}
        </Link>
      </p>
    </div>
  );
}
