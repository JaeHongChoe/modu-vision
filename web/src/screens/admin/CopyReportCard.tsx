import { useContext, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import type { CopyReport } from '../../api/setup';
import { useConfirmCopyRemoval, useCopyReports } from '../../api/setupHooks';
import { Card } from '../../components/Card';
import { LoadingBlock } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { SharedReadCode } from '../sharedReadCode';
import { formatEventTime } from '../../domain/format';
import { copyReports as M } from '../../messages.adminSetup';
import { CareForm } from './CareForm';
import { useSettingsAnchor } from './useSettingsAnchor';

const time = (seconds?: number | null) =>
  seconds == null ? null : formatEventTime(new Date(seconds * 1000).toISOString());

/** 서버가 이름 목록을 20개에서 끊는다. */
const FOLDERS = 20;

/** 한 번에 너무 많은 사본을 지우게 된 점검은 멈추고 묻는다. 서버 날짜가 앞서가도 똑같이 보이기 때문이다. */
function RemovalQuestion({
  folderId,
  name,
  question,
  team,
}: {
  folderId: string;
  name: string;
  question: NonNullable<CopyReport['question']>;
  team: boolean;
}) {
  const confirm = useConfirmCopyRemoval();
  // 확인한 폴더와 점검. 이름이 바뀌거나 새로 점검하면 확인란을 비우고 다시 묻는다.
  const [checked, setChecked] = useState<string | null>(null);
  const Q = M.question;
  const { count, total, until, confirmedAt } = question;
  const asked = JSON.stringify([folderId, name, count, until]);
  if (confirmedAt != null) {
    return (
      <p role="status" className="small">
        {Q.done(time(confirmedAt))}
      </p>
    );
  }
  return (
    <div className="stack">
      <div role="alert" className="prelabel-note warn stack-sm">
        <p>
          <strong>{Q.title}</strong>
        </p>
        <p>{Q.lead(count, total)}</p>
      </div>
      <table className="data-table">
        <tbody>
          <tr>
            <th scope="row">{Q.count}</th>
            <td>{Q.countValue(count)}</td>
          </tr>
          <tr>
            <th scope="row">{Q.serverTime}</th>
            <td>{time(question.serverTime)}</td>
          </tr>
          <tr>
            <th scope="row">{Q.newest}</th>
            <td>{time(question.newestAt)}</td>
          </tr>
        </tbody>
      </table>
      <p className="small muted">
        {Q.waits} {Q.keep}
      </p>
      <CareForm
        account={team}
        label={`${Q.title} · ${name}`}
        submit={Q.submit}
        danger
        busy={confirm.isPending}
        disabled={checked !== asked}
        error={confirm.error}
        onSubmit={(password) =>
          confirm.mutate(
            { password, seen: { folderId, name, count, until } },
            { onError: () => setChecked(null) },
          )
        }
      >
        <label className="check">
          <input
            type="checkbox"
            checked={checked === asked}
            onChange={(event) => setChecked(event.target.checked ? asked : null)}
          />
          <span>{Q.confirm(count)}</span>
        </label>
      </CareForm>
    </div>
  );
}

function OutputReport({ report, team }: { report: CopyReport; team: boolean }) {
  const left = Object.entries(report.left ?? {}).filter(([, count]) => count > 0);
  const folders = report.unrecordedFolders ?? [];
  const outside = report.outsideRoots;
  const waiting = Object.entries(report.waiting ?? {});
  return (
    <Card pad className="stack backup-facts">
      <div>
        <h3 className="h4">{report.name}</h3>
        <bdi className="mono small">{report.output}</bdi>
      </div>
      <table className="data-table">
        <tbody>
          <tr>
            <th scope="row">{M.days}</th>
            <td>{report.checkedAt == null ? M.notChecked : M.daysValue(report.days ?? 0)}</td>
          </tr>
          <tr>
            <th scope="row">{M.checked}</th>
            <td>{time(report.checkedAt) ?? M.notChecked}</td>
          </tr>
          <tr>
            <th scope="row">{M.removed}</th>
            <td>
              {M.removedValue(
                report.removed ?? 0,
                report.removedTotal ?? 0,
                time(report.removedAt),
              )}
            </td>
          </tr>
          <tr>
            <th scope="row">{M.left}</th>
            <td>
              {outside || (report.checkedAt == null && left.length === 0)
                ? M.unchecked
                : left.length === 0
                  ? M.leftNone
                  : left.map(([reason, count]) => (
                      <div key={reason}>{M.leftValue(M.reasons[reason] ?? reason, count)}</div>
                    ))}
            </td>
          </tr>
          <tr>
            <th scope="row">{M.unrecorded}</th>
            <td>{M.unrecordedValue(report.unrecorded ?? null, time(report.unrecordedAt))}</td>
          </tr>
        </tbody>
      </table>
      {report.question && (
        <RemovalQuestion
          folderId={report.folderId}
          name={report.name}
          question={report.question}
          team={team}
        />
      )}
      {report.error && (
        <p role="alert" className="prelabel-note warn">
          {report.error}
          {outside && (
            <>
              {' '}
              <Link className="link" to="/admin/folders">
                {M.serverFolders}
              </Link>
            </>
          )}
        </p>
      )}
      {waiting.length > 0 && (
        <div role="status" className="prelabel-note warn stack-sm">
          <p>{M.waitingNote}</p>
          <ul className="care-findings small">
            {waiting.map(([name, path]) => (
              <li key={name}>
                <bdi className="mono small">{name}</bdi> · {M.waitingPath(path)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!outside && !!report.unrecorded && (
        <div role="status" className="prelabel-note warn stack-sm">
          <p>{M.unrecordedNote}</p>
          {folders.length > 0 && <p>{M.folders(folders, folders.length >= FOLDERS)}</p>}
        </div>
      )}
    </Card>
  );
}

/** 저장 공간 화면의 검사 사본: 출력 폴더마다 지운 사본, 남긴 사본과 이유, 직접 지워야 하는 사본. */
export function CopyReportCard({ team }: { team: boolean }) {
  const reports = useCopyReports();
  const shared = useContext(SharedReadCode);
  const items = reports.isSuccess ? reports.data.items : null;
  useSettingsAnchor('copy-reports-title', !reports.isPending, 'start');
  return (
    <section aria-labelledby="copy-reports-title" className="stack copy-reports">
      <h2 id="copy-reports-title" className="h3" tabIndex={-1}>
        {M.title}
      </h2>
      <p className="small muted">{M.lead}</p>
      {reports.isPending && <LoadingBlock text={M.loading} />}
      {reports.isError && (
        <ReadFailure
          block
          standalone
          error={reports.error}
          message={
            reports.error instanceof ApiError && !shared?.(reports.error)
              ? reports.error.message
              : M.failed
          }
          onRetry={() => void reports.refetch()}
        />
      )}
      {items?.length === 0 && <p className="muted">{M.empty}</p>}
      {items?.map((report) => (
        <OutputReport key={report.folderId} report={report} team={team} />
      ))}
    </section>
  );
}
