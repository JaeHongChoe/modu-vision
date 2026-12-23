import { ApiError } from '../../api';
import type { CopyReport } from '../../api/setup';
import { useCopyReports } from '../../api/setupHooks';
import { Card } from '../../components/Card';
import { LoadingBlock } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { formatEventTime } from '../../domain/format';
import { copyReports as M } from '../../messages.adminSetup';

const time = (seconds?: number | null) =>
  seconds == null ? null : formatEventTime(new Date(seconds * 1000).toISOString());

/** 서버가 이름 목록을 20개에서 끊는다. */
const FOLDERS = 20;

function OutputReport({ report }: { report: CopyReport }) {
  const left = Object.entries(report.left ?? {}).filter(([, count]) => count > 0);
  const folders = report.unrecordedFolders ?? [];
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
              {left.length === 0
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
      {report.error && (
        <p role="alert" className="prelabel-note warn">
          {report.error}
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
      {!!report.unrecorded && (
        <div role="status" className="prelabel-note warn stack-sm">
          <p>{M.unrecordedNote}</p>
          {folders.length > 0 && <p>{M.folders(folders, folders.length >= FOLDERS)}</p>}
        </div>
      )}
    </Card>
  );
}

/** 저장 공간 화면의 검사 사본: 출력 폴더마다 지운 사본, 남긴 사본과 이유, 직접 지워야 하는 사본. */
export function CopyReportCard() {
  const reports = useCopyReports();
  const items = reports.isSuccess ? reports.data.items : null;
  return (
    <section aria-labelledby="copy-reports-title" className="stack copy-reports">
      <h2 id="copy-reports-title" className="h3">
        {M.title}
      </h2>
      <p className="small muted">{M.lead}</p>
      {reports.isPending && <LoadingBlock text={M.loading} />}
      {reports.isError && (
        <ReadFailure
          block
          standalone
          error={reports.error}
          message={reports.error instanceof ApiError ? reports.error.message : M.failed}
          onRetry={() => void reports.refetch()}
        />
      )}
      {items?.length === 0 && <p className="muted">{M.empty}</p>}
      {items?.map((report) => (
        <OutputReport key={report.name} report={report} />
      ))}
    </section>
  );
}
