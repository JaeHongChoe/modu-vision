import { useRef, useState } from 'react';
import {
  ApiError,
  isActiveSearch,
  isExperimentalModel,
  useCancelSearch,
  useCandidateEstimates,
  useSearch,
  useStartSearch,
  type AdvancedOptions,
  type CatalogueModel,
  type Project,
  type SearchCandidate,
  type SearchJob,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { ProgressBar } from '../../components/ProgressBar';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { newIdempotencyKey } from '../../domain/idempotency';
import { modelName, optionValueLabel } from '../../domain/modelNames';
import { totalSeconds } from '../../domain/training';
import { training as M } from '../../messages';

interface Row {
  model: string;
  inputSize: string;
}

/** 몇 가지 후보 시험: 예산을 먼저 보이고, 서버가 후보를 차례로 학습하는 동안 후보별 진행을 보이며, 다시 열어도 이어서 본다. */
export function SearchPanel({
  project,
  catalogue,
  estimatedMinutes,
  busy,
}: {
  project: Project;
  catalogue: CatalogueModel[];
  estimatedMinutes: number | null | undefined;
  busy: boolean;
}) {
  // 새로 열었을 때는 프로젝트의 latestSearchId로 진행을 되살린다. 새로 시작한 시험이 있으면 그것을 본다.
  const [started, setStarted] = useState<string | null>(null);
  const searchId = started ?? project.latestSearchId ?? null;
  const search = useSearch(project.id, searchId);
  const start = useStartSearch(project.id);
  const job = search.data;
  const active = job ? isActiveSearch(job.state) : false;

  return (
    <section aria-labelledby="adv-search" className="stack">
      <h2 id="adv-search">{M.sectionSearch}</h2>
      <p className="small muted">{M.searchLead}</p>
      {!active && (
        <SearchForm
          projectId={project.id}
          catalogue={catalogue}
          estimatedMinutes={estimatedMinutes}
          busy={busy || start.isPending}
          error={start.error instanceof ApiError ? start.error : null}
          starting={start.isPending}
          onStart={(input, key) =>
            start.mutate({ input, key }, { onSuccess: (j) => setStarted(j.id) })
          }
        />
      )}
      {search.isError && (
        <p role="alert" className="small">
          {M.searchLoadFailed}
        </p>
      )}
      {job ? (
        <SearchProgress
          projectId={project.id}
          job={job}
          catalogue={catalogue}
          recovered={started === null}
        />
      ) : (
        !search.isLoading &&
        !active &&
        searchId === null && <p className="small muted">{M.searchNone}</p>
      )}
    </section>
  );
}

function SearchForm({
  projectId,
  catalogue,
  estimatedMinutes,
  busy,
  error,
  starting,
  onStart,
}: {
  projectId: string;
  catalogue: CatalogueModel[];
  estimatedMinutes: number | null | undefined;
  busy: boolean;
  error: ApiError | null;
  starting: boolean;
  onStart: (
    input: { maxRuns: number; candidates?: { model: string; inputSize?: number }[] },
    key: string,
  ) => void;
}) {
  const [maxRuns, setMaxRuns] = useState(2);
  const [manual, setManual] = useState(false);
  const first = catalogue[0]?.model ?? '';
  const [rows, setRows] = useState<Row[]>([
    { model: first, inputSize: '' },
    { model: first, inputSize: '' },
  ]);
  // 같은 요청을 다시 보낼 때(연결이 끊겨 재시도) 같은 키를 쓴다. 성공하면 새 키.
  const key = useRef(newIdempotencyKey());
  const runs = manual ? rows.length : maxRuns;
  const sizesOf = (model: string): number[] =>
    ((catalogue.find((m) => m.model === model)?.ranges.inputSize ?? []) as number[]).filter(
      (v) => typeof v === 'number',
    );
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
    manual ? (input.candidates as AdvancedOptions[]) : null,
  );
  const settled = manual && estimates.every((q) => q.isSuccess);
  const total = settled ? totalSeconds(estimates.map((q) => q.data?.estimatedSeconds)) : null;
  return (
    <Card pad className="stack search-form">
      <div className="budget" role="status">
        <b>{M.budgetTitle}</b>
        <p>{M.budget(runs)}</p>
        <p className="small muted">
          {manual
            ? !settled
              ? M.budgetEstimating
              : total !== null
                ? M.budgetTotal(Math.max(1, Math.round(total / 60)))
                : M.budgetPartial
            : estimatedMinutes
              ? M.budgetPer(estimatedMinutes, estimatedMinutes * runs)
              : M.budgetUnknown}
        </p>
      </div>
      <Segmented
        label={M.candidateMode}
        value={manual ? 'manual' : 'auto'}
        options={[
          { value: 'auto', label: M.candidateAuto },
          { value: 'manual', label: M.candidateManual },
        ]}
        onChange={(v) => setManual(v === 'manual')}
      />
      {!manual ? (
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
                  {catalogue.map((m) => (
                    <option key={m.model} value={m.model}>
                      {labelOf(m.model, catalogue)}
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
                  <option value="">{M.defaultPlaceholder}</option>
                  {sizesOf(r.model).map((v) => (
                    <option key={v}>{v}</option>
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
            </div>
          ))}
          <div className="row">
            <Button
              size="sm"
              disabled={rows.length >= 4}
              onClick={() => setRows([...rows, { model: first, inputSize: '' }])}
            >
              {M.candidateAdd}
            </Button>
            <span className="small muted">{M.candidateRule}</span>
          </div>
        </div>
      )}
      <div className="row">
        <Button
          variant="primary"
          disabled={busy || catalogue.length === 0}
          aria-busy={starting}
          onClick={() => {
            onStart(input, key.current);
          }}
        >
          {starting ? M.searchStarting : M.searchStart}
        </Button>
        {busy && !starting && <span className="small muted">{M.budgetBlocked}</span>}
      </div>
      {error && (
        <div role="alert">
          <WarningBox tone="warn" title={M.searchFailed} body={error.message} />
        </div>
      )}
    </Card>
  );
}

function labelOf(model: string, catalogue: readonly CatalogueModel[]): string {
  const n = modelName(model, catalogue);
  const base = n.secondary ? `${n.primary} (${n.secondary})` : n.primary;
  return isExperimentalModel(model) ? `${base} · ${M.experimentalTag}` : base;
}

function candidateText(c: SearchCandidate, catalogue: readonly CatalogueModel[]): string {
  const o = c.options;
  return [
    o.model && labelOf(o.model, catalogue),
    o.inputSize && `${o.inputSize}px`,
    o.epochs && `${o.epochs}회차`,
    o.augmentation && `사진 변형 ${optionValueLabel('augmentation', o.augmentation)}`,
  ]
    .filter(Boolean)
    .join(' · ');
}

function SearchProgress({
  projectId,
  job,
  catalogue,
  recovered,
}: {
  projectId: string;
  job: SearchJob;
  catalogue: readonly CatalogueModel[];
  recovered: boolean;
}) {
  const toast = useToast();
  const cancel = useCancelSearch(projectId);
  const [confirm, setConfirm] = useState(false);
  const active = isActiveSearch(job.state);
  const title =
    job.state === 'stopping'
      ? M.searchStopping
      : active
        ? M.searchRunning
        : job.state === 'done'
          ? M.searchDone
          : job.state === 'stopped'
            ? M.searchStopped
            : M.searchFailedTitle;
  const finished = job.candidates.filter(
    (c) => c.state === 'done' || c.state === 'failed' || c.state === 'cancelled',
  ).length;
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
      {recovered && <p className="small muted">{M.searchRecovered}</p>}
      <p className="small">{M.searchRuns(job.runs, job.maxRuns)}</p>
      <ProgressBar
        value={job.candidates.length ? finished / job.candidates.length : 0}
        label={M.searchProgressAria}
      />
      {job.error && (
        <div role="alert">
          <WarningBox tone="warn" title={M.searchFailedTitle} body={job.error} />
        </div>
      )}
      <ol className="candidates">
        {job.candidates.map((c, i) => (
          <Candidate
            key={i}
            index={i}
            c={c}
            catalogue={catalogue}
            selected={job.selectedModelId !== null && c.jobId === job.selectedModelId}
          />
        ))}
      </ol>
      {job.state === 'done' && (
        <p className="small muted">
          {job.selectedModelId ? M.selectedNote : M.selectedNone} {M.validationNote}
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
  index,
  c,
  catalogue,
  selected,
}: {
  index: number;
  c: SearchCandidate;
  catalogue: readonly CatalogueModel[];
  selected: boolean;
}) {
  const p = c.progress;
  const stopping = p?.cancel?.requested && c.state === 'training';
  return (
    <li className={['candidate', selected && 'sel'].filter(Boolean).join(' ')}>
      <div className="row between">
        <span>
          <b>{M.candidateRow(index + 1)}</b>{' '}
          <span className="small">{candidateText(c, catalogue) || '–'}</span>
        </span>
        <span className="row">
          {selected && <Pill tone="ok">{M.selected}</Pill>}
          <Pill tone={c.state === 'done' ? 'ok' : c.state === 'failed' ? 'bad' : undefined}>
            {M.candidateState[c.state] ?? c.state}
          </Pill>
        </span>
      </div>
      {c.state === 'training' && p && (
        <div className="stack">
          <p className="small muted">
            {stopping ? M.candidateStopping : (M.candidateStage[p.stage] ?? p.stage)}
            {p.epochs ? ` · ${M.candidateProgress(p.epoch ?? 0, p.epochs)}` : ''}
          </p>
          {p.epochs ? (
            <ProgressBar
              value={(p.epoch ?? 0) / p.epochs}
              label={M.candidateProgress(p.epoch ?? 0, p.epochs)}
            />
          ) : null}
        </div>
      )}
      {c.validation && (
        <p className="small">
          {M.candidateValidation(
            c.validation.missed,
            c.validation.falseRejects,
            c.validation.review,
            c.validation.wrong,
          )}
        </p>
      )}
      {c.error && (
        <p className="small">
          {M.candidateFailedReason}: {c.error}
        </p>
      )}
    </li>
  );
}
