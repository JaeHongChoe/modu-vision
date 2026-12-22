import { useId, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, useApi, useInspectionFolders, type Project } from '../../api';
import type { PassCopyIssue, PassCopyIssues } from '../../api/generated';
import { useOperationDay } from '../../api/operationDay';
import { Button } from '../../components/Button';
import { useToast } from '../../components/Toast';
import { formatShortId } from '../../domain/format';
import { operationStamp } from '../../domain/operationTime';
import { field } from '../../messages.field';
import { overview } from '../../messages.operation';
import { outputFolderLabel } from '../inspection/folderNames';
import { operatePath } from './paths';

const M = overview.passCopy;

/**
 * 합격을 거둔 사진의 사본 가운데 합격 폴더에서 찾지 못했거나 아직 옮기지 못한 것.
 * 합격 폴더에 없던 사본은 부품이 이미 넘어갔을 수 있으므로, 담당자나 관리자가 확인한 내용을
 * 적어야만 알림에서 빠진다. 아직 옮기지 못한 사본은 합격 폴더에 그대로 있으므로 기록할 수 없다.
 * 등록을 해제한 폴더의 사본은 사람만 꺼낼 수 있다. 꺼냈다고 따로 표시하고 기록해야 빠진다.
 */
export function PassCopyNotice({
  project,
  issues,
  onChanged,
}: {
  project: Project;
  issues: PassCopyIssues;
  onChanged: () => unknown;
}) {
  const api = useApi();
  const toast = useToast();
  const folders = useInspectionFolders(project.id);
  const calendar = useOperationDay(project.id);
  const clock = calendar.error ? null : calendar.data;
  const folder = (item: PassCopyIssue) => outputFolderLabel(folders.data, item.folder);
  const number = (item: PassCopyIssue) =>
    field.send.selection(formatShortId(item.run), String(item.photoId));
  const noteId = useId();
  const canAcknowledge = project.access?.actions.includes('manage') ?? true;
  const missing = issues.items.filter((item) => item.state === 'missing');
  const [target, setTarget] = useState<PassCopyIssue[] | null>(null);
  const [note, setNote] = useState('');
  const [blank, setBlank] = useState(false);
  const [removed, setRemoved] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const removal = !!target?.some((item) => item.state === 'released');
  const acknowledge = useMutation({
    mutationFn: (items: PassCopyIssue[]) =>
      api.acknowledgePassCopies(project.id, {
        items: items.map((item) => ({ run: item.run, photoId: item.photoId })),
        note: note.trim(),
        ...(items.some((item) => item.state === 'released') && { removed }),
      }),
    onSuccess: (_, items) => {
      toast(M.acknowledged(items.length));
      setTarget(null);
      setNote('');
    },
    onSettled: () => onChanged(),
  });
  const open = (items: PassCopyIssue[]) => {
    acknowledge.reset();
    setBlank(false);
    setRemoved(false);
    setUnconfirmed(false);
    setTarget(items);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!target) return;
    setBlank(!note.trim());
    setUnconfirmed(removal && !removed);
    if (!note.trim() || (removal && !removed)) return;
    acknowledge.mutate(target);
  };
  const changed =
    acknowledge.error instanceof ApiError && acknowledge.error.code === 'pass_copy_changed';
  const released = issues.released ?? 0;
  const shown = issues.missing + issues.waiting + released;
  return (
    <div className="warn" role="group" aria-label={M.title}>
      <b>{M.title}</b>
      {released > 0 && <p>{M.released(released)}</p>}
      {issues.missing > 0 && <p>{M.missing(issues.missing)}</p>}
      {issues.waiting > 0 && <p>{M.waiting(issues.waiting)}</p>}
      {(issues.folderChanged ?? 0) > 0 && <p>{M.folderChanged(issues.folderChanged ?? 0)}</p>}
      {(issues.moved ?? 0) > 0 && <p className="small">{M.moved(issues.moved ?? 0)}</p>}
      {(issues.acknowledged ?? 0) > 0 && (
        <p className="small">{M.acknowledged(issues.acknowledged ?? 0)}</p>
      )}
      <p className="small">{clock ? overview.today.zone(clock.timeZone, clock.legacy) : 'UTC'}</p>
      <ul aria-label={M.listLabel}>
        {issues.items.map((item) => (
          <li key={`${item.run}-${item.photoId}`}>
            <strong>
              {item.state === 'missing'
                ? M.stateMissing
                : item.state === 'released'
                  ? M.stateReleased
                  : item.folderChanged
                    ? M.stateFolderChanged
                    : M.stateWaiting}
            </strong>
            {' · '}
            {M.item(item.name, folder(item), operationStamp(item.at, clock?.timeZone ?? 'UTC'))}
            {' · '}
            {number(item)}{' '}
            <Link
              className="link"
              to={operatePath(project.id, `inspect/${encodeURIComponent(item.run)}`)}
            >
              {M.link}
            </Link>
            {canAcknowledge && item.state !== 'waiting' && !target && (
              <>
                {' '}
                <Button size="sm" onClick={() => open([item])}>
                  {item.state === 'released' ? M.acknowledgeRemoval : M.acknowledge}
                </Button>
              </>
            )}
            {item.state === 'released' && item.file && (
              <div className="small folder-path">
                {M.file(item.path ?? folder(item), item.file)}
              </div>
            )}
          </li>
        ))}
      </ul>
      {shown > issues.items.length && (
        <p className="small">{M.more(shown - issues.items.length)}</p>
      )}
      {missing.length + released > 0 && !canAcknowledge && <p className="small">{M.askManager}</p>}
      {canAcknowledge && missing.length > 1 && !target && (
        <Button size="sm" onClick={() => open(missing)}>
          {M.acknowledgeShown(missing.length)}
        </Button>
      )}
      {target && (
        <form onSubmit={submit} aria-label={M.formLabel} noValidate>
          <p className="small">
            {M.target(
              target.map((item) => item.name ?? M.unnamed),
              target.length,
            )}
          </p>
          {target.map((item) => (
            <p className="small" key={`${item.run}-${item.photoId}`}>
              {number(item)} · {folder(item)}
            </p>
          ))}
          <div className="field">
            <label className="flabel" htmlFor={noteId}>
              {M.noteLabel}
            </label>
            <textarea
              id={noteId}
              className="input"
              rows={2}
              maxLength={500}
              required
              aria-invalid={blank}
              aria-describedby={`${noteId}-hint`}
              value={note}
              onChange={(event) => {
                setNote(event.target.value);
                setBlank(false);
              }}
            />
            <span id={`${noteId}-hint`} className={blank ? 'form-error' : 'hint'}>
              {blank ? M.noteRequired : M.noteHint}
            </span>
          </div>
          {removal && (
            <div className="field">
              <label className="check">
                <input
                  type="checkbox"
                  checked={removed}
                  aria-invalid={unconfirmed}
                  aria-describedby={unconfirmed ? `${noteId}-removal` : undefined}
                  onChange={(event) => {
                    setRemoved(event.target.checked);
                    setUnconfirmed(false);
                  }}
                />
                {M.removalLabel}
              </label>
              {unconfirmed && (
                <span id={`${noteId}-removal`} className="form-error">
                  {M.removalRequired}
                </span>
              )}
            </div>
          )}
          {acknowledge.isError && (
            <p role="alert" className="form-error">
              {changed ? M.changed : M.failed}
            </p>
          )}
          <div className="row">
            <Button type="submit" disabled={acknowledge.isPending}>
              {M.submit}
            </Button>
            <Button
              variant="ghost"
              disabled={acknowledge.isPending}
              onClick={() => setTarget(null)}
            >
              {M.cancel}
            </Button>
            {acknowledge.isPending && <span role="status">{M.saving}</span>}
          </div>
        </form>
      )}
    </div>
  );
}
