import { useState } from 'react';
import {
  ApiError,
  isActiveReport,
  useApi,
  useDownloadReport,
  useReport,
  useStartReport,
  type ReportFormat,
  type ReportTarget,
} from '../../api';
import { Button } from '../../components/Button';
import { saveBlob } from '../../domain/download';
import { lifecycle } from '../../messages.lifecycle';

const M = lifecycle.report;

/** 모델 결과 또는 현장 검사의 보고서(HTML·XLSX)를 서버에서 만든다. 큰 검사는 작업으로 돌고 화면을 떠나도 계속된다. */
export function ReportButton({ projectId, target }: { projectId: string; target: ReportTarget }) {
  const site = useApi().site;
  const start = useStartReport(projectId);
  const [jobId, setJobId] = useState<string | null>(null);
  const report = useReport(projectId, jobId);
  const download = useDownloadReport(projectId);
  const [saved, setSaved] = useState<string | null>(null);
  if (!site) return null;
  const job = report.data;
  const active = start.isPending || (job ? isActiveReport(job.state) : false);
  const error = start.error ?? download.error ?? report.error;

  const save = (format: ReportFormat) => {
    if (!job) return;
    download.mutate(
      { jobId: job.id, format },
      {
        onSuccess: ({ blob, filename }) => {
          saveBlob(blob, `${target.kind === 'model' ? 'model' : 'inspection'}-${filename}`);
          setSaved(format.toUpperCase());
        },
      },
    );
  };

  return (
    <div className="report-box stack" aria-label={target.kind === 'model' ? M.model : M.inspection}>
      <div className="row">
        <Button
          size="sm"
          disabled={active}
          onClick={() => {
            setSaved(null);
            start.mutate(target, { onSuccess: (j) => setJobId(j.id) });
          }}
        >
          {target.kind === 'model' ? M.model : M.inspection}
          {job?.state === 'completed' ? ` · ${M.again}` : ''}
        </Button>
      </div>
      {active && (
        <p className="small" role="status">
          {M.creating}
        </p>
      )}
      {job?.state === 'completed' && (
        <div className="stack" role="status">
          <p className="small">{M.ready}</p>
          <div className="row">
            <Button size="sm" disabled={download.isPending} onClick={() => save('html')}>
              {M.html}
            </Button>
            <Button size="sm" disabled={download.isPending} onClick={() => save('xlsx')}>
              {M.xlsx}
            </Button>
          </div>
          <p className="small muted">
            {M.htmlNote} {M.xlsxNote}
          </p>
          {saved && <p className="small">{M.downloaded(saved)}</p>}
        </div>
      )}
      {(job?.state === 'failed' || job?.state === 'interrupted') && (
        <p className="small" role="alert">
          {job.state === 'interrupted' ? M.interrupted : (job.error ?? M.failed)}
        </p>
      )}
      {error && (
        <p className="small" role="alert">
          {error instanceof ApiError ? error.message : M.failed}
        </p>
      )}
      <p className="small muted">{target.kind === 'model' ? M.modelScope : M.inspectionScope}</p>
    </div>
  );
}
