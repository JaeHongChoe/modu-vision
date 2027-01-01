import { useMutation } from '../../api/cacheWrite';
import { useId, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, useApi, useInspectionFolders, type Project } from '../../api';
import type { PassCopyIssue, PassCopyIssues } from '../../api/generated';
import { useOperationDay } from '../../api/operationDay';
import { useCopyLists, usePassFolderCopies } from '../../api/withdrawalHooks';
import { copyKey, copyTotal, type Copy, type CopySummary } from '../../api/withdrawalWarnings';
import { Button } from '../../components/Button';
import { useToast } from '../../components/Toast';
import { formatShortId } from '../../domain/format';
import { operationStamp } from '../../domain/operationTime';
import { withdrawal } from '../../messages';
import { field } from '../../messages.field';
import { overview } from '../../messages.operation';
import { outputFolderLabel } from '../inspection/folderNames';
import { operatePath } from './paths';

const M = overview.passCopy;
const STATE: Record<PassCopyIssue['state'], string> = {
  missing: M.stateMissing,
  waiting: M.stateWaiting,
  released: M.stateReleased,
  unconfirmed: M.stateUnconfirmed,
  unclear: M.stateUnclear,
  found: M.stateFound,
  elsewhere: M.stateElsewhere,
  foreign: M.stateForeign,
  replaced: M.stateReplaced,
  unlisted: M.stateUnlisted,
  noted: M.stateNoted,
};
/** 서버가 옮길 수 없어, 사람이 꺼냈다고 밝혀야 기록할 수 있는 사본 */
const byHand = (item: PassCopyIssue) =>
  item.state === 'released' ||
  item.state === 'unconfirmed' ||
  (item.state === 'found' && item.inPassFolder === true);
/**
 * 사본이 지금 어디에 있고 어디에 있어야 하는지. 서버가 합격 폴더에 남아 있을 수 있다고 센 행에는 다른 폴더를 적지 않는다. 자리를
 * 모르거나 이전 서버가 다른 폴더를 적었으면 알 수 없다고 한다.
 */
const whereabouts = (item: PassCopyIssue) =>
  item.inPassFolder && item.place !== '합격'
    ? M.placeUnknown(item.target)
    : item.state === 'foreign' || item.state === 'unlisted'
      ? null
      : item.state === 'found' || item.state === 'replaced'
        ? item.place === '합격'
          ? M.foundInPlace
          : item.place
            ? M.foundMoved(item.place)
            : M.foundGone
        : item.state === 'elsewhere' && item.place
          ? M.elsewhereWay(item.place)
          : item.target
            ? M.way(item.place, item.target)
            : null;
const stateLabel = (item: Copy) =>
  item.state === 'missing'
    ? item.passFolderMissing === true
      ? M.stateMissingFolder
      : item.passFolderMissing === false
        ? M.stateMissing
        : M.stateMissingUnknown
    : item.folderChanged
      ? M.stateFolderChanged
      : STATE[item.state];

function missingText({ missing, passFolderMissing: absent }: CopySummary) {
  if (absent == null || absent < 0 || absent > missing) return M.missingUnknown(missing);
  return [absent && M.missingFolder(absent), missing > absent && M.missing(missing - absent)]
    .filter(Boolean)
    .join(' ');
}

/**
 * 제목은 사람이 가장 먼저 처리해야 할 일을 말한다. 합격을 거둔 부품이 넘어갔을 수 있는 것, 합격 기록 없이 합격 폴더에
 * 있던 것, 사본의 이름으로 합격 폴더에 있던 다른 파일, 기록에 없는 합격 사본, 합격 사본이 만들어졌는지 모르는 것, 합격
 * 사본이 다른 폴더에 있는 것, 서버가 다시 옮기는 것, 아직 비교하지 못한 것의 순서다.
 */
export function passCopyTitle(issues: CopySummary) {
  if (issues.missing && issues.passFolderMissing == null) return M.titleMissingUnknown;
  if (issues.missing && issues.passFolderMissing) return M.titleMissingFolder;
  if (issues.missing || issues.released || issues.unconfirmed) return M.title;
  if (issues.found) return M.titleFound;
  if (issues.replaced) return M.titleReplaced;
  if (issues.foreign || issues.unlisted) return M.titleUnlisted;
  if (issues.unclear) return M.titleUnclear;
  if (issues.elsewhere) return M.titleElsewhere;
  if (issues.noted) return M.titleNoted;
  if (issues.waiting) return M.titleWaiting;
  if (issues.settingsUnreadSince) return M.titleUnread;
  if (issues.notCompared) return M.titleNotCompared;
  return M.titleWaiting;
}
export const passCopyCount = copyTotal;

/**
 * 합격 폴더에 남아 있을 수 있는 사본의 수. 화면 위의 틀이 그 수를 제목에 적으면 되풀이하지 않는다. 제목에 적지 않는 때에는 알림을
 * 접어도 보이도록 NoticeGroup이 접힌 줄 아래에 둔다. 답이 말한 수라도 그대로 적어도 되는지는 틀과 같은 곳에 묻고, 수를 받지
 * 못해도 말없이 지나가지 않는다.
 */
export function usePassFolderLine(projectId: string, issues: PassCopyIssues | null | undefined) {
  const { copies, inTitle, limit } = usePassFolderCopies(useApi(), projectId);
  if (inTitle || !issues?.inPassFolder) return null;
  if (copies) return M.inPassFolder(copies);
  return limit
    ? limit === 'more'
      ? withdrawal.firstList
      : withdrawal.everyList
    : withdrawal.counting;
}

/** 판정별 복사로 만든 파일. 복사할 때마다 합격 폴더가 따로 있어 어느 폴더인지 함께 보여야 한다. */
const ofExport = (item: PassCopyIssue) => !!item.file?.includes('/');

/** 확인 양식이 그 행을 부르는 말. 서버가 만든 사본이 아니거나 그렇다고 할 수 없는 행은 사본이라고 하지 않는다. */
const isCopy = (item: PassCopyIssue) =>
  !(['foreign', 'replaced', 'unlisted', 'noted'] as PassCopyIssue['state'][]).includes(item.state);
const nameOf = (item: PassCopyIssue) => item.name ?? M.unnamed;
const thing = (item: PassCopyIssue) => {
  const file = item.file ?? nameOf(item);
  if (isCopy(item)) return M.thing.copy(nameOf(item));
  if (item.state === 'unlisted') return M.thing.unlisted(file);
  if (item.state === 'noted' && item.reason === 'stage_left') return M.thing.stage(file);
  if (item.state === 'noted' && item.other) return M.thing.beside(file, item.other);
  return M.thing.file(file);
};
export const acknowledgeText = (items: PassCopyIssue[]) =>
  items.every(isCopy) ? M.target(items.map(nameOf), items.length) : M.targetFiles(items.map(thing));

/**
 * 합격을 거둔 사진의 사본 가운데 합격 폴더에서 찾지 못한 것과, 현재 판정의 폴더로 아직 옮기지 못한 사본.
 * 합격 폴더에 없던 사본은 부품이 이미 넘어갔을 수 있으므로, 담당자나 관리자가 확인한 내용을
 * 적어야만 알림에서 빠진다. 아직 옮기지 못한 사본은 다른 폴더에 그대로 있으므로 기록할 수 없다.
 * 등록을 해제한 폴더의 사본과 넣었던 폴더인지 알 수 없는 사본은 사람만 꺼낼 수 있다. 꺼냈다고 따로 표시하고
 * 기록해야 빠진다. 서버가 시작할 때 폴더를 확인하다가 찾은 것(합격 기록 없이 합격 폴더에 있던 사본, 다른 폴더에 있는
 * 합격 사본)도 담당자가 기록할 때까지 남는다. 사람이 처리할 사본이 먼저 나오고, 나머지는 다음 목록에서 모두 볼 수 있다.
 */
export function PassCopyNotice({
  project,
  issues,
  hideTitle = false,
  onChanged,
}: {
  project: Project;
  hideTitle?: boolean;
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
  // 이어 읽은 목록은 합격 취소의 경고와 같은 곳에 적힌다. 그 답이 첫 목록과 맞지 않으면 첫 목록을 새로 읽는 일도 그곳이 정한다.
  const { items, next, rest, stale, failedAt } = useCopyLists(api, project.id, issues);
  const line = usePassFolderLine(project.id, issues);
  const nextPage = useMutation({
    mutationFn: (offset: number) => api.listPassCopies(project.id, offset),
  });
  const missing = items.filter((item) => item.state === 'missing');
  const [target, setTarget] = useState<PassCopyIssue[] | null>(null);
  const [note, setNote] = useState('');
  const [blank, setBlank] = useState(false);
  const [removed, setRemoved] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const removal = !!target?.some(byHand);
  const acknowledge = useMutation({
    mutationFn: (items: PassCopyIssue[]) =>
      api.acknowledgePassCopies(project.id, {
        items: items.map((item) => ({
          run: item.run,
          photoId: item.photoId,
          publication: item.publication ?? null,
          ...(item.finding != null && { finding: item.finding }),
        })),
        note: note.trim(),
        ...(items.some(byHand) && { removed }),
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
  const unsure = issues.unconfirmed ?? 0;
  const unclear = issues.unclear ?? 0;
  const found = issues.found ?? 0;
  const elsewhere = issues.elsewhere ?? 0;
  const foreign = issues.foreign ?? 0;
  const replaced = issues.replaced ?? 0;
  const unlisted = issues.unlisted ?? 0;
  const forPerson = passCopyCount(issues) - issues.waiting;
  const notCompared = issues.notCompared;
  const unread = issues.settingsUnreadSince;
  const title = passCopyTitle(issues);
  return (
    <div className="warn pass-copies" role="group" aria-label={title}>
      {!hideTitle && (
        <>
          <b>{title}</b>
          {line && <p className="op-notice-lead">{line}</p>}
        </>
      )}
      {unread && <p>{M.unread(operationStamp(unread, clock?.timeZone ?? 'UTC'))}</p>}
      {failedAt && (
        <p role="status">
          {M.refreshFailed(operationStamp(failedAt, clock?.timeZone ?? 'UTC', true))}
        </p>
      )}
      {stale ? (
        <p role="status">{M.checkingBody}</p>
      ) : (
        <>
          {released > 0 && <p>{M.released(released)}</p>}
          {unsure > 0 && <p>{M.unconfirmed(unsure)}</p>}
          {issues.missing > 0 && <p>{missingText(issues)}</p>}
          {found > 0 && <p>{M.found(found)}</p>}
          {replaced > 0 && <p>{M.replaced(replaced)}</p>}
          {!!issues.noted && <p>{M.noted(issues.noted)}</p>}
          {unlisted > 0 && <p>{M.unlisted(unlisted)}</p>}
          {foreign > 0 && <p>{M.foreign(foreign)}</p>}
          {unclear > 0 && <p>{M.unclear(unclear)}</p>}
          {elsewhere > 0 && <p>{M.elsewhere(elsewhere)}</p>}
          {issues.waiting > 0 && <p>{M.waiting(issues.waiting)}</p>}
        </>
      )}
      {!stale && notCompared && (
        <>
          <p>{M.notCompared(operationStamp(notCompared.since, clock?.timeZone ?? 'UTC'))}</p>
          <ul aria-label={M.notComparedLabel}>
            {notCompared.folders.map(({ folder: name, reason }) => (
              <li key={name}>
                {M.notComparedFolder(outputFolderLabel(folders.data, name), reason)}
              </li>
            ))}
            {notCompared.inspections > 0 && <li>{M.notComparedRuns(notCompared.inspections)}</li>}
          </ul>
        </>
      )}
      {!stale && (
        <>
          {(issues.folderChanged ?? 0) > 0 && <p>{M.folderChanged(issues.folderChanged ?? 0)}</p>}
          {(issues.moved ?? 0) > 0 && <p className="small">{M.moved(issues.moved ?? 0)}</p>}
          {(issues.acknowledged ?? 0) > 0 && (
            <p className="small">{M.acknowledged(issues.acknowledged ?? 0)}</p>
          )}
        </>
      )}
      <p className="small">{clock ? overview.today.zone(clock.timeZone, clock.legacy) : 'UTC'}</p>
      <ul aria-label={M.listLabel} hidden={items.length === 0}>
        {items.map((item) => (
          // 한 사진의 사본이 여럿일 수 있다 (실시간 검사의 사본과 판정별 복사)
          <li key={copyKey(item)}>
            <strong>{stateLabel(item)}</strong>
            {' · '}
            {item.run
              ? M.item(item.name, folder(item), operationStamp(item.at, clock?.timeZone ?? 'UTC'))
              : M.itemFolder(folder(item), operationStamp(item.at, clock?.timeZone ?? 'UTC'))}
            {item.run && (
              <>
                {' · '}
                {number(item)}
                {whereabouts(item) && ` · ${whereabouts(item)}`}
                {item.state === 'waiting' &&
                  item.reason &&
                  !item.cause &&
                  ` · ${item.reason === 'folder_changed_name_taken' && item.target === '합격' ? M.changedFile : M.why[item.reason]}`}
                {item.cause && ` · ${M.cause[item.cause]}`}{' '}
                <Link
                  className="link"
                  to={operatePath(project.id, `inspect/${encodeURIComponent(item.run)}`)}
                >
                  {M.link}
                </Link>
              </>
            )}
            {canAcknowledge && item.state !== 'waiting' && !target && (
              <>
                {' '}
                <Button size="sm" onClick={() => open([item])}>
                  {byHand(item) ? M.acknowledgeRemoval : M.acknowledge}
                </Button>
              </>
            )}
            {item.state === 'noted' ? (
              <div className="small folder-path">
                {item.reason === 'stage_left'
                  ? M.stage(item.file)
                  : M.beside(item.file, item.other)}
              </div>
            ) : item.finding != null ? (
              item.file &&
              item.place && (
                <div className="small folder-path">
                  {M.lies(folder(item), item.file)}
                  {item.other && (
                    <div>
                      {item.state === 'replaced' ? M.wasNamed(item.other) : M.other(item.other)}
                    </div>
                  )}
                </div>
              )
            ) : (
              (byHand(item) || item.state === 'unclear' || ofExport(item)) &&
              item.file && (
                <div className="small folder-path">
                  {M.file(item.path ?? folder(item), item.file)}
                </div>
              )
            )}
          </li>
        ))}
      </ul>
      {rest > 0 && <p className="small">{M.more(rest)}</p>}
      {next !== null && (
        <div className="op-notice-next">
          <Button size="sm" disabled={nextPage.isPending} onClick={() => nextPage.mutate(next)}>
            {M.next}
          </Button>
        </div>
      )}
      {nextPage.isError && (
        <p role="alert" className="form-error">
          {M.nextFailed}
        </p>
      )}
      {forPerson > 0 && !canAcknowledge && (
        <p className="small">{issues.noted ? M.askManagerNoted : M.askManager}</p>
      )}
      {canAcknowledge && missing.length > 1 && !target && (
        <Button size="sm" onClick={() => open(missing)}>
          {missing.every((item) => item.passFolderMissing === false)
            ? M.acknowledgeShown(missing.length)
            : M.acknowledgeUnlocated(missing.length)}
        </Button>
      )}
      {target && (
        <form onSubmit={submit} aria-label={M.formLabel} noValidate>
          <p className="small">{acknowledgeText(target)}</p>
          {target.map((item) => (
            <p className="small" key={copyKey(item)}>
              {item.run && `${number(item)} · `}
              {folder(item)}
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
