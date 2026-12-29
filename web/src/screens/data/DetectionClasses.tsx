import { useId, useState } from 'react';
import { useProject, useAddLabel, useDeleteLabel, useRenameLabel } from '../../api';
import { Button } from '../../components/Button';
import { labelLimit, labelTooLong, reservedMaskName } from '../../domain/exchange';
import { detection as M } from '../../messages';

export function DetectionClasses({
  projectId,
  cls,
  canDelete,
  disabled,
  onBusy,
}: {
  projectId: string;
  cls: string;
  canDelete: boolean;
  disabled: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const project = useProject(projectId).data;
  const operate = project?.access?.actions.includes('operate') ?? true;
  const add = useAddLabel(projectId);
  const rename = useRenameLabel(projectId);
  const remove = useDeleteLabel(projectId);
  const [mode, setMode] = useState<'add' | 'rename' | null>(null);
  const [name, setName] = useState('');
  const [originalName, setOriginalName] = useState('');
  const [error, setError] = useState('');
  const errorId = useId();
  const reserved = mode && reservedMaskName(project?.task, name);
  const issue = labelTooLong(name) ? labelLimit : reserved ? M.reservedName : error;
  const busy = add.isPending || rename.isPending || remove.isPending;
  const options = {
    onSuccess: () => {
      setMode(null);
      onBusy(false);
    },
    onError: (e: Error) => setError(e.message),
    onSettled: () => onBusy(false),
  };

  const open = (next: 'add' | 'rename') => {
    setMode(next);
    setOriginalName(cls);
    setName(next === 'rename' ? cls : '');
    setError('');
    onBusy(true);
  };

  return (
    <div className="det-classes">
      {mode ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!name.trim() || busy || reserved || labelTooLong(name)) return;
            setError('');
            if (mode === 'add') add.mutate(name, { ...options, onSettled: undefined });
            else
              rename.mutate(
                { labelId: `l:${originalName}`, name },
                { ...options, onSettled: undefined },
              );
          }}
        >
          <label>
            {M.className}
            <input
              autoFocus
              value={name}
              aria-invalid={Boolean(issue)}
              aria-describedby={issue ? errorId : undefined}
              onChange={(e) => {
                setName(e.target.value);
                setError('');
              }}
              disabled={busy}
            />
          </label>
          <Button
            type="submit"
            size="sm"
            disabled={busy || !name.trim() || Boolean(reserved) || labelTooLong(name)}
          >
            {M.saveClass}
          </Button>
          <Button
            size="sm"
            disabled={busy}
            onClick={() => {
              setMode(null);
              setError('');
              onBusy(false);
            }}
          >
            {M.cancelClass}
          </Button>
        </form>
      ) : (
        <>
          <Button size="sm" disabled={disabled || busy} onClick={() => open('add')}>
            {M.addClass}
          </Button>
          <Button size="sm" disabled={disabled || busy || !cls} onClick={() => open('rename')}>
            {M.renameClass}
          </Button>
          <Button
            size="sm"
            title={operate ? undefined : '이 작업에 필요한 권한이 없습니다.'}
            disabled={!operate || disabled || busy || !canDelete}
            onClick={() => {
              setError('');
              onBusy(true);
              remove.mutate(`l:${cls}`, options);
            }}
          >
            {M.deleteClass}
          </Button>
        </>
      )}
      {issue && (
        <p role="alert" id={errorId}>
          {issue}
        </p>
      )}
    </div>
  );
}
