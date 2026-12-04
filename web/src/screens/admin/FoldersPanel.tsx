import { useState } from 'react';
import {
  ApiError,
  useAddServerFolder,
  useRemoveServerFolder,
  useRenameServerFolder,
  useServerFolders,
  type RegisteredFolder,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { admin as A } from '../../messages.admin';

const M = A.folders;
const errorText = (e: unknown) => (e instanceof ApiError ? e.message : M.failedAction);

/** 관리 · 감시 폴더: 서버 등록 폴더를 등록·이름 변경·해제한다. 경로는 관리자 화면에서만 다룬다. */
export function FoldersPanel() {
  const list = useServerFolders();
  const add = useAddServerFolder();
  const remove = useRemoveServerFolder();
  const toast = useToast();
  const [removing, setRemoving] = useState<RegisteredFolder | null>(null);
  const [form, setForm] = useState({ name: '', input: '', output: '' });
  const roots = list.data?.roots ?? [];

  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      <Card pad className="stack">
        <h2 className="h3">{M.listTitle}</h2>
        {list.isPending && <LoadingBlock text={M.loading} />}
        {list.isError && (
          <p role="alert" className="form-error">
            {errorText(list.error) || M.failed}
          </p>
        )}
        {list.data && list.data.items.length === 0 && <p className="muted">{M.empty}</p>}
        {list.data && list.data.items.length > 0 && (
          <div className="table-scroll">
            <table className="data-table folder-table">
              <caption className="sr">{M.listTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">{M.colName}</th>
                  <th scope="col">{M.colInput}</th>
                  <th scope="col">{M.colOutput}</th>
                  <th scope="col">{M.colState}</th>
                  <th scope="col" />
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((f) => (
                  <FolderRow key={f.id} folder={f} onRemove={() => setRemoving(f)} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card pad className="stack">
        <h2 className="h3">{M.addTitle}</h2>
        <p className="small muted">{M.addLead}</p>
        <p className="small">{roots.length ? M.roots(roots.join(', ')) : M.noRoots}</p>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate(
              {
                name: form.name.trim(),
                input: form.input.trim(),
                output: form.output.trim() || null,
              },
              {
                onSuccess: (row: RegisteredFolder) => {
                  toast(M.added(row.name));
                  setForm({ name: '', input: '', output: '' });
                },
              },
            );
          }}
        >
          <div className="field">
            <label htmlFor="folder-name">{M.name}</label>
            <input
              id="folder-name"
              className="input"
              required
              maxLength={120}
              placeholder={M.namePlaceholder}
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </div>
          <div className="field">
            <label htmlFor="folder-input">{M.input}</label>
            <input
              id="folder-input"
              className="input mono"
              required
              placeholder={M.inputPlaceholder}
              value={form.input}
              onChange={(e) => setForm({ ...form, input: e.target.value })}
            />
          </div>
          <div className="field">
            <label htmlFor="folder-output">{M.output}</label>
            <input
              id="folder-output"
              className="input mono"
              aria-describedby="folder-output-hint"
              value={form.output}
              onChange={(e) => setForm({ ...form, output: e.target.value })}
            />
            <span className="hint" id="folder-output-hint">
              {M.outputHint}
            </span>
          </div>
          {add.isError && (
            <p role="alert" className="form-error">
              {errorText(add.error)}
            </p>
          )}
          <div>
            <Button
              type="submit"
              variant="primary"
              disabled={add.isPending || !form.name.trim() || !form.input.trim()}
            >
              {add.isPending ? M.adding : M.add}
            </Button>
          </div>
        </form>
      </Card>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => !open && setRemoving(null)}
        title={M.removeTitle(removing?.name ?? '')}
        body={M.removeBody}
        keepLabel={M.removeKeep}
        confirmLabel={M.removeYes}
        onConfirm={() => {
          const target = removing;
          if (!target) return;
          remove.mutate(target.id, {
            onSuccess: () => toast(M.removed(target.name)),
            onError: (e) => toast(errorText(e)),
          });
        }}
      />
    </div>
  );
}

function FolderRow({ folder, onRemove }: { folder: RegisteredFolder; onRemove: () => void }) {
  const rename = useRenameServerFolder();
  const toast = useToast();
  const [editing, setEditing] = useState<string | null>(null);
  const issues = Object.entries(folder.issues ?? {});
  return (
    <tr>
      <th scope="row">
        {editing === null ? (
          folder.name
        ) : (
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              const name = editing.trim();
              if (!name) return;
              rename.mutate(
                { id: folder.id, name },
                {
                  onSuccess: () => {
                    setEditing(null);
                    toast(M.renamed(name));
                  },
                  onError: (err) => toast(errorText(err)),
                },
              );
            }}
          >
            <input
              className="input sm"
              aria-label={M.renameInput(folder.name)}
              autoFocus
              required
              maxLength={120}
              value={editing}
              onChange={(e) => setEditing(e.target.value)}
            />
            <Button size="sm" type="submit" disabled={rename.isPending}>
              {M.save}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
              {M.cancel}
            </Button>
          </form>
        )}
      </th>
      <td className="mono small">{folder.input ?? M.none}</td>
      <td className="mono small">{folder.output ?? M.none}</td>
      <td className="small">
        {issues.length === 0 ? (
          <Pill tone="ok">{M.ok}</Pill>
        ) : (
          issues.map(([kind, text]) => (
            <span key={kind} className="warn-text">
              {M.issue(kind === 'output' ? M.kindOutput : M.kindInput, text)}
            </span>
          ))
        )}
      </td>
      <td>
        <div className="row">
          <Button
            size="sm"
            variant="ghost"
            aria-label={M.renameAria(folder.name)}
            onClick={() => setEditing(folder.name)}
          >
            {M.rename}
          </Button>
          <Button
            size="sm"
            variant="danger"
            aria-label={M.removeAria(folder.name)}
            onClick={onRemove}
          >
            {M.remove}
          </Button>
        </div>
      </td>
    </tr>
  );
}
