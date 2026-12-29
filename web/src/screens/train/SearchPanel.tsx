import { storageWarning } from '../../api/errors';
import { useRef, useState, type ReactNode } from 'react';
import {
  ApiError,
  isActiveSearch,
  waitingCandidate,
  useCanAdminister,
  useCancelSearch,
  useCandidateEstimates,
  useSearch,
  useStartSearch,
  useTrainingCatalogue,
  type AdvancedOptions,
  type CatalogueModel,
  type Project,
  type SearchCandidate,
  type SearchInput,
  type SearchJob,
  type TaskKind,
} from '../../api';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { rotated as RM } from '../../messages.rotated';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { ProgressBar } from '../../components/ProgressBar';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { PassLineNote } from './StartChecks';
import { newIdempotencyKey } from '../../domain/idempotency';
import { trainingTask } from '../../domain/tasks';
import {
  candidateTitle,
  candidateModel,
  chosenByValidation,
  totalSeconds,
  type SearchChoice,
  firstSearchChoices,
  nextSearchChoice,
  defaultSize,
  searchSizes,
  sameSearchChoice,
  searchScores,
  searchProgress,
  onlySelectedCandidate,
} from '../../domain/training';
import { formatClock } from '../../domain/format';
import { candidateTime, roundFraction, searchTime } from '../../domain/progress';
import { failureReason, failureSentence, serverSentence } from '../../domain/trainingFailure';
import { trainingState } from '../../messages.trainingState';
import { FailureDetail, TrainingBlocked } from '../../components/TrainingNotices';
import { ScratchCandidatesNote, scratchCause } from './StartChecks';
import { progress as P } from '../../messages.progress';
import { server, train as TR, training as M } from '../../messages';
import { useRefusedStart } from './useRefusedStart';

/** 몇 가지 후보 시험: 예산을 먼저 보이고, 서버가 후보를 차례로 학습하는 동안 후보별 진행을 보이며, 다시 열어도 이어서 본다. */
export function SearchPanel({
  project,
  estimatedSeconds,
  labels,
  blockedReason,
  ready,
  busy,
  confirmations,
}: {
  project: Project;
  estimatedSeconds: number | null | undefined;
  /** 이름표 수: 처음부터 학습하는 후보의 한계를 적는 문장이 달라진다 */
  labels: number;
  blockedReason?: string | undefined;
  ready: boolean;
  busy: boolean;
  /** 시작 전 점검이 요구한 확인(운영에 지정할 수 없는 모델)을 사람이 눌렀을 때만 넘어온다. */
  confirmations?: SearchInput['confirmations'];
}) {
  // 새로 열었을 때는 프로젝트의 latestSearchId로 진행을 되살린다. 새로 시작한 시험이 있으면 그것을 본다.
  const [started, setStarted] = useState<string | null>(null);
  const searchId = started ?? project.latestSearchId ?? null;
  const search = useSearch(project.id, searchId);
  const options = useTrainingCatalogue(project.id);
  const catalogue = options.data?.models ?? [];
  const start = useStartSearch(project.id);
  const refused = useRefusedStart(start.error);
  const sent = confirmations ?? refused.confirmations;
  const task = trainingTask(project);
  const job = search.isError ? undefined : search.data;
  const active = job ? isActiveSearch(job.state) : false;

  return (
    <section aria-labelledby="adv-search" className="stack">
      <h2 id="adv-search">{M.sectionSearch}</h2>
      <p className="small muted">{M.searchLead(task === 'kinds')}</p>
      {!active && blockedReason && (
        <TrainingBlocked projectId={project.id} reason={blockedReason} />
      )}
      {!active &&
        !search.isError &&
        (search.isLoading ? (
          <LoadingBlock />
        ) : options.isLoading ? (
          <LoadingBlock text={M.catalogueLoading} />
        ) : options.isError ? (
          <ErrorBlock
            message={storageWarning(options.error) ?? M.catalogueFailed}
            onRetry={() => void options.refetch()}
          />
        ) : !catalogue.length ? (
          <p className="muted">{M.catalogueEmpty}</p>
        ) : (
          <SearchForm
            previous={
              job && !job.automatic && (job.state === 'failed' || job.state === 'stopped')
                ? job
                : null
            }
            projectId={project.id}
            catalogue={catalogue}
            preferred={options.data?.default}
            labels={labels}
            refusal={options.data?.searchRefusal ?? null}
            estimatedSeconds={estimatedSeconds}
            busy={busy || start.isPending}
            ready={ready}
            error={start.error instanceof ApiError ? start.error : null}
            refused={refused.note}
            starting={start.isPending}
            onStart={(input, key) =>
              start.mutate(
                { input: { ...input, ...(sent ? { confirmations: sent } : {}) }, key },
                { onSuccess: (j) => setStarted(j.id) },
              )
            }
          />
        ))}
      {search.isError && (
        <p role="alert" className="small">
          {storageWarning(search.error) ?? M.searchLoadFailed}
        </p>
      )}
      {job ? (
        <SearchProgress
          projectId={project.id}
          job={job}
          catalogue={catalogue}
          recovered={started === null}
          task={task}
        />
      ) : (
        !search.isLoading &&
        !active &&
        searchId === null && <p className="small muted">{M.searchNone}</p>
      )}
    </section>
  );
}

// 이 화면에서 지정할 수 있는 조건만 온전히 기록된 시험을 다시 열 수 있다.
function previousChoices(job: SearchJob | null): SearchChoice[] | null {
  if (!job || job.candidates.length < 2 || job.candidates.length > 4) return null;
  const choices: SearchChoice[] = [];
  for (const { options } of job.candidates) {
    if (
      !options.model ||
      Object.keys(options).some((key) => key !== 'model' && key !== 'inputSize')
    )
      return null;
    choices.push({
      model: options.model,
      inputSize: options.inputSize == null ? '' : String(options.inputSize),
    });
  }
  return choices;
}

function SearchForm({
  previous,
  projectId,
  catalogue,
  preferred,
  labels,
  refusal,
  estimatedSeconds,
  busy,
  ready,
  error,
  refused: confirmationNote,
  starting,
  onStart,
}: {
  previous: SearchJob | null;
  projectId: string;
  catalogue: CatalogueModel[];
  /** 이 프로젝트의 기본 모델 */
  preferred: string | undefined;
  labels: number;
  /** 서버가 후보를 고르지 않는 까닭. 직접 지정한 후보에는 해당하지 않는다. */
  refusal: string | null;
  estimatedSeconds: number | null | undefined;
  busy: boolean;
  ready: boolean;
  error: ApiError | null;
  refused: ReactNode;
  starting: boolean;
  onStart: (
    input: { maxRuns: number; candidates?: { model: string; inputSize?: number }[] },
    key: string,
  ) => void;
}) {
  const [maxRuns, setMaxRuns] = useState(2);
  const [restored] = useState(() => previousChoices(previous));
  const [manual, setManual] = useState(restored !== null);
  const [rows, setRows] = useState<SearchChoice[]>(
    () => restored ?? firstSearchChoices(catalogue, preferred),
  );
  const key = useRef<{ plan: string; id: string } | null>(null);
  const runs = manual ? rows.length : maxRuns;
  const refused = manual ? null : refusal;
  const models = rows.map((row) => catalogue.find((m) => m.model === row.model));
  const repeated =
    manual &&
    rows.some((row, i) => rows.slice(0, i).some((prev) => sameSearchChoice(row, prev, models[i])));
  const issues = rows.map((row, i) => {
    const m = models[i];
    if (!m || (row.inputSize && !searchSizes(m).includes(Number(row.inputSize))))
      return M.candidateChanged;
    if (m.trainable) return null;
    return m.engineAvailable
      ? M.weightsMissing
      : m.model === 'rfdetr_nano_obb'
        ? RM.rfdetrMissing
        : M.engineMissing;
  });
  const invalid = manual && issues.some(Boolean);
  // 서버가 고르는 후보도 합격선을 정할 수 없는 모델이다 (training_options.search_models의 MODELS)
  const passLine = (manual ? models : catalogue).find((m) => m?.passLineNotice)?.passLineNotice;
  const input = manual
    ? {
        maxRuns: rows.length,
        candidates: rows.map((r) => ({
          model: r.model,
          ...(r.inputSize ? { inputSize: Number(r.inputSize) } : {}),
        })),
      }
    : { maxRuns };
  // 직접 지정한 후보는 후보마다 서버에 시간을 묻는다. 서버가 고르는 후보는 알 수 없어 한 번의 시간에 곱해 어림한다.
  const estimates = useCandidateEstimates(
    projectId,
    manual && !invalid ? (input.candidates as AdvancedOptions[]) : null,
  );
  const unavailable = [...new Set(estimates.filter((q) => q.isError))];
  const warning = unavailable.map((q) => storageWarning(q.error)).find(Boolean);
  const settled = manual && !invalid && estimates.every((q) => q.isSuccess);
  // 파일 없이 처음부터 학습하는 후보는 단일 학습과 같은 문장으로 시작 전에 알린다.
  const scratch = estimates.map((q) => q.data?.fromNothing ?? null);
  const causes = scratch.map((facts) => facts && scratchCause(facts));
  const firstScratch = scratch.find((facts) => facts !== null);
  const total = settled ? totalSeconds(estimates.map((q) => q.data?.estimatedSeconds)) : null;
  return (
    <Card pad className="stack search-form">
      {!refused && (
        <div className="budget" role="status">
          <b>{M.budgetTitle}</b>
          <p>{M.budget(runs)}</p>
          {!invalid &&
            (unavailable.length ? (
              <div role="alert" className="row">
                <span className="small warn-text">{warning ?? M.budgetFailed}</span>
                <Button
                  size="sm"
                  disabled={unavailable.some((q) => q.isFetching)}
                  onClick={() => unavailable.forEach((q) => void q.refetch())}
                >
                  {M.budgetRetry}
                </Button>
              </div>
            ) : (
              <p className="small muted">
                {manual
                  ? !settled
                    ? M.budgetEstimating
                    : total !== null
                      ? M.budgetTotal(total)
                      : M.budgetPartial
                  : estimatedSeconds
                    ? M.budgetPer(estimatedSeconds, runs)
                    : M.budgetUnknown}
              </p>
            ))}
        </div>
      )}
      {!refused && <PassLineNote notice={passLine} />}
      {previous && (
        <p className={restored ? 'small muted' : 'small warn-text'}>
          {restored ? M.recoverChoices : M.chooseAgain}
        </p>
      )}
      <Segmented
        label={M.candidateMode}
        value={manual ? 'manual' : 'auto'}
        options={[
          { value: 'auto', label: M.candidateAuto },
          { value: 'manual', label: M.candidateManual },
        ]}
        onChange={(v) => setManual(v === 'manual')}
      />
      {refused ? (
        <div role="status">
          <WarningBox tone="warn" title={M.searchRefused} body={refused} />
        </div>
      ) : !manual ? (
        <>
          <div className="field">
            <label htmlFor="search-runs">{M.maxRuns}</label>
            <select
              id="search-runs"
              className="select"
              value={maxRuns}
              onChange={(e) => setMaxRuns(Number(e.target.value))}
            >
              {[2, 3, 4].map((n) => (
                <option key={n} value={n}>
                  {M.maxRunsValue(n)}
                </option>
              ))}
            </select>
          </div>
          <p className="small muted">{M.candidateAutoNote}</p>
        </>
      ) : (
        <div className="stack">
          {rows.map((r, i) => (
            <div key={i} className="row candidate-row">
              <b>{M.candidateRow(i + 1)}</b>
              <label className="split-cell">
                <span className="small">{M.candidateModel}</span>
                <select
                  className="select"
                  value={r.model}
                  onChange={(e) =>
                    setRows(
                      rows.map((x, j) => (j === i ? { model: e.target.value, inputSize: '' } : x)),
                    )
                  }
                >
                  {!models[i] && (
                    <option value={r.model} disabled>
                      {M.candidateChanged}
                    </option>
                  )}
                  {catalogue.map((m) => (
                    <option key={m.model} value={m.model}>
                      {candidateModel(m.model, catalogue)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="split-cell">
                <span className="small">{M.candidateSize}</span>
                <select
                  className="select"
                  value={r.inputSize}
                  onChange={(e) =>
                    setRows(rows.map((x, j) => (j === i ? { ...x, inputSize: e.target.value } : x)))
                  }
                >
                  <option value="">
                    {defaultSize(models[i])
                      ? M.candidateDefaultSize(defaultSize(models[i])!)
                      : M.defaultPlaceholder}
                  </option>
                  {r.inputSize && !searchSizes(models[i]).includes(Number(r.inputSize)) && (
                    <option value={r.inputSize} disabled>
                      {r.inputSize}
                    </option>
                  )}
                  {searchSizes(models[i]).map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <Button
                size="sm"
                variant="ghost"
                disabled={rows.length <= 2}
                onClick={() => setRows(rows.filter((_, j) => j !== i))}
              >
                {M.candidateRemove}
              </Button>
              {issues[i] && (
                <p role="alert" className="small warn-text">
                  {issues[i]}
                </p>
              )}
              {causes[i] && <p className="small warn-text">{causes[i]}</p>}
            </div>
          ))}
          <div className="row">
            <Button
              size="sm"
              disabled={rows.length >= 4}
              onClick={() => setRows([...rows, nextSearchChoice(catalogue, rows)])}
            >
              {M.candidateAdd}
            </Button>
            <span className="small muted">{M.candidateRule}</span>
          </div>
          {firstScratch && <ScratchCandidatesNote facts={firstScratch} labels={labels} />}
          {repeated && (
            <p role="status" className="small warn-text">
              {M.candidateRepeat}
            </p>
          )}
        </div>
      )}
      <div className="row">
        <Button
          variant="primary"
          disabled={
            busy ||
            !ready ||
            invalid ||
            Boolean(refused) ||
            Boolean(warning) ||
            catalogue.length === 0
          }
          aria-busy={starting}
          onClick={() => {
            const plan = JSON.stringify(input);
            if (key.current?.plan !== plan) key.current = { plan, id: newIdempotencyKey() };
            onStart(input, key.current.id);
          }}
        >
          {starting ? M.searchStarting : M.searchStart}
        </Button>
        {busy && !starting && <span className="small muted">{M.budgetBlocked}</span>}
      </div>
      {confirmationNote}
      {error && !confirmationNote && (
        <div role="alert">
          <WarningBox tone="warn" title={M.searchFailed} body={error.message} />
        </div>
      )}
    </Card>
  );
}

export function SearchProgress({
  projectId,
  job,
  catalogue,
  recovered,
  previousTitle,
  task,
}: {
  projectId: string;
  job: SearchJob;
  catalogue: readonly CatalogueModel[];
  recovered: boolean;
  previousTitle?: string | undefined;
  /** 지금 이 프로젝트에서 다시 학습할 때의 분류 방식. 과거 후보의 지표는 별도로 보존한다. */
  task?: TaskKind;
}) {
  const toast = useToast();
  const cancel = useCancelSearch(projectId);
  const [confirm, setConfirm] = useState(false);
  const active = isActiveSearch(job.state);
  const waiting = job.candidates.some(waitingCandidate);
  const title =
    job.state === 'stopping'
      ? M.searchStopping
      : active
        ? M.searchRunning
        : job.state === 'done'
          ? // 학습 화면의 '학습 시작'으로 돌린 자동 학습은 사용자가 후보 시험을 시작한 적이 없다.
            job.automatic
            ? (previousTitle ?? M.automaticDone)
            : M.searchDone
          : job.state === 'stopped'
            ? M.searchStopped
            : M.searchFailedTitle;
  const { kind, total } = searchScores(
    job.candidates.flatMap((c) => (c.validation ? [c.validation] : [])),
  );
  const { completed, ratio } = searchProgress(job);
  const admin = useCanAdminister();
  const soleResult = onlySelectedCandidate(job);
  const classification = task === 'kinds' || task === 'goodbad';
  const selectedNote =
    kind === 'mixed'
      ? M.mixedValidation
      : kind === 'sorting'
        ? job.automatic
          ? M.automaticSorting
          : M.selectedSorting
        : job.automatic
          ? M.automaticSelection(classification, task === 'location' || task === 'segmentation')
          : M.selectedNote(classification);
  const failureIndex = job.candidates.findIndex(
    (c) =>
      c.state === 'failed' &&
      (c.error || c.failure) &&
      c.failure?.code === job.failure?.code &&
      (c.failure?.detail ?? c.error) === (job.failure?.detail ?? job.error),
  );
  return (
    <Card pad className="stack search-progress" aria-live="polite">
      <div className="row between">
        <h3>{title}</h3>
        {active && (
          <Button
            variant="danger"
            size="sm"
            disabled={job.state === 'stopping' || cancel.isPending}
            onClick={() => setConfirm(true)}
          >
            {job.state === 'stopping' ? M.searchCancelling : M.searchCancel}
          </Button>
        )}
      </div>
      {recovered && !(job.automatic && job.state === 'done') && (
        <p className="small muted">{M.searchRecovered}</p>
      )}
      <p className="small">
        {active
          ? M.searchRuns(job.runs, job.candidates.length)
          : M.searchCompleted(completed, job.candidates.length)}
      </p>
      {/* 전체 지난 시간·남은 시간: 서버가 끝난 후보의 실제 시간과 지금 후보의 진행으로 잰다 */}
      {job.elapsedSeconds != null && (
        <p className="small" data-testid="search-time">
          {P.totalElapsed} <b>{formatClock(job.elapsedSeconds)}</b>
          {active && job.state !== 'stopping' && (
            <span className="muted"> · {waiting ? TR.queueClock : searchTime(job)}</span>
          )}
        </p>
      )}
      {ratio !== null && <ProgressBar value={ratio} label={M.searchProgressAria} />}
      {failureIndex < 0 && (job.error || job.failure) && (
        <div role="alert">
          <WarningBox
            tone="warn"
            title={M.candidateFailedReason}
            body={failureSentence(job.failure ?? { code: 'unknown', detail: job.error }, admin)}
          />
          <FailureDetail detail={job.failure?.detail ?? job.error} />
        </div>
      )}
      {kind === 'inspection' && task === 'kinds' && (
        <p className="small warn-text">{M.earlierInspection}</p>
      )}
      {kind === 'sorting' && task === 'goodbad' && (
        <p className="small warn-text">{M.earlierSorting}</p>
      )}
      <ol className="candidates">
        {job.candidates.map((c, i) => (
          <Candidate
            key={i}
            index={i}
            c={c}
            overall={job.elapsedSeconds != null ? job.timeEstimate : undefined}
            catalogue={catalogue}
            classification={classification}
            automatic={Boolean(job.automatic && job.usedForSelection)}
            primaryFailure={i === failureIndex}
            selected={chosenByValidation(job, c.jobId)}
            soleResult={soleResult}
          />
        ))}
      </ol>
      {kind === 'inspection' && (
        <p className="small muted">{M.candidateBasis(total, classification)}</p>
      )}
      {kind === 'sorting' && <p className="small muted">{M.sortingBasis(total)}</p>}
      {job.state === 'done' && (
        <p className="small muted">
          {job.automatic && !job.usedForSelection ? (
            M.singleBaseline[job.singleReason ?? 'other']
          ) : soleResult ? (
            M.noComparison
          ) : (
            <>
              {job.selectedModelId ? selectedNote : M.selectedNone} {M.validationNote}
            </>
          )}
        </p>
      )}
      {cancel.isError && (
        <p role="alert" className="form-error">
          {cancel.error instanceof ApiError ? cancel.error.message : M.searchCancelFailed}
        </p>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={M.searchCancelTitle}
        body={M.searchCancelBody}
        keepLabel={M.searchKeep}
        confirmLabel={M.searchStopConfirm}
        onConfirm={() => cancel.mutate(job.id, { onSuccess: () => toast(M.searchStopping) })}
      />
    </Card>
  );
}

function Candidate({
  overall,
  index,
  c,
  catalogue,
  selected,
  soleResult,
  primaryFailure,
  automatic,
  classification,
}: {
  automatic: boolean;
  classification: boolean;
  primaryFailure: boolean;
  index: number;
  c: SearchCandidate;
  overall: SearchJob['timeEstimate'];
  catalogue: readonly CatalogueModel[];
  selected: boolean;
  soleResult: boolean;
}) {
  const score = c.validation;
  const criteria =
    score && automatic && !score.failed && score.missed != null
      ? [
          score.flaggedGood != null && M.rankingGood(score.flaggedGood),
          score.wrong != null && M.rankingWrong(score.wrong),
          score.locationHits != null && M.rankingHits(score.locationHits),
          score.sufficientLocalization != null &&
            M.rankingLocalization(score.sufficientLocalization),
        ]
          .filter(Boolean)
          .join(' · ')
      : '';
  const p = c.progress;
  const waiting = waitingCandidate(c);
  const stopping = p?.cancel?.requested && c.state === 'training';
  const timing = !waiting && !stopping && p ? candidateTime(p, overall) : '';
  // 회차를 보고하지 않는 단일 학습이 끝난 뒤에는 0 / 1회차라고 표시하지 않는다.
  const showRounds = p?.epochs && (p.epoch || p.stage === 'training');
  const roundText =
    p?.engineStage === 'scratch_first'
      ? P.completedRounds(p.epoch ?? 0)
      : M.candidateProgress(p?.epoch ?? 0, p?.epochs ?? 0);
  return (
    <li className={['candidate', selected && 'sel'].filter(Boolean).join(' ')}>
      <div className="row between">
        <span>
          <b>{M.candidateRow(index + 1)}</b>{' '}
          <span className="small">{candidateTitle(c.options, catalogue)}</span>
        </span>
        <span className="row">
          {selected && <Pill tone="ok">{soleResult ? M.soleResult : M.selected}</Pill>}
          <Pill
            tone={
              c.validation?.failed
                ? 'warn'
                : c.state === 'done'
                  ? 'ok'
                  : c.state === 'failed'
                    ? 'bad'
                    : undefined
            }
          >
            {waiting
              ? P.candidateWaiting
              : c.state === 'training' && p?.state === 'done'
                ? P.candidateValidating
                : (M.candidateState[c.state] ?? c.state)}
          </Pill>
        </span>
      </div>
      {c.state === 'training' && p && (
        <div className="stack">
          <p className="small muted">
            {stopping
              ? M.candidateStopping
              : waiting
                ? (p.waitReason && server.waitReasons[p.waitReason]) || server.deviceQueued
                : p.state === 'done'
                  ? P.selecting
                  : (M.candidateStage[p.stage] ?? p.stage)}
            {showRounds ? ` · ${roundText}` : ''}
            {!stopping && p.elapsedSeconds != null
              ? ` · ${P.elapsed} ${formatClock(p.elapsedSeconds)}`
              : ''}
            {timing ? ` · ${timing}` : ''}
          </p>
          {!stopping && p.engineStage === 'scratch_second' && <p role="status">{P.secondStart}</p>}
          {showRounds ? <ProgressBar value={roundFraction(p)} label={roundText} /> : null}
        </div>
      )}
      {c.validation?.failed ? (
        <p className="small warn-text">{M.boxLimitUnscored(c.validation.failed)}</p>
      ) : (
        c.validation && (
          <p className="small">
            {M.candidateValidation(
              c.validation.missed,
              c.validation.falseRejects,
              c.validation.review,
              c.validation.wrong,
              classification,
            )}
          </p>
        )
      )}
      {criteria && <p className="small muted">{criteria}</p>}
      {(c.error || c.failure) && (
        <div className="stack-sm" role={primaryFailure ? 'alert' : undefined}>
          <p className="small warn-text">
            {M.candidateFailedReason}:{' '}
            {failureReason(c.failure ?? { code: 'unknown', detail: c.error ?? null })}
          </p>
          {c.options.synthesis &&
            (!c.failure || c.failure.code === 'unknown') &&
            !serverSentence(c.failure?.detail ?? c.error) && (
              <p className="small">{trainingState.history.checkSynthesis}</p>
            )}
          <FailureDetail detail={c.failure?.detail ?? c.error} />
        </div>
      )}
      {/* 서버 재시작으로 끊긴 후보는 잃어버리지 않고 다시 학습하거나 까닭을 남긴다 */}
      {c.note && c.note !== c.error && c.note !== failureReason(c.failure) && (
        <p className="small muted">{c.note}</p>
      )}
    </li>
  );
}
