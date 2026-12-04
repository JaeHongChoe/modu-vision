import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ApiError,
  useCanAdminister,
  useInspectionFolders,
  useInspections,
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
import { attentionCount, runSource } from '../../domain/inspection';
import { IMAGE_EXTENSIONS } from '../../domain/uploadPlan';
import { TASKS } from '../../domain/tasks';
import { inspection as M } from '../../messages';
import { line as L } from '../../messages.line';
import { runStart as RS } from '../../messages.review';
import { ModelNote } from '../result/ModelNote';

type SourceKind = 'folder' | 'upload';

const ARCHIVE_FILTERS: InspectionArchiveFilter[] = ['available', 'active', 'archived', 'deleted'];

const isImage = (f: File) =>
  IMAGE_EXTENSIONS.has(f.name.slice(f.name.lastIndexOf('.')).toLowerCase());

/** 현장 적용 — 검사 시작: 모델, 사진을 가져올 곳, 시작. 아래에 지난 검사 기록. */
export function StartView({ project, onBack }: { project: Project; onBack: () => void }) {
  const navigate = useNavigate();
  const folders = useInspectionFolders(project.id);
  const runs = useInspections(project.id);
  const [filter, setFilter] = useState<InspectionArchiveFilter>('available');
  const listing = useInspections(project.id, filter);
  const start = useStartInspection(project.id);
  // 기본은 내 컴퓨터의 사진이다. 서버 폴더는 사용자가 직접 고른다 (모르는 사이 서버의 다른 사진을 검사하지 않게).
  const [picked, setKind] = useState<SourceKind | null>(null);
  const [folder, setFolder] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const hasModel = project.status === 'trained';
  const choices = folders.data?.input ?? [];
  const kind: SourceKind = picked ?? 'upload';
  const admin = useCanAdminister();
  const chosen = folder && choices.includes(folder) ? folder : (choices[0] ?? '');
  const active = (runs.data ?? []).find(
    (r) => r.state === 'accepted' || r.state === 'running' || r.state === 'stopping',
  );
  const canStart =
    hasModel && !start.isPending && (kind === 'folder' ? chosen !== '' : files.length > 0);

  const begin = () =>
    start.mutate(kind === 'folder' ? { kind, folder: chosen } : { kind: 'upload', files }, {
      onSuccess: (run) => navigate(`/p/${project.id}/result/inspect/${run.id}`),
    });

  const pickUpload = (directory: boolean) =>
    void pickFiles({ directory }).then((picked) => {
      const images = picked.filter(isImage);
      if (images.length) {
        setKind('upload');
        setFiles(images);
      }
    });

  const startError = start.error instanceof ApiError ? start.error : null;

  return (
    <section className="screen inspection">
      <div>
        <LinkButton onClick={onBack}>{M.back}</LinkButton>
        <p className="eyebrow field-control">{M.eyebrow(project.name)}</p>
        <PageHeading>{M.title}</PageHeading>
        <p className="lead">{M.lead}</p>
      </div>

      {!hasModel ? (
        <div role="status">
          <WarningBox tone="warn" title={M.noModelTitle} body={M.noModelBody}>
            <Button size="sm" onClick={() => navigate(`/p/${project.id}/train`)}>
              {M.toTrain}
            </Button>
          </WarningBox>
        </div>
      ) : (
        <div className="apply-steps">
          <Card pad className="stack">
            <h2>
              <span className="step-no">1</span> {M.stepModel}
            </h2>
            <p>{TASKS[project.task].title}</p>
            <ModelNote project={project} />
            <p className="small muted">{M.modelNote}</p>
          </Card>

          <Card pad className="stack">
            <h2>
              <span className="step-no">2</span> {M.stepInput}
            </h2>
            <Segmented
              label={M.sourceGroup}
              value={kind}
              options={[
                { value: 'upload', label: M.sourceUpload },
                { value: 'folder', label: M.sourceFolder },
              ]}
              onChange={setKind}
            />
            {kind === 'folder' ? (
              <div className="stack">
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
                {choices.length > 0 && (
                  <div className="field">
                    <label htmlFor="insp-folder">{M.folderLabel}</label>
                    <select
                      id="insp-folder"
                      className="select"
                      value={chosen}
                      onChange={(e) => setFolder(e.target.value)}
                    >
                      {choices.map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </select>
                    <span className="hint">{M.folderNote}</span>
                    <span className="hint">{M.folderOnce}</span>
                  </div>
                )}
              </div>
            ) : (
              <DropZone
                id="inspection-drop"
                compact
                onFiles={(dropped) => {
                  const images = dropped.filter(isImage);
                  if (images.length) {
                    setKind('upload');
                    setFiles(images);
                  }
                }}
              >
                <div className="stack">
                  <b>{M.uploadDrop}</b>
                  <span className="small muted">{M.uploadNote}</span>
                  {files.length > 0 && (
                    <span role="status">
                      {M.uploadChosen(files.length)}{' '}
                      <LinkButton onClick={() => setFiles([])}>{M.uploadClear}</LinkButton>
                    </span>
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
          </Card>

          {active && (
            <WarningBox
              tone="info"
              title={M.state[active.state]}
              body={M.runProgress(active.processed, active.total)}
            >
              <Button
                size="sm"
                onClick={() => navigate(`/p/${project.id}/result/inspect/${active.id}`)}
              >
                {M.runOpen}
              </Button>
            </WarningBox>
          )}

          {start.isError && (
            <div role="alert">
              <WarningBox
                tone="warn"
                title={M.startFailed}
                body={
                  startError?.code === 'not_found'
                    ? M.folderNotFound
                    : (startError?.message ?? M.startFailed)
                }
              >
                {startError?.code === 'not_found' && (
                  <Button size="sm" onClick={() => void folders.refetch()}>
                    {M.reloadFolders}
                  </Button>
                )}
              </WarningBox>
            </div>
          )}

          <div className="footbar">
            <span className="why">{M.failClosed}</span>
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

      {hasModel && (folders.data?.input.length ?? 0) > 0 && (
        <Card pad className="stack watch-entry">
          <h2>{L.entry.title}</h2>
          <p className="small">{L.entry.lead}</p>
          <div>
            <Button size="sm" onClick={() => navigate(`/p/${project.id}/result/inspect/watch`)}>
              {L.entry.open}
            </Button>
          </div>
        </Card>
      )}

      <div>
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
        {listing.isError && (
          <ErrorBlock message={M.runsFailed} onRetry={() => void listing.refetch()} />
        )}
        {listing.data && listing.data.length === 0 && (
          <p className="muted">{filter === 'available' ? M.runsEmpty : M.runsEmptyFiltered}</p>
        )}
        {listing.data && listing.data.length > 0 && (
          <ul className="run-list">
            {listing.data.map((r) => (
              <RunItem
                key={r.id}
                run={r}
                onOpen={() => navigate(`/p/${project.id}/result/inspect/${r.id}`)}
              />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function RunItem({ run, onOpen }: { run: InspectionRun; onOpen: () => void }) {
  const attention = attentionCount(run);
  return (
    <li className="run-item">
      <div>
        <b title={RS.runIdTitle(formatShortId(run.id))}>{formatRunName(run.createdAt, run.id)}</b>{' '}
        {run.watch && <Pill>{L.live.tag}</Pill>}{' '}
        <Pill
          tone={
            run.state === 'failed'
              ? 'bad'
              : run.state === 'completed' && attention === 0
                ? 'ok'
                : 'warn'
          }
        >
          {M.state[run.state]}
        </Pill>{' '}
        {run.deletedAt ? (
          <Pill tone="bad">{M.deletedTag}</Pill>
        ) : run.archivedAt ? (
          <Pill>{M.archivedTag}</Pill>
        ) : null}
        {/* 시작 시각은 이름에 이미 있다 (같은 시각을 두 번 쓰지 않는다) */}
        <p className="small muted">{runSource(run)}</p>
        <p className="small muted">
          {M.runProgress(run.processed, run.total)}
          {attention > 0 && ` · ${M.needsAttention(attention)}`}
          {run.deletedAt
            ? ` · ${M.deletedAt(formatDateTime(run.deletedAt) ?? '')}`
            : run.archivedAt
              ? ` · ${M.archivedAt(formatDateTime(run.archivedAt) ?? '')}`
              : ''}
        </p>
      </div>
      {/* 삭제한 검사는 사진 판정 파일이 없어 열 수 없다 */}
      <Button size="sm" disabled={Boolean(run.deletedAt)} onClick={onOpen}>
        {M.runOpen}
      </Button>
    </li>
  );
}
