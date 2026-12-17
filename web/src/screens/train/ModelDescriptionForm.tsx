import type { ModelListItem } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { training as M } from '../../messages';
import type { ModelEditor } from './useModelDescriptions';

export function ModelDescriptionForm({
  item,
  editor,
}: {
  item: ModelListItem;
  editor: ModelEditor;
}) {
  const { draft, saving, change, save, canSave, conflict } = editor;
  const value = (field: 'name' | 'note') => draft?.[field]?.value ?? item[field] ?? '';
  const resolve = (field: 'name' | 'note', label: string) =>
    conflict(field) && (
      <div className="stack">
        <FormError>{M.renameChanged(label)}</FormError>
        <div className="small">
          {M.renameCurrent} · <span className="recorded-value">{item[field] ?? M.renameBlank}</span>
        </div>
        <div className="row">
          <Button size="sm" onClick={() => change(field, item[field] ?? '')}>
            {M.renameAccept}
          </Button>
          <Button size="sm" onClick={() => change(field, value(field), true)}>
            {M.renameKeep}
          </Button>
        </div>
      </div>
    );
  return (
    <>
      <h3>{M.renameTitle}</h3>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <div className="field">
          <label htmlFor={`name-${item.id}`}>{M.renameName}</label>
          <input
            id={`name-${item.id}`}
            className="input"
            maxLength={120}
            value={value('name')}
            disabled={saving}
            onChange={(e) => change('name', e.target.value)}
          />
          {resolve('name', M.renameName)}
        </div>
        <div className="field">
          <label htmlFor={`note-${item.id}`}>{M.renameNote}</label>
          <textarea
            id={`note-${item.id}`}
            className="input"
            rows={2}
            maxLength={2000}
            value={value('note')}
            disabled={saving}
            onChange={(e) => change('note', e.target.value)}
          />
          {resolve('note', M.renameNote)}
          <span className="hint">{M.renameHelp}</span>
        </div>
        <div>
          <Button type="submit" size="sm" disabled={!canSave}>
            {saving ? M.renameSaving : M.renameSave}
          </Button>
        </div>
      </form>
    </>
  );
}
