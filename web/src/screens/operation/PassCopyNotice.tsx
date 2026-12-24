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
const STATE = { missing: M.stateMissing, waiting: M.stateWaiting, noted: M.stateNoted };

/** 합격인 사진의 사본이 있어야 할 합격 폴더에, 내용이 다른 파일이 있다. 옮길 것은 없다 */
const differs = (item: PassCopyIssue) =>
  item.reason === 'folder_changed_name_taken' && item.place === item.target;

function reason(item: PassCopyIssue) {
  if (differs(item)) return ` · ${M.changedFile}`;
  if (item.state === 'noted')
    return ` · ${
      item.reason === 'stage_left'
        ? M.stage(item.path)
        : item.reason === 'elsewhere'
          ? M.elsewhere
          : M.beside(item.path, item.taken)
    }`;
  const why = item.reason && M.why[item.reason];
  return why ? ` · ${why}` : '';
}

const away = (item: PassCopyIssue) => item.state === 'waiting' && item.reason === 'folder_changed';

/**
 * 합격을 거둔 사진의 사본 가운데 합격 폴더에서 찾지 못한 것과, 현재 판정의 폴더로 아직 옮기지 못한 사본.
 * 합격 폴더에 없던 사본은 부품이 이미 넘어갔을 수 있으므로, 담당자나 관리자가 확인한 내용을
 * 적어야만 알림에서 빠진다. 다른 이름으로 옮긴 사본과 지우지 않은 준비 폴더도 같다(`noted`).
 * 아직 옮기지 못한 사본은 다른 폴더에 그대로 있으므로 기록할 수 없다. 사본을 만든 폴더가 연결되어 있지 않을 때만
 * (`folder_changed`) 기록할 수 있고, 서버는 그 뒤에도 옮기려고 계속 시도한다.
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
  const awayFolders = [...new Set(issues.items.filter(away).map((item) => item.folder))]
    .map((name) => issues.items.filter((item) => away(item) && item.folder === name))
    .filter((items) => items.length > 1);
  const [target, setTarget] = useState<PassCopyIssue[] | null>(null);
  const [note, setNote] = useState('');
  const [blank, setBlank] = useState(false);
  const acknowledge = useMutation({
    mutationFn: (items: PassCopyIssue[]) =>
      api.acknowledgePassCopies(project.id, {
        items: items.map((item) => ({ run: item.run, photoId: item.photoId })),
        note: note.trim(),
      }),
    onSuccess: (_, items) => {
      toast(
        items.every((item) => item.state === 'missing') ? M.acknowledged(items.length) : M.saved,
      );
      setTarget(null);
      setNote('');
    },
    onSettled: () => onChanged(),
  });
  const open = (items: PassCopyIssue[]) => {
    acknowledge.reset();
    setBlank(false);
    setTarget(items);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!target) return;
    if (!note.trim()) {
      setBlank(true);
      return;
    }
    acknowledge.mutate(target);
  };
  const changed =
    acknowledge.error instanceof ApiError && acknowledge.error.code === 'pass_copy_changed';
  const noted = issues.noted ?? 0;
  const shown = issues.missing + issues.waiting + noted;
  const unread = issues.settingsUnreadSince;
  const title =
    issues.missing > 0
      ? M.title
      : issues.waiting > 0
        ? issues.items.some(differs) &&
          issues.items.every((item) => item.state !== 'waiting' || differs(item))
          ? M.titleChanged
          : M.titleWaiting
        : unread
          ? M.titleUnread
          : noted > 0
            ? M.titleNoted
            : M.titleWaiting;
  return (
    <div className="warn" role="group" aria-label={title}>
      <b>{title}</b>
      {unread && <p>{M.unread(operationStamp(unread, clock?.timeZone ?? 'UTC'))}</p>}
      {issues.missing > 0 && <p>{M.missing(issues.missing)}</p>}
      {issues.waiting > 0 && <p>{M.waiting(issues.waiting)}</p>}
      {noted > 0 && <p>{M.noted(noted)}</p>}
      {(issues.moved ?? 0) > 0 && <p className="small">{M.moved(issues.moved ?? 0)}</p>}
      {(issues.acknowledged ?? 0) > 0 && (
        <p className="small">{M.acknowledged(issues.acknowledged ?? 0)}</p>
      )}
      <p className="small">{clock ? overview.today.zone(clock.timeZone, clock.legacy) : 'UTC'}</p>
      <ul aria-label={M.listLabel} hidden={issues.items.length === 0}>
        {issues.items.map((item, index) => (
          // 한 사진의 사본이 여럿일 수 있다 (실시간 검사의 사본과 판정별 복사)
          <li key={`${item.run}-${item.photoId}-${index}`}>
            <strong>{differs(item) ? M.stateNoted : STATE[item.state]}</strong>
            {' · '}
            {M.item(item.name, folder(item), operationStamp(item.at, clock?.timeZone ?? 'UTC'))}
            {' · '}
            {number(item)}
            {item.target && !differs(item) && ` · ${M.way(item.place, item.target)}`}
            {reason(item)}{' '}
            <Link
              className="link"
              to={operatePath(project.id, `inspect/${encodeURIComponent(item.run)}`)}
            >
              {M.link}
            </Link>
            {canAcknowledge && (item.state !== 'waiting' || away(item)) && !target && (
              <>
                {' '}
                <Button size="sm" onClick={() => open([item])}>
                  {M.acknowledge}
                </Button>
              </>
            )}
          </li>
        ))}
      </ul>
      {shown > issues.items.length && (
        <p className="small">{M.more(shown - issues.items.length)}</p>
      )}
      {missing.length + noted > 0 && !canAcknowledge && (
        <p className="small">{noted > 0 ? M.askManagerNoted : M.askManager}</p>
      )}
      {canAcknowledge && missing.length > 1 && !target && (
        <Button size="sm" onClick={() => open(missing)}>
          {M.acknowledgeShown(missing.length)}
        </Button>
      )}
      {canAcknowledge &&
        !target &&
        awayFolders.map(([first, ...others]) => (
          <Button key={first!.folder} size="sm" onClick={() => open([first!, ...others])}>
            {M.acknowledgeAway(folder(first!), others.length + 1)}
          </Button>
        ))}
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
              {blank ? M.noteRequired : target.every(away) ? M.awayHint : M.noteHint}
            </span>
          </div>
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
