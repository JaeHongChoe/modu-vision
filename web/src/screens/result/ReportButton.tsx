import { createContext, useContext, useState, type ReactNode } from 'react';
import {
  ApiError,
  isActiveReport,
  useApi,
  useDownloadReport,
  useReportSource,
  useReport,
  useStartReport,
  type ReportFormat,
  type ReportTarget,
} from '../../api';
import { Button } from '../../components/Button';
import { exportFileName, reportNumber, saveBlob } from '../../domain/download';
import { formatDateTime } from '../../domain/format';
import { lifecycle } from '../../messages.lifecycle';
import { reportPrint as P } from '../../messages.report';
import { openBlankWindow, showForPrint } from './printReport';

const M = lifecycle.report;

type Snapshot = {
  id: string;
  revision: string | null;
  /** 사람이 창을 닫았다. 운영 모델을 지정해 화면을 다시 그려도 첫 카드의 단추 위에 다시 펼치지 않는다 */
  closed?: boolean;
};

function useReportMemory() {
  const [reports, setReports] = useState<ReadonlyMap<string, Snapshot>>(() => new Map());
  const remember = (modelId: string, snapshot: Snapshot) =>
    setReports((previous) => new Map(previous).set(modelId, snapshot));
  return { reports, remember };
}

const ReportMemory = createContext<ReturnType<typeof useReportMemory> | null>(null);

/** 같은 프로젝트의 결과 화면 안에서만 요청을 기억한다. 지정 직후 세 자료를 다시 읽는 동안에는
 * 화면을 비워도 같은 모델의 보고서는 변경 전 문서로 구분해 다시 열 수 있다. */
export function ResultReports({ children }: { children: ReactNode }) {
  const memory = useReportMemory();
  return <ReportMemory.Provider value={memory}>{children}</ReportMemory.Provider>;
}

/** 모델 결과 또는 현장 검사의 보고서(HTML·XLSX)를 서버에서 만든다. 큰 검사는 작업으로 돌고 화면을 떠나도 계속된다. */
interface ReportProps {
  projectId: string;
  target: ReportTarget;
  taskSummary?: boolean;
  trial?: boolean;
  sorting?: boolean;
  /** 보고서 단추와 한 줄에 놓을 다른 내려받기 */
  beside?: ReactNode;
  /** 제목 줄: 보고서의 범위는 단추의 설명으로만 둔다 */
  compact?: boolean;
  /** 만든 문서를 단추 아래의 창에 연다: 아래의 판단과 표가 움직이지 않는다 */
  floating?: boolean;
}

export function ReportButton(props: ReportProps) {
  const { projectId, target } = props;
  const id =
    target.kind === 'model'
      ? target.modelId
      : target.kind === 'evaluation'
        ? target.sheetId
        : target.runId;
  // 다른 검사나 모델을 열 때 이전 대상의 다운로드가 남지 않게 한다.
  return <ReportJob key={JSON.stringify([projectId, target.kind, id])} {...props} />;
}

function ReportJob({
  projectId,
  target,
  trial = false,
  taskSummary = false,
  sorting: runSorting = false,
  beside,
  compact = false,
  floating = false,
}: ReportProps) {
  const site = useApi().site;
  const { project, revision, refresh } = useReportSource(projectId, target);
  const start = useStartReport(projectId, refresh);
  const memory = useContext(ReportMemory);
  const [local, setLocal] = useState<Snapshot | null>(null);
  const snapshot =
    memory && target.kind === 'model' ? (memory.reports.get(target.modelId) ?? null) : local;
  const remember = (value: Snapshot) => {
    if (memory && target.kind === 'model') memory.remember(target.modelId, value);
    else setLocal(value);
  };
  const report = useReport(projectId, snapshot?.id ?? null);
  const changed = snapshot !== null && revision !== snapshot.revision;
  // 바뀐 뒤에는 이전 문서를 따로 펼쳐서 선택한 경우에만 그대로 내려받는다.
  const download = useDownloadReport(
    projectId,
    async () => changed || (await refresh()) === snapshot?.revision,
  );
  const projectName = project?.name ?? '';
  const model = target.kind === 'model';
  const evaluation = target.kind === 'evaluation';
  const sorting = model
    ? project?.classificationMode === 'sorting' &&
      (project.activeModelId ?? project.latestModelId) === target.modelId
    : runSorting;
  const [saved, setSaved] = useState<string | null>(null);
  // 이미 만든 문서가 있는 채로 화면을 다시 그리면(운영 모델 지정 직후) 창은 사람이 둔 그대로다
  const [shown, setShown] = useState(!snapshot?.closed);
  const show = (open: boolean) => {
    setShown(open);
    if (snapshot) remember({ ...snapshot, closed: !open });
  };
  const [printing, setPrinting] = useState<'opening' | 'opened' | 'blocked' | null>(null);
  if (!site) return beside ?? null;
  const job = report.data;
  const documentNumber = job ? reportNumber(job.id) : null;
  const active = start.isPending || (job ? isActiveReport(job.state) : false);
  const error = start.error ?? download.error ?? report.error;

  const kind = evaluation ? M.evaluation : model ? M.model : trial ? M.trial : M.inspection;
  const save = (format: ReportFormat) => {
    if (!job) return;
    download.mutate(
      { jobId: job.id, format },
      {
        onSuccess: (file) => {
          if (!file) return;
          const { blob, filename } = file;
          const ext = filename.includes('.')
            ? filename.slice(filename.lastIndexOf('.') + 1)
            : format;
          const label = format === 'csv' ? `${kind} 집계` : kind;
          saveBlob(
            blob,
            exportFileName(projectName, documentNumber ? `${documentNumber}_${label}` : label, ext),
          );
          setSaved(format.toUpperCase());
        },
      },
    );
  };

  // 첫 쪽(서명용 요약)부터 A4로 인쇄하거나 PDF로 저장한다. 같은 HTML을 새 창에 띄우고 인쇄 창을 연다.
  const print = async () => {
    if (!job) return;
    const win = openBlankWindow();
    if (!win) {
      setPrinting('blocked');
      return;
    }
    setSaved(null);
    setPrinting('opening');
    // 새 운영 모델을 확인하면서 이 화면이 바뀌더라도 빈 창을 닫는다.
    const file = await download.mutateAsync({ jobId: job.id, format: 'html' }).catch(() => null);
    if (!file) {
      win.close();
      setPrinting(null);
      return;
    }
    showForPrint(win, file.blob);
    setPrinting('opened');
  };

  const requestedAt = formatDateTime(job?.createdAt);
  const issuedAt = !model && !sorting ? formatDateTime(job?.issuedAt) : null;
  const controls = job?.state === 'completed' && (
    <>
      <p className="small">{sorting ? (model ? P.sortingModel : P.sortingRun) : P.cover}</p>
      <div className="row">
        <Button size="sm" disabled={download.isPending} onClick={print}>
          {P.print}
        </Button>
        <Button size="sm" disabled={download.isPending} onClick={() => save('html')}>
          {M.html}
        </Button>
        <Button size="sm" disabled={download.isPending} onClick={() => save('xlsx')}>
          {M.xlsx}
        </Button>
        {job.downloadUrls?.csv && (
          <Button size="sm" disabled={download.isPending} onClick={() => save('csv')}>
            {taskSummary || sorting ? M.summaryCsv : M.csv}
          </Button>
        )}
      </div>
      <p className="small muted">
        {!taskSummary && !sorting && !trial && !evaluation && P.htmlNote}{' '}
        {evaluation ? M.evaluationXlsx : M.xlsxNote}{' '}
        <a href="/help/reports" target="_blank" rel="noopener" aria-label={P.guideLabel}>
          {P.guide}
        </a>
      </p>
      {printing === 'opening' && <p className="small">{P.opening}</p>}
      {printing === 'opened' && <p className="small">{P.opened}</p>}
      {saved && <p className="small">{M.downloaded(saved)}</p>}
    </>
  );

  const scope = evaluation
    ? M.evaluationScope
    : taskSummary
      ? M.summaryScope
      : model
        ? sorting
          ? M.sortingModelScope
          : M.modelScope
        : trial
          ? M.trialScope
          : sorting
            ? M.sortingScope
            : M.inspectionScope;
  // 창을 닫은 뒤의 첫 번째 누름은 만든 문서를 다시 연다. 새로 만드는 것은 열린 창에서 한 번 더 누를 때다.
  const closed = floating && !shown && job?.state === 'completed' && !active;
  const has = active || !!job || !!error || printing === 'blocked';
  const place = (content: ReactNode) =>
    !floating ? (
      content
    ) : has && shown ? (
      <div
        className="card pad stack report-panel"
        role="group"
        aria-label={kind}
        onKeyDown={(e) => e.key === 'Escape' && show(false)}
      >
        {content}
        <Button size="sm" className="report-close" onClick={() => show(false)}>
          {M.close}
        </Button>
      </div>
    ) : null;
  return (
    <div className={compact ? 'report-box is-compact' : 'report-box stack'} aria-label={kind}>
      <div className="row">
        <Button
          size="sm"
          title={compact ? scope : undefined}
          disabled={active || download.isPending}
          aria-expanded={floating && job ? shown : undefined}
          onClick={() => {
            if (closed) {
              show(true);
              return;
            }
            setShown(true);
            setSaved(null);
            setPrinting(null);
            download.reset();
            // 지정 중에 이 단추가 잠깐 사라져도 요청 번호를 기억한다. 오류는 아래 start.error로 알린다.
            void start.mutateAsync(target).then(remember, () => undefined);
          }}
        >
          {kind}
          {job?.state === 'completed' && !closed ? ` · ${M.again}` : ''}
        </Button>
        {beside}
      </div>
      {place(
        <>
          {active && (
            <p className="small" role="status">
              {M.creating}
            </p>
          )}
          {!start.isPending && job?.state === 'completed' && (
            <div className="stack" role="status">
              {(requestedAt || documentNumber) && (
                <p className="small muted">
                  {[
                    documentNumber && M.number(documentNumber),
                    requestedAt && M.requestedAt(requestedAt),
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              )}
              {issuedAt && <p className="small muted">{M.issuedAt(issuedAt)}</p>}
              {changed ? (
                <>
                  <p className="small warn">{model ? M.changedModel : M.changedRun}</p>
                  <details className="adv">
                    <summary>{M.previous}</summary>
                    <div className="body stack">{controls}</div>
                  </details>
                </>
              ) : (
                <>
                  <p className="small">{M.ready}</p>
                  {controls}
                </>
              )}
            </div>
          )}
          {(job?.state === 'failed' || job?.state === 'interrupted') && (
            <p className="small" role="alert">
              {job.state === 'interrupted' ? M.interrupted : (job.error ?? M.failed)}
            </p>
          )}
          {printing === 'blocked' && (
            <p className="small" role="alert">
              {P.blocked}
            </p>
          )}
          {error && (
            <p className="small" role="alert">
              {error instanceof ApiError ? error.message : M.failed}
            </p>
          )}
          {(!compact || job) && <p className="small muted">{scope}</p>}
        </>,
      )}
    </div>
  );
}
