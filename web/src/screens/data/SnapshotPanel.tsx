import { useId, useState } from 'react';
import {
  ApiError,
  useCreateSnapshot,
  useDeleteSnapshot,
  useExportSnapshot,
  useSnapshotDiff,
  useSnapshots,
  type DataSnapshot,
} from '../../api';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { saveBlob } from '../../domain/download';
import { formatUnix } from '../../domain/format';
import type { SnapshotScope } from '../../domain/organize';
import { common } from '../../messages';
import { organize as M } from '../../messages.organize';

/**
 * 저장한 시점 서랍: 이름 붙여 만들기, 목록, 지금과 비교(추가·삭제·바뀜 수와 해당 사진 보기), 사진 목록 CSV, 지우기.
 * 저장한 시점은 기록일 뿐 학습이나 판정에 쓰이지 않는다.
 */
export function SnapshotPanel({
  projectId,
  canCreate,
  canDelete,
  onShow,
}: {
  projectId: string;
  canCreate: boolean;
  canDelete: boolean;
  /** 비교 결과의 사진을 화면에서 본다 (조건을 걸고 서랍을 닫는다) */
  onShow: (snapshotId: string, scope: SnapshotScope) => void;
}) {
  const id = useId();
  const toast = useToast();
  const list = useSnapshots(projectId);
  const create = useCreateSnapshot(projectId);
  const remove = useDeleteSnapshot(projectId);
  const exporter = useExportSnapshot(projectId);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<DataSnapshot | null>(null);

  const submit = () => {
    if (!name.trim()) return setError(M.snapshot.name);
    create.mutate(
      { name: name.trim(), note: note.trim() || null },
      {
        onSuccess: (s) => {
          toast(M.snapshot.created(s.name));
          setName('');
          setNote('');
          setError(null);
        },
        onError: (e) => setError(e instanceof ApiError ? e.message : M.snapshot.createFailed),
      },
    );
  };

  return (
    <div className="organize-form">
      <p className="small muted">{M.snapshot.lead}</p>
      {canCreate ? (
        <form
          className="organize-group snapshot-create"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label htmlFor={`${id}-name`} className="organize-cap">
            {M.snapshot.name}
          </label>
          <input
            id={`${id}-name`}
            className="input"
            maxLength={60}
            required
            placeholder={M.snapshot.namePlaceholder}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <label htmlFor={`${id}-note`} className="organize-cap">
            {M.snapshot.note}
          </label>
          <input
            id={`${id}-note`}
            className="input"
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {error && <FormError>{error}</FormError>}
          <div className="row acts">
            <Button type="submit" variant="primary" disabled={create.isPending}>
              {create.isPending ? M.snapshot.creating : M.snapshot.create}
            </Button>
          </div>
        </form>
      ) : (
        <p className="small muted">{M.snapshot.readOnly}</p>
      )}

      <h3 className="h4">{M.snapshot.listTitle}</h3>
      {list.isLoading ? (
        <p role="status" className="small muted">
          {common.loading}
        </p>
      ) : list.isError || list.isPaused ? (
        <>
          <FormError>{M.snapshot.listFailed}</FormError>
          <Button disabled={list.isFetching} onClick={() => void list.refetch()}>
            {common.retry}
          </Button>
        </>
      ) : !list.data?.length ? (
        <p className="small muted">{M.snapshot.empty}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table snapshot-table">
            <thead>
              <tr>
                <th scope="col">{M.snapshot.head.name}</th>
                <th scope="col">{M.snapshot.head.created}</th>
                <th scope="col" className="num">
                  {M.snapshot.head.photos}
                </th>
                <th scope="col">{M.snapshot.head.labels}</th>
                <th scope="col">
                  <span className="sr">{M.snapshot.head.actions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((s) => (
                <SnapshotRow
                  key={s.id}
                  snapshot={s}
                  projectId={projectId}
                  open={open === s.id}
                  onToggle={() => setOpen((o) => (o === s.id ? null : s.id))}
                  onShow={(scope) => onShow(s.id, scope)}
                  onDownload={() =>
                    exporter.mutate(s.id, {
                      onSuccess: ({ blob, filename }) => saveBlob(blob, filename),
                      onError: () => toast(M.snapshot.downloadFailed),
                    })
                  }
                  onDelete={canDelete ? () => setConfirm(s) : undefined}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!canDelete && (list.data?.length ?? 0) > 0 && (
        <p className="small muted">{M.snapshot.manageOnly}</p>
      )}
      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(o) => {
          if (!o) setConfirm(null);
        }}
        title={confirm ? M.snapshot.removeTitle(confirm.name) : ''}
        body={M.snapshot.removeBody}
        keepLabel={common.cancel}
        confirmLabel={M.snapshot.removeConfirm}
        onConfirm={() => {
          if (!confirm) return;
          remove.mutate(confirm.id, {
            onSuccess: () => {
              toast(M.snapshot.removed);
              if (open === confirm.id) setOpen(null);
            },
            onError: (e) => toast(e instanceof ApiError ? e.message : M.snapshot.removeFailed),
          });
          setConfirm(null);
        }}
      />
    </div>
  );
}

function SnapshotRow({
  snapshot: s,
  projectId,
  open,
  onToggle,
  onShow,
  onDownload,
  onDelete,
}: {
  snapshot: DataSnapshot;
  projectId: string;
  open: boolean;
  onToggle: () => void;
  onShow: (scope: SnapshotScope) => void;
  onDownload: () => void;
  onDelete: (() => void) | undefined;
}) {
  const diff = useSnapshotDiff(projectId, open ? s.id : null);
  const d = diff.data?.diff;
  const labels = Object.entries(s.summary.labels);
  return (
    <>
      <tr>
        <th scope="row">
          {s.name}
          {s.note && <span className="small muted block">{M.snapshot.noteLine(s.note)}</span>}
        </th>
        <td>
          {formatUnix(s.created)}
          <span className="small muted block">{s.author ?? M.snapshot.unknownAuthor}</span>
        </td>
        <td className="num">{M.snapshot.count(s.summary.total)}</td>
        <td className="small snapshot-labels">
          {labels.length
            ? labels.map(([label, count]) => (
                <span className="block" key={label}>
                  {M.snapshot.labelCount(label, count)}
                </span>
              ))
            : '—'}
        </td>
        <td>
          <div className="snapshot-acts">
            <Button size="sm" aria-expanded={open} onClick={onToggle}>
              {open ? M.snapshot.hide : M.snapshot.compare}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              aria-label={M.snapshot.downloadAria(s.name)}
              onClick={onDownload}
            >
              {M.snapshot.download}
            </Button>
            {onDelete && (
              <Button
                size="sm"
                variant="ghost"
                aria-label={M.snapshot.removeAria(s.name)}
                onClick={onDelete}
              >
                {M.snapshot.remove}
              </Button>
            )}
          </div>
        </td>
      </tr>
      {open && (
        <tr className="snapshot-diff">
          <td colSpan={5}>
            <p className="small">
              <b>{M.snapshot.diffTitle(s.name)}</b>
            </p>
            {diff.isFetching ? (
              <p className="small muted" role="status">
                {M.snapshot.diffLoading}
              </p>
            ) : diff.isError || diff.isPaused || !d ? (
              <>
                <FormError>{M.snapshot.diffFailed}</FormError>
                <Button size="sm" onClick={() => void diff.refetch()}>
                  {common.retry}
                </Button>
              </>
            ) : (
              <>
                <dl className="snapshot-counts">
                  {(['added', 'removed', 'changed', 'infoChanged', 'unchanged'] as const).map(
                    (k) => (
                      <div key={k}>
                        <dt>{M.snapshot.diff[k]}</dt>
                        <dd>{M.snapshot.count(d[k])}</dd>
                      </div>
                    ),
                  )}
                </dl>
                <div className="snapshot-acts">
                  <Button size="sm" onClick={() => onShow('in')}>
                    {M.snapshot.show.in}
                  </Button>
                  <Button size="sm" disabled={!d.added} onClick={() => onShow('added')}>
                    {M.snapshot.show.added}
                  </Button>
                  <Button size="sm" disabled={!d.changed} onClick={() => onShow('changed')}>
                    {M.snapshot.show.changed}
                  </Button>
                  <Button size="sm" disabled={!d.infoChanged} onClick={() => onShow('infoChanged')}>
                    {M.snapshot.show.infoChanged}
                  </Button>
                </div>
                <p className="small muted">{M.snapshot.comparisonNote}</p>
                {d.removed > 0 && <p className="small muted">{M.snapshot.removedNote}</p>}
              </>
            )}
          </td>
        </tr>
      )}
    </>
  );
}
