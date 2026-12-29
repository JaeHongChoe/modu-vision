import { Fragment, useEffect, useRef, useState } from 'react';
import {
  AllowedFolderInUse,
  ApiError,
  useAddAllowedFolder,
  useCanAdminister,
  useRemoveAllowedFolder,
  useServerFolders,
  type AllowedFolder,
} from '../../api';
import { actionProblem } from '../../api/storageWarning';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { Pill } from '../../components/Tag';
import { formatDateTime } from '../../domain/format';
import { admin as A } from '../../messages.admin';
import { ActionMessage } from '../StorageReadNotice';

const M = A.allowed;

/** 긴 서버 경로를 폴더 경계에서 먼저 줄바꿈한다(글자는 바꾸지 않는다). */
function pathText(path: string) {
  return path.split(/(\/)/).map((part, index) => (
    <Fragment key={index}>
      {part}
      {index % 2 === 1 && <wbr />}
    </Fragment>
  ));
}

function Problem({ error }: { error: unknown }) {
  const admin = useCanAdminister();
  if (error instanceof AllowedFolderInUse) {
    return (
      <div className="stack-sm">
        <strong>{M.inUseTitle}</strong>
        {error.folders.length > 0 && (
          <div>
            <span>{M.inUseFolders}</span>
            <ul className="folder-roots">
              {error.folders.map((name) => (
                <li key={name}>{name}</li>
              ))}
            </ul>
          </div>
        )}
        {error.inspections.length > 0 && (
          <div>
            <span>{M.inUseRuns}</span>
            <ul className="folder-roots">
              {error.inspections.map((run, index) => (
                <li key={index}>{M.inUseRun(run)}</li>
              ))}
            </ul>
          </div>
        )}
        <span>{M.inUseNext}</span>
      </div>
    );
  }
  const message = error instanceof ApiError ? error.message : A.folders.failedAction;
  return <ActionMessage problem={actionProblem(error, message)} admin={admin} />;
}

/**
 * 관리 · 서버 폴더 · 등록할 수 있는 경로. 설치 설정의 경로는 고정으로 보이고, 관리자가 추가한 경로만 해제할 수 있다.
 * 경로의 검사(절대 경로, 존재, 읽기 권한, 심볼릭 링크, 운영체제·데이터 폴더, 겹침)는 서버가 한다.
 */
export function AllowedFolders({ locked, readOnly }: { locked: boolean; readOnly: boolean }) {
  const list = useServerFolders();
  const add = useAddAllowedFolder();
  const remove = useRemoveAllowedFolder();
  const [pendingId, setPendingId] = useState<string>();
  const [path, setPath] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [removing, setRemoving] = useState<AllowedFolder | null>(null);
  const password = useRef<HTMLInputElement>(null);
  const rows = list.data?.allowedFolders ?? [];
  const review = list.data?.grantsReview;
  const waiting = rows.some((row) => row.pending);
  const unknown = list.isError || list.isFetching;
  const busy = add.isPending || remove.isPending;
  const disabled = locked || busy || readOnly || !list.isSuccess;
  const entered = path.trim();
  const canAdd = !disabled && !!entered && entered === path;

  const afterRemoval = useRef<number | null>(null);
  const table = useRef<HTMLTableElement>(null);
  useEffect(() => {
    if (afterRemoval.current === null || disabled || list.isFetching) return;
    const buttons = table.current?.querySelectorAll<HTMLButtonElement>('[data-remove]');
    const index = afterRemoval.current;
    afterRemoval.current = null;
    (
      buttons?.[index] ??
      buttons?.[index - 1] ??
      document.getElementById('allowed-folder-path')
    )?.focus();
  }, [disabled, list.isFetching, notice]);

  function reset() {
    setNotice(null);
    add.reset();
    remove.reset();
  }

  return (
    <Card pad className="stack">
      <h2 className="h3" id="allowed-folders-title">
        {M.title}
      </h2>
      <p className="small muted">{M.lead}</p>
      {review && !unknown && (
        <p className={waiting ? 'warn small' : 'small muted'}>
          {M.review(review.result, formatDateTime(review.at) ?? '', review.kept, review.waiting)}
          {waiting && ' ' + M.reviewWaiting}
        </p>
      )}
      {notice && (
        <div className="row warn okk" role="status">
          <span>{notice}</span>
        </div>
      )}
      {remove.isError && (
        <div className="warn small" role="alert">
          <Problem error={remove.error} />
        </div>
      )}
      {list.isSuccess && rows.length === 0 && (
        <p className="muted">{readOnly ? M.emptyReadOnly : M.empty}</p>
      )}
      {rows.length > 0 && (
        <div className="table-scroll">
          <table ref={table} className="data-table" aria-labelledby="allowed-folders-title">
            <thead>
              <tr>
                <th scope="col">{M.colPath}</th>
                <th scope="col">{M.colSource}</th>
                <th scope="col">{M.colState}</th>
                <th scope="col">{M.actions}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id ?? 'fixed:' + row.path}>
                  <th scope="row" className="mono small folder-path">
                    {pathText(row.path)}
                  </th>
                  <td className="small">
                    {row.fixed ? (
                      <span className="stack-sm">
                        <span>{M.fixed}</span>
                        <span className="muted">{M.fixedNote}</span>
                      </span>
                    ) : (
                      M.added(
                        !row.addedBy || row.addedBy === 'process-token' ? M.byServer : row.addedBy,
                        formatDateTime(row.addedAt) ?? '',
                      )
                    )}
                  </td>
                  <td className="small">
                    {unknown ? (
                      <span className="warn-text">{M.unverified}</span>
                    ) : row.pending ? (
                      <Pill>{M.pending}</Pill>
                    ) : row.issue ? (
                      <span className="warn-text">{row.issue}</span>
                    ) : row.writable ? (
                      <Pill tone="ok">{M.ok}</Pill>
                    ) : (
                      <span className="stack-sm">
                        <Pill>{M.readOnly}</Pill>
                        <span className="muted">{M.readOnlyNote}</span>
                      </span>
                    )}
                  </td>
                  <td>
                    {row.pending && row.id && (
                      <Button
                        size="sm"
                        disabled={disabled}
                        onClick={() => {
                          reset();
                          setPath(row.path.endsWith(' ') ? row.path + '/' : row.path);
                          setPendingId(row.id ?? undefined);
                          if (password.current) password.current.value = '';
                          password.current?.focus();
                        }}
                      >
                        {M.approve}
                      </Button>
                    )}
                    {row.fixed ? (
                      <span className="small muted">{M.fixedAction}</span>
                    ) : (
                      <Button
                        size="sm"
                        variant="danger"
                        data-remove=""
                        aria-label={M.removeAria(row.path)}
                        disabled={disabled}
                        onClick={() => {
                          reset();
                          setRemoving(row);
                        }}
                      >
                        {M.remove}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!readOnly && (
        <>
          <h3 className="h4">{M.addTitle}</h3>
          <p className="small muted">{M.addLead}</p>
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault();
              if (!canAdd || !list.data?.orderRevision || !password.current?.value) return;
              reset();
              const secret = password.current.value;
              add.mutate(
                { path, password: secret, orderRevision: list.data.orderRevision, pendingId },
                {
                  onSuccess: (row) => {
                    if (password.current) password.current.value = '';
                    setPath('');
                    setPendingId(undefined);
                    setNotice(
                      (row.path !== path.replace(/\/+$/, '')
                        ? M.resolved(path, row.path) + ' '
                        : '') + M.addedNotice(row.path, row.writable ?? false),
                    );
                  },
                  onError: (error) => {
                    if (error instanceof ApiError && error.code === 'folder_list_changed')
                      void list.refetch();
                    if (password.current) password.current.value = '';
                  },
                },
              );
            }}
          >
            <div className="field">
              <label htmlFor="allowed-folder-path">{M.path}</label>
              <input
                id="allowed-folder-path"
                className="input mono"
                required
                spellCheck={false}
                autoComplete="off"
                placeholder={M.pathPlaceholder}
                value={path}
                disabled={disabled}
                aria-invalid={entered !== path}
                aria-describedby={entered !== path ? 'allowed-folder-path-error' : undefined}
                onChange={(event) => {
                  reset();
                  setPendingId(undefined);
                  setPath(event.target.value);
                }}
              />
              {entered !== path && (
                <span className="form-error" role="alert" id="allowed-folder-path-error">
                  {A.folders.pathSpace}
                </span>
              )}
            </div>
            <div className="field">
              <label htmlFor="allowed-folder-password">{M.password}</label>
              <input
                id="allowed-folder-password"
                ref={password}
                className="input"
                type="password"
                required
                autoComplete="current-password"
                disabled={disabled}
                aria-describedby="allowed-folder-password-hint"
              />
              <span className="hint" id="allowed-folder-password-hint">
                {M.passwordHint}
              </span>
            </div>
            {add.isError && (
              <div role="alert" className="form-error">
                <Problem error={add.error} />
              </div>
            )}
            <div>
              <Button type="submit" variant="primary" disabled={!canAdd}>
                {add.isPending ? M.adding : pendingId ? M.approve : M.add}
              </Button>
            </div>
          </form>
        </>
      )}

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => !open && setRemoving(null)}
        title={M.removeTitle}
        body={
          <span className="stack-sm">
            <span className="folder-path mono small">{removing && pathText(removing.path)}</span>
            <span>{M.removeBody}</span>
          </span>
        }
        keepLabel={M.removeKeep}
        confirmLabel={M.removeYes}
        onConfirm={() => {
          const target = removing;
          if (!target?.id || disabled) return;
          const index = rows.filter((row) => !row.fixed).findIndex((row) => row.id === target.id);
          remove.mutate(target.id, {
            onSuccess: () => {
              afterRemoval.current = index;
              setNotice(M.removed(target.path));
            },
          });
        }}
      />
    </Card>
  );
}
