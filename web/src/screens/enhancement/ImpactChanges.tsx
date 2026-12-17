import { useMemo, useState } from 'react';
import {
  ApiError,
  useEnhancementPhotos,
  usePreviewEnhancement,
  type EnhancementAudit,
} from '../../api';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { bodyFromResolved, impactPhotos } from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';
import { CompareView } from './CompareView';
import { useComparePreferences } from './useComparePreferences';

type Props = { projectId: string; audit: EnhancementAudit };

const verdict = (value: keyof typeof M.impactVerdict, missed?: boolean) =>
  value === 'REVIEW' && missed ? M.impactMissedReview : M.impactVerdict[value];

export function ImpactChanges({ projectId, audit }: Props) {
  const [open, setOpen] = useState(false);
  const count = audit.validation.changed + audit.test.changed;
  if (!count) return null;
  if ([audit.validation, audit.test].some((s) => (s.changes?.length ?? 0) !== s.changed))
    return <p className="small muted">{M.impactNoIds}</p>;
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{M.impactActions(count)}</summary>
      {open && <ChangedPhoto projectId={projectId} audit={audit} />}
    </details>
  );
}

function ChangedPhoto({ projectId, audit }: Props) {
  const photos = useEnhancementPhotos(projectId);
  const preview = usePreviewEnhancement(projectId);
  const preferences = useComparePreferences();
  const rows = useMemo(() => impactPhotos(audit), [audit]);
  const names = useMemo(() => new Map(photos.data?.map((p) => [p.id, p.name])), [photos.data]);
  const [index, setIndex] = useState(0);
  const item = rows[index];
  if (photos.isError)
    return <ErrorBlock message={M.dataFailed} onRetry={() => void photos.refetch()} />;
  if (!item || !photos.data) return <LoadingBlock />;
  const name = names.get(item.photoId);
  const show = (i: number) => {
    setIndex(i);
    const next = rows[i];
    if (!next || !names.has(next.photoId)) {
      preview.reset();
      return;
    }
    preview.mutate({ photoId: next.photoId, recipe: bodyFromResolved(audit.recipe) });
  };
  const result = preview.data?.sourcePhotoId === item.photoId ? preview.data : null;
  return (
    <div className="body stack">
      <div className="field">
        <label htmlFor="enh-change">{M.impactPhoto}</label>
        <select
          className="select"
          id="enh-change"
          value={index}
          onChange={(e) => show(Number(e.target.value))}
        >
          {rows.map((r, i) => (
            <option key={r.photoId} value={i}>
              {i + 1} / {rows.length} · {M[r.split]} · {r.missed ? M.impactNewTitle + ' · ' : ''}
              {names.get(r.photoId) ?? M.impactUnknownPhoto} · {verdict(r.before, r.missedBefore)} →{' '}
              {verdict(r.after, r.missedAfter)}
            </option>
          ))}
        </select>
      </div>
      <div className="row">
        <Button size="sm" disabled={!index} onClick={() => show(index - 1)}>
          {M.impactPrev}
        </Button>
        <Button size="sm" disabled={index + 1 === rows.length} onClick={() => show(index + 1)}>
          {M.impactNext}
        </Button>
        {item.missed && <Pill tone="bad">{M.impactNewTitle}</Pill>}
        <span>
          {M.impactOriginal} · {item.defective ? M.impactDefective : M.impactNormal}
        </span>
        {name && !result && !preview.isError && (
          <Button size="sm" disabled={preview.isPending} onClick={() => show(index)}>
            {preview.isPending ? M.previewing : M.impactPreview}
          </Button>
        )}
      </div>
      {preview.isError && (
        <ErrorBlock
          message={preview.error instanceof ApiError ? preview.error.message : M.previewFailed}
          onRetry={() => show(index)}
        />
      )}
      {name && result && (
        <CompareView
          key={item.photoId}
          preferences={preferences}
          name={name}
          originalUrl={result.originalUrl}
          enhancedUrl={result.enhancedUrl}
          serverLabel={result.label}
        />
      )}
    </div>
  );
}
