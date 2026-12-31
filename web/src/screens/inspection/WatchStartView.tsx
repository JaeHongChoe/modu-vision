import { refusalCode } from '../../api/useOnePress';
import { recordWarning } from '../../api/errors';
import { RejectSafetyNotice } from '../operation/RejectSafetyNotice';
import { FolderSelect } from '../../components/FolderSelect';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { NoInspectionModel } from '../operation/BeforeDesignation';
import {
  useCanAdminister,
  ApiError,
  isOpenRun,
  useInspectionFolders,
  useInspections,
  useStartWatch,
  type ArrivalMode,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { PageHead } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { formatRunName } from '../../domain/format';
import { inspection as I } from '../../messages';
import { arrivalRule } from '../../messages.folders';
import { line as L } from '../../messages.line';
import { operation as O } from '../../messages.operation';
import { usePageTitle } from '../../usePageTitle';
import {
  InputFolderAnswer,
  InputFolderPath,
  inputOptions,
  revealed,
  useInputFolder,
} from './InputFolder';
import { useFolderChoice } from './useFolderChoice';
import { StartingRegion } from './InspectionRegionNotice';
import { FilesChangedNotice, operatingStopped } from '../operation/FilesChangedNotice';
import { GateStatus, ModelGateLine, useModelGate } from './ModelGateNote';
import { ModelInputHold } from '../result/ModelInputHold';
import { gateForbids } from '../../domain/nextStep';
import { CopyFolderHold } from './CopyFolderHold';
import { outputFolderLabel } from './folderNames';
import { watchSettings } from './watchSettings';

const DEFAULT_PATTERN = '*.tmp*';
const MODES: ArrivalMode[] = ['settled', 'rename', 'marker'];

const inRange = (v: string, lo: number, hi: number, integer: boolean) => {
  const n = Number(v);
  return (
    v.trim() !== '' && Number.isFinite(n) && n >= lo && n <= hi && (!integer || Number.isInteger(n))
  );
};

/** 실시간 검사 시작: 폴더, 들어오는 방식(쉬운 말), 대기·재시도, 결과 분류. 한 번에 시작 단추 하나. */
export function WatchStartView({ project }: { project: Project }) {
  const admin = useCanAdminister();
  const navigate = useNavigate();
  usePageTitle(L.watch.title, project.name);
  const folders = useInspectionFolders(project.id);
  const runs = useInspections(project.id);
  const model = useModelGate(project);
  const start = useStartWatch(project.id, model.choice);
  const [advanced, setAdvanced] = useState(false);
  const [mode, setMode] = useState<ArrivalMode>('settled');
  const [quiet, setQuiet] = useState('5');
  const [attempts, setAttempts] = useState('3');
  const [pattern, setPattern] = useState(DEFAULT_PATTERN);
  const back = () => navigate(`/p/${project.id}/operate/inspect`);
  // 실시간 검사는 운영 모델로만 시작한다 (서버도 같은 이유로 거절한다).
  const designated = Boolean(project.activeModelId);
  const sorting = project.classificationMode === 'sorting';
  const { hasModel, gate, criterion } = model;
  const gatePending = model.pending || model.failed;
  const forbidden = gateForbids(gate);
  const inputs = folders.data?.input ?? [];
  const outputs = folders.data?.output ?? [];
  const {
    chosen,
    mark,
    select: setFolder,
    missing: missingInput,
  } = useFolderChoice(inputs, false, folders.data?.inputMarks);
  const {
    chosen: sorted,
    mark: copyMark,
    select: setCopyTo,
    missing: missingOutput,
  } = useFolderChoice(outputs, false, folders.data?.outputMarks);
  const [countError, setCountError] = useState('');
  const changed = () => {
    setFolder('');
    // 새 목록에서 복사 폴더가 바뀌었으면 missingOutput으로 막는다. 복사하지 않음은 사람이 고른다.
    void folders.refetch();
  };
  const countChanged = (message: string) => {
    setCountError(message);
    changed();
  };
  const source = useInputFolder(project.id, folders.data, chosen, true, countChanged);
  const watching =
    !runs.isError && runs.data?.find((r) => r.watch?.folder === chosen && isOpenRun(r));
  const validNumbers = inRange(quiet, 0.1, 3600, false) && inRange(attempts, 1, 100, true);
  const validPattern = mode !== 'rename' || pattern.trim() !== '';
  /** 고른 값과 폴더로 시작할 수 있다. 아니면 시작 막대에는 그 까닭만 둔다 */
  const watchBlock = runs.isError
    ? I.runsFailed
    : !runs.isSuccess
      ? L.watch.checking
      : watching
        ? L.watch.inUse
        : null;
  const usable = !watchBlock && validNumbers && validPattern && !missingOutput && !source.refused;
  const error = start.error instanceof ApiError ? start.error : null;

  const begin = () =>
    start.mutate(
      {
        folder: chosen,
        folderMark: mark ?? null,
        copyToMark: copyMark ?? null,
        publication: mode,
        quietSeconds: Number(quiet),
        maxAttempts: Number(attempts),
        temporaryPattern: mode === 'rename' ? pattern.trim() : DEFAULT_PATTERN,
        copyTo: sorted || null,
      },
      {
        onError: (error) => {
          if (refusalCode(error) === 'folder_changed') changed();
        },
        onSuccess: (run) => navigate(`/p/${project.id}/operate/inspect/${run.id}`),
      },
    );

  return (
    <section className="screen inspection">
      <PageHead
        back={{ onClick: back, label: L.watch.back }}
        above={L.watch.eyebrow(project.name)}
        title={L.watch.title}
        lead={hasModel && !model.blocked && (sorting ? O.sorting.live : L.watch.lead)}
      >
        {hasModel && designated && model.name && !model.choice.trial && (
          <div className="small">
            <strong>{I.currentInspectionModel(model.name, false)}</strong>
            <p>{L.watch.transition}</p>
          </div>
        )}
        {hasModel && <StartingRegion project={project} />}
        {project.activeModelId &&
          !sorting &&
          (project.task === 'goodbad' || project.task === 'kinds') && (
            <RejectSafetyNotice projectId={project.id} modelId={project.activeModelId} compact />
          )}
        {hasModel && <FilesChangedNotice project={project} />}
        {hasModel && !gatePending && !operatingStopped(project) && (
          <ModelGateLine gate={gate} criterion={criterion} sorting={sorting} />
        )}
      </PageHead>

      {model.blocked ? (
        <ModelInputHold project={project} />
      ) : !hasModel ? (
        <NoInspectionModel project={project} />
      ) : (
        <div className="apply-steps">
          {!designated && (
            <div role="status">
              <WarningBox tone="warn" title={O.watchBlocked.title} body={O.watchBlocked.body}>
                <Button size="sm" onClick={() => navigate(`/p/${project.id}/result`)}>
                  {L.watch.toResult}
                </Button>
              </WarningBox>
            </div>
          )}
          {runs.isError && (
            <ErrorBlock
              message={recordWarning(runs.error) ?? I.runsFailed}
              onRetry={() => void runs.refetch()}
            />
          )}
          {watching && (
            <div role="status">
              <WarningBox
                tone="info"
                title={L.watch.active(formatRunName(watching.createdAt, watching.id))}
                body={L.watch.activeBody}
              >
                <Button
                  size="sm"
                  onClick={() => navigate(`/p/${project.id}/operate/inspect/${watching.id}`)}
                >
                  {L.watch.open}
                </Button>
              </WarningBox>
            </div>
          )}

          <fieldset
            className="apply-steps inspection-source"
            disabled={start.isPending}
            aria-busy={start.isPending}
            onChange={() => {
              if (start.isError) start.reset();
            }}
          >
            <Card pad className="stack">
              <h2>{L.watch.stepFolder}</h2>
              {countError && <p role="alert">{countError}</p>}
              {folders.isLoading && <LoadingBlock />}
              {folders.isError && (
                <ErrorBlock
                  message={recordWarning(folders.error) ?? I.loadFailed}
                  onRetry={() => void folders.refetch()}
                />
              )}
              {folders.data && inputs.length === 0 && (
                <p className="muted">
                  {admin ? L.watch.folderNoneAdmin : L.watch.folderNone}{' '}
                  {admin && (
                    <Link className="link" to="/admin/folders">
                      {I.folderRegister}
                    </Link>
                  )}
                </p>
              )}
              {folders.isSuccess && missingInput && (
                <p role="alert" className="form-error">
                  {I.folderRemoved(missingInput)}
                </p>
              )}
              {inputs.length > 0 && (
                <div className="field">
                  <label htmlFor="watch-folder">{L.watch.folderLabel}</label>
                  <FolderSelect
                    id="watch-folder"
                    className="select"
                    value={chosen}
                    onChange={(e) => {
                      setCountError('');
                      start.reset();
                      setFolder(e.target.value);
                    }}
                  >
                    {!chosen && (
                      <option disabled value="">
                        {I.folderAgain}
                      </option>
                    )}
                    {inputOptions(folders.data).map((c) => (
                      <option key={c.name} value={c.name}>
                        {c.label}
                      </option>
                    ))}
                  </FolderSelect>
                  <InputFolderPath folder={source} />
                  <span className="hint">{L.watch.folderNote}</span>
                </div>
              )}
            </Card>

            <Fold
              summary={L.watch.advanced}
              open={advanced || !validNumbers || !validPattern || Boolean(missingOutput)}
              onToggle={setAdvanced}
            >
              <div className="stack">
                <h2 className="h3">{L.watch.stepArrival}</h2>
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
                          {m === 'settled' && !sorting && (
                            <span className="small muted">{arrivalRule.settledNoPass}</span>
                          )}
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>
                <h2 className="h3">{L.watch.stepOptions}</h2>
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
                        aria-invalid={!validPattern}
                        onChange={(e) => setPattern(e.target.value)}
                      />
                      <span className="hint">{L.watch.patternHint}</span>
                    </div>
                  )}
                </div>
                <h2 className="h3">{L.watch.stepSort}</h2>
                {folders.data && outputs.length === 0 ? (
                  <p className="muted">
                    {admin ? L.watch.sortNoOutputAdmin : L.watch.sortNoOutput}{' '}
                    {admin && (
                      <Link className="link" to="/admin/folders">
                        {I.folderRegister}
                      </Link>
                    )}
                  </p>
                ) : (
                  <div className="field">
                    <label htmlFor="watch-sort">{L.watch.sortLabel}</label>
                    <FolderSelect
                      displayName={sorted ? outputFolderLabel(folders.data, sorted) : ''}
                      id="watch-sort"
                      className="select"
                      value={missingOutput ? '' : sorted}
                      onChange={(e) => setCopyTo(e.target.value)}
                    >
                      {missingOutput && (
                        <option disabled value="">
                          {I.outputAgain}
                        </option>
                      )}
                      {!missingOutput && <option value="">{L.watch.sortNone}</option>}
                      {outputs.map((o) => (
                        <option key={o} value={o}>
                          {outputFolderLabel(folders.data, o)}
                        </option>
                      ))}
                    </FolderSelect>
                    <span className="hint">
                      {sorting ? L.watch.categoryFolders : L.watch.sortHint}
                    </span>
                    {sorted && <CopyFolderHold projectId={project.id} folder={sorted} />}
                  </div>
                )}
              </div>
            </Fold>
          </fieldset>
          {start.isError && error?.code !== 'outcome_unknown' && (
            <div ref={revealed} role="alert">
              <WarningBox
                tone="warn"
                title={L.watch.startFailed}
                body={
                  error?.code === 'not_found'
                    ? I.folderNotFound
                    : (error?.message ?? L.watch.startFailed)
                }
              >
                {error?.code === 'inspection_policy_changed' && model.name && (
                  <p>{I.currentInspectionModel(model.name, model.choice.trial)}</p>
                )}
                {error?.code === 'not_found' && (
                  <Button
                    size="sm"
                    onClick={() => void folders.refetch().then(() => start.reset())}
                  >
                    {I.reloadFolders}
                  </Button>
                )}
              </WarningBox>
            </div>
          )}

          <div className="footbar sticky start-bar">
            <div>
              {start.checking && <p role="status">{start.checking}</p>}
              {error?.code === 'outcome_unknown' && (
                <p role="alert" className="small warn-text">
                  {error.message}
                  {refusalCode(error) === 'inspection_policy_changed' && model.name && (
                    <> {I.currentInspectionModel(model.name, model.choice.trial)}</>
                  )}
                  {refusalCode(error) === 'not_found' && (
                    <Button
                      size="sm"
                      onClick={() => void folders.refetch().then(() => start.reset())}
                    >
                      {I.reloadFolders}
                    </Button>
                  )}
                </p>
              )}
              {watchBlock ? (
                <p className="small" role="status">
                  {watchBlock}
                </p>
              ) : (
                <InputFolderAnswer folder={source} marker={mode === 'marker'} />
              )}
              {!validNumbers && (
                <p role="alert" className="form-error small">
                  {L.watch.invalidNumber}
                </p>
              )}
              {!validPattern && (
                <p role="alert" className="form-error small">
                  {L.watch.invalidPattern}
                </p>
              )}
              {folders.isSuccess && missingOutput && (
                <div className="row small" role="alert">
                  <span className="form-error">{I.outputRemoved(missingOutput)}</span>
                  <Button size="sm" onClick={() => setCopyTo('')}>
                    {I.outputReset}
                  </Button>
                </div>
              )}
              {usable && (
                <p className="small">
                  {watchSettings({
                    mode,
                    seconds: Number(quiet),
                    pattern: pattern.trim(),
                    copyTo: sorted && outputFolderLabel(folders.data, sorted),
                  })}
                </p>
              )}
              {(gatePending || forbidden || usable) && (
                <GateStatus
                  state={model}
                  otherwise={sorting ? O.sorting.liveReview : L.watch.failClosed}
                />
              )}
            </div>
            <Button
              variant="primary"
              size="big"
              disabled={
                !designated ||
                !validNumbers ||
                !validPattern ||
                !runs.isSuccess ||
                Boolean(watching) ||
                folders.isError ||
                Boolean(missingOutput) ||
                refusalCode(error) === 'not_found' ||
                chosen === '' ||
                source.hold ||
                start.isPending ||
                forbidden ||
                gatePending
              }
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
