import { useLayoutEffect, useRef, useState } from 'react';
import { Button } from '../components/Button';
import { ProgressBar } from '../components/ProgressBar';
import { assistant as M } from '../messages';
import { attachmentIssue, attachmentSize, singlePhoto } from './attachmentPlan';
import type { Attachment, UploadProgress } from './useAttachment';

function FileList({ plan, excluded = false }: Pick<Attachment, 'plan'> & { excluded?: boolean }) {
  const list = useRef<HTMLDetailsElement>(null);
  const [open, setOpen] = useState(false);
  useLayoutEffect(() => {
    if (open) list.current?.scrollIntoView({ block: 'nearest' });
  }, [open]);
  return (
    <details className="cmp-files" ref={list} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{excluded ? M.attachSkipped(plan.skipped.length) : M.attachList}</summary>
      {open && (
        <ul>
          {excluded
            ? plan.skipped.map(({ name, reason }, index) => (
                <li key={index}>
                  <bdi>{name}</bdi> · {M.attachReasons[reason]}
                </li>
              ))
            : plan.batches.flat().map((entry, index) => (
                <li key={index}>
                  <bdi>{entry.name}</bdi> · {attachmentSize(entry.size)}
                </li>
              ))}
        </ul>
      )}
    </details>
  );
}

export function AttachmentSummary({
  attachment,
  busy,
  clear,
  chooseFirst,
}: {
  attachment: Attachment;
  busy: boolean;
  clear: () => void;
  chooseFirst: ((file: File) => void) | undefined;
}) {
  const { plan, purpose } = attachment;
  const issue = attachmentIssue(plan, purpose);
  const first = plan.batches[0]?.[0];
  const single = singlePhoto(purpose);
  return (
    <div className="cmp-summary small">
      <div className="cmp-count">
        {plan.files > 0 && (
          <span role="status" title={M.attachBytes(plan.bytes)}>
            {M.attachSummary(plan.photos, attachmentSize(plan.bytes), plan.files - plan.photos)}
          </span>
        )}
        <button type="button" className="link" onClick={clear} disabled={busy}>
          {M.attachRemove}
        </button>
      </div>
      {issue && (
        <p className="cmp-error" role="alert">
          {issue}
        </p>
      )}
      {first && (plan.files === 1 || single) && (
        <div className="cmp-count">
          <span>
            {single && issue && M.attachFirst + ' · '}
            <bdi>{first.name}</bdi>
          </span>
          {single && issue && chooseFirst && (
            <Button size="sm" disabled={busy} onClick={() => chooseFirst(first.file)}>
              {M.attachKeepFirst}
            </Button>
          )}
        </div>
      )}
      {plan.files > 1 && <FileList plan={plan} />}
      {plan.skipped.length > 0 && <FileList plan={plan} excluded />}
    </div>
  );
}

export function UploadStatus({
  progress,
  cancel,
}: {
  progress: NonNullable<UploadProgress>;
  cancel: () => void;
}) {
  const { loaded, total } = progress;
  const label =
    loaded >= total
      ? M.uploadReceiving
      : M.uploading(attachmentSize(loaded), attachmentSize(total));
  return (
    <div className="cmp-upload">
      <ProgressBar value={total > 0 ? loaded / total : 0} label={label} />
      <div className="cmp-count">
        <p className="small">{label}</p>
        <Button size="sm" onClick={cancel}>
          {M.uploadCancel}
        </Button>
      </div>
    </div>
  );
}
