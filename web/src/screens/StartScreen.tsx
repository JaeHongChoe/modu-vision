import { accounts } from '../messages';
import { usePersonName } from './TeamSession';
import { TodayQueue, useQueueRows } from './access/TodayQueue';
import { ProjectHeldNote, evidencePath } from './result/PassEvidence';
import { evidence as E } from '../messages.evidence';
import type { FieldNotice } from '../domain/fieldNotice';
import { Fragment, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ApiError,
  useApi,
  useCapabilities,
  useCreateProject,
  useCreateSampleProject,
  useDeleteProject,
  useRenameProject,
  useProjects,
  useHome,
  useSampleInfo,
  type ProjectSummary,
  type HomeState,
  type ReviewEntry,
  type TaskKind,
} from '../api';
import { Button } from '../components/Button';
import { FormError } from '../components/FormError';
import { Card } from '../components/Card';
import { MenuButton } from '../components/MenuButton';
import { ConfirmDialog } from '../components/Dialogs';
import { useToast } from '../components/Toast';
import { PageHeading } from '../components/PageHeading';
import { usePageTitle } from '../usePageTitle';
import { CheckIcon } from '../components/icons';
import { TaskIcon } from '../components/TaskIcon';
import { Pill } from '../components/Tag';
import { common, server as server_, start as M } from '../messages';
import { home as H } from '../messages.home';
import { TASKS, defaultProjectName } from '../domain/tasks';
import { formatDateTime } from '../domain/format';
import { reviewEntryState } from './inspection/useReviewEntry';

/** 첫 줄 세 카드. 분류 카드는 양품/불량과 종류 분류를 함께 맡는다(분류 방식은 카드를 고른 뒤 정한다). */
const MAIN: TaskKind[] = ['goodbad', 'location', 'segmentation'];
/** "다른 검사 유형" 접힘 안의 실험용 유형 (docs/STATUS.md의 실험용) */
const MORE: TaskKind[] = ['reading', 'enhancement', 'anomaly'];
const RECENT_SHOWN = 5;

/** 첫 화면(오늘): 남은 재검 → 이어하기 → 새 검사 */
export function StartScreen() {
  usePageTitle(H.title);
  const projects = useProjects();
  const access = useApi().projectAccess;
  const queue = useHome(projects.data);
  const reviewQueue = useQueueRows(access ? (projects.data ?? []) : []);
  const hasProjects = (projects.data?.length ?? 0) > 0;
  // 위 확인 목록에 이미 나온 프로젝트는 이어하기에서 접어 둔다 (모두 보기를 누르면 보인다).
  const listed = new Set([
    ...reviewQueue.rows.map((r) => r.project.id),
    ...queue.entries.map((e) => e.project.id),
  ]);

  return (
    <section className="screen home" aria-labelledby="h1">
      <div>
        <PageHeading id="h1">{H.title}</PageHeading>
        {!hasProjects && !projects.isPending && <p className="lead">{H.leadFirst}</p>}
      </div>
      <FieldNoticeLine notices={queue.notices} projects={projects.data ?? []} />
      {access ? (
        <TodayQueue queue={reviewQueue} {...(queue.summarized ? { held: queue.held } : {})} />
      ) : queue.entries.length > 0 ? (
        <ReviewBlock
          entries={queue.entries}
          failed={queue.failed}
          {...(queue.summarized ? { held: queue.held } : {})}
        />
      ) : (
        queue.failed && <p className="small form-error">{H.review.failed}</p>
      )}
      {projects.isPending && (
        <p className="muted small" role="status">
          {common.loading}
        </p>
      )}
      {hasProjects && (
        <ResumeBlock
          projects={projects.data ?? []}
          next={queue.next}
          held={queue.held}
          listed={listed}
        />
      )}
      {projects.isError && <p className="form-error">{H.resume.failed}</p>}
      {/* 목록을 받은 뒤에 그린다. 먼저 그리면 이어하기가 들어오며 카드가 아래로 밀린다. */}
      {!projects.isPending && <CreateBlock first={!hasProjects} />}
    </section>
  );
}

/* ---------- 현장 알림 (담당자) ---------- */
const DISMISSED = 'mv-field-notice-dismissed';

function readDismissed(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(DISMISSED) ?? '[]') as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

/**
 * 자동 합격이 다시 닫혔거나 열렸거나, 양품만으로 시작한 프로젝트에서 처음 놓친 불량이 나왔을 때 담당자에게 한 줄.
 * 프로젝트가 여럿이어도 가장 최근 것 하나만 보이고, 닫으면 이 브라우저에서 다시 띄우지 않는다.
 */
function FieldNoticeLine({
  notices,
  projects,
}: {
  notices: HomeState['notices'];
  projects: ProjectSummary[];
}) {
  const [dismissed, setDismissed] = useState(readDismissed);
  const names = new Map(projects.map((p) => [p.id, p.name]));
  const shown = notices
    .filter((n) => n.manager && names.has(n.projectId))
    .filter((n) => !dismissed.includes(n.projectId + '|' + n.notice.key))
    .sort((a, b) => (b.notice.time ?? '').localeCompare(a.notice.time ?? ''))[0];
  if (!shown) return null;
  const name = names.get(shown.projectId) ?? '';
  const n: FieldNotice = shown.notice;
  const when = formatDateTime(n.time);
  const dismiss = () => {
    const next = [...dismissed, shown.projectId + '|' + n.key].slice(-50);
    setDismissed(next);
    try {
      localStorage.setItem(DISMISSED, JSON.stringify(next));
    } catch {
      /* 저장하지 못해도 이번 화면에서는 닫는다 */
    }
  };
  return (
    <div
      className={`field-notice${n.kind === 'opened' || n.kind === 'missStillOpen' ? ' is-info' : ''}`}
      role="status"
    >
      <p>
        {E.notice[n.kind](name)}
        {n.basis && E.notice.openedBasis(n.basis.defects, n.basis.misses)}
        {when && <span className="muted">{E.notice.at(when)}</span>}{' '}
        <Link className="link" to={evidencePath(shown.projectId)}>
          {E.notice.evidence}
        </Link>
        {n.photo && n.kind !== 'opened' && (
          <>
            {' · '}
            <Link
              className="link"
              to={`/p/${shown.projectId}/result/inspect/${n.photo.runId}`}
              state={{ review: true, photoId: n.photo.photoId }}
            >
              {E.notice.photo}
            </Link>
          </>
        )}
        {n.linePhotoUrl && n.kind !== 'opened' && (
          <>
            {' · '}
            <a className="link" href={n.linePhotoUrl} target="_blank" rel="noreferrer">
              {E.notice.linePhoto}
            </a>
          </>
        )}
      </p>
      <Button size="sm" variant="ghost" aria-label={E.notice.dismissAria(name)} onClick={dismiss}>
        {E.notice.dismiss}
      </Button>
    </div>
  );
}

/* ---------- 재검 대기 ---------- */
function ReviewBlock({
  entries,
  failed,
  held,
}: {
  entries: ReviewEntry[];
  failed: boolean;
  held?: ReadonlyMap<string, boolean>;
}) {
  const navigate = useNavigate();
  return (
    <section className="home-block" aria-labelledby="home-review">
      <div className="home-head">
        <h2 id="home-review">{H.review.title}</h2>
      </div>
      <ul className="review-queue">
        {entries.map((e) => {
          const when = formatDateTime(e.runCreatedAt);
          const runLabel = e.runName ?? (when ? H.review.runAt(when) : H.review.runUnknown);
          return (
            <li key={e.project.id} className="card review-item">
              <span className="review-count">{H.review.count(e.total)}</span>
              <span className="meta">
                <span className="nm">{e.project.name}</span>
                <span className="st">
                  {TASKS[e.project.task].title} · {runLabel}
                  {e.runs !== null && e.runs > 1 ? ` · ${H.review.otherRuns(e.runs - 1)}` : ''}
                </span>
                <ProjectHeldNote
                  projectId={e.project.id}
                  held={held ? (held.get(e.project.id) ?? false) : undefined}
                  className="queue-held"
                />
              </span>
              <Button
                variant="primary"
                aria-label={H.review.openAria(e.project.name, e.total)}
                onClick={() =>
                  navigate(`/p/${e.project.id}/result/inspect/${e.runId}`, {
                    state: reviewEntryState,
                  })
                }
              >
                {H.review.open}
              </Button>
            </li>
          );
        })}
      </ul>
      {failed && <p className="small form-error">{H.review.failed}</p>}
    </section>
  );
}

/* ---------- 이어하기 ---------- */
type Next = HomeState['next'];

/** 프로젝트가 어디까지 왔는지에 따른 다음 할 일과 여는 곳. 서버 요약이 있으면 그것을 따른다. */
function nextStep(p: ProjectSummary, next: Next): { text: string; path: string } {
  const base = `/p/${p.id}`;
  const server = next.get(p.id);
  if (p.badge.text === server_.status.trainingBadge)
    return { text: H.resume.next.training, path: `${base}/train` };
  switch (server?.action) {
    case 'add_photos':
      return { text: H.resume.action.add_photos, path: `${base}/data` };
    case 'label_photos':
      return { text: H.resume.action.label_photos, path: `${base}/data` };
    case 'train_model':
      return { text: H.resume.action.train_model, path: `${base}/train` };
    case 'start_inspection':
      return { text: H.resume.action.start_inspection, path: `${base}/result` };
    case 'open_inspection':
    case 'review_inspection':
      return {
        text: H.resume.action[server.action],
        path: server.latestRunId
          ? `${base}/result/inspect/${server.latestRunId}`
          : `${base}/result/inspect`,
      };
    default:
      return { text: H.resume.next[p.resumeAt], path: `${base}/${p.resumeAt}` };
  }
}

function ResumeBlock({
  projects: everything,
  next,
  held,
  listed,
}: {
  projects: ProjectSummary[];
  next: Next;
  /** 프로젝트 요약의 자동 합격 보류 여부 (근거가 있는 프로젝트만) */
  held: ReadonlyMap<string, boolean>;
  /** 위 확인 목록에 이미 나온 프로젝트 (모두 보기 전에는 빼 둔다) */
  listed: ReadonlySet<string>;
}) {
  const person = usePersonName();
  const navigate = useNavigate();
  const caps = useCapabilities();
  const rename = useRenameProject();
  const remove = useDeleteProject();
  const toast = useToast();
  const [all, setAll] = useState(false);
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const [deleting, setDeleting] = useState<{ id: string; name: string } | null>(null);
  const rest = everything.filter((p) => !listed.has(p.id));
  const shown = all ? everything : rest.slice(0, RECENT_SHOWN);

  return (
    <section className="home-block" aria-labelledby="home-resume">
      <div className="home-head">
        <h2 id="home-resume">{H.resume.title}</h2>
      </div>
      <Card>
        <ul className="recent">
          {shown.map((r) => (
            <li key={r.id} className="recent-row">
              {renaming?.id === r.id ? (
                <form
                  className="recent-rename"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const name = renaming.name.trim();
                    if (!name) return;
                    rename.mutate(
                      { id: r.id, name },
                      {
                        onSuccess: () => {
                          setRenaming(null);
                          toast(M.renamed(name));
                        },
                        onError: (err) =>
                          toast(err instanceof ApiError ? err.message : M.renameFailed),
                      },
                    );
                  }}
                >
                  <input
                    className="input"
                    aria-label={M.renameInputAria(r.name)}
                    maxLength={60}
                    required
                    autoFocus
                    value={renaming.name}
                    onChange={(e) => setRenaming({ id: r.id, name: e.target.value })}
                  />
                  <Button size="sm" type="submit" disabled={rename.isPending}>
                    {M.save}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setRenaming(null)}>
                    {common.cancel}
                  </Button>
                </form>
              ) : (
                <>
                  <button
                    type="button"
                    className="recent-open"
                    aria-label={H.resume.openAria(r.name, nextStep(r, next).text)}
                    onClick={() => navigate(nextStep(r, next).path)}
                  >
                    <span className="mini">
                      {r.cover && <img src={r.cover.url} alt="" className="fill-cover" />}
                    </span>
                    <span className="meta">
                      <span className="nm">
                        {r.name}
                        {r.sample && (
                          <>
                            {' '}
                            <Pill title={H.sampleTagTitle}>{H.sampleTag}</Pill>
                          </>
                        )}
                      </span>
                      <span className="st">
                        {TASKS[r.task].title} · {r.statusText}
                        {r.createdBy && ' · ' + accounts.creator(person(r.createdBy))}
                        {r.latestTrainingBy && ' · ' + accounts.trainer(person(r.latestTrainingBy))}
                        {held.has(r.id) && (
                          <span className={held.get(r.id) ? 'pass-flag held' : 'pass-flag'}>
                            {' · '}
                            {held.get(r.id) ? E.flag.held : E.flag.open}
                          </span>
                        )}
                      </span>
                    </span>
                    <span className="next">{nextStep(r, next).text}</span>
                  </button>
                  {caps.projectManagement &&
                    (!r.access || r.access.actions.includes('operate')) && (
                      <MenuButton
                        label={<span aria-hidden="true">{H.resume.manage}</span>}
                        ariaLabel={H.resume.more(r.name)}
                        items={[
                          {
                            id: 'rename',
                            label: M.rename,
                            onSelect: () => setRenaming({ id: r.id, name: r.name }),
                          },
                          ...(caps.teamSettings && r.access?.actions.includes('manage')
                            ? [
                                {
                                  id: 'settings',
                                  label: '프로젝트 설정',
                                  onSelect: () => navigate('/p/' + r.id + '/settings'),
                                },
                              ]
                            : []),
                          ...(!r.access || r.access.actions.includes('manage')
                            ? [
                                {
                                  id: 'delete',
                                  label: M.delete,
                                  onSelect: () => setDeleting({ id: r.id, name: r.name }),
                                },
                              ]
                            : []),
                        ]}
                      />
                    )}
                </>
              )}
            </li>
          ))}
        </ul>
        {shown.length === 0 && <p className="muted small recent-empty">{H.resume.allListed}</p>}
        {(everything.length > shown.length || all) && everything.length > 0 && (
          <div className="recent-foot">
            <Button size="sm" variant="ghost" onClick={() => setAll((v) => !v)}>
              {all ? H.resume.showFewer : H.resume.showAll(everything.length)}
            </Button>
          </div>
        )}
      </Card>
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={M.deleteTitle(deleting?.name ?? '')}
        body={M.deleteBody}
        keepLabel={common.cancel}
        confirmLabel={M.deleteConfirm}
        onConfirm={() => {
          const target = deleting;
          if (!target) return;
          remove.mutate(target.id, {
            onSuccess: (r) => toast(M.deleted(r.name, r.photos, r.models)),
            onError: (err) => toast(err instanceof ApiError ? err.message : M.deleteFailed),
          });
        }}
      />
    </section>
  );
}

/* ---------- 새 검사 ---------- */
function CreateBlock({ first }: { first: boolean }) {
  const navigate = useNavigate();
  const caps = useCapabilities();
  const hasSite = Boolean(useApi().site);
  const sample = useSampleInfo();
  const create = useCreateProject();
  const createSample = useCreateSampleProject();
  const [card, setCard] = useState<TaskKind | null>(null);
  const [classify, setClassify] = useState<'goodbad' | 'kinds'>('goodbad');
  const [name, setName] = useState('');
  const [moreOpen, setMoreOpen] = useState(false);

  // 서버가 실행할 수 없는 유형은 아예 보이지 않는다.
  const runnable = (k: TaskKind) =>
    k === 'location'
      ? caps.locationTask
      : k === 'segmentation'
        ? Boolean(caps.segmentationTask)
        : k === 'reading' || k === 'enhancement'
          ? hasSite
          : k === 'anomaly'
            ? Boolean(caps.anomalyTask)
            : true;
  const main = MAIN.filter(runnable);
  const more = MORE.filter(runnable);
  const task: TaskKind | null = card === 'goodbad' ? classify : card;

  const onCreate = () => {
    if (!task) return;
    create.mutate(
      { task, name: name.trim() || defaultProjectName(task, new Date()) },
      { onSuccess: (p) => navigate(`/p/${p.id}/data`) },
    );
  };

  // 고른 카드 바로 뒤에 붙는 이름 칸과 시작. 카드 격자가 dense로 채워 넓은 화면에서는 카드 줄 아래에 온다.
  const attached = task && (
    <div
      className="task-attached"
      role="group"
      aria-label={H.create.attachedTitle(TASKS[task].title)}
    >
      {card === 'goodbad' && (
        <fieldset className="classify-choice">
          <legend className="flabel">{H.create.classify.legend}</legend>
          {(['goodbad', 'kinds'] as const).map((v) => (
            <label key={v} className="radio-line">
              <input
                type="radio"
                name="classify"
                value={v}
                checked={classify === v}
                onChange={() => setClassify(v)}
              />{' '}
              <b>{H.create.classify[v]}</b>{' '}
              <span className="small muted">{H.create.classify[`${v}Help`]}</span>
            </label>
          ))}
        </fieldset>
      )}
      <div className="startrow">
        <div className="field">
          <label htmlFor="pname">{M.nameLabel}</label>
          <input
            id="pname"
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={M.namePlaceholder}
            autoComplete="off"
            aria-describedby="pname-hint"
          />
        </div>
        <Button type="submit" variant="primary" disabled={create.isPending}>
          {create.isPending ? M.creating : M.create}
        </Button>
      </div>
      <span className="hint" id="pname-hint">
        {M.nameHint(defaultProjectName(task, new Date()))}
      </span>
      {create.isError && (
        <p role="alert" className="form-error">
          {create.error instanceof ApiError ? create.error.message : M.createFailed}
        </p>
      )}
    </div>
  );

  const cards = (kinds: TaskKind[], experimental: boolean): ReactNode =>
    kinds.map((k) => (
      <Fragment key={k}>
        <label className="taskcard">
          <input
            type="radio"
            name="task"
            value={k}
            checked={card === k}
            onChange={() => setCard(k)}
          />
          <span className="check" aria-hidden="true">
            <CheckIcon size={14} />
          </span>
          <TaskIcon task={k} />
          <span className="t">
            {TASKS[k].title}
            {experimental && (
              <>
                {' '}
                <Pill tone="warn">{H.create.experimental}</Pill>
              </>
            )}
          </span>
          <span className="d">{H.cards[k]}</span>
          <span className="ex">{H.examples[k] ?? TASKS[k].example}</span>
        </label>
        {card === k && attached}
      </Fragment>
    ));

  return (
    <section className="home-block" aria-labelledby="home-create">
      {!first && (
        <div className="home-head">
          <h2 id="home-create">{H.create.title}</h2>
          <p className="muted small">{H.create.lead}</p>
        </div>
      )}
      {first && (
        <h2 id="home-create" className="sr">
          {H.create.title}
        </h2>
      )}
      {/* 서버가 샘플을 알릴 때만 (묶음 사진과 학습 환경이 있는 서버). 사용자마다 하나이고 다시 누르면 같은 프로젝트를 연다. */}
      {sample.data?.available && (
        <div className="sample-line">
          <p className="small muted">{H.sample(sample.data.photoCount || '…')}</p>
          <Button
            size="sm"
            disabled={createSample.isPending}
            aria-busy={createSample.isPending}
            onClick={() =>
              createSample.mutate(undefined, { onSuccess: (p) => navigate(`/p/${p.id}/data`) })
            }
          >
            {createSample.isPending ? H.sampleOpening : M.sampleButton}
          </Button>
          {createSample.error && (
            <FormError>
              {createSample.error instanceof ApiError ? createSample.error.message : H.sampleFailed}
            </FormError>
          )}
        </div>
      )}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          onCreate();
        }}
      >
        <fieldset className="taskcards">
          <legend className="sr">{H.create.group}</legend>
          {cards(main, false)}
        </fieldset>
        {more.length > 0 && (
          <details
            className="more-tasks"
            open={moreOpen || (card !== null && more.includes(card))}
            onToggle={(e) => {
              const open = e.currentTarget.open;
              setMoreOpen(open);
              // 접으면 그 안에서 고른 유형도 놓는다 (보이지 않는 선택으로 시작하지 않게).
              if (!open && card !== null && more.includes(card)) setCard(null);
            }}
          >
            <summary>{H.create.more}</summary>
            <p className="small muted">{H.create.moreNote}</p>
            <fieldset className="taskcards">
              <legend className="sr">{H.create.more}</legend>
              {cards(more, true)}
            </fieldset>
          </details>
        )}
      </form>
    </section>
  );
}
