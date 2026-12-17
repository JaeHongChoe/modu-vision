import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/types';
import { actionProblem, type ActionProblem } from '../api/storageWarning';
import { Button, LinkButton } from '../components/Button';
import { exportFileName, saveBlob } from '../domain/download';
import { assistantLocal as L } from '../messages.assistantLocal';
import { ActionMessage } from '../screens/StorageReadNotice';
import { receiveFile, type AssistantFile } from './downloads';

const D = L.download;

type Page = { file: AssistantFile; number: number };
type Receipt = { page: Page; next: AssistantFile | null; unknown: boolean };

function problem(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'assistant_download_format') return D.badFile;
    if (['http-403', 'forbidden', 'permission_denied'].includes(error.code)) return D.denied;
    if (['http-404', 'not_found'].includes(error.code)) return D.missing;
  }
  return actionProblem(error, D.failed);
}

export function DownloadAction({
  file,
  project,
  admin,
  name,
}: {
  file: AssistantFile;
  project: string;
  admin: boolean;
  name: string;
}) {
  const current = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [failure, setFailure] = useState<{ error: ActionProblem; page: Page } | null>(null);
  useEffect(() => () => current.current?.abort(), []);

  const take = async (page: Page) => {
    if (current.current) return;
    const controller = (current.current = new AbortController());
    setBusy(true);
    setCancelled(false);
    setFailure(null);
    try {
      const { blob, next, unknown } = await receiveFile(page.file, controller.signal);
      if (controller.signal.aborted) return;
      const kind =
        file.kind.name +
        (file.description ? ' ' + file.description : '') +
        (file.records ? ' ' + D.page(page.number) : '');
      saveBlob(blob, exportFileName(name, kind, file.format));
      setReceipt({ page, next, unknown });
    } catch (error) {
      if (!controller.signal.aborted) setFailure({ error: problem(error), page });
    } finally {
      if (!controller.signal.aborted) {
        current.current = null;
        setBusy(false);
      }
    }
  };
  const stop = () => {
    current.current?.abort();
    current.current = null;
    setBusy(false);
    setCancelled(true);
  };
  const range = file.records;
  const format = file.format.toUpperCase();
  const next = receipt?.next ? { file: receipt.next, number: receipt.page.number + 1 } : null;
  const request = failure?.page ?? next ?? receipt?.page ?? { file, number: 1 };
  const action = failure
    ? D.retry
    : next
      ? D.next(format)
      : range && receipt
        ? D.repeat(receipt.page.number)
        : file.kind.receive(format);
  return (
    <>
      {file.description && <p className="tl-note">{file.description}</p>}
      {file.kind === D.model && <p className="tl-note">{D.modelNote}</p>}
      {range && (
        <p className="tl-note">
          {[
            range.start &&
              D.start(range.start.length === 10 ? range.start + ' 00:00 UTC' : range.start),
            range.end && D.end(range.end.length === 10 ? range.end + ' 00:00 UTC' : range.end),
            range.after && D.continuation,
            D.range(range.limit),
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
      )}
      <div className="tl-acts">
        <Button size="sm" disabled={busy} onClick={() => void take(request)}>
          {action}
        </Button>
        {busy ? (
          <LinkButton onClick={stop}>{D.stop}</LinkButton>
        ) : (
          receipt &&
          next &&
          !failure && (
            <LinkButton onClick={() => void take(receipt.page)}>
              {D.repeat(receipt.page.number)}
            </LinkButton>
          )
        )}
      </div>
      {failure ? (
        <p className="tl-note" role="alert">
          <strong>
            {file.kind.name} {format}
            {range ? ' · ' + D.page(failure.page.number) : ''}
          </strong>{' '}
          <ActionMessage problem={failure.error} project={project} admin={admin} />
        </p>
      ) : busy || cancelled || receipt ? (
        <p className="tl-note" role="status">
          {busy
            ? D.waiting
            : cancelled
              ? D.stopped
              : receipt && range
                ? D.sentPage(receipt.page.number) +
                  ' ' +
                  (receipt.unknown ? D.unknown : receipt.next ? D.more : D.last)
                : D.sent}
        </p>
      ) : null}
    </>
  );
}
