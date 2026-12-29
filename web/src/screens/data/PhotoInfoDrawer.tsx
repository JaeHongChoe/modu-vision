import { useEffect, useId, useState } from 'react';
import {
  ApiError,
  isSelectionChanged,
  usePhotoFacets,
  usePhotoSummary,
  useApplyPhotoInfo,
  type PhotoInfoChange,
} from '../../api';
import { Button } from '../../components/Button';
import { Drawer } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { cleanTag, formatTaken, takenInput } from '../../domain/organize';
import { common } from '../../messages';
import { organize as M } from '../../messages.organize';
import { photoWork as W } from '../../messages.photowork';
import type { InfoTarget } from './useOrganize';

type Field = 'lot' | 'camera' | 'taken';
type Mode = 'keep' | 'set' | 'clear';
const FIELDS: Field[] = ['lot', 'camera', 'taken'];

/**
 * 고른 사진(또는 조건에 맞는 사진 모두)의 태그를 붙이고 떼며 LOT·카메라·촬영 일시를 지정하거나 지운다.
 * 바꾸지 않을 항목은 `그대로`. 적용은 한 번에 모두 되거나 하나도 되지 않는다.
 */
export function PhotoInfoDrawer({
  projectId,
  target,
  onClose,
}: {
  projectId: string;
  target: InfoTarget | null;
  onClose: () => void;
}) {
  return (
    <Drawer
      open={target !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={M.info.title}
      closeLabel={M.info.cancel}
    >
      {target && <InfoForm projectId={projectId} target={target} onClose={onClose} />}
    </Drawer>
  );
}

function targetLine(target: InfoTarget, photos: number | undefined): string {
  if (target.kind === 'one') return M.info.targetOne;
  const count = photos ?? target.selection.ids?.length;
  if (count === undefined) return M.info.loading;
  return target.kind === 'matches' ? M.info.targetMatches(count) : M.info.targetSelected(count);
}

function InfoForm({
  projectId,
  target,
  onClose,
}: {
  projectId: string;
  target: InfoTarget;
  onClose: () => void;
}) {
  const id = useId();
  const toast = useToast();
  const summary = usePhotoSummary(projectId, target.selection, true);
  const facets = usePhotoFacets(projectId);
  const save = useApplyPhotoInfo(projectId);
  const [removing, setRemoving] = useState<ReadonlySet<string>>(new Set());
  const [adding, setAdding] = useState<string[]>([]);
  const [typed, setTyped] = useState('');
  const [tagError, setTagError] = useState<string | null>(null);
  const [modes, setModes] = useState<Record<Field, Mode>>({
    lot: 'keep',
    camera: 'keep',
    taken: 'keep',
  });
  const [values, setValues] = useState<Record<Field, string>>({ lot: '', camera: '', taken: '' });
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setError(null), [modes, values, adding, removing]);

  const s = summary.data;
  const proposed: Record<string, string | null> = {};
  for (const f of FIELDS) {
    if (modes[f] === 'clear') proposed[f] = null;
    if (modes[f] === 'set')
      proposed[f] = f === 'taken' ? takenInput(values[f]) || null : values[f].trim();
  }
  const multiple = !!s && s.photos > 1 && Object.keys(proposed).length > 0;
  const input = JSON.stringify(proposed);
  const [previewInput, setPreviewInput] = useState(input);
  useEffect(() => {
    const timer = setTimeout(() => setPreviewInput(input), 200);
    return () => clearTimeout(timer);
  }, [input]);
  const preview = usePhotoSummary(
    projectId,
    target.selection,
    multiple && previewInput === input,
    JSON.parse(previewInput),
  );
  const ready =
    !multiple ||
    (previewInput === input && preview.data && !preview.isError && !preview.isFetching);
  const stale =
    isSelectionChanged(save.error) ||
    isSelectionChanged(summary.error) ||
    (multiple && isSelectionChanged(preview.error));
  const canSubmit =
    s &&
    s.photos > 0 &&
    !stale &&
    !summary.isError &&
    !save.isPending &&
    ready &&
    !summary.isFetching;
  const feedback = stale ? (
    <FormError>{M.info.selectionChanged}</FormError>
  ) : summary.isError ? (
    <>
      <FormError>{M.info.loadFailed}</FormError>
      <Button disabled={summary.isFetching} onClick={() => void summary.refetch()}>
        {common.retry}
      </Button>
    </>
  ) : error ? (
    <FormError>{error}</FormError>
  ) : null;
  if (!s && summary.isError)
    return (
      <div className="organize-form">
        {feedback}
        <Button onClick={onClose}>{M.info.cancel}</Button>
      </div>
    );
  const addTag = () => {
    const tag = cleanTag(typed);
    if (!tag) return setTagError(M.info.tagInvalid);
    setTagError(null);
    setTyped('');
    if (!adding.some((t) => t.toLocaleLowerCase() === tag.toLocaleLowerCase()))
      setAdding((a) => [...a, tag]);
  };

  const now = (field: Field): string => {
    if (!s) return M.info.loading;
    const missing = s.missing[field] ?? 0;
    if (field === 'taken') {
      const first = formatTaken(s.taken.first);
      const last = formatTaken(s.taken.last);
      if (!first || !last) return M.info.nowNone;
      return M.info.now(
        [M.info.nowRange(first, last), missing ? M.info.nowMissing(missing) : '']
          .filter(Boolean)
          .join(' · '),
      );
    }
    const list = field === 'lot' ? s.lots : s.cameras;
    if (!list.length) return M.info.nowNone;
    const shown = list
      .slice(0, 3)
      .map((v) => `${v.value} (${v.count.toLocaleString('ko-KR')})`)
      .join(', ');
    return M.info.now(
      [shown, list.length > 3 ? '…' : '', missing ? M.info.nowMissing(missing) : '']
        .filter(Boolean)
        .join(' · '),
    );
  };

  const submit = () => {
    if (!canSubmit) return;
    const change: PhotoInfoChange = {
      selection: {
        ...target.selection,
        selectionRevision: s.selectionRevision ?? target.selection.selectionRevision,
      },
      addTags: adding,
      removeTags: [...removing],
    };
    for (const f of FIELDS) {
      const mode = modes[f];
      if (mode === 'keep') continue;
      if (mode === 'clear') {
        change[f] = { mode };
        continue;
      }
      const value = f === 'taken' ? takenInput(values[f]) : values[f].trim();
      if (!value) return setError(M.info.valueMissing(M.info.field[f]));
      change[f] = { mode, value };
    }
    if (!adding.length && !removing.size && FIELDS.every((f) => modes[f] === 'keep'))
      return setError(M.info.nothing);
    if (Object.keys(proposed).length) {
      if (!s.infoRevisions || (multiple && preview.data?.overwritten === undefined))
        return setError(M.info.loadFailed);
      change.expectedInfo = s.infoRevisions;
      if (multiple) change.expectedOverwritten = preview.data?.overwritten;
    }
    save.mutate(
      { change, count: s.photos },
      {
        onSuccess: (r) => {
          toast(M.info.applied(r.photos));
          onClose();
        },
        onError: (e) => {
          setError(e instanceof ApiError ? e.message : M.info.failed);
          if (e instanceof ApiError && e.code === 'photo_info_changed') {
            void summary.refetch();
            if (multiple) void preview.refetch();
          }
        },
      },
    );
  };

  return (
    <form
      className="organize-form organize-info"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <p>
        <b>{targetLine(target, s?.photos)}</b>
      </p>
      <div className="organize-form organize-fields">
        <p className="small muted">{M.info.lead}</p>

        <fieldset className="organize-group" disabled={save.isPending}>
          <legend>{M.info.tagsNow}</legend>
          {!s ? (
            <p className="small muted">{M.info.loading}</p>
          ) : s.tags.length === 0 ? (
            <p className="small muted">{M.info.noTags}</p>
          ) : (
            <ul className="organize-chips">
              {s.tags.map((t) => {
                const off = removing.has(t.value);
                return (
                  <li key={t.value}>
                    <button
                      type="button"
                      className={['organize-chip', 'toggle', off && 'off']
                        .filter(Boolean)
                        .join(' ')}
                      aria-pressed={off}
                      aria-label={off ? M.info.keepTag(t.value) : M.info.removeTag(t.value)}
                      onClick={() =>
                        setRemoving((r) => {
                          const next = new Set(r);
                          if (off) next.delete(t.value);
                          else next.add(t.value);
                          return next;
                        })
                      }
                    >
                      {M.info.tagCount(t.value, t.count)}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {removing.size > 0 && (
            <p className="small">
              {M.info.willRemove}: {[...removing].join(', ')}
            </p>
          )}
        </fieldset>

        <fieldset className="organize-group" disabled={save.isPending}>
          <legend>
            <label htmlFor={`${id}-tag`}>{M.info.addTag}</label>
          </legend>
          <div className="organize-inline">
            <input
              id={`${id}-tag`}
              className="input"
              list={`${id}-tags`}
              maxLength={40}
              placeholder={M.info.addTagPlaceholder}
              aria-describedby={`${id}-tag-hint`}
              aria-invalid={tagError !== null}
              value={typed}
              onChange={(e) => {
                setTyped(e.target.value);
                setTagError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addTag();
                }
              }}
            />
            <datalist id={`${id}-tags`}>
              {(facets.data?.tags ?? []).map((t) => (
                <option key={t.value} value={t.value} />
              ))}
            </datalist>
            <Button size="sm" onClick={addTag}>
              {M.info.addTagButton}
            </Button>
          </div>
          <p id={`${id}-tag-hint`} className="small muted">
            {M.info.addTagHint}
          </p>
          {tagError && <FormError>{tagError}</FormError>}
          {adding.length > 0 && (
            <ul className="organize-chips">
              {adding.map((t) => (
                <li key={t}>
                  <button
                    type="button"
                    className="organize-chip toggle on"
                    aria-label={M.info.dropAdd(t)}
                    onClick={() => setAdding((a) => a.filter((x) => x !== t))}
                  >
                    + {t}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </fieldset>

        {FIELDS.map((f) => (
          <fieldset
            key={f}
            className="organize-group"
            aria-label={M.info.field[f]}
            disabled={save.isPending}
          >
            <legend>
              {M.info.field[f]} <span className="small muted">{now(f)}</span>
            </legend>
            <div className="seg" role="radiogroup" aria-label={M.info.field[f]}>
              {(['keep', 'set', 'clear'] as const).map((m) => (
                <label key={m}>
                  <input
                    type="radio"
                    name={`${id}-${f}`}
                    value={m}
                    checked={modes[f] === m}
                    onChange={() => setModes((x) => ({ ...x, [f]: m }))}
                  />
                  {M.info.modes[m]}
                </label>
              ))}
            </div>
            {modes[f] === 'set' && (
              <input
                className="input"
                aria-label={M.info.valueOf(M.info.field[f])}
                type={f === 'taken' ? 'datetime-local' : 'text'}
                list={f === 'taken' ? undefined : `${id}-${f}-values`}
                maxLength={64}
                value={values[f]}
                onChange={(e) => setValues((v) => ({ ...v, [f]: e.target.value }))}
              />
            )}
            {f !== 'taken' && (
              <datalist id={`${id}-${f}-values`}>
                {((f === 'lot' ? facets.data?.lots : facets.data?.cameras) ?? []).map((v) => (
                  <option key={v.value} value={v.value} />
                ))}
              </datalist>
            )}
          </fieldset>
        ))}
      </div>
      {multiple &&
        !save.isPending &&
        (preview.isError ? (
          <>
            <FormError>{M.info.loadFailed}</FormError>
            <Button onClick={() => void preview.refetch()}>{common.retry}</Button>
          </>
        ) : (
          <p role="status">
            {ready ? `이미 다른 값이 있는 사진 ${preview.data?.overwritten}장` : M.info.loading}
          </p>
        ))}
      {save.isPending ? (
        <span className="small" role="status">
          {W.bulk.progress.info(save.variables.count)}
        </span>
      ) : (
        feedback
      )}
      <div className="row acts">
        <Button onClick={onClose}>{save.isPending ? common.close : M.info.cancel}</Button>
        <Button type="submit" variant="primary" disabled={!canSubmit}>
          {M.info.apply}
        </Button>
      </div>
    </form>
  );
}
