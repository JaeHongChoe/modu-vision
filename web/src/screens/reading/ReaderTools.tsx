import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { modelNumber } from '../../domain/modelNames';
import {
  ApiError,
  isTuneActive,
  useCancelTune,
  useCompareReaders,
  useReader,
  useReaderCatalogue,
  useReaders,
  useStartTune,
  useTune,
  type Project,
  type ReaderRecord,
} from '../../api';
import { DesignateDialog } from '../operation/DesignateDialog';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { RetryNotice, LoadingBlock } from '../../components/StateMessage';
import { common } from '../../messages';
import { reading as M } from '../../messages.reading';
import { percent, readerResultPath } from '../../domain/reading';

const R = M.train.readers;
const TU = M.train.tune;
const CM = M.train.compare;

/** 리더 목록(운영 리더 지정), 추가 학습, 리더 비교. 리더가 없으면 아무것도 보이지 않는다. */
export function ReaderTools({ project }: { project: Project }) {
  const readers = useReaders(project.id);
  const items = readers.data?.items ?? [];
  if (readers.isPending) return <LoadingBlock text={R.loading} />;
  if (readers.isError)
    return <RetryNotice message={R.failed} onRetry={() => void readers.refetch()} />;
  if (items.length === 0) return <p className="muted">{R.none}</p>;
  return (
    <>
      <ReaderList project={project} />
      <Tune project={project} />
      <Compare project={project} />
    </>
  );
}

function ReaderRow({
  projectId,
  id,
  active,
  onUse,
  busy,
}: {
  projectId: string;
  id: string;
  active: boolean;
  onUse?: () => void;
  busy: boolean;
}) {
  const detail = useReader(projectId, id);
  const reader = detail.isSuccess ? detail.data : undefined;
  const navigate = useNavigate();
  return (
    <li className="row between">
      <span>
        <b className="mono">{R.id(modelNumber(id))}</b>{' '}
        {active && <span className="pill ok">{R.active}</span>}
        <span className="small muted">
          {' '}
          ·{' '}
          {detail.isError ? R.unknown : !reader ? R.checking : reader.automatic ? R.auto : R.fixed}
          {reader?.parent ? ` · ${R.tuned(modelNumber(reader.parent))}` : ''}
        </span>
      </span>
      <div className="row">
        {detail.isError && (
          <Button size="sm" onClick={() => void detail.refetch()}>
            {common.retry}
          </Button>
        )}
        <Button size="sm" onClick={() => navigate(readerResultPath(projectId, id))}>
          {R.results}
        </Button>
        <Button size="sm" disabled={active || busy || !onUse} onClick={onUse}>
          {busy ? R.using : R.use}
        </Button>
      </div>
    </li>
  );
}

function ReaderList({ project }: { project: Project }) {
  const readers = useReaders(project.id);
  const [candidate, setCandidate] = useState<string | null>(null);
  return (
    <Card pad className="stack" aria-labelledby="readers-title">
      <h2 id="readers-title" className="h3">
        {R.title}
      </h2>
      <p className="small muted">{R.lead}</p>
      {project.access && !project.access.canDesignate && (
        <p>운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.</p>
      )}
      <ul className="stack">
        {(readers.data?.items ?? []).map((m) => (
          <ReaderRow
            key={m.id}
            projectId={project.id}
            id={m.id}
            active={readers.data?.activeModelId === m.id}
            busy={candidate === m.id}
            onUse={
              !project.access || project.access.canDesignate ? () => setCandidate(m.id) : undefined
            }
          />
        ))}
      </ul>
      <DesignateDialog
        projectId={project.id}
        modelId={candidate}
        onClose={() => setCandidate(null)}
      />
    </Card>
  );
}

function Tune({ project }: { project: Project }) {
  const readers = useReaders(project.id);
  const items = useMemo(() => readers.data?.items ?? [], [readers.data?.items]);
  const [parent, setParent] = useState('');
  const [epochs, setEpochs] = useState('10');
  const [jobId, setJobId] = useState<string | null>(null);
  useEffect(() => {
    if (!parent && items[0]) setParent(readers.data?.activeModelId ?? items[0].id);
  }, [items, parent, readers.data?.activeModelId]);
  const start = useStartTune(project.id, parent);
  const catalogue = useReaderCatalogue(project.id);
  const reader = useReader(project.id, parent || null);
  const cancel = useCancelTune(project.id);
  const job = useTune(project.id, jobId);
  const n = Number(epochs);
  const valid = Number.isInteger(n) && n >= 1 && n <= 30;
  const running = job.data ? isTuneActive(job.data.state) : false;
  useEffect(() => {
    if (job.data?.state === 'done') void readers.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.data?.state]);
  const error = start.error instanceof ApiError ? start.error : null;
  const failed = catalogue.isError || reader.isError;
  const source = reader.data;
  const unsupported =
    source && (source.automatic || source.recognizer === 'server' || source.parent);
  const available = catalogue.data?.models.some((model) => model.trainable);
  const problem = reader.isError
    ? R.unknown
    : reader.isPending
      ? R.checking
      : catalogue.isError
        ? M.train.engineUnknown
        : catalogue.isPending
          ? M.train.engineChecking
          : unsupported
            ? TU.unsupported
            : available
              ? ''
              : TU.missing;
  return (
    <Card pad className="stack" role="region" aria-labelledby="tune-title">
      <h2 id="tune-title" className="h3">
        {TU.title}
      </h2>
      <p className="small">{TU.lead}</p>
      {problem && <p role="status">{problem}</p>}
      {failed && (
        <div>
          <Button
            size="sm"
            onClick={() => {
              if (catalogue.isError) void catalogue.refetch();
              if (reader.isError) void reader.refetch();
            }}
          >
            {common.retry}
          </Button>
        </div>
      )}
      <div className="grid-fields">
        <div className="field">
          <label htmlFor="tune-parent">{TU.parent}</label>
          <select
            id="tune-parent"
            className="select"
            value={parent}
            onChange={(e) => setParent(e.target.value)}
          >
            {items.map((m) => (
              <option key={m.id} value={m.id}>
                {R.id(modelNumber(m.id))}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="tune-epochs">{TU.epochs}</label>
          <input
            id="tune-epochs"
            className="input"
            inputMode="numeric"
            value={epochs}
            aria-invalid={!valid}
            onChange={(e) => setEpochs(e.target.value)}
          />
          <span className="hint">1 ~ 30</span>
        </div>
      </div>
      <div className="row">
        <Button
          size="sm"
          disabled={!valid || !parent || Boolean(problem) || start.isPending || running}
          onClick={() => start.mutate(n, { onSuccess: (j) => setJobId(j.id) })}
        >
          {start.isPending ? TU.starting : TU.start}
        </Button>
        {running && jobId && (
          <Button
            size="sm"
            variant="danger"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate(jobId)}
          >
            {TU.cancel}
          </Button>
        )}
      </div>
      {job.isError && <RetryNotice message={TU.readFailed} onRetry={() => void job.refetch()} />}
      {job.data && !job.isError && (
        <div role="status" className="stack">
          <p>{TU.states[job.data.state]}</p>
          {running && <ProgressBar label={TU.states[job.data.state]} />}
          {job.data.error && <FormError>{job.data.error}</FormError>}
        </div>
      )}
      {start.isError && (
        <FormError>
          {error?.code === 'ocr_engine_unavailable'
            ? TU.missing
            : (error?.message ?? TU.states.failed)}
        </FormError>
      )}
      <p className="small muted">{TU.split}</p>
      <p className="small muted">{TU.needTranscripts}</p>
    </Card>
  );
}

function Compare({ project }: { project: Project }) {
  const readers = useReaders(project.id);
  const items = readers.data?.items ?? [];
  const [picked, setPicked] = useState<string[]>([]);
  const compare = useCompareReaders(project.id);
  if (items.length < 2) return null;
  const error = compare.error instanceof ApiError ? compare.error : null;
  return (
    <Card pad className="stack" aria-labelledby="compare-title">
      <h2 id="compare-title" className="h3">
        {CM.title}
      </h2>
      <p className="small muted">{CM.lead}</p>
      <fieldset className="budget-choice">
        <legend className="small">{CM.pick}</legend>
        {items.map((m) => (
          <label key={m.id} className="check">
            <input
              type="checkbox"
              checked={picked.includes(m.id)}
              onChange={(e) =>
                setPicked((p) => (e.target.checked ? [...p, m.id] : p.filter((x) => x !== m.id)))
              }
            />
            {R.id(modelNumber(m.id))}
          </label>
        ))}
      </fieldset>
      <div>
        <Button
          size="sm"
          disabled={picked.length < 2 || compare.isPending}
          onClick={() => compare.mutate(picked)}
        >
          {CM.run}
        </Button>
      </div>
      {compare.isError && <FormError>{error?.message}</FormError>}
      {compare.data && (
        <div className="stack">
          <table className="data-table">
            <caption className="sr">{CM.title}</caption>
            <thead>
              <tr>
                <th scope="col">리더</th>
                <th scope="col">{CM.crops}</th>
                <th scope="col">{CM.exact}</th>
                <th scope="col">{CM.charAcc}</th>
              </tr>
            </thead>
            <tbody>
              {compare.data.models.map((m) => (
                <tr key={m.modelId}>
                  <th scope="row" className="mono">
                    {R.id(modelNumber(m.modelId))}
                  </th>
                  <td className="num">{m.crops}</td>
                  <td className="num">{percent(m.wholeStringAccuracy)}</td>
                  <td className="num">{percent(m.characterAccuracy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">
            {CM.note} {CM.split} {compare.data.splitDigest.slice(0, 8)}
          </p>
        </div>
      )}
    </Card>
  );
}

export type { ReaderRecord };
