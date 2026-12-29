import { sbStart } from '../../messages.sbStart';
import { watchHistory } from '../../messages.inspect';
import { recordWarning } from '../../api/errors';
import { NoInspectionModel } from '../operation/BeforeDesignation';
import { ModelInputHold } from '../result/ModelInputHold';
import { RejectSafetyNotice } from '../operation/RejectSafetyNotice';
import { FolderSelect } from '../../components/FolderSelect';
import { permission } from '../../messages.access';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ApiError,
  useCanAdminister,
  useInspectionFolders,
  useInspections,
  useUnreadableInspections,
  useStartInspection,
  type InspectionArchiveFilter,
  type InspectionRun,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatRunName, formatShortId } from '../../domain/format';
import { runSource, runStateText, unprocessedCount } from '../../domain/inspection';
import { inspectionSource } from '../../domain/inspectionSource';
import { inspectionTask, TASKS } from '../../domain/tasks';
import { lifecycle } from '../../messages.lifecycle';
import { inspection as M } from '../../messages';
import { operation as O } from '../../messages.operation';
import { line as L } from '../../messages.line';
import { RunStatus } from './RunStatus';
import { runStart as RS } from '../../messages.review';
import { ModelNote } from '../result/ModelNote';
import { operatingStopped } from '../operation/FilesChangedNotice';
import {
  InputFolderAnswer,
  InputFolderPath,
  inputOptions,
  revealed,
  useInputFolder,
} from './InputFolder';
import { useFolderChoice } from './useFolderChoice';
import { StartingRegion } from './InspectionRegionNotice';
import { GateStatus, ModelGateLine, useModelGate } from './ModelGateNote';
import { gateForbids } from '../../domain/nextStep';

type SourceKind = 'folder' | 'upload';

const ARCHIVE_FILTERS: InspectionArchiveFilter[] = ['available', 'active', 'archived', 'deleted'];

/** 현장 적용 — 검사 시작: 모델, 사진을 가져올 곳, 시작. 아래에 지난 검사 기록. */
export function StartView({ project, onBack }: { project: Project; onBack: () => void }) {
  const navigate = useNavigate();
  const folders = useInspectionFolders(project.id);
  const runs = useInspections(project.id);
  const [filter, setFilter] = useState<InspectionArchiveFilter>('available');
  const listing = useInspections(project.id, filter);
  const unreadable = useUnreadableInspections(project.id, filter);
  const model = useModelGate(project);
  const start = useStartInspection(project.id, model.choice);
  // 기본은 내 컴퓨터의 사진이다. 서버 폴더는 사용자가 직접 고른다 (모르는 사이 서버의 다른 사진을 검사하지 않게).
  const [picked, setKind] = useState<SourceKind | null>(null);
  const [selection, setSelection] = useState<ReturnType<typeof inspectionSource> | null>(null);
  const [reading, setReading] = useState(false);
  const [readFailed, setReadFailed] = useState(false);
  const files = selection?.images ?? [];
  const locked = reading || start.isPending;
  const overLimit = selection?.tooLarge || selection?.tooMany;
  const startError = start.error instanceof ApiError ? start.error : null;
  const task = inspectionTask(project);
  const sorting = task === 'kinds';
  const { hasModel, gate, criterion } = model;
  const gatePending = model.pending || model.failed;
  const forbidden = gateForbids(gate);
  const choices = folders.data?.input ?? [];
  const kind: SourceKind = picked ?? 'upload';
  const admin = useCanAdminister();
  const {
    chosen,
    mark,
    select: setFolder,
    missing: removed,
  } = useFolderChoice(choices, false, folders.data?.inputMarks);
  const [countError, setCountError] = useState('');
  const changed = () => {
    setFolder('');
    void folders.refetch();
  };
  const countChanged = (message: string) => {
    setCountError(message);
    changed();
  };
  const source = useInputFolder(
    project.id,
    folders.data,
    kind === 'folder' ? chosen : '',
    false,
    countChanged,
  );
  const listingStorage = recordWarning(listing.error);
  // 모델이 없으면 시작 단계도 없으므로 조회 실패는 기록 아래에 표시한다.
  const storage = hasModel ? (recordWarning(runs.error) ?? listingStorage) : null;
  const retryStorage = () => {
    if (recordWarning(runs.error)) void runs.refetch();
    if (filter !== 'available' && listingStorage) void listing.refetch();
  };
  const initialReadFailed = hasModel && filter === 'available' && listing.isError && !storage;
  const active =
    !runs.isError &&
    (runs.data ?? []).find(
      (r) => r.state === 'accepted' || r.state === 'running' || r.state === 'stopping',
    );
  const canStart =
    hasModel &&
    !forbidden &&
    !gatePending &&
    !storage &&
    !locked &&
    (kind === 'folder'
      ? chosen !== '' && !source.hold && !folders.isError && startError?.code !== 'not_found'
      : files.length > 0 && !overLimit);

  const begin = () => {
    if (!canStart) return;
    start.mutate(
      kind === 'folder' ? { kind, folder: chosen, folderMark: mark } : { kind: 'upload', files },
      {
        onError: (error) => {
          if (error instanceof ApiError && error.code === 'folder_changed') changed();
        },
        onSuccess: (run) => navigate(`/p/${project.id}/operate/inspect/${run.id}`),
      },
    );
  };

  const clear = () => {
    start.reset();
    setSelection(null);
    setReadFailed(false);
  };
  const readStart = () => {
    clear();
    setReading(true);
  };
  const readFiles = (picked: File[]) => {
    setReading(false);
    setSelection(inspectionSource(picked));
  };
  const readError = () => {
    setReading(false);
    setReadFailed(true);
  };
  const pickUpload = (directory: boolean) => {
    if (locked) return;
    // 고르기 창을 취소하면 기존 선택을 유지한다. 새 파일을 골랐다면 사진이 없어도 이전 선택을 지운다.
    void pickFiles({
      directory,
      onEmpty: () => {
        clear();
        readFiles([]);
      },
    }).then((picked) => {
      if (picked.length) {
        clear();
        readFiles(picked);
      }
    });
  };

  return (
    <section className="screen inspection">
      <div>
        <LinkButton onClick={onBack}>{M.back}</LinkButton>
        <p className="eyebrow field-control">{M.eyebrow(project.name)}</p>
        <PageHeading>{M.title}</PageHeading>
        {hasModel && !model.blocked && <p className="lead">{sorting ? O.sorting.scope : M.lead}</p>}
      </div>

      {/* 시작을 막는 저장소 오류와 진행 중인 검사는 시작 막대에 가리지 않도록 카드 위에 둔다 */}
      {!model.blocked && storage && <ErrorBlock message={storage} onRetry={retryStorage} />}
      {initialReadFailed && (
        <ErrorBlock message={M.runsFailed} onRetry={() => void listing.refetch()} />
      )}
      {!model.blocked && hasModel && active && (
        <div className="warn info running-inspection">
          <b>
            <span title={runSource(active) ?? undefined}>{runSource(active)}</span>
            {RS.runIdTitle(formatShortId(active.id))}
          </b>
          <p>
            {runStateText(active)} ·{' '}
            {active.watch
              ? watchHistory.processed(active.processed)
              : M.runProgress(active.processed, active.total)}
          </p>
          <div className="acts">
            <Button
              size="sm"
              onClick={() => navigate(`/p/${project.id}/operate/inspect/${active.id}`)}
            >
              {M.runOpen}
            </Button>
          </div>
        </div>
      )}
      {model.blocked ? (
        <ModelInputHold project={project} />
      ) : !hasModel ? (
        <NoInspectionModel project={project} />
      ) : (
        <div className="apply-steps inspect-start">
          <Card pad className="stack">
            <h2>
              <span className="step-no">1</span>{' '}
              {project.activeModelId ? M.stepModel : M.stepTrialModel}
            </h2>
            <p>{sorting ? O.sorting.title : TASKS[task].title}</p>
            <ModelNote
              project={project}
              inspectionState={
                model.pending ? 'pending' : model.failed || forbidden ? 'blocked' : 'ready'
              }
              inspectionNotice={
                <>
                  <StartingRegion project={project} />
                  {project.activeModelId &&
                    !sorting &&
                    (project.task === 'goodbad' || project.task === 'kinds') && (
                      <RejectSafetyNotice
                        projectId={project.id}
                        modelId={project.activeModelId}
                        compact
                      />
                    )}
                  {!gatePending && !operatingStopped(project) && (
                    <ModelGateLine gate={gate} criterion={criterion} sorting={sorting} />
                  )}
                </>
              }
            />
          </Card>

          <Card pad className="stack">
            <h2>
              <span className="step-no">2</span> {M.stepInput}
            </h2>
            <fieldset
              className="stack inspection-source"
              aria-label={M.sourceGroup}
              aria-busy={locked}
              disabled={locked}
            >
              <Segmented
                label={M.sourceGroup}
                value={kind}
                options={[
                  { value: 'upload', label: M.sourceUpload },
                  { value: 'folder', label: M.sourceFolder },
                ]}
                onChange={(value) => {
                  start.reset();
                  setKind(value);
                }}
              />
              {kind === 'folder' ? (
                <div className="stack">
                  {countError && <p role="alert">{countError}</p>}
                  {folders.isLoading && <LoadingBlock />}
                  {folders.isError && (
                    <div role="alert" className="stack">
                      <p>
                        {folders.error instanceof ApiError ? folders.error.message : M.loadFailed}
                      </p>
                      <div>
                        <Button size="sm" onClick={() => void folders.refetch()}>
                          {M.reloadFolders}
                        </Button>
                      </div>
                    </div>
                  )}
                  {folders.data && choices.length === 0 && (
                    <p className="muted">
                      {M.folderNone}{' '}
                      {admin && (
                        <Link className="link" to="/admin/folders">
                          {M.folderRegister}
                        </Link>
                      )}
                    </p>
                  )}
                  {removed && folders.isSuccess && (
                    <p role="alert" className="form-error">
                      {M.folderRemoved(removed)}
                    </p>
                  )}
                  {choices.length > 0 && (
                    <div className="field">
                      <label htmlFor="insp-folder">{M.folderLabel}</label>
                      <FolderSelect
                        id="insp-folder"
                        className="select"
                        value={chosen}
                        onChange={(e) => {
                          start.reset();
                          setCountError('');
                          setFolder(e.target.value);
                        }}
                      >
                        {!chosen && (
                          <option disabled value="">
                            {M.folderAgain}
                          </option>
                        )}
                        {inputOptions(folders.data).map((c) => (
                          <option key={c.name} value={c.name}>
                            {c.label}
                          </option>
                        ))}
                      </FolderSelect>
                      <InputFolderPath folder={source} />
                      <span className="hint">{M.folderNote}</span>
                      <span className="hint">{M.folderOnce}</span>
                    </div>
                  )}
                </div>
              ) : (
                <DropZone
                  id="inspection-drop"
                  compact
                  disabled={locked}
                  onReadStart={readStart}
                  onReadError={readError}
                  onFiles={readFiles}
                >
                  <div className="stack">
                    <b>{M.uploadDrop}</b>
                    <span className="small muted">{M.uploadNote}</span>
                    {reading && <span role="status">{M.uploadReading}</span>}
                    {readFailed && (
                      <span ref={revealed} className="form-error" role="alert">
                        {M.uploadUnreadable}
                      </span>
                    )}
                    {selection && !files.length && (
                      <span ref={revealed} className="form-error" role="alert">
                        {M.uploadEmpty}
                      </span>
                    )}
                    {selection && files.length > 0 && (
                      <div className="stack" role="status">
                        <div className="row">
                          <strong>
                            {M.uploadSource(
                              selection.source,
                              selection.directory,
                              selection.others,
                            )}
                          </strong>
                          <span>{M.uploadChosen(files.length)}</span>
                          <LinkButton onClick={clear}>{M.uploadClear}</LinkButton>
                        </div>
                        {selection.skipped > 0 && (
                          <span className="small">{M.uploadSkipped(selection.skipped)}</span>
                        )}
                        {overLimit && (
                          <span ref={revealed} className="form-error" role="alert">
                            {M.uploadLimit}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <div className="row">
                    <Button size="sm" onClick={() => pickUpload(false)}>
                      {M.uploadPick}
                    </Button>
                    <Button size="sm" onClick={() => pickUpload(true)}>
                      {M.uploadFolder}
                    </Button>
                  </div>
                </DropZone>
              )}
            </fieldset>
          </Card>

          {start.isError && startError?.code !== 'outcome_unknown' && (
            <div ref={revealed} role="alert">
              <WarningBox
                tone="warn"
                title={M.startFailed}
                body={
                  kind === 'folder' && startError?.code === 'not_found'
                    ? M.folderNotFound
                    : (startError?.message ?? M.startFailed)
                }
              >
                {startError?.code === 'inspection_policy_changed' && model.name && (
                  <p>{M.currentInspectionModel(model.name, model.choice.trial)}</p>
                )}
                {kind === 'folder' && startError?.code === 'not_found' && (
                  <Button
                    size="sm"
                    onClick={() => void folders.refetch().then(() => start.reset())}
                  >
                    {M.reloadFolders}
                  </Button>
                )}
              </WarningBox>
            </div>
          )}

          <div className="footbar sticky start-bar">
            <div>
              {start.checking && <p role="status">{start.checking}</p>}
              {startError?.code === 'outcome_unknown' && (
                <p role="alert" className="small warn-text">
                  {startError.message}
                </p>
              )}
              <InputFolderAnswer folder={source} />
              {kind === 'upload' && !reading && !files.length && !gatePending && !forbidden && (
                <p className="small" role="status">
                  {sbStart.choosePhotos}
                </p>
              )}
              {!project.activeModelId && !gatePending && !forbidden && (
                <p className="small">
                  <Pill tone="warn">{O.trial.tag}</Pill> {O.trial.before}
                </p>
              )}
              {(gatePending || forbidden || !source.refused) && (
                <GateStatus state={model} otherwise={sorting ? O.sorting.review : M.failClosed} />
              )}
            </div>
            <Button
              variant="primary"
              size="big"
              disabled={!canStart}
              aria-busy={start.isPending}
              onClick={begin}
            >
              {start.isPending ? M.starting : M.start}
            </Button>
          </div>
        </div>
      )}

      {hasModel && !gatePending && !forbidden && (folders.data?.input.length ?? 0) > 0 && (
        <Card pad className="stack watch-entry">
          <h2>{L.entry.title}</h2>
          <p className="small">{sorting ? O.sorting.live : L.entry.lead}</p>
          <div>
            {project.access && !project.access.actions.includes('manage') ? (
              <p className="small muted">{permission.manage}</p>
            ) : (
              <Button size="sm" onClick={() => navigate(`/p/${project.id}/operate/inspect/watch`)}>
                {L.entry.open}
              </Button>
            )}
          </div>
        </Card>
      )}

      <div className="stack">
        <h2>{M.runsTitle}</h2>
        <div className="row">
          <Segmented
            label={M.archiveFilterLabel}
            value={filter}
            onChange={setFilter}
            options={ARCHIVE_FILTERS.map((v) => ({ value: v, label: M.archiveFilter[v] ?? v }))}
          />
        </div>
        <p className="small muted">{M.archiveFilterNote[filter]}</p>
        {listing.isLoading && <LoadingBlock />}
        {listing.isError && !initialReadFailed && (!storage || !listingStorage) && (
          <ErrorBlock
            message={listingStorage ?? M.runsFailed}
            onRetry={() => void listing.refetch()}
          />
        )}
        {!listing.isError &&
          listing.data &&
          listing.data.length === 0 &&
          unreadable.length === 0 && (
            <p className="muted">
              {filter !== 'available'
                ? M.runsEmptyFiltered
                : project.unlinkedInspections
                  ? M.runsUnlinked
                  : project.reached.includes('result') || hasModel
                    ? M.runsEmptyAvailable
                    : M.runsEmpty}
            </p>
          )}
        {!listing.isError && listing.data && (listing.data.length > 0 || unreadable.length > 0) && (
          <ul className="run-list">
            {unreadable.map((id) => (
              <li className="warn" key={id}>
                {M.unreadableRun(formatShortId(id))}
              </li>
            ))}
            {listing.data.map((r) => (
              <RunItem
                key={r.id}
                run={r}
                manage={!project.access || project.access.actions.includes('manage')}
                to={`/p/${project.id}/operate/inspect/${r.id}`}
                onOpen={() => navigate(`/p/${project.id}/operate/inspect/${r.id}`)}
              />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function RunItem({
  run,
  manage,
  to,
  onOpen,
}: {
  run: InspectionRun;
  manage: boolean;
  to: string;
  onOpen: () => void;
}) {
  const unprocessed = unprocessedCount(run);
  const number = RS.runIdTitle(formatShortId(run.id));
  return (
    <li className="run-item">
      <div>
        <b title={number}>{formatRunName(run.createdAt, run.id)}</b> <RunStatus run={run} />{' '}
        {run.deletedAt ? (
          <Pill tone="bad">{M.deletedTag}</Pill>
        ) : run.archivedAt ? (
          <Pill>{M.archivedTag}</Pill>
        ) : null}
        {/* 시작 시각은 이름에 이미 있다 (같은 시각을 두 번 쓰지 않는다) */}
        <p className="small muted">
          {runSource(run) && `${runSource(run)} · `}
          {/* 번호도 ‘열기’와 같은 검사를 연다. 삭제한 검사는 열 수 없다 */}
          {run.deletedAt ? (
            number
          ) : (
            <Link className="link" to={to}>
              {number}
            </Link>
          )}
        </p>
        <p className="small muted">
          {M.runProgress(run.processed, run.total)}
          {(run.reviewCount > 0 || unprocessed > 0) &&
            ` · ${run.deletedAt ? M.unconfirmedReviews(run.reviewCount) : M.needsAttention(run.reviewCount)}`}
          {unprocessed > 0 && ` · ${M.unprocessed(unprocessed)}`}
          {run.deletedAt
            ? ` · ${M.deletedAt(formatDateTime(run.deletedAt) ?? '')}`
            : run.archivedAt
              ? ` · ${M.archivedAt(formatDateTime(run.archivedAt) ?? '')}`
              : ''}
        </p>
        {run.deletedAt && run.cleanupPending && (
          <p className="small warn">
            {lifecycle.pending} {!manage && lifecycle.pendingRole}
          </p>
        )}
      </div>
      {manage && run.deletedAt && run.cleanupPending ? (
        <Button size="sm" aria-label={`${lifecycle.pendingAction} · ${number}`} onClick={onOpen}>
          {lifecycle.pendingAction}
        </Button>
      ) : (
        <Button
          size="sm"
          aria-label={`${M.runOpen} · ${number}`}
          disabled={Boolean(run.deletedAt)}
          onClick={onOpen}
        >
          {M.runOpen}
        </Button>
      )}
    </li>
  );
}
