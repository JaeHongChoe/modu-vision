import { usePersonName } from '../TeamSession';
import { useQuery } from '@tanstack/react-query';
import { ReviewAssignment } from './ReviewAssignment';
import { useState, type ReactNode } from 'react';
import { Link, useNavigate, useLocation, useParams } from 'react-router-dom';
import {
  useApi,
  useProject,
  useDataset,
  useResults,
  useInspections,
  useInspection,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { ReviewMode } from '../inspection/ReviewMode';
import { useRunRows } from '../inspection/useRunRows';
import { useReviewEntry } from '../inspection/useReviewEntry';
import { formatRunName } from '../../domain/format';
import type { InspectionRun } from '../../api';
import type { InspectionRow } from '../../api/inspection';
import type { Verdict } from '../../api/types';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { Tag } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import { common } from '../../messages';
import { limited as L, roles, type RoleKey } from '../../messages.access';

export function ProjectRoute({ children }: { children: ReactNode }) {
  return (
    <>
      <ReviewAssignment />
      <WorkingPage>{children}</WorkingPage>
    </>
  );
}
function WorkingPage({ children }: { children: ReactNode }) {
  const { projectId: id = '' } = useParams();
  const p = useProject(id);
  const location = useLocation();
  const path = location.pathname.split('/').slice(3);
  const assignment = location.state as { photoId?: string; assignment?: { kind: string } } | null;
  if (p.error) return <ErrorBlock message={p.error.message} onRetry={() => void p.refetch()} />;
  if (!p.data) return <LoadingBlock />;
  const actions = p.data.access?.actions;
  if (assignment?.assignment?.kind === 'second' && assignment.photoId && path[0] === 'data')
    return <PhotoView id={id} target={assignment.photoId} />;
  if (
    path[1] === 'inspect' &&
    path[2] &&
    assignment?.assignment &&
    assignment.photoId &&
    actions?.includes('inspect')
  )
    return (
      <ClaimedInspection project={p.data} runId={path[2]} photo={Number(assignment.photoId)} />
    );
  if (!actions || actions.includes('operate')) return <>{children}</>;
  if (path[0] === 'data')
    return actions.includes('label') ? <>{children}</> : <PhotoView id={id} />;
  if (path[0] === 'train') return <TrainRefused project={p.data} />;
  // 변화 감지는 읽기만 하는 화면이다 (허용 범위는 담당자만 바꾼다)
  if (path[0] === 'result' && path[1] === 'drift') return <>{children}</>;
  if (path[1] === 'inspect' && path[2])
    return <InspectionDetail project={p.data} runId={path[2]} />;
  return <ResultView project={p.data} />;
}

const roleName = (project: Project) => roles[(project.access?.role ?? 'none') as RoleKey].name;

function TrainRefused({ project }: { project: Project }) {
  return (
    <section className="screen page-md">
      <div className="page-head">
        <p className="eyebrow">{L.roleNote(roleName(project))}</p>
        <PageHeading>{L.train.title}</PageHeading>
      </div>
      <Card pad className="notice" role="alert">
        <h2 className="h3">{L.train.heading}</h2>
        <p>{L.train.body}</p>
        <div className="acts">
          <Link className="btn" to={'/p/' + project.id + '/data'}>
            {L.train.photos}
          </Link>
          <Link className="btn" to={'/p/' + project.id + '/result'}>
            {L.train.result}
          </Link>
        </div>
      </Card>
    </section>
  );
}

const PHOTOS = 24;
function PhotoView({ id, target }: { id: string; target?: string }) {
  const project = useProject(id);
  const q = useDataset(id, target);
  const [page, setPage] = useState(0);
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <LoadingBlock />;
  const d = q.data;
  const all = Array.isArray(d.photos) ? d.photos : Object.values(d.photos);
  const labelOf = (photoId: string) =>
    d.kind === 'classification'
      ? d.labels.find((l) => l.photoIds.includes(photoId))?.name
      : undefined;
  const head = (
    <div className="page-head">
      {project.data && <p className="eyebrow">{L.roleNote(roleName(project.data))}</p>}
      <PageHeading>{L.photos.title}</PageHeading>
      <p className="lead">{target ? L.photos.target : L.photos.lead}</p>
    </div>
  );
  if (target) {
    const photo = all.find((p) => p.id === target);
    return (
      <section className="screen">
        {head}
        {photo ? (
          <Card pad className="view-one">
            <img src={photo.preview ?? photo.original?.url ?? photo.url} alt={photo.file} />
            <dl className="facts-list">
              <dt>{L.rows.photo}</dt>
              <dd>{photo.file}</dd>
              {d.kind === 'classification' && (
                <>
                  <dt>{L.photos.label}</dt>
                  <dd>
                    <Tag small>{labelOf(photo.id) ?? L.photos.noLabel}</Tag>
                  </dd>
                </>
              )}
            </dl>
          </Card>
        ) : (
          <ErrorBlock message={L.rows.notFound} />
        )}
      </section>
    );
  }
  const pages = Math.max(1, Math.ceil(all.length / PHOTOS));
  const at = Math.min(page, pages - 1);
  const shown = all.slice(at * PHOTOS, at * PHOTOS + PHOTOS);
  return (
    <section className="screen">
      {head}
      {all.length === 0 ? (
        <Card pad className="notice">
          <p>{L.photos.empty}</p>
        </Card>
      ) : (
        <Card pad className="stack">
          <ul className="view-grid">
            {shown.map((photo) => (
              <li key={photo.id}>
                <figure>
                  <img src={photo.url} alt={photo.file} loading="lazy" />
                  <figcaption>
                    <span className="file">{photo.file}</span>
                    {d.kind === 'classification' && (
                      <span>
                        <Tag small>{labelOf(photo.id) ?? L.photos.noLabel}</Tag>
                      </span>
                    )}
                  </figcaption>
                </figure>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <div className="pager">
              <Button size="sm" disabled={at === 0} onClick={() => setPage(at - 1)}>
                {L.photos.prev}
              </Button>
              <span>
                {L.photos.range(
                  at * PHOTOS + 1,
                  Math.min(all.length, (at + 1) * PHOTOS),
                  all.length,
                )}
              </span>
              <Button size="sm" disabled={at + 1 >= pages} onClick={() => setPage(at + 1)}>
                {L.photos.next}
              </Button>
            </div>
          )}
        </Card>
      )}
    </section>
  );
}

function ResultView({ project }: { project: Project }) {
  const q = useResults(project.id, !!project.latestModelId);
  const runs = useInspections(project.id);
  const field = useApi().field;
  return (
    <section className="screen">
      <div className="page-head">
        <p className="eyebrow">{L.roleNote(roleName(project))}</p>
        <PageHeading>{L.result.title}</PageHeading>
      </div>
      <Card pad className="stack" aria-labelledby="limited-model">
        <h2 id="limited-model" className="h3">
          {L.result.model}
        </h2>
        {q.error ? (
          <FormError>{q.error.message}</FormError>
        ) : q.data ? (
          <>
            <p className="lead">
              {q.data.headline.before}
              <strong>{q.data.headline.highlight}</strong>
              {q.data.headline.after}
            </p>
            <ul className="facts">
              {q.data.facts.map((f) => (
                <li key={f.text} className={f.tone}>
                  {f.text}
                </li>
              ))}
            </ul>
          </>
        ) : project.latestModelId ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : (
          <p className="muted">{L.result.noModel}</p>
        )}
      </Card>
      <Card pad className="stack" aria-labelledby="limited-runs">
        <h2 id="limited-runs" className="h3">
          {L.result.runs}
        </h2>
        {runs.error ? (
          <FormError>{runs.error.message}</FormError>
        ) : !runs.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : runs.data.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{L.result.run}</th>
                  <th scope="col">{L.result.source}</th>
                  <th scope="col" className="num">
                    {L.result.review}
                  </th>
                  <th scope="col">
                    <span className="sr">{L.result.open}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {runs.data.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">{formatRunName(r.createdAt, r.id)}</th>
                    <td>
                      {r.folder
                        ? L.result.folder(r.folder)
                        : r.uploadedCount != null
                          ? L.result.uploaded(r.uploadedCount)
                          : '—'}
                    </td>
                    <td className="num">
                      {r.reviewCount ? L.result.reviewLeft(r.reviewCount) : L.result.none}
                    </td>
                    <td>
                      <Link
                        className="btn sm"
                        to={'/p/' + project.id + '/result/inspect/' + r.id}
                        aria-label={formatRunName(r.createdAt, r.id) + ' ' + L.result.open}
                      >
                        {L.result.open}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">{L.result.noRuns}</p>
        )}
      </Card>
      {field && (
        <div className="adv-entry">
          <div>
            <h2>{L.result.drift}</h2>
            <p className="small muted">{L.result.driftLead}</p>
          </div>
          <Link className="btn" to={'/p/' + project.id + '/result/drift'}>
            {L.result.driftOpen}
          </Link>
        </div>
      )}
    </section>
  );
}
function InspectionDetail({ project, runId }: { project: Project; runId: string }) {
  const q = useInspection(project.id, runId);
  return q.error ? (
    <ErrorBlock message={q.error.message} />
  ) : q.data ? (
    <Rows project={project} run={q.data} />
  ) : (
    <LoadingBlock />
  );
}
function ClaimedInspection({
  project,
  runId,
  photo,
}: {
  project: Project;
  runId: string;
  photo: number;
}) {
  const api = useApi();
  const run = useInspection(project.id, runId);
  const navigate = useNavigate();
  const q = useQuery({
    queryKey: ['inspectionRows', project.id, runId, 'claimed', photo],
    queryFn: () => api.listInspectionRows(project.id, runId, { after: photo - 1, limit: 1 }),
  });
  if (run.error || q.error) return <ErrorBlock message={(run.error ?? q.error)!.message} />;
  if (!run.data || !q.data) return <LoadingBlock />;
  const row = q.data.items.find((r) => r.id === photo);
  if (!row) return <ErrorBlock message={L.rows.notFound} />;
  return (
    <section className="screen">
      <PageHeading>{L.rows.claimed}</PageHeading>
      <ReviewMode
        project={project}
        run={run.data}
        rows={[row]}
        startId={row.id}
        onClose={() => navigate('/')}
      />
    </section>
  );
}

function verdictOf(row: InspectionRow): { tone: Verdict; text: string } {
  const value = row.decision ?? row.verdict ?? row.prediction ?? 'REVIEW';
  const word = VERDICT_WORD[value];
  return word ? word : { tone: 'kind', text: value };
}
const VERDICT_WORD: Record<string, { tone: Verdict; text: string }> = {
  OK: { tone: 'ok', text: '합격' },
  NG: { tone: 'bad', text: '불합격' },
  REVIEW: { tone: 'recheck', text: '재검' },
};

function Rows({ project, run }: { project: Project; run: InspectionRun }) {
  const person = usePersonName();
  const list = useRunRows(project.id, run, 'all');
  const [active, setActive] = useState<number | null>(null);
  useReviewEntry(list.rows, setActive);
  const inspect = project.access?.actions.includes('inspect');
  return (
    <section className="screen">
      <div className="page-head">
        <Link className="crumb" to={'/p/' + project.id + '/result'}>
          {L.rows.back}
        </Link>
        <p className="eyebrow">{L.roleNote(roleName(project))}</p>
        <PageHeading>{formatRunName(run.createdAt, run.id)}</PageHeading>
      </div>
      {list.error ? (
        <ErrorBlock message={list.error.message} onRetry={list.retry} />
      ) : list.loading ? (
        <LoadingBlock />
      ) : inspect && active !== null ? (
        <ReviewMode
          project={project}
          run={run}
          rows={list.rows}
          startId={active}
          onClose={() => setActive(null)}
        />
      ) : list.rows.length === 0 ? (
        <Card pad className="notice">
          <p>{L.rows.empty}</p>
        </Card>
      ) : (
        <Card pad className="stack">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{L.rows.photo}</th>
                  <th scope="col">{L.rows.verdict}</th>
                  <th scope="col">{L.rows.who}</th>
                  {inspect && (
                    <th scope="col">
                      <span className="sr">{L.rows.open}</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {list.rows.map((row) => {
                  const v = verdictOf(row);
                  return (
                    <tr key={row.id}>
                      <th scope="row">{row.name}</th>
                      <td>
                        <VerdictBadge tone={v.tone}>{v.text}</VerdictBadge>
                      </td>
                      <td>{person(row.reviewer) || '—'}</td>
                      {inspect && (
                        <td>
                          <Button
                            size="sm"
                            aria-label={L.rows.openAria(row.name)}
                            onClick={() => setActive(row.id)}
                          >
                            {L.rows.open}
                          </Button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {list.hasMore && (
            <div>
              <Button onClick={list.loadMore}>{L.rows.more}</Button>
            </div>
          )}
        </Card>
      )}
    </section>
  );
}
