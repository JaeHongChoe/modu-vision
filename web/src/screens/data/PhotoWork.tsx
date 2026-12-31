import * as Dialog from '@radix-ui/react-dialog';
import { useId, useState, type ReactNode } from 'react';
import {
  ApiError,
  isSelectionChanged,
  readAlready,
  saidInOutcome,
  useApi,
  useAssignablePeople,
  useAssignPhotos,
  useExcludedPhotos,
  useExcludePhotos,
  usePurgeExcluded,
  usePendingPhotoWork,
  usePhotoSummary,
  useRestorePhotos,
  useUndoAssignment,
  type PhotoSelection,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { usePageToast, useToast } from '../../components/Toast';
import { formatUnix } from '../../domain/format';
import { anomaly, common } from '../../messages';
import { photoWork as W } from '../../messages.photowork';
import { PhotoOutcomeNotice } from './PhotoOutcomeNotice';
import '../../styles/organize.css';

/** 서버가 한 번에 받는 사진 번호 수 (backend photo_tags.MAX_SELECTED) */
const MAX_IDS = 50_000;

/** 사진 화면의 일괄 작업: 제외(되돌리기 알림), 맡기기(팀 서버). 분류 칸과 자료 정리 막대가 함께 쓴다. */
export interface PhotoWork {
  /** 이 사람이 사진을 제외할 수 있는가 (이름표 작업 권한. 남의 사진은 관리 권한이 있어야 한다) */
  canExclude: boolean;
  /** 팀 서버이고 관리 권한이 있으며 맡길 사람이 있는가 */
  canAssign: boolean;
  busy: boolean;
  progress: string | null;
  /** 고른 사진을 바로 제외하고 `되돌리기` 알림을 띄운다 */
  exclude: (
    ids: string[],
    revisions: Record<string, number>,
    after?: () => void,
    afterLoss?: () => void,
  ) => void;
  /** 조건에 맞는 사진 모두를 확인한 뒤 제외한다 */
  excludeMatches: (selection: PhotoSelection, count: number) => void;
  /** 맡기기 창을 연다 */
  assign: (selection: PhotoSelection, count: number, after?: () => void) => void;
}

const errorText = (err: unknown, fallback: string) =>
  err instanceof ApiError ? err.message : fallback;

export function usePhotoWork(
  projectId: string,
  project: Project | undefined,
): { work: PhotoWork | null; dialogs: ReactNode } {
  const organize = useApi().organize;
  const toast = usePageToast();
  const actions = project?.access?.actions;
  const label = actions?.includes('label') ?? true;
  const manage = actions?.includes('manage') ?? true;
  const people = useAssignablePeople(projectId, Boolean(project) && manage);
  const pending = usePendingPhotoWork(projectId);
  const busy = Boolean(pending);
  const excludeM = useExcludePhotos(projectId);
  const restoreM = useRestorePhotos(projectId);
  const assignM = useAssignPhotos(projectId);
  const undoM = useUndoAssignment(projectId);
  const [confirm, setConfirm] = useState<{ selection: PhotoSelection; count: number } | null>(null);
  const [assigning, setAssigning] = useState<{
    selection: PhotoSelection;
    count: number;
    after?: () => void;
  } | null>(null);

  const summary = usePhotoSummary(projectId, assigning?.selection ?? {}, !!assigning);
  if (!organize) return { work: null, dialogs: null };

  const exclude = (
    selection: PhotoSelection & { revisions?: Record<string, number> },
    count: number,
    after?: () => void,
    afterLoss?: () => void,
  ) => {
    if (busy || count === 0) return;
    if ((selection.ids?.length ?? 0) > MAX_IDS) return toast(W.bulk.excludeTooMany(MAX_IDS));
    excludeM.mutate(
      { selection, count },
      {
        onSuccess: (r) => {
          after?.();
          toast(W.bulk.excluded(r.excluded.length), {
            label: W.bulk.undo,
            run: () =>
              restoreM.mutate(
                { ids: r.excluded, revisions: r.revisions },
                {
                  onSuccess: (back) => toast(W.bulk.undone(back.restored.length)),
                  onError: (err) => {
                    if (!saidInOutcome(err)) toast(errorText(err, W.bulk.undoFailed));
                  },
                },
              ),
          });
        },
        onError: (err) => {
          // 제외 성공을 단정하지 않고 같은 사진들의 현재 수만 확인한다.
          if (readAlready(err)) afterLoss?.();
          if (!saidInOutcome(err)) toast(errorText(err, W.bulk.excludeFailed));
        },
      },
    );
  };

  const undoAssign = (undoRevision: string, count: number) =>
    undoM.mutate(
      { undoRevision, count },
      {
        onSuccess: () => toast(W.bulk.assignUndone),
        onError: (error) => toast(errorText(error, W.bulk.assignUndoFailed)),
      },
    );

  const list = people.data ?? null;
  const work: PhotoWork = {
    canExclude: label,
    canAssign: manage && Boolean(list && list.length > 0),
    busy,
    progress: pending ? W.bulk.progress[pending.task](pending.count) : null,
    exclude: (ids, revisions, after, afterLoss) =>
      exclude({ ids, revisions }, ids.length, after, afterLoss),
    excludeMatches: (selection, count) => {
      if (busy) return;
      if (count > MAX_IDS) return toast(W.bulk.excludeTooMany(MAX_IDS));
      setConfirm({ selection, count });
    },
    assign: (selection, count, after) => {
      if (!busy) {
        assignM.reset();
        setAssigning({ selection, count, after });
      }
    },
  };

  const dialogs = (
    <>
      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={W.bulk.excludeTitle(confirm?.count ?? 0)}
        body={W.bulk.excludeBody}
        keepLabel={common.cancel}
        confirmLabel={W.bulk.excludeConfirm}
        onConfirm={() => {
          if (confirm) exclude(confirm.selection, confirm.count);
          setConfirm(null);
        }}
      />
      {assigning && (
        <AssignDialog
          count={assigning.count}
          notice={
            assignM.error instanceof ApiError && assignM.error.code === 'assignment_increased'
              ? assignM.error.message
              : undefined
          }
          assignments={
            summary.isFetching || summary.isError ? undefined : summary.data?.assignmentCounts
          }
          failed={summary.isError || (!!summary.data && summary.data.photos !== assigning.count)}
          retry={() => void summary.refetch()}
          people={list ?? []}
          busy={busy}
          onClose={() => setAssigning(null)}
          onAssign={(person, name, expectedAssigned) => {
            const { selection, after, count } = assigning;
            assignM.mutate(
              {
                selection: {
                  ...selection,
                  selectionRevision: summary.data?.selectionRevision ?? selection.selectionRevision,
                },
                person,
                count,
                expectedAssigned,
              },
              {
                onSuccess: (r) => {
                  setAssigning(null);
                  after?.();
                  const changed = r.previous.reduce((n, g) => n + g.ids.length, 0);
                  if (!changed) return toast(W.bulk.assignUnchanged);
                  const revision = r.undoRevision;
                  toast(
                    person ? W.bulk.assigned(r.photos, name) : W.bulk.unassigned(r.photos),
                    revision
                      ? { label: W.bulk.undo, run: () => undoAssign(revision, changed) }
                      : undefined,
                  );
                },
                onError: (err) => {
                  if (isSelectionChanged(err)) setAssigning(null);
                  if (err instanceof ApiError && err.code === 'assignment_increased')
                    return void summary.refetch();
                  toast(errorText(err, W.bulk.assignFailed));
                },
              },
            );
          }}
        />
      )}
    </>
  );
  return { work, dialogs };
}

function AssignDialog({
  assignments,
  failed,
  retry,
  notice,
  count,
  people,
  busy,
  onClose,
  onAssign,
}: {
  count: number;
  people: { value: string; name: string }[];
  busy: boolean;
  onClose: () => void;
  assignments?: Record<string, number>;
  notice?: string;
  failed: boolean;
  retry: () => void;
  onAssign: (person: string | null, name: string, assigned: number) => void;
}) {
  const id = useId();
  const [person, setPerson] = useState('');
  const NONE = '\u0000none';
  const assigned = Object.entries(assignments ?? {}).reduce(
    (sum, [who, n]) => sum + (who === person ? 0 : n),
    0,
  );
  const disabled = busy || failed || !assignments || !person;
  const chosen = people.find((p) => p.value === person);
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="dialog-base modal" aria-describedby={`${id}-lead`}>
          <form
            className="modal-in"
            onSubmit={(e) => {
              e.preventDefault();
              if (disabled) return;
              if (person === NONE) onAssign(null, '', assigned);
              else if (chosen) onAssign(chosen.value, chosen.name, assigned);
            }}
          >
            <Dialog.Title asChild>
              <h2>{W.bulk.assignTitle(count)}</h2>
            </Dialog.Title>
            <p id={`${id}-lead`}>{person === NONE ? W.bulk.unassignLead : W.bulk.assignLead}</p>
            {people.length === 0 ? (
              <p className="small muted">{W.bulk.noPeople}</p>
            ) : (
              <label className="work-field" htmlFor={`${id}-person`}>
                <span className="flabel">{W.bulk.assignPerson}</span>
                <select
                  id={`${id}-person`}
                  className="select"
                  value={person}
                  disabled={busy}
                  onChange={(e) => setPerson(e.target.value)}
                  required
                >
                  <option value="" disabled>
                    {W.bulk.assignPerson}
                  </option>
                  {people.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.name}
                    </option>
                  ))}
                  <option value={NONE}>{W.bulk.assignNone}</option>
                </select>
              </label>
            )}
            {notice && (
              <p className="form-error" role="alert">
                {notice}
              </p>
            )}
            {failed ? (
              <p role="alert">
                선택한 사진과 담당자를 다시 확인하십시오.{' '}
                <Button onClick={retry}>{common.retry}</Button>
              </p>
            ) : (
              person &&
              assignments && (
                <p role="status">
                  {person === NONE ? '맡은 사람이 있는 사진' : '다른 사람이 맡은 사진'} {assigned}장
                </p>
              )
            )}
            {busy && <p role="status">{W.bulk.progress.assign(count)}</p>}
            <div className="modal-acts">
              <Dialog.Close asChild>
                <Button>{common.cancel}</Button>
              </Dialog.Close>
              <Button type="submit" variant="primary" disabled={disabled}>
                {person === NONE ? W.bulk.assignNone : W.bulk.assignConfirm}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** 도구 → 제외한 사진: 제외한 사진을 보고 되돌리거나(이름표 작업 권한) 영구 삭제한다(관리 권한). */
export function ExcludedPanel({ projectId, project }: { projectId: string; project: Project }) {
  const toast = useToast();
  const manage = project.access?.actions.includes('manage') ?? true;
  const page = useExcludedPhotos(projectId, true);
  const pending = usePendingPhotoWork(projectId);
  const restore = useRestorePhotos(projectId);
  const purge = usePurgeExcluded(projectId);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [failure, setFailure] = useState('');
  const fail = (err: unknown, fallback: string) =>
    setFailure(saidInOutcome(err) ? '' : errorText(err, fallback));
  const [confirmPurge, setConfirmPurge] = useState<Record<string, number> | null>(null);
  const items = page.data?.pages.flatMap((p) => p.items) ?? [];
  const total = page.data?.pages[0]?.total ?? 0;
  const ids = [...picked].filter((id) => items.some((i) => i.id === id));
  const revisions = Object.fromEntries(
    items.filter((p) => picked.has(p.id)).map((p) => [p.id, p.revision]),
  );
  const toggle = (id: string) =>
    setPicked((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (page.isPending) return <p className="muted">{common.loading}</p>;
  if (page.isError)
    return (
      <p className="form-error">
        {common.loadFailedTitle}{' '}
        <LinkButton onClick={() => void page.refetch()}>{common.retry}</LinkButton>
      </p>
    );
  return (
    <div className="excluded">
      <p className="muted">{W.excluded.lead}</p>
      <PhotoOutcomeNotice projectId={projectId} />
      {failure && (
        <p role="alert" className="form-error">
          {failure}
        </p>
      )}
      {items.length === 0 ? (
        <p role="status">{W.excluded.empty}</p>
      ) : (
        <>
          <div className="excluded-head">
            <b>{W.excluded.count(total)}</b>
            {ids.length > 0 && <span className="muted">{W.excluded.selected(ids.length)}</span>}
            <span className="sp" />
            <LinkButton
              disabled={Boolean(pending)}
              onClick={() =>
                setPicked(ids.length === items.length ? new Set() : new Set(items.map((i) => i.id)))
              }
            >
              {ids.length === items.length ? W.excluded.clear : W.excluded.selectAll}
            </LinkButton>
          </div>
          <ul className="excluded-list">
            {items.map((item) => (
              <li key={item.id}>
                <label className="excluded-item">
                  <input
                    type="checkbox"
                    checked={picked.has(item.id)}
                    disabled={Boolean(pending) || (!item.canRestore && !manage)}
                    onChange={() => toggle(item.id)}
                  />
                  {item.inputIssue ? (
                    <span className="small">{W.format.thumbnail}</span>
                  ) : (
                    <img src={item.thumbnailUrl} alt="" loading="lazy" />
                  )}
                  <span className="excluded-text">
                    <span className="mono excluded-name">{item.name}</span>
                    {item.inputIssue && (
                      <span className="small">{W.format.reason[item.inputIssue]}</span>
                    )}
                    <span className="small muted">
                      {project.task === 'anomaly' &&
                      (item.label === 'good' || item.label === 'defect')
                        ? anomaly[item.label]
                        : (item.label ?? W.excluded.noLabel)}{' '}
                      · {W.excluded.by(item.excludedBy ?? null, formatUnix(item.excludedAt))}
                    </span>
                    {!item.canRestore && (
                      <span className="small muted">{W.excluded.cannotRestore}</span>
                    )}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {page.hasNextPage && (
            <Button
              size="sm"
              disabled={page.isFetchingNextPage}
              onClick={() => void page.fetchNextPage()}
            >
              {W.excluded.more}
            </Button>
          )}
          <div className="row acts excluded-acts">
            {pending && (
              <span className="small" role="status">
                {W.bulk.progress[pending.task](pending.count)}
              </span>
            )}
            <Button
              variant="primary"
              disabled={ids.length === 0 || Boolean(pending)}
              onClick={() =>
                restore.mutate(
                  { ids, revisions },
                  {
                    onSuccess: (r) => {
                      setFailure('');
                      setPicked(new Set());
                      toast(
                        r.labelsAdded.length
                          ? `${W.excluded.restored(r.restored.length)} ${W.excluded.labelsAdded(r.labelsAdded)}`
                          : W.excluded.restored(r.restored.length),
                      );
                    },
                    onError: (err) => fail(err, W.excluded.restoreFailed),
                  },
                )
              }
            >
              {W.excluded.restore}
            </Button>
            {manage && (
              <Button
                variant="danger"
                disabled={ids.length === 0 || Boolean(pending)}
                onClick={() => setConfirmPurge(revisions)}
              >
                {W.excluded.purge}
              </Button>
            )}
          </div>
        </>
      )}
      <ConfirmDialog
        open={!!confirmPurge}
        onOpenChange={(open) => !open && setConfirmPurge(null)}
        title={W.excluded.purgeTitle(Object.keys(confirmPurge ?? {}).length)}
        body={W.excluded.purgeBody}
        keepLabel={common.cancel}
        confirmLabel={W.excluded.purgeConfirm}
        onConfirm={() =>
          confirmPurge &&
          purge.mutate(
            { ids: Object.keys(confirmPurge), revisions: confirmPurge },
            {
              onSuccess: (r) => {
                setFailure('');
                setPicked(new Set());
                toast(W.excluded.purged(r.deleted.length));
              },
              onError: (err) => fail(err, W.excluded.purgeFailed),
            },
          )
        }
      />
    </div>
  );
}
