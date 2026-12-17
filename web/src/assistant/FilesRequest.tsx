import { useLayoutEffect, useRef, useState } from 'react';
import { DropZone } from '../components/DropZone';
import { pickFiles } from '../components/files';
import { Button } from '../components/Button';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { actionProblem, type ActionProblem } from '../api/storageWarning';
import { ActionMessage } from '../screens/StorageReadNotice';
import { useAttachment } from './useAttachment';
import { AttachmentSummary, UploadStatus } from './AttachmentSummary';
import { attachmentIssue, singlePhoto, uploadProblem } from './attachmentPlan';
import { useAssistantAccess } from './useAssistantAccess';
import type { FilesItem } from './timeline';
import { filePrompt } from './filePrompt';

interface Props {
  item: FilesItem;
  project: string | undefined;
  isAdmin: boolean;
  unavailable: boolean;
  onAttach: (requestId: string, handles: string[]) => Promise<boolean>;
}

export function FilesRequest({ item, project, isAdmin, unavailable, onAttach }: Props) {
  const access = useAssistantAccess(project, isAdmin);
  const attach = useAttachment(project, access.task);
  const { purpose } = item;
  const labels = purpose === 'import_labels';
  const allowed = labels || purpose === 'import_photos' ? access.canImport : access.canOperate;
  const denied = attach.denied || !allowed;
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ActionProblem | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const attachment = attach.attachment;
  const actions = useRef<HTMLDivElement>(null);
  const { heading, lead } = filePrompt(purpose);
  useLayoutEffect(() => {
    if (attachment || problem) actions.current?.scrollIntoView({ block: 'nearest' });
  }, [attachment, problem]);
  if (!purpose)
    return (
      <div data-files className="tl-card question" tabIndex={-1}>
        <h3>{heading}</h3>
        <p role="alert" tabIndex={-1}>
          {lead}
        </p>
      </div>
    );
  const canSend =
    !busy &&
    !unavailable &&
    !denied &&
    (!labels || confirmed) &&
    attachment?.purpose === purpose &&
    attachment.project === project &&
    !attachmentIssue(attachment.plan, purpose);
  const includeJson = access.task === 'segmentation' && purpose === 'import_photos';
  const choose = (files: File[]) => {
    if (files.length === 0 || busy || denied) return;
    setConfirmed(false);
    attach.choose(files, purpose);
    setProblem(null);
  };
  const send = async () => {
    if (!canSend) return;
    setProblem(null);
    setBusy(true);
    try {
      const handles = await attach.upload();
      if (!(await onAttach(item.requestId, handles))) setProblem(M.files.sendFailed);
    } catch (error) {
      if (!attach.checkDenied(error)) setProblem(actionProblem(error, uploadProblem(error, true)));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="tl-card question" data-files tabIndex={-1}>
      <h3>{heading}</h3>
      <p>{lead}</p>
      {access.loading ? (
        <p role="status">{L.checkingAccess}</p>
      ) : access.failed ? (
        <div role="alert">
          <p>{L.accessError}</p>
          <Button size="sm" onClick={() => void access.reload()}>
            {L.checkAccess}
          </Button>
        </div>
      ) : (
        denied && (
          <p className="tl-note" role="alert" tabIndex={-1}>
            {L.waitingDenied}
          </p>
        )
      )}
      <DropZone compact className="cmp-drop" onFiles={choose}>
        <div className="cmp-attach-in">
          <div className="cmp-attach-acts">
            {!singlePhoto(purpose) && (
              <Button
                size="sm"
                disabled={busy || denied}
                onClick={async () => choose(await pickFiles({ directory: true }))}
              >
                {M.attachFolder}
              </Button>
            )}
            <Button
              size="sm"
              disabled={busy || denied}
              onClick={async () =>
                choose(
                  await pickFiles({
                    directory: false,
                    multiple: !singlePhoto(purpose),
                    accept: labels
                      ? 'image/*,.json,.txt,.xml,.yaml,.yml'
                      : includeJson
                        ? 'image/*,.json'
                        : 'image/*',
                  }),
                )
              }
            >
              {labels ? L.requestFiles.pick : M.attachPhotos}
            </Button>
          </div>
          {labels && !attachment && <span className="small muted">{L.requestFiles.formats}</span>}
          {includeJson && <span className="small muted">{M.attachJson}</span>}
          {attachment && (
            <AttachmentSummary
              attachment={attachment}
              busy={busy}
              clear={() => {
                setConfirmed(false);
                attach.clear();
                setProblem(null);
              }}
              chooseFirst={denied ? undefined : (file) => choose([file])}
            />
          )}
          <div className="cmp-attach-in" ref={actions}>
            {labels && attachment && !attachmentIssue(attachment.plan, purpose) && !denied && (
              <label className="cmp-follow">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                {L.requestFiles.confirm}
              </label>
            )}
            {attach.progress && <UploadStatus progress={attach.progress} cancel={attach.cancel} />}
            <div className="tl-acts">
              <Button size="sm" variant="primary" disabled={!canSend} onClick={() => void send()}>
                {busy ? M.files.sending : M.files.send}
              </Button>
            </div>
            {problem && (
              <p className="tl-note" role="alert">
                <ActionMessage problem={problem} admin={isAdmin} project={project} />
              </p>
            )}
          </div>
        </div>
      </DropZone>
    </div>
  );
}
