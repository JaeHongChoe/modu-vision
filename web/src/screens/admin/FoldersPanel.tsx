import {
  Fragment,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  type TextareaHTMLAttributes,
} from 'react';
import {
  ApiError,
  useAddServerFolder,
  useCanAdminister,
  useConfirmServerFolder,
  useReleaseServerFolder,
  useRemoveServerFolder,
  useRenameServerFolder,
  useServerFolders,
  WithdrawnCopiesRemain,
  type RegisteredFolder,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { LoadingBlock } from '../../components/StateMessage';
import { ActionMessage, ReadFailure } from '../StorageReadNotice';
import { actionProblem } from '../../api/storageWarning';
import { folderList, checkReceipt, type Receipt } from './folderList';
import { AllowedFolders } from './AllowedFolders';
import { WithdrawnCopies } from './WithdrawnCopies';
import {
  folderDestination,
  folderNameKey,
  folderNameProblem,
} from '../../domain/serverFolderNames';
import { Pill } from '../../components/Tag';
import { admin as A } from '../../messages.admin';
import { serverFolders as F } from '../../messages.inspect';

const M = A.folders;
const emptyForm = { name: '', input: '', output: '', outputName: '' };
function FolderProblem({ error }: { error: unknown }) {
  const admin = useCanAdminister();
  const message =
    error instanceof ApiError
      ? error.code === 'folder_outside_roots'
        ? M.outsideAllowed
        : error.message
      : M.failedAction;
  return <ActionMessage problem={actionProblem(error, message)} admin={admin} />;
}

function reveal(node: HTMLElement | null) {
  if (!node) return;
  node.focus({ preventScroll: true });
  node.scrollIntoView({ block: 'center' });
}

function readableName(name: string) {
  if (folderNameProblem(name) !== 'unsafeName' && name.trim()) return name;
  const key = folderNameKey(name);
  return key && !folderNameProblem(key) ? key : null;
}

// 한 줄 입력란에 붙여 넣으면 줄바꿈은 공백이 되고 길이 제한을 넘는 글자는 잘린다.
// 여러 줄을 그대로 받아 검사하고, 조합이 끝난 뒤의 Enter는 원래처럼 제출한다.
function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
  if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }
}

function NameField({
  id,
  label,
  inputRef,
  error,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  id: string;
  label: string;
  inputRef?: Ref<HTMLTextAreaElement>;
  error?: string;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea
        {...props}
        id={id}
        ref={inputRef}
        className={props.className ?? 'input folder-entry'}
        rows={1}
        wrap={error ? 'soft' : 'off'}
        onKeyDown={submitOnEnter}
        aria-invalid={!!error}
        aria-describedby={error ? id + '-error' : undefined}
      />
      {error && (
        <span className="form-error" role="alert" id={id + '-error'}>
          {error}
        </span>
      )}
    </div>
  );
}

function renameNotice(before: RegisteredFolder, after: RegisteredFolder) {
  const nameChanged = before.name !== after.name;
  const copyChanged = (before.outputName ?? null) !== (after.outputName ?? null);
  if (nameChanged) return copyChanged ? M.bothRenamed : M.renamed(after.name);
  if (!copyChanged) return M.unchanged;
  return after.outputName
    ? M.copyRenamed(after.outputName)
    : M.copyReset(F.outputFallback(after.name));
}

function pathIssue(path: string) {
  if (/[\p{Cc}\u2028\u2029]/u.test(path)) return M.pathLine;
  if (path.trim() !== path) return M.pathSpace;
  if (path.length > 4096 && Array.from(path).length > 4096) return M.pathLength;
  return undefined;
}

function visiblePath(path: string) {
  return path.trimEnd() === path ? path : path + '/';
}

// 등록 직후 연결이 끊겨 목록과 대조할 때만, 서버의 Path와 같이 끝의 /와 현재 폴더 표기를 뺀다.
function storedPath(path: string | null) {
  if (!path?.startsWith('/') || path.startsWith('//')) return path;
  return (
    '/' +
    path
      .split('/')
      .filter((part) => part && part !== '.')
      .join('/')
  );
}

function refreshReason(error: unknown) {
  if (!error) return null;
  if (
    !(error instanceof ApiError) ||
    error.code === 'unreachable' ||
    error.code.startsWith('http-5')
  )
    return M.unknown;
  if (error.code === 'folder_changed' || error.code === 'not_found') return M.changed;
  return null;
}

function FolderDifference({
  receipt,
  checked,
}: {
  receipt: Receipt;
  checked: ReturnType<typeof checkReceipt>;
}) {
  const { folder, removed } = receipt;
  const { target, nameReused, copyReused } = checked;
  const requestedCopy = folderDestination(folder);
  const currentCopy = target && folderDestination(target);
  const message =
    nameReused || copyReused
      ? [
          nameReused && (removed ? M.sameName : M.replaced),
          copyReused && M.sameCopy,
          target ? M.checkPath : M.checkEach,
        ]
          .filter(Boolean)
          .join(' ')
      : target
        ? M.mismatch
        : M.missing;
  return (
    <div className="stack-sm">
      <strong>{message}</strong>
      <span>{M.previousName(readableName(folder.name) ?? M.missingName)}</span>
      {target && target.name !== folder.name && (
        <span>{M.currentName(readableName(target.name) ?? M.missingName)}</span>
      )}
      {requestedCopy && <span>{M.previousCopy(readableName(requestedCopy) ?? M.missingName)}</span>}
      {currentCopy && currentCopy !== requestedCopy && (
        <span>{M.currentCopy(readableName(currentCopy) ?? M.missingName)}</span>
      )}
      {folder.input && (
        <span className="small folder-path">
          {M.previousInput} · {folderPath(folder.input)}
        </span>
      )}
      {folder.output && (
        <span className="small folder-path">
          {M.previousOutput} · {folderPath(folder.output)}
        </span>
      )}
    </div>
  );
}

type Edit = { folder: RegisteredFolder; name: string; outputName: string };

/** 관리 · 서버 폴더. 편집과 해제는 관리자가 보았던 등록 정보를 기준으로 요청한다. */
export function FoldersPanel() {
  const list = useServerFolders();
  const add = useAddServerFolder();
  const remove = useRemoveServerFolder();
  const release = useReleaseServerFolder();
  const rename = useRenameServerFolder();
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const targetCell = useRef<HTMLTableCellElement>(null);
  const [removing, setRemoving] = useState<RegisteredFolder | null>(null);
  const confirm = useConfirmServerFolder();
  const [confirming, setConfirming] = useState<RegisteredFolder | null>(null);
  // 합격을 거둔 사진의 사본이 남아 해제가 거절된 등록과 그 목록
  const [held, setHeld] = useState<{ folder: RegisteredFolder; copies: WithdrawnCopiesRemain }>();
  const [edit, setEdit] = useState<Edit | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [query, setQuery] = useState('');
  const search = useRef<HTMLInputElement>(null);
  const nameField = useRef<HTMLTextAreaElement>(null);
  const registration = useRef<HTMLHeadingElement>(null);
  const removeWarning = useRef<HTMLDivElement>(null);
  const readWarning = useRef<HTMLDivElement>(null);
  const roots = list.data?.roots ?? [];
  // 서버가 이 접속의 변경을 받지 않는다. 언제나 거절되는 입력란을 보이지 않는다.
  const readOnly = list.data?.changeable === false;
  const items = list.data?.items ?? [];
  const previous = edit?.folder;
  const current = previous && items.find((row) => row.id === previous.id);
  // 다른 창에서 등록을 해제했어도 입력 중인 이름은 목록을 다시 읽을 때까지 남긴다.
  const all = previous && !current ? [previous, ...items] : items;
  const { rows, issueCount, hiddenIssues, filtered } = folderList(all, query, previous?.id);
  const visibleIssues = issueCount - hiddenIssues;
  const searchable = all.length > 5 || !!query;
  const changed =
    previous && (!current || previous.revision !== current.revision) && !rename.isPending;
  const addReason = refreshReason(add.error);
  const editReason = changed ? M.changed : refreshReason(rename.error);
  const removeReason =
    refreshReason(remove.error) ??
    refreshReason(release.error) ??
    (confirm.error instanceof ApiError && confirm.error.code === 'folder_changed'
      ? null
      : refreshReason(confirm.error));
  const busy =
    add.isPending || rename.isPending || remove.isPending || release.isPending || confirm.isPending;
  const needsRefresh = !!(editReason || removeReason || addReason);
  const locked = busy || needsRefresh || !list.isSuccess || list.isFetching;
  const unknown = list.isError || needsRefresh || list.isFetching;
  const checked = receipt && list.isSuccess && !unknown ? checkReceipt(receipt, items) : null;
  const rowFocus = useRef<string | null>(null);
  const table = useRef<HTMLTableElement>(null);
  useEffect(() => {
    if (rowFocus.current === null || edit || locked) return;
    const row = Array.from(table.current?.tBodies[0]?.rows ?? []).find(
      (r) => r.dataset.folder === rowFocus.current,
    );
    rowFocus.current = null;
    if (!receipt || checked?.matches)
      reveal(
        row?.querySelector<HTMLButtonElement>('[data-rename]') ??
          search.current ??
          registration.current,
      );
  }, [edit, locked, receipt, checked]);
  const readProblem =
    list.error instanceof ApiError && list.error.code === 'folder_list_changed'
      ? M.listChanged
      : M.failed;
  const removeRefused = remove.isError && !(remove.error instanceof WithdrawnCopiesRemain);
  const removeName =
    remove.isError &&
    readableName(items.find((row) => row.id === remove.variables?.id)?.name ?? '');
  // 긴 목록의 끝에서 등록 해제가 거절되면 위에 있는 복구 단추로 이어지게 한다.
  useEffect(() => {
    if (remove.error || release.error || confirm.error) reveal(removeWarning.current);
  }, [remove.error, release.error, confirm.error]);
  useEffect(() => {
    if (list.error && list.isRefetchError) reveal(readWarning.current);
  }, [list.error, list.isRefetchError]);
  const inputIssue = pathIssue(form.input);
  const outputIssue = pathIssue(form.output);
  const output = form.output || null;
  const body = {
    name: form.name.trim(),
    input: form.input,
    output,
    outputName: output ? form.outputName.trim() || null : null,
  };
  const nameIssue = folderNameProblem(form.name);
  const displayIssue = folderNameProblem(form.outputName);
  const invalid = nameIssue || displayIssue;
  const canAdd =
    !locked &&
    !edit &&
    roots.length > 0 &&
    !invalid &&
    !inputIssue &&
    !outputIssue &&
    !!body.name &&
    !!body.input;

  function forgetRemoval() {
    setHeld(undefined);
    release.reset();
    remove.reset();
    confirm.reset();
  }

  function removed(target: RegisteredFolder) {
    const index = rows.findIndex((r) => r.id === target.id);
    rowFocus.current = (rows[index + 1] ?? rows[index - 1])?.id ?? '';
    setHeld(undefined);
    setQuery('');
    setReceipt({ folder: target, removed: true, text: M.removed(readableName(target.name)) });
  }

  function change(values: Partial<typeof form>) {
    setReceipt(null);
    forgetRemoval();
    add.reset();
    setForm({ ...form, ...values });
  }

  async function refresh() {
    if (!list.isError) setReceipt(null);
    const latest = await list.refetch();
    if (!latest.isSuccess) return;
    if (
      addReason &&
      latest.data.items.some(
        (row) =>
          row.name === body.name &&
          row.input === storedPath(body.input) &&
          row.output === storedPath(body.output) &&
          (row.outputName ?? null) === body.outputName,
      )
    ) {
      setForm(emptyForm);
    }
    if (addReason || editReason || removeReason) setQuery('');
    if (addReason) add.reset();
    forgetRemoval();
    if (editReason) {
      rename.reset();
      setEdit(null);
    }
  }

  const reloadButton = (
    <Button size="sm" disabled={list.isFetching || busy} onClick={() => void refresh()}>
      {M.reload}
    </Button>
  );

  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      {readOnly && (
        <div className="row warn" role="note">
          <span>{M.readOnly}</span>
        </div>
      )}
      <Card pad className="stack">
        <div className="row between">
          <h2 className="h3">{M.listTitle}</h2>
          {list.data && !list.isError && !needsRefresh && (
            <div className="row">
              {searchable && !readOnly && (
                <Button
                  size="sm"
                  disabled={locked || !!edit}
                  onClick={() => reveal(roots.length ? nameField.current : registration.current)}
                >
                  {M.jumpToForm}
                </Button>
              )}
              <Button size="sm" disabled={locked || !!edit} onClick={() => void refresh()}>
                {list.isFetching ? M.refreshing : M.refresh}
              </Button>
            </div>
          )}
        </div>
        {list.isPending && <LoadingBlock text={M.loading} />}
        {list.isError && (
          <div ref={readWarning} tabIndex={-1}>
            <ReadFailure
              error={list.error}
              message={receipt ? M.accepted + ' ' + readProblem : readProblem}
              onRetry={() => void refresh()}
            />
          </div>
        )}
        {confirm.isError && !removeReason && (
          <div className="row warn folder-path" role="alert" ref={removeWarning} tabIndex={-1}>
            <FolderProblem error={confirm.error} />
          </div>
        )}
        {(removeRefused || removeReason) && (
          <div className="row warn folder-path" role="alert" ref={removeWarning} tabIndex={-1}>
            {removeName && <strong>{M.removeTarget(removeName)}</strong>}
            <span>{removeReason ?? <FolderProblem error={remove.error} />}</span>
            {removeReason && reloadButton}
          </div>
        )}
        {held && !removeReason && (
          <div className="warn" role="alert" ref={removeWarning} tabIndex={-1}>
            <WithdrawnCopies
              key={held.folder.id}
              name={readableName(held.folder.name)}
              held={held.copies}
              problem={
                release.isError &&
                !(release.error instanceof WithdrawnCopiesRemain) && (
                  <FolderProblem error={release.error} />
                )
              }
              busy={release.isPending}
              locked={locked}
              onClose={forgetRemoval}
              onRelease={(body) => {
                const { folder } = held;
                release.mutate(
                  { id: folder.id, revision: folder.revision, ...body },
                  {
                    onSuccess: () => removed(folder),
                    onError: (error) => {
                      if (error instanceof WithdrawnCopiesRemain)
                        setHeld({ folder, copies: error });
                    },
                  },
                );
              }}
            />
          </div>
        )}
        {searchable && (
          <div className="row between">
            <div className="row">
              <label className="small" htmlFor="folder-search">
                {M.search}
              </label>
              <input
                ref={search}
                id="folder-search"
                className="input search-input"
                type="search"
                placeholder={M.searchHint}
                value={query}
                disabled={!!edit || busy}
                onChange={(e) => {
                  setReceipt(null);
                  setQuery(e.target.value);
                }}
              />
              {query && (
                <Button
                  size="sm"
                  disabled={!!edit || busy}
                  onClick={() => {
                    setReceipt(null);
                    setQuery('');
                    search.current?.focus();
                  }}
                >
                  {M.showAll}
                </Button>
              )}
            </div>
            <div role="status" className="row small">
              {unknown ? (
                <span className="warn-text">{M.unverified}</span>
              ) : (
                <>
                  <span>
                    {M.total(items.length)}
                    {filtered && ' · ' + M.found(rows.length)}
                  </span>
                  {visibleIssues > 0 && (
                    <strong className="warn-text">
                      {filtered ? M.shownProblems(visibleIssues) : M.problems(visibleIssues)}
                    </strong>
                  )}
                  {hiddenIssues > 0 && (
                    <span className="warn-text">{M.hiddenProblems(hiddenIssues)}</span>
                  )}
                </>
              )}
            </div>
          </div>
        )}
        {receipt && busy && list.isFetching && (
          <div className="row warn folder-receipt" role="status" ref={reveal} tabIndex={-1}>
            {M.accepted}
          </div>
        )}
        {receipt && checked && (
          <div
            className={
              checked.matches
                ? 'row between warn okk folder-receipt'
                : 'row between warn folder-receipt'
            }
            ref={reveal}
            tabIndex={-1}
            role={checked.matches ? 'status' : 'alert'}
          >
            {checked.matches ? (
              <span>{receipt.text}</span>
            ) : (
              <FolderDifference receipt={receipt} checked={checked} />
            )}
            {checked.target && (
              <Button size="sm" onClick={() => reveal(targetCell.current)}>
                {M.seeFolder}
              </Button>
            )}
          </div>
        )}
        {list.isSuccess && !needsRefresh && all.length === 0 && (!checked || checked.matches) && (
          <p className="muted">
            {readOnly ? M.emptyReadOnly : roots.length ? M.empty : M.unconfigured}
          </p>
        )}
        {!unknown && all.length > 0 && !rows.length && <p className="muted">{M.noMatches}</p>}
        {rows.length > 0 && (
          <div className="table-scroll">
            <table ref={table} className="data-table folder-table">
              <caption className="sr">{M.listTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">{M.colName}</th>
                  <th scope="col">{M.colInput}</th>
                  <th scope="col">{M.colOutput}</th>
                  <th scope="col">{M.colState}</th>
                  <th scope="col">{M.actions}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((folder) => (
                  <FolderRow
                    key={folder.id}
                    folder={folder}
                    targetRef={checked?.target === folder ? targetCell : undefined}
                    locked={locked || !!edit || readOnly}
                    unknown={unknown}
                    onRemove={() => {
                      setReceipt(null);
                      add.reset();
                      forgetRemoval();
                      setRemoving(folder);
                    }}
                    onConfirm={() => {
                      setReceipt(null);
                      add.reset();
                      forgetRemoval();
                      setConfirming(folder);
                    }}
                    onEdit={() => {
                      setReceipt(null);
                      add.reset();
                      forgetRemoval();
                      rename.reset();
                      setEdit({ folder, name: folder.name, outputName: folder.outputName ?? '' });
                    }}
                  >
                    {edit?.folder.id === folder.id && (
                      <EditName
                        value={edit}
                        locked={locked}
                        error={rename.error}
                        conflict={editReason}
                        onChange={(next) => {
                          rename.reset();
                          if (!next) rowFocus.current = folder.id;
                          setEdit(next);
                        }}
                        onSave={() => {
                          const { id, revision } = edit.folder;
                          const name = edit.name.trim();
                          rename.mutate(
                            { id, revision, name, outputName: edit.outputName.trim() || null },
                            {
                              onSuccess: (row) => {
                                setQuery('');
                                rowFocus.current = row.id;
                                setEdit(null);
                                setReceipt({ folder: row, text: renameNotice(edit.folder, row) });
                              },
                            },
                          );
                        }}
                      >
                        {reloadButton}
                      </EditName>
                    )}
                  </FolderRow>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {!readOnly && (
        <Card pad className="stack">
          <div className="row between">
            <h2 className="h3" ref={registration} tabIndex={-1}>
              {M.addTitle}
            </h2>
            {searchable && (
              <Button size="sm" disabled={!!edit || busy} onClick={() => reveal(search.current)}>
                {M.jumpToList}
              </Button>
            )}
          </div>
          <p className="small muted">{M.addLead}</p>
          {roots.length > 1 ? (
            <div className="small">
              <p id="folder-root-label">{M.roots}</p>
              <ul className="folder-roots mono" aria-labelledby="folder-root-label">
                {roots.map((root, i) => (
                  <li className="folder-path" key={i}>
                    {folderPath(root)}
                  </li>
                ))}
              </ul>
            </div>
          ) : roots[0] ? (
            <p className="small folder-path">
              {M.roots}: {visiblePath(roots[0])}
            </p>
          ) : (
            list.isSuccess && (
              // 등록할 수 있는 경로가 없으면 무엇을 어떻게 설정하는지 예를 함께 보인다 (단일 설치도 같은 설정이다).
              <div className="stack" role="note">
                <p className="small">{F.noRoots}</p>
                <p className="small">
                  {F.exampleLabel}: <code className="mono">{F.example}</code>
                </p>
                <p className="small muted">{F.exampleNote}</p>
              </div>
            )
          )}
          <fieldset disabled={!roots.length || locked || !!edit}>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (!canAdd) return;
                setReceipt(null);
                forgetRemoval();
                add.mutate(body, {
                  onError: (error) => {
                    if (error instanceof ApiError && error.code === 'folder_mark_taken')
                      void list.refetch();
                  },
                  onSuccess: (row: RegisteredFolder) => {
                    setQuery('');
                    setReceipt({ folder: row, text: M.added(row.name) });
                    setForm(emptyForm);
                  },
                });
              }}
            >
              <NameField
                id="folder-name"
                label={M.name}
                inputRef={nameField}
                required
                placeholder={M.namePlaceholder}
                value={form.name}
                onChange={(e) => change({ name: e.target.value })}
                error={nameIssue && M[nameIssue]}
              />
              <FolderPathField
                kind="input"
                value={form.input}
                error={inputIssue}
                onChange={(input) => change({ input })}
              />
              <FolderPathField
                kind="output"
                value={form.output}
                error={outputIssue}
                onChange={(output) => change({ output, ...(!output.trim() && { outputName: '' }) })}
              />
              {form.output.trim() && (
                <NameField
                  id="folder-output-name"
                  label={M.outputName}
                  value={form.outputName}
                  onChange={(e) => change({ outputName: e.target.value })}
                  error={displayIssue && M[displayIssue]}
                />
              )}
              {add.isError && !addReason && (
                <p role="alert" className="form-error">
                  <FolderProblem error={add.error} />
                </p>
              )}
              <div>
                <Button type="submit" variant="primary" disabled={!canAdd}>
                  {add.isPending ? M.adding : M.add}
                </Button>
              </div>
            </form>
          </fieldset>
          {addReason && (
            <div className="row warn" role="alert">
              <span>{addReason}</span>
              {reloadButton}
            </div>
          )}
        </Card>
      )}

      <AllowedFolders locked={busy || !!edit} readOnly={readOnly} />

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => !open && setRemoving(null)}
        title={M.removeTitle(readableName(removing?.name ?? ''))}
        body={
          <span className="stack-sm">
            {removing?.input && (
              <span>
                <strong>{M.colInput}</strong>
                <span className="folder-path mono small">{folderPath(removing.input)}</span>
              </span>
            )}
            {removing?.output && (
              <span>
                <strong>{M.colOutput}</strong>
                <span className="folder-path mono small">{folderPath(removing.output)}</span>
              </span>
            )}
            <span>{M.removeBody}</span>
          </span>
        }
        keepLabel={M.removeKeep}
        confirmLabel={M.removeYes}
        onConfirm={() => {
          const target = removing;
          if (!target || locked) return;
          remove.mutate(
            { id: target.id, revision: target.revision },
            {
              onSuccess: () => removed(target),
              onError: (error) => {
                if (error instanceof WithdrawnCopiesRemain)
                  setHeld({ folder: target, copies: error });
              },
            },
          );
        }}
      />
      <ConfirmDialog
        open={confirming !== null}
        onOpenChange={(open) => !open && setConfirming(null)}
        title={M.confirmTitle}
        body={
          <span className="stack-sm">
            <span>
              <strong>{M.colOutput}</strong>
              <span className="folder-path mono small">
                {folderPath(confirming?.output ?? null)}
              </span>
            </span>
            <span>{M.confirmBody}</span>
          </span>
        }
        keepLabel={M.cancel}
        confirmLabel={M.confirmYes}
        tone="primary"
        onConfirm={() => {
          const target = confirming;
          if (!target || locked) return;
          confirm.mutate(
            { id: target.id, revision: target.revision, directory: target.outputDirectory ?? '' },
            {
              onError: () => void list.refetch(),
              onSuccess: () =>
                setReceipt({ folder: target, text: M.confirmed(readableName(target.name)) }),
            },
          );
        }}
      />
    </div>
  );
}

function FolderPathField({
  kind,
  value,
  error,
  onChange,
}: {
  kind: 'input' | 'output';
  value: string;
  error?: string;
  onChange: (next: string) => void;
}) {
  const id = 'folder-' + kind;
  const source = kind === 'input';
  return (
    <div className="field">
      <label htmlFor={id}>{source ? M.input : M.output}</label>
      <textarea
        id={id}
        className="input mono folder-entry"
        rows={1}
        required={source}
        spellCheck={false}
        aria-invalid={!!error}
        aria-describedby={error ? id + '-error' : source ? undefined : 'folder-output-hint'}
        placeholder={source ? M.inputPlaceholder : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={submitOnEnter}
      />
      {error && (
        <span className="form-error" id={id + '-error'} role="alert">
          {error}
        </span>
      )}
      {!source && (
        <span className="hint" id="folder-output-hint">
          {M.outputHint}
        </span>
      )}
    </div>
  );
}

function EditName({
  value,
  locked,
  error,
  conflict,
  onChange,
  onSave,
  children,
}: {
  value: Edit;
  locked: boolean;
  error: unknown;
  conflict: string | null;
  onChange: (value: Edit | null) => void;
  onSave: () => void;
  children: ReactNode;
}) {
  const { folder, name, outputName } = value;
  const nameIssue = folderNameProblem(name);
  const displayIssue = folderNameProblem(outputName);
  const invalid = nameIssue || displayIssue;
  const canSave = !locked && !invalid && !!name.trim();
  return (
    <form
      className="stack-sm folder-edit"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave) onSave();
      }}
    >
      <NameField
        id="folder-edit-name"
        className="input sm folder-entry"
        label={M.newName}
        aria-label={M.renameInput(readableName(folder.name))}
        autoFocus
        required
        value={name}
        readOnly={locked}
        onChange={(e) => onChange({ ...value, name: e.target.value })}
        error={!conflict && nameIssue ? M[nameIssue] : undefined}
      />
      {folder.output && (
        <NameField
          id="folder-edit-output-name"
          className="input sm folder-entry"
          label={M.outputName}
          value={outputName}
          readOnly={locked}
          onChange={(e) => onChange({ ...value, outputName: e.target.value })}
          error={!conflict && displayIssue ? M[displayIssue] : undefined}
        />
      )}
      {conflict ? (
        <div className="warn small stack-sm" role="alert">
          <span>{conflict}</span>
          <span>{M.editLost}</span>
          {children}
        </div>
      ) : (
        !!error && (
          <div className="form-error" role="alert">
            <FolderProblem error={error} />
          </div>
        )
      )}
      <div className="row">
        <Button size="sm" variant="primary" type="submit" disabled={!canSave}>
          {M.save}
        </Button>
        <Button size="sm" variant="ghost" disabled={locked} onClick={() => onChange(null)}>
          {M.cancel}
        </Button>
      </div>
    </form>
  );
}

/** 복사한 경로의 문자열을 보존하면서 폴더 사이를 먼저 줄바꿈한다. */
function folderPath(path: string | null) {
  return (
    (path === null ? null : visiblePath(path))?.split(/([/\\])/).map((part, index) => (
      <Fragment key={index}>
        {part}
        {index % 2 === 1 && <wbr />}
      </Fragment>
    )) ?? M.none
  );
}

function FolderRow({
  folder,
  targetRef,
  onRemove,
  onConfirm,
  onEdit,
  locked,
  unknown,
  children,
}: {
  folder: RegisteredFolder;
  targetRef?: Ref<HTMLTableCellElement>;
  onRemove: () => void;
  onConfirm: () => void;
  onEdit: () => void;
  locked: boolean;
  unknown: boolean;
  children: ReactNode;
}) {
  const id = useId();
  const issues = Object.entries(folder.issues ?? {});
  const paths = folder.issues?.name ? id + '-input ' + id + '-output' : undefined;
  const name = readableName(folder.name);
  const destination = folder.issues?.outputName ? folderDestination(folder) : folder.outputName;
  return (
    <tr data-folder={folder.id}>
      <th scope="row" ref={targetRef} tabIndex={targetRef ? -1 : undefined}>
        {children || name || M.missingName}
      </th>
      <td className="mono small" id={id + '-input'}>
        {folderPath(folder.input)}
      </td>
      <td className="mono small">
        {destination && <div>{readableName(destination) ?? M.missingName}</div>}
        <span id={id + '-output'}>{folderPath(folder.output)}</span>
      </td>
      <td className="small">
        {unknown ? (
          <span className="warn-text">{M.unverified}</span>
        ) : issues.length === 0 ? (
          <Pill tone="ok">{M.ok}</Pill>
        ) : (
          <details className="folder-issue">
            <summary aria-label={name ? M.checkAria(name) : undefined}>
              <Pill tone="warn">{M.check}</Pill>
            </summary>
            {issues.map(([kind, text]) => (
              <p key={kind}>
                {kind === 'input' || kind === 'output'
                  ? M.issue(kind === 'output' ? M.kindOutput : M.kindInput, text)
                  : text}
              </p>
            ))}
          </details>
        )}
      </td>
      <td>
        <div className="stack-sm">
          {(folder.outputMark === 'unconfirmed' || folder.outputMark === 'missing') && (
            <Button
              size="sm"
              aria-label={name ? M.confirmAria(name) : M.confirm}
              aria-describedby={paths}
              disabled={locked}
              onClick={onConfirm}
            >
              {M.confirm}
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            aria-label={name ? M.renameAria(name) : M.rename}
            aria-describedby={paths}
            disabled={locked}
            data-rename=""
            onClick={onEdit}
          >
            {M.rename}
          </Button>
          <Button
            size="sm"
            variant="danger"
            aria-label={name ? M.removeAria(name) : M.remove}
            aria-describedby={paths}
            disabled={locked}
            onClick={onRemove}
          >
            {M.remove}
          </Button>
        </div>
      </td>
    </tr>
  );
}
