import { usePersonName } from '../TeamSession';
import { RunLifecycle } from './RunLifecycle';
import { WatchPanel } from './WatchPanel';
import { useReviewEntry } from './useReviewEntry';
import { useCallback, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  useCancelInspection,
  useCopyInspection,
  useInspection,
  useInspectionFolders,
  useInspectionUrls,
  useModels,
  useTrainingCatalogue,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import { isActiveRun } from '../../api/inspection';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { PageHeading } from '../../components/PageHeading';
import { ProgressBar } from '../../components/ProgressBar';
import { Pill } from '../../components/Tag';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { VerdictBadge } from '../../components/VerdictBadge';
import { SortIcon, VerdictShape, type ShapeTone } from '../../components/icons';
import { evidence as E } from '../../messages.evidence';
import { HeldNote, isHeld } from '../result/PassEvidence';
import { WarningBox } from '../../components/Warning';
import {
  attentionCount,
  isPending,
  policyLines,
  policyThreshold,
  rankedForReview,
  runHeadline,
  runSource,
  suspicion,
  suspicionLevel,
  unprocessedCount,
  type RowFilter,
} from '../../domain/inspection';
import {
  carriedDecisionOf,
  decisionWord,
  filterCarried,
  isAuditSample,
  type CarriedView,
} from '../../domain/inspection';
import { formatDateTime, formatRunName, formatUnix } from '../../domain/format';
import { readingLine } from '../../domain/reading';
import { inspection as M } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { CarryMarker } from './CarryPanel';
import { carry as C } from '../../messages.line';
import { runStart as RS } from '../../messages.review';
import { modelName } from '../../domain/modelNames';
import { ReviewMode } from './ReviewMode';
import { useRunRows } from './useRunRows';

const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/** 검사 하나: 진행 → 요약·판정 기준 → 결과 목록(불합격·재검 먼저) → 한 장씩 확인 → 결과 저장 */
export function RunView({ project, runId }: { project: Project; runId: string }) {
  const navigate = useNavigate();
  const query = useInspection(project.id, runId);
  usePageTitle(M.title, project.name);
  const back = () => navigate(`/p/${project.id}/result/inspect`);

  if (query.isError)
    return (
      <section className="screen">
        <LinkButton onClick={back}>{M.backToRuns}</LinkButton>
        <ErrorBlock
          message={
            query.error instanceof ApiError && query.error.code === 'not_found'
              ? M.runNotFound
              : M.runLoadFailed
          }
          onRetry={() => void query.refetch()}
        />
      </section>
    );
  if (!query.data) return <LoadingBlock />;
  return <Run key={runId} project={project} run={query.data} onBack={back} />;
}

function Run({
  project,
  run,
  onBack,
}: {
  project: Project;
  run: InspectionRun;
  onBack: () => void;
}) {
  const toast = useToast();
  const cancel = useCancelInspection(project.id);
  const [filter, setFilter] = useState<RowFilter>('attention');
  const [review, setReview] = useState<number | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const active = isActiveRun(run.state);
  // 확인 목록의 기본 순서는 불량 가능성이 높은 사진부터 (서버의 확인 목록 순위와 같은 정의).
  const normal = run.policy?.normalLabel ?? project.normalLabel;
  const rank = useCallback(
    (row: InspectionRow) => suspicion(row, project.task, normal),
    [project.task, normal],
  );
  const ordered = project.task === 'goodbad' || project.task === 'anomaly';
  const list = useRunRows(project.id, run, filter, rank, ordered ? 'defect' : 'id');
  const ranked = rankedForReview(list.rows, rank);
  const headline = runHeadline(run);
  const attention = attentionCount(run);
  const unprocessed = unprocessedCount(run);
  const policy = policyThreshold(list.rows, project.task);
  const pendingStart = run.reviewCount > 0;
  const first = list.rows.find((r) => isPending(r) || r.verdict === 'NG');
  useReviewEntry(list.rows, setReview);

  const lead =
    headline === 'attention'
      ? M.runLead.attention(run.reviewCount)
      : headline === 'abortedAttention'
        ? M.runLead.abortedAttention(run.reviewCount)
        : headline === 'needsReview'
          ? M.runLead.needsReview(run.needsReviewCount ?? 0)
          : headline === 'accepted'
            ? M.runLead.running
            : M.runLead[headline];

  // 한 장씩 확인 중에는 확정 단추가 첫 화면에 보이도록 다른 블록을 두지 않는다.
  if (review !== null)
    return (
      <section className="screen inspection">
        <h1 className="sr">{M.runTitle[headline]}</h1>
        <ReviewMode
          project={project}
          run={run}
          rows={list.rows}
          startId={review}
          ranked={ranked}
          rank={rank}
          onClose={() => setReview(null)}
        />
      </section>
    );

  return (
    <section className="screen inspection">
      <div>
        <LinkButton onClick={onBack}>{M.backToRuns}</LinkButton>
        <p className="eyebrow field-control">
          {M.eyebrow(project.name)} · {formatRunName(run.createdAt, run.id)}
        </p>
        <p className="small muted">{runSource(run)}</p>
        <PageHeading>{M.runTitle[headline]}</PageHeading>
        <p className="lead" role="status">
          {lead}
        </p>
      </div>

      {run.watch && active && <WatchPanel projectId={project.id} run={run} />}

      {!run.watch && (active || run.processed < run.total) && (
        <Card pad className="stack">
          <div className="run-head">
            <span aria-live="polite">{M.progressText(run.processed, run.total)}</span>
            {active && (
              <Button
                variant="danger"
                size="sm"
                disabled={run.state === 'stopping' || cancel.isPending}
                onClick={() => setConfirmCancel(true)}
              >
                {run.state === 'stopping' ? M.cancelling : M.cancel}
              </Button>
            )}
          </div>
          <ProgressBar value={run.total ? run.processed / run.total : 0} label={M.progressAria} />
          {unprocessed > 0 && <p className="small">{M.unprocessed(unprocessed)}</p>}
          {cancel.isError && (
            <p role="alert">
              {cancel.error instanceof ApiError ? cancel.error.message : M.cancelFailed}
            </p>
          )}
        </Card>
      )}
      <ConfirmDialog
        open={confirmCancel}
        onOpenChange={setConfirmCancel}
        title={M.cancelConfirmTitle}
        body={M.cancelConfirmBody}
        keepLabel={M.cancelKeep}
        confirmLabel={M.cancelConfirm}
        onConfirm={() => cancel.mutate(run.id, { onSuccess: () => toast(M.runLead.stopping) })}
      />

      {headline === 'failed' && (
        <div role="alert">
          <WarningBox tone="warn" title={M.runTitle.failed} body={M.runLead.failed} />
        </div>
      )}

      {
        <>
          <Summary run={run} unprocessed={unprocessed} />
          {/* 검사 당시의 보류 여부와 그 수는 서버의 검사 요약을 따른다. 이전 서버는 지금 프로젝트의 근거로 정한다. */}
          <HeldNote
            project={project}
            held={run.automaticPassHeld ?? isHeld(project)}
            count={run.heldGoodReviewCount ?? null}
          />
          {pendingStart && (
            <StartBlock
              count={run.reviewCount}
              disabled={!first}
              onStart={() => first && setReview(first.id)}
            />
          )}
          <Results
            run={run}
            filter={filter}
            onFilter={setFilter}
            list={list}
            attention={attention}
            hideStart={pendingStart}
            ranked={ranked}
            rank={rank}
            onOpen={(id) => setReview(id)}
          />
          {/* 판정 기준, 그다음 보관·보고서·결과 저장. 확인할 사진이 남아 있으면 둘 다 접어 둔다. */}
          <details className="adv run-fold" open={!pendingStart}>
            <summary>{RS.policySummary}</summary>
            <div className="body">
              <Policy run={run} task={project.task} threshold={policy} project={project} />
            </div>
          </details>
          <details className="adv run-fold" open={!pendingStart}>
            <summary>{RS.archiveSummary}</summary>
            <div className="body stack">
              <RunLifecycle projectId={project.id} run={run} />
              <Outputs project={project} run={run} />
            </div>
          </details>
        </>
      }
    </section>
  );
}

/** 확인할 사진이 있으면 맨 위에 둔다: 몇 장이 남았는지와 시작 단추. 보관·보고서·판정 기준은 그 아래 접힘에 있다. */
function StartBlock({
  count,
  disabled,
  onStart,
}: {
  count: number;
  disabled: boolean;
  onStart: () => void;
}) {
  return (
    <Card pad className="review-start">
      <div>
        <h2 className="h3">{RS.startTitle(count)}</h2>
        <p className="small muted">{RS.startNote}</p>
      </div>
      <Button variant="primary" disabled={disabled} onClick={onStart}>
        {M.reviewStart}
      </Button>
    </Card>
  );
}

/* ---------- 요약 ---------- */

function Summary({ run, unprocessed }: { run: InspectionRun; unprocessed: number }) {
  const tiles: { key: string; label: string; value: number; cls: string; shape?: ShapeTone }[] =
    run.mode === 'inspection'
      ? [
          { key: 'OK', label: M.verdict.OK, value: run.counts.OK ?? 0, cls: 'a', shape: 'ok' },
          { key: 'NG', label: M.verdict.NG, value: run.counts.NG ?? 0, cls: 'b', shape: 'bad' },
          {
            key: 'REVIEW',
            label: M.reviewPending(run.reviewCount),
            value: run.reviewCount,
            cls: 'c',
            shape: 'recheck',
          },
        ]
      : [
          ...Object.entries(run.counts).map(([k, v]) => ({ key: k, label: k, value: v, cls: 'n' })),
          {
            key: 'REVIEW',
            label: M.reviewPending(run.reviewCount),
            value: run.reviewCount,
            cls: 'c',
            shape: 'recheck',
          },
        ];
  if (unprocessed > 0)
    tiles.push({
      key: 'unprocessed',
      label: M.unprocessed(unprocessed),
      value: unprocessed,
      cls: 'c',
      shape: 'recheck',
    });
  return (
    <div className="run-counts" role="group" aria-label={M.summaryAria}>
      {tiles.map((t) => (
        <div key={t.key} className={t.cls}>
          <b>{t.value}</b>
          <span>
            {t.shape && <VerdictShape tone={t.shape} />}
            {t.label}
          </span>
        </div>
      ))}
    </div>
  );
}

/* ---------- 이 검사가 쓴 판정 기준 (서버가 알려 준 것만) ---------- */

function Policy({
  run,
  task,
  threshold,
  project,
}: {
  run: InspectionRun;
  task: Project['task'];
  threshold: number | null;
  project: Project;
}) {
  const person = usePersonName();
  const navigate = useNavigate();
  const projectId = project.id;
  const models = useModels(projectId);
  const catalogue = useTrainingCatalogue(projectId).data?.models;
  const model = models.data?.items.find((m) => m.id === run.modelId);
  const { lines, recorded } = policyLines(
    run,
    task,
    threshold,
    formatDateTime(run.policy?.modelCreatedAt) ?? formatUnix(model?.createdAt),
    model ? (model.name ?? modelName(model.model, catalogue).primary) : null,
    person,
  );
  return (
    <Card pad className="stack">
      <h2>{M.policyTitle}</h2>
      <ul className="small keylist">
        {lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
      <p className="small muted">{recorded ? M.policyFrozen : M.policyMissing}</p>
      {!recorded && lines.length <= 2 && <p className="small muted">{M.policyUnknown}</p>}
      <p className="small muted">
        {M.policyChange}{' '}
        <LinkButton onClick={() => navigate(`/p/${projectId}/result`)}>{M.policyLink}</LinkButton>
      </p>
    </Card>
  );
}

/* ---------- 결과 목록 ---------- */

function Results({
  run,
  filter,
  onFilter,
  list,
  attention,
  hideStart,
  ranked,
  rank,
  onOpen,
}: {
  ranked: boolean;
  rank: (row: InspectionRow) => number | null;
  run: InspectionRun;
  filter: RowFilter;
  onFilter: (f: RowFilter) => void;
  list: ReturnType<typeof useRunRows>;
  attention: number;
  /** 맨 위의 확인 시작 블록이 이미 있으면 목록 머리에는 두지 않는다 */
  hideStart: boolean;
  onOpen: (id: number) => void;
}) {
  const options: { value: RowFilter; label: string }[] =
    run.mode === 'inspection'
      ? [
          {
            value: 'attention',
            label: M.filterCount(M.filterAttention, (run.counts.NG ?? 0) + run.reviewCount),
          },
          { value: 'NG', label: M.filterCount(M.verdict.NG, run.counts.NG ?? 0) },
          { value: 'REVIEW', label: M.filterCount(M.verdict.REVIEW, run.reviewCount) },
          { value: 'OK', label: M.filterCount(M.verdict.OK, run.counts.OK ?? 0) },
          { value: 'all', label: M.filterAll },
        ]
      : [
          { value: 'REVIEW', label: M.filterCount(M.verdict.REVIEW, run.reviewCount) },
          { value: 'all', label: M.filterAll },
        ];
  const current = options.some((o) => o.value === filter) ? filter : (options[0]?.value ?? 'all');
  const first = list.rows.find((r) => isPending(r) || r.verdict === 'NG');
  // 이어받은 판정은 사람이 다시 볼 일이 아니므로 빼고 볼 수 있다 (불러온 쪽 안에서 거른다).
  const [carriedView, setCarriedView] = useState<CarriedView>('with');
  const carriedCount = list.rows.filter((r) => carriedDecisionOf(r) !== null).length;
  const shownRows = filterCarried(list.rows, carriedCount > 0 ? carriedView : 'with');
  return (
    <div>
      <div className="row between">
        <h2>{M.listTitle}</h2>
        {!hideStart && (
          <Button
            variant="primary"
            size="sm"
            disabled={!first && list.rows.length === 0}
            onClick={() => {
              const target = first ?? list.rows[0];
              if (target) onOpen(target.id);
            }}
          >
            {attention > 0 || first ? M.reviewStart : M.reviewStartNone}
          </Button>
        )}
      </div>
      <p className="muted section-lead">{M.listLead}</p>
      {list.rows.some((r) => r.candidates !== undefined) && (
        <p className="small">
          <Pill tone="warn">{M.experimentalTag}</Pill> {M.experimentalNote}
        </p>
      )}
      {run.processed < run.total && attention > 0 && <p className="small">{M.failClosed}</p>}
      <Segmented label={M.filterLabel} value={current} options={options} onChange={onFilter} />
      {carriedCount > 0 && (
        <label className="carried-view small">
          <span>{C.carriedViewLabel}</span>
          <select
            className="select"
            value={carriedView}
            onChange={(e) => setCarriedView(e.target.value as CarriedView)}
          >
            {(['with', 'without', 'only'] as const).map((v) => (
              <option key={v} value={v}>
                {C.carriedView[v]}
              </option>
            ))}
          </select>
          <span className="muted">{C.carriedCount(carriedCount)}</span>
        </label>
      )}
      <div className="field-control">
        {list.loading && <LoadingBlock />}
        {list.error && (
          <ErrorBlock
            message={list.error instanceof ApiError ? list.error.message : M.listFailed}
            onRetry={list.retry}
          />
        )}
        {!list.loading && !list.error && list.rows.length === 0 && (
          <p className="muted">
            {current === 'all' && run.processed === 0 ? M.listEmpty : M.listEmptyFilter}
          </p>
        )}
        {list.rows.length > 0 && (
          <div className="table-scroll">
            <table className="data-table run-table">
              <caption className="sr">{M.listTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">No.</th>
                  <th scope="col">{M.thumbHeader}</th>
                  <th scope="col">파일</th>
                  <th scope="col">판정</th>
                  {ranked && (
                    <th scope="col" aria-sort="descending" title={E.order.rankedHint}>
                      {E.order.column} <SortIcon />
                      <span className="sr"> — {E.order.sortedAria}</span>
                    </th>
                  )}
                  <th scope="col">상태</th>
                </tr>
              </thead>
              <tbody>
                {shownRows.map((r) => (
                  <Row
                    key={r.id}
                    row={r}
                    score={ranked ? rank(r) : undefined}
                    onOpen={() => onOpen(r.id)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.hasMore && (
          <div className="bin-more">
            <span className="small muted">{M.shown(list.rows.length, list.rows.length)}</span>
            <Button size="sm" disabled={list.loadingMore} onClick={list.loadMore}>
              {list.loadingMore ? M.loadingMore : M.loadMore}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

/** 서버가 줄인 사진. 열 수 없는 사진은 깨진 그림 대신 이유를 말한다. */
function RowThumb({ row }: { row: InspectionRow }) {
  const [failed, setFailed] = useState(false);
  if (!row.thumbnailUrl || failed || row.processingError)
    return (
      <span className="run-thumb run-thumb-empty" role="img" aria-label={M.rowFailed}>
        –
      </span>
    );
  return (
    <img
      className="run-thumb"
      src={row.thumbnailUrl}
      alt=""
      loading="lazy"
      decoding="async"
      width={64}
      height={64}
      onError={() => setFailed(true)}
    />
  );
}

function Row({
  row,
  score,
  onOpen,
}: {
  row: InspectionRow;
  /** 순서를 매긴 목록이면 이 사진의 불량 가능성 (계산할 수 없으면 null), 아니면 undefined */
  score?: number | null;
  onOpen: () => void;
}) {
  const person = usePersonName();
  const pendingRow = isPending(row);
  // 이어받지 못해 다시 판정해야 하는 사진은 기계 판정이 합격이어도 재검으로 보인다.
  const verdict = row.needsReview ? 'REVIEW' : row.verdict;
  const word = verdict ? M.verdict[verdict] : (row.prediction ?? '');
  return (
    <tr className={pendingRow ? 'pending' : undefined}>
      <th scope="row" className="mono">
        {M.rowNo(row.id)}
      </th>
      <td className="run-thumb-cell">
        <RowThumb row={row} />
      </td>
      <td>
        <button
          type="button"
          className="link row-open"
          aria-label={M.rowAria(row.id, row.name, word)}
          onClick={onOpen}
        >
          {row.name}
        </button>
      </td>
      <td>
        {verdict ? <VerdictBadge tone={tone[verdict]}>{word}</VerdictBadge> : <span>{word}</span>}
      </td>
      {score !== undefined && <SuspicionCell score={score} />}
      <td className="small">
        {row.decision !== null ? (
          <span>{M.decisionDone(decisionWord(row.decision), person(row.reviewer))}</span>
        ) : row.verdict === 'REVIEW' ? (
          <span>
            <b>{M.decisionPending}</b>
            {isAuditSample(row)
              ? ''
              : row.reason
                ? ` · ${M.reasons[row.reason] ?? M.reasonUnknown}`
                : ''}
          </span>
        ) : null}
        {isAuditSample(row) && (
          <>
            {' '}
            <Pill title={E.audit.why}>{E.audit.tag}</Pill>
          </>
        )}
        {row.readings && <span className="mono">{readingLine(row.readings)}</span>}
        <CarryMarker row={row} />
      </td>
    </tr>
  );
}

/** 불량 가능성: 세 단계 낱말, 점수는 title. 계산할 수 없으면 줄표. */
function SuspicionCell({ score }: { score: number | null }) {
  const level = suspicionLevel(score);
  return (
    <td className="small">
      {level && score !== null ? (
        <span
          className={`suspicion ${level}`}
          title={level === 'must' ? E.order.mustTitle : E.order.score(Math.round(score * 100))}
        >
          {E.order.level[level]}
        </span>
      ) : (
        <span className="muted">–</span>
      )}
    </td>
  );
}

/* ---------- 결과 저장 ---------- */

function Outputs({ project, run }: { project: Project; run: InspectionRun }) {
  const toast = useToast();
  const folders = useInspectionFolders(project.id);
  const copy = useCopyInspection(project.id, run.id);
  const urls = useInspectionUrls(
    project.id,
    run.id,
    `${run.processed}:${run.reviewCount}:${run.state}`,
  );
  const [dest, setDest] = useState('');
  const outputs = folders.data?.output ?? [];
  const target = dest && outputs.includes(dest) ? dest : (outputs[0] ?? '');
  const active = isActiveRun(run.state);
  const blocked = run.needsReviewCount ?? 0;
  const copyError = copy.error instanceof ApiError ? copy.error : null;
  const csvName = useMemo(() => `${run.id}.csv`, [run.id]);
  return (
    <div className="outputs">
      <Card pad className="stack">
        <h2>{M.outputTitle}</h2>
        <div className="row">
          <a className="btn" href={urls.csv} download={csvName}>
            {M.csv}
          </a>
          <span className="small muted">{M.csvNote}</span>
        </div>
        <hr className="rule" />
        <h3>{M.copyTitle}</h3>
        <p className="small muted">{M.copyNote}</p>
        {run.reviewCount > 0 && <p className="small">{M.copyPendingWarn(run.reviewCount)}</p>}
        {blocked > 0 && <p role="status">{C.copyBlocked(blocked)}</p>}
        {folders.data && outputs.length === 0 && <p className="muted">{M.copyNone}</p>}
        {outputs.length > 0 && (
          <div className="row">
            <label className="sr" htmlFor="insp-out">
              {M.copyFolderLabel}
            </label>
            <select
              id="insp-out"
              className="select out-select"
              value={target}
              onChange={(e) => setDest(e.target.value)}
            >
              {outputs.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
            <Button
              disabled={active || copy.isPending || !target || blocked > 0}
              onClick={() =>
                copy.mutate(target, { onSuccess: (r) => toast(M.copyDone(r.folder, r.snapshot)) })
              }
            >
              {copy.isPending ? M.copying : M.copyAction}
            </Button>
          </div>
        )}
        {active && <p className="small muted">{M.copyActive}</p>}
        {copy.isError && <p role="alert">{copyError ? copyError.message : M.copyFailed}</p>}
      </Card>
    </div>
  );
}
