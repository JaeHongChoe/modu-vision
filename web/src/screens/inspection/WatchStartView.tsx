import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  isActiveRun,
  useInspectionFolders,
  useInspections,
  useStartWatch,
  type ArrivalMode,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { formatRunName } from '../../domain/format';
import { inspection as I } from '../../messages';
import { line as L } from '../../messages.line';
import { usePageTitle } from '../../usePageTitle';

const MODES: ArrivalMode[] = ['settled', 'rename', 'marker'];

const inRange = (v: string, lo: number, hi: number, integer: boolean) => {
  const n = Number(v);
  return (
    v.trim() !== '' && Number.isFinite(n) && n >= lo && n <= hi && (!integer || Number.isInteger(n))
  );
};

/** 실시간 검사 시작: 폴더, 들어오는 방식(쉬운 말), 대기·재시도, 결과 분류. 한 번에 시작 단추 하나. */
export function WatchStartView({ project }: { project: Project }) {
  const navigate = useNavigate();
  usePageTitle(L.watch.title, project.name);
  const folders = useInspectionFolders(project.id);
  const runs = useInspections(project.id);
  const start = useStartWatch(project.id);
  const [folder, setFolder] = useState('');
  const [mode, setMode] = useState<ArrivalMode>('settled');
  const [quiet, setQuiet] = useState('5');
  const [attempts, setAttempts] = useState('3');
  const [pattern, setPattern] = useState('*.tmp*');
  const [copyTo, setCopyTo] = useState('');
  const back = () => navigate(`/p/${project.id}/result/inspect`);
  const hasModel = project.status === 'trained';
  const inputs = folders.data?.input ?? [];
  const outputs = folders.data?.output ?? [];
  const chosen = folder && inputs.includes(folder) ? folder : (inputs[0] ?? '');
  const sorted = copyTo && outputs.includes(copyTo) ? copyTo : '';
  const watching = (runs.data ?? []).find((r) => r.watch && isActiveRun(r.state));
  const valid =
    inRange(quiet, 0.1, 3600, false) && inRange(attempts, 1, 100, true) && pattern.trim() !== '';
  const error = start.error instanceof ApiError ? start.error : null;

  const begin = () =>
    start.mutate(
      {
        folder: chosen,
        publication: mode,
        quietSeconds: Number(quiet),
        maxAttempts: Number(attempts),
        temporaryPattern: pattern.trim(),
        copyTo: sorted || null,
      },
      { onSuccess: (run) => navigate(`/p/${project.id}/result/inspect/${run.id}`) },
    );

  return (
    <section className="screen inspection">
      <div>
        <LinkButton onClick={back}>{L.watch.back}</LinkButton>
        <p className="eyebrow field-control">{L.watch.eyebrow(project.name)}</p>
        <PageHeading>{L.watch.title}</PageHeading>
        <p className="lead">{L.watch.lead}</p>
      </div>

      {!hasModel ? (
        <div role="status">
          <WarningBox tone="warn" title={I.noModelTitle} body={I.noModelBody}>
            <Button size="sm" onClick={() => navigate(`/p/${project.id}/train`)}>
              {I.toTrain}
            </Button>
          </WarningBox>
        </div>
      ) : (
        <div className="apply-steps">
          {watching && (
            <div role="status">
              <WarningBox
                tone="info"
                title={L.watch.active(formatRunName(watching.createdAt, watching.id))}
                body={L.watch.activeBody}
              >
                <Button
                  size="sm"
                  onClick={() => navigate(`/p/${project.id}/result/inspect/${watching.id}`)}
                >
                  {L.watch.open}
                </Button>
              </WarningBox>
            </div>
          )}

          <Card pad className="stack">
            <h2>
              <span className="step-no">1</span> {L.watch.stepFolder}
            </h2>
            {folders.isLoading && <LoadingBlock />}
            {folders.isError && (
              <ErrorBlock message={I.loadFailed} onRetry={() => void folders.refetch()} />
            )}
            {folders.data && inputs.length === 0 && <p className="muted">{L.watch.folderNone}</p>}
            {inputs.length > 0 && (
              <div className="field">
                <label htmlFor="watch-folder">{L.watch.folderLabel}</label>
                <select
                  id="watch-folder"
                  className="select"
                  value={chosen}
                  onChange={(e) => setFolder(e.target.value)}
                >
                  {inputs.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
                <span className="hint">{L.watch.folderNote}</span>
              </div>
            )}
          </Card>

          <Card pad className="stack">
            <h2>
              <span className="step-no">2</span> {L.watch.stepArrival}
            </h2>
            <fieldset className="budget-choice">
              <legend className="sr">{L.watch.arrivalLabel}</legend>
              <div className="budget-rows">
                {MODES.map((m) => (
                  <label key={m} className={`budget-row${mode === m ? ' on' : ''}`}>
                    <input
                      type="radio"
                      name="arrival"
                      value={m}
                      checked={mode === m}
                      onChange={() => setMode(m)}
                    />
                    <span>
                      <b>{L.watch.arrival[m].label}</b>
                      <span className="small">{L.watch.arrival[m].body}</span>
                      <span className="small muted">{L.watch.arrival[m].caution}</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
          </Card>

          <Card pad className="stack">
            <h2>
              <span className="step-no">3</span> {L.watch.stepOptions}
            </h2>
            <div className="grid-fields">
              <div className="field">
                <label htmlFor="watch-quiet">{L.watch.quiet}</label>
                <input
                  id="watch-quiet"
                  className="input"
                  inputMode="decimal"
                  value={quiet}
                  aria-invalid={!inRange(quiet, 0.1, 3600, false)}
                  onChange={(e) => setQuiet(e.target.value)}
                />
                <span className="hint">{L.watch.quietHint} (0.1 ~ 3600)</span>
              </div>
              <div className="field">
                <label htmlFor="watch-attempts">{L.watch.attempts}</label>
                <input
                  id="watch-attempts"
                  className="input"
                  inputMode="numeric"
                  value={attempts}
                  aria-invalid={!inRange(attempts, 1, 100, true)}
                  onChange={(e) => setAttempts(e.target.value)}
                />
                <span className="hint">{L.watch.attemptsHint} (1 ~ 100)</span>
              </div>
              {mode === 'rename' && (
                <div className="field">
                  <label htmlFor="watch-pattern">{L.watch.pattern}</label>
                  <input
                    id="watch-pattern"
                    className="input mono"
                    value={pattern}
                    aria-invalid={pattern.trim() === ''}
                    onChange={(e) => setPattern(e.target.value)}
                  />
                  <span className="hint">{L.watch.patternHint}</span>
                </div>
              )}
            </div>
            {!valid && <p role="alert">{L.watch.invalidNumber}</p>}
          </Card>

          <Card pad className="stack">
            <h2>
              <span className="step-no">4</span> {L.watch.stepSort}
            </h2>
            {folders.data && outputs.length === 0 ? (
              <p className="muted">{L.watch.sortNoOutput}</p>
            ) : (
              <div className="field">
                <label htmlFor="watch-sort">{L.watch.sortLabel}</label>
                <select
                  id="watch-sort"
                  className="select"
                  value={sorted}
                  onChange={(e) => setCopyTo(e.target.value)}
                >
                  <option value="">{L.watch.sortNone}</option>
                  {outputs.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
                <span className="hint">{L.watch.sortHint}</span>
              </div>
            )}
          </Card>

          {start.isError && (
            <div role="alert">
              <WarningBox
                tone="warn"
                title={L.watch.startFailed}
                body={
                  error?.code === 'not_found'
                    ? I.folderNotFound
                    : (error?.message ?? L.watch.startFailed)
                }
              />
            </div>
          )}

          <div className="footbar">
            <span className="why">{L.watch.failClosed}</span>
            <Button
              variant="primary"
              size="big"
              disabled={!valid || chosen === '' || start.isPending}
              aria-busy={start.isPending}
              onClick={begin}
            >
              {start.isPending ? L.watch.starting : L.watch.start}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
