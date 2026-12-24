import {
  useEffect,
  useId,
  useImperativeHandle,
  useRef,
  useState,
  type KeyboardEvent,
  type Ref,
} from 'react';
import { Button } from '../components/Button';
import { DropZone } from '../components/DropZone';
import { pickFiles } from '../components/files';
import { AttachmentSummary, UploadStatus } from './AttachmentSummary';
import { assistant as M } from '../messages';
import {
  assistantLocal as L,
  assistantInputWarning,
  taskRequests,
} from '../messages.assistantLocal';
import { assistantUx as AU } from '../messages.review';
import { ClipIcon } from '../components/icons';
import { startersFor, type Where } from './sync';
import { useAttachment } from './useAttachment';
import { actionProblem, type ActionProblem } from '../api/storageWarning';
import { ActionMessage } from '../screens/StorageReadNotice';
import { attachmentIssue, uploadProblem } from './attachmentPlan';
import type { TaskKind } from '../api/types';

export interface ComposerActions {
  recover(text: string): void;
}

interface Props {
  connection?: string;
  project: string | undefined;
  actions?: Ref<ComposerActions>;
  projectName?: string;
  where: Where;
  task: TaskKind | undefined;
  /** 실행 중이라 새 요청을 받을 수 없다 */
  disabled: boolean;
  /** 키가 없어 보낼 수 없다 */
  blocked: boolean;
  explainOnly: boolean;
  canOperate: boolean;
  canImport: boolean;
  isAdmin: boolean;
  startError: ActionProblem | null;
  onSend: (input: { message: string; handles: string[]; follow: boolean }) => Promise<boolean>;
  /** 처음 화면에서만 보이는 안내와 시작 문장 */
  showStarters: boolean;
}

/** 요청 입력, 시작 문장, 사진 첨부. 초점은 사용자가 도우미에서 일하던 때에만 받는다 (keepFocus.ts). */
export function Composer({
  connection,
  project,
  actions,
  projectName,
  where,
  task,
  disabled,
  blocked,
  explainOnly,
  canOperate,
  canImport,
  isAdmin,
  startError,
  onSend,
  showStarters,
}: Props) {
  const [message, setMessage] = useState('');
  const [draftProject, setDraftProject] = useState(project);
  const [recovered, setRecovered] = useState(false);
  const changed = Boolean(message.trim()) && draftProject !== project;
  const [follow, setFollow] = useState(false);
  const [requestedPurpose, setPurpose] = useState<'import_photos' | 'predict'>(
    where === 'result' ? 'predict' : 'import_photos',
  );
  const [sending, setSending] = useState(false);
  const [attachShown, setAttachShown] = useState(false);
  const [examplesOpen, setExamplesOpen] = useState(true);
  const [problem, setProblem] = useState<ActionProblem | null>(null);
  const attach = useAttachment(project, task);
  const id = useId();
  const input = useRef<HTMLTextAreaElement>(null);
  const options = useRef<HTMLDivElement>(null);
  const { attachment } = attach;
  // 설정을 다시 읽더라도 이미 쓴 문장이나 첨부를 새 공급자에게 그대로 넘기지 않는다.
  const hasDraft = Boolean(message.trim() || attachment);
  const [draftConnection, setDraftConnection] = useState(connection);
  useEffect(() => {
    if (!hasDraft) setDraftConnection(connection);
    if (!hasDraft && problem === L.providerChanged) setProblem(null);
  }, [hasDraft, connection, problem]);
  const needsConfirmation =
    !blocked && hasDraft && (problem === L.providerChanged || draftConnection !== connection);
  const canAttach = !blocked && !explainOnly && (canImport || canOperate);
  useImperativeHandle(actions, () => ({
    recover(text: string) {
      if (disabled || sending) return;
      input.current?.focus();
      if (attachment || message.trim()) {
        setProblem(M.retryBusy);
        return;
      }
      setMessage(text);
      setDraftProject(project);
      setProblem(null);
      setRecovered(true);
      setExamplesOpen(false);
    },
  }));
  const purpose =
    attachment?.purpose ??
    (!project || !canOperate ? 'import_photos' : !canImport ? 'predict' : requestedPurpose);
  const purposeAllowed = purpose === 'predict' ? canOperate : canImport;
  const attachmentProblem = !attachment
    ? null
    : attachment.project !== project
      ? L.projectChanged
      : explainOnly
        ? L.removeAttachment
        : !purposeAllowed || attach.denied
          ? L.attachDenied
          : null;
  const notice =
    attachmentProblem ??
    (changed ? M.draftChanged : needsConfirmation ? L.providerChanged : (problem ?? startError));
  const unavailable =
    disabled || sending || changed || needsConfirmation || Boolean(attachmentProblem);
  const limitNotice = assistantInputWarning(message);
  const cannotSend =
    !!limitNotice ||
    unavailable ||
    blocked ||
    !message.trim() ||
    Boolean(attachment && attachmentIssue(attachment.plan, attachment.purpose));

  const changePurpose = (next: 'import_photos' | 'predict') => {
    if (!canAttach || unavailable) return;
    setPurpose(next);
    if (attachment) attach.choose(attachment.files, next);
    setProblem(null);
  };

  const choose = (files: File[]) => {
    if (files.length === 0 || !canAttach || unavailable) return;
    attach.choose(files, purpose);
    setProblem(null);
    setExamplesOpen(false);
  };

  const clear = () => {
    attach.clear();
    setProblem(null);
  };

  const submit = async () => {
    if (cannotSend) return;
    const text = message.trim();
    setSending(true);
    setProblem(null);
    try {
      const handles = await attach.upload();
      const ok = await onSend({ message: text, handles, follow: !explainOnly && follow });
      if (ok) {
        setMessage('');
        setRecovered(false);
        attach.clear();
        setAttachShown(false);
      }
    } catch (e) {
      if (!attach.checkDenied(e)) setProblem(actionProblem(e, uploadProblem(e)));
    } finally {
      setSending(false);
    }
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // 한글 조합 중의 Enter는 글자를 확정하는 키이므로 보내지 않는다.
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  };

  const starters = canOperate ? startersFor(where, task) : [];
  const placeholder = explainOnly
    ? L.explainPlaceholder
    : starters[0]
      ? taskRequests.example(starters[0].text)
      : project || !canOperate
        ? L.readPlaceholder
        : M.inputPlaceholder;
  const uploading = attach.progress;
  const includeJson = task === 'segmentation' && purpose === 'import_photos';
  const hasExamples = showStarters && !needsConfirmation && starters.length > 0;
  const showAttach = (attachShown && canAttach) || Boolean(attachment);

  return (
    <div className="cmp">
      {(hasExamples || showAttach) && (
        <div className="cmp-options" ref={options}>
          {hasExamples && (
            <details
              className="cmp-starters"
              open={examplesOpen}
              onToggle={(e) => setExamplesOpen(e.currentTarget.open)}
            >
              <summary className="cmp-kicker">{M.starters}</summary>
              <div className="cmp-chips">
                {starters.map((s) => (
                  <button
                    key={s.text}
                    type="button"
                    className="ap-chip"
                    disabled={unavailable || blocked}
                    onClick={() => {
                      setMessage(s.text);
                      setDraftProject(project);
                      setRecovered(false);
                      if (s.photos || showAttach) setExamplesOpen(false);
                      if (s.photos) {
                        changePurpose(where === 'result' ? 'predict' : 'import_photos');
                        setAttachShown(true);
                      }
                      input.current?.focus();
                    }}
                  >
                    {s.text}
                  </button>
                ))}
              </div>
            </details>
          )}
          {showAttach && (
            <div className="cmp-attach" id={`${id}-attach`}>
              <DropZone compact className="cmp-drop" onFiles={choose}>
                <div className="cmp-attach-in">
                  {attachShown && canAttach && (
                    <>
                      {canImport && !canOperate && (
                        <span className="small muted">{L.importOnly}</span>
                      )}
                      <div className="cmp-attach-acts">
                        {project && canAttach && canOperate && canImport && (
                          <div className="cmp-purpose" role="group" aria-label={M.attachTitle}>
                            <button
                              type="button"
                              disabled={unavailable}
                              aria-pressed={purpose === 'import_photos'}
                              onClick={() => changePurpose('import_photos')}
                            >
                              {M.attachPurposeTrain}
                            </button>
                            <button
                              type="button"
                              disabled={unavailable}
                              aria-pressed={purpose === 'predict'}
                              onClick={() => changePurpose('predict')}
                            >
                              {M.attachPurposeJudge}
                            </button>
                          </div>
                        )}
                        <Button
                          size="sm"
                          disabled={unavailable || !canAttach}
                          onClick={async () => choose(await pickFiles({ directory: true }))}
                        >
                          {M.attachFolder}
                        </Button>
                        <Button
                          size="sm"
                          disabled={unavailable || !canAttach}
                          onClick={async () =>
                            choose(
                              await pickFiles({
                                directory: false,
                                accept: includeJson ? 'image/*,.json' : 'image/*',
                                multiple: purpose !== 'predict',
                              }),
                            )
                          }
                        >
                          {M.attachPhotos}
                        </Button>
                      </div>
                      {!attachment && <span className="small muted">{M.attachDrop}</span>}
                      {includeJson && <span className="small muted">{M.attachJson}</span>}
                    </>
                  )}
                  {attachment && (
                    <>
                      {!attachShown && (
                        <strong className="small">
                          {purpose === 'predict' ? M.attachPurposeJudge : M.attachPurposeTrain}
                        </strong>
                      )}
                      <AttachmentSummary
                        attachment={attachment}
                        busy={sending}
                        clear={clear}
                        chooseFirst={
                          !unavailable && canAttach ? (file) => choose([file]) : undefined
                        }
                      />
                    </>
                  )}
                  <details className="ap-more">
                    <summary>{M.attachHelp}</summary>
                    <p className="small muted">{M.attachLead}</p>
                  </details>
                </div>
              </DropZone>
              {uploading && <UploadStatus progress={uploading} cancel={attach.cancel} />}
            </div>
          )}
        </div>
      )}
      <div className="cmp-entry">
        <label className="cmp-label" htmlFor={`${id}-msg`}>
          {M.inputLabel}
        </label>
        <div className="cmp-row">
          <button
            type="button"
            className="iconbtn cmp-clip"
            aria-label={AU.attach}
            title={AU.attach}
            aria-expanded={attachShown}
            aria-controls={showAttach ? `${id}-attach` : undefined}
            disabled={disabled || sending || !canAttach}
            onClick={() => {
              if (!attachShown) setExamplesOpen(false);
              setAttachShown((v) => !v);
              if (options.current) options.current.scrollTop = 0;
            }}
          >
            <ClipIcon />
          </button>
          <textarea
            id={`${id}-msg`}
            ref={input}
            className="cmp-text"
            rows={3}
            aria-invalid={limitNotice ? true : undefined}
            value={message}
            placeholder={placeholder}
            disabled={disabled || sending}
            onChange={(e) => {
              const value = e.target.value;
              if (!message.trim()) setDraftProject(project);
              if (!value.trim()) setRecovered(false);
              if (problem === M.retryBusy) setProblem(null);
              setMessage(value);
            }}
            onKeyDown={onKey}
            aria-describedby={[`${id}-hint`, limitNotice && `${id}-limit`, notice && `${id}-notice`]
              .filter(Boolean)
              .join(' ')}
          />
        </div>
        {limitNotice && (
          <p id={`${id}-limit`} className="cmp-error" role="alert">
            {limitNotice}
          </p>
        )}
        {notice && (
          <p id={`${id}-notice`} className="cmp-error" role="alert">
            <ActionMessage problem={notice} admin={isAdmin} project={project} />
            {needsConfirmation && notice === L.providerChanged && (
              <Button
                size="sm"
                disabled={disabled || sending}
                onClick={() => {
                  setDraftConnection(connection);
                  if (problem === L.providerChanged) setProblem(null);
                  input.current?.focus();
                }}
              >
                {L.confirmProvider}
              </Button>
            )}
          </p>
        )}
        {recovered && !changed && (
          <div className="small cmp-recovered" role="status">
            <strong>
              {M.requestTarget(project ? projectName || M.past.missingProject : M.past.noProject)}
            </strong>
            <p>{M.retryReady}</p>
          </div>
        )}
        {!explainOnly && (
          <label className="cmp-follow">
            <input
              type="checkbox"
              disabled={disabled || sending}
              checked={follow}
              onChange={(e) => setFollow(e.target.checked)}
            />
            <span>
              {M.followLabel}
              {follow && <span className="small muted cmp-follow-hint">{M.followHint}</span>}
            </span>
          </label>
        )}
        <div className="cmp-send">
          <p className="small muted" id={`${id}-hint`}>
            {M.inputHint}
          </p>
          <Button variant="primary" disabled={cannotSend} onClick={() => void submit()}>
            {sending ? M.sending : M.send}
          </Button>
        </div>
      </div>
    </div>
  );
}
