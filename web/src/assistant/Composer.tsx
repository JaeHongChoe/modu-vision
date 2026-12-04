import { useId, useRef, useState, type KeyboardEvent } from 'react';
import { Button } from '../components/Button';
import { DropZone } from '../components/DropZone';
import { pickFiles } from '../components/files';
import { ProgressBar } from '../components/ProgressBar';
import { assistant as M } from '../messages';
import { assistantUx as AU } from '../messages.review';
import { ClipIcon } from '../components/icons';
import { startersFor, type Where } from './sync';
import { MAX_HANDLES, useAttachment, type Purpose } from './useAttachment';
import { ApiError } from '../api/types';

interface Props {
  project: string | undefined;
  where: Where;
  detection: boolean;
  /** 실행 중이라 새 요청을 받을 수 없다 */
  disabled: boolean;
  /** 키가 없어 보낼 수 없다 */
  blocked: boolean;
  startError: string | null;
  onSend: (input: { message: string; handles: string[]; follow: boolean }) => Promise<boolean>;
  /** 처음 화면에서만 보이는 안내와 시작 문장 */
  showStarters: boolean;
}

const megabytes = (bytes: number) => Math.max(1, Math.round(bytes / (1024 * 1024)));

/** 요청 입력, 시작 문장, 사진 첨부. 초점은 사용자가 누르기 전에는 가져오지 않는다. */
export function Composer({
  project,
  where,
  detection,
  disabled,
  blocked,
  startError,
  onSend,
  showStarters,
}: Props) {
  const [message, setMessage] = useState('');
  const [follow, setFollow] = useState(false);
  const [purpose, setPurpose] = useState<Purpose>(where === 'result' ? 'predict' : 'import_photos');
  const [sending, setSending] = useState(false);
  const [attachShown, setAttachShown] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const attach = useAttachment(project, detection);
  const id = useId();
  const input = useRef<HTMLTextAreaElement>(null);
  const { attachment } = attach;
  const plan = attachment?.plan;

  const choose = (files: File[]) => {
    if (files.length === 0) return;
    attach.choose(files, purpose);
    setProblem(null);
  };

  // 사진은 미리 첨부해도 되고, 도우미가 실행 중에 요청하면 그때 첨부해도 된다.
  const submit = async () => {
    const text = message.trim();
    if (!text || sending || disabled || blocked) return;
    setSending(true);
    setProblem(null);
    try {
      let handles: string[] = [];
      if (attachment) {
        if (!plan || plan.files === 0) {
          setProblem(M.attachNone);
          return;
        }
        if (plan.batches.length > MAX_HANDLES) {
          setProblem(M.attachTooMany(MAX_HANDLES * 500));
          return;
        }
        handles = await attach.upload();
      }
      const ok = await onSend({ message: text, handles, follow });
      if (ok) {
        setMessage('');
        attach.clear();
      }
    } catch (e) {
      setProblem(
        e instanceof ApiError && e.code === 'aborted' ? M.uploadCancelled : M.uploadFailed,
      );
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

  const starters = startersFor(where);
  const uploading = attach.progress;
  // 첨부한 것이 있거나 올리는 중이면 접어 둘 수 없다.
  const attachOpen = attachShown || Boolean(attachment) || Boolean(uploading);

  return (
    <div className="cmp">
      {showStarters && starters.length > 0 && (
        <div className="cmp-starters">
          <p className="cmp-kicker">{M.starters}</p>
          <div className="cmp-chips">
            {starters.map((s) => (
              <button
                key={s.text}
                type="button"
                className="ap-chip"
                disabled={disabled || blocked}
                onClick={() => {
                  setMessage(s.text);
                  if (s.photos) {
                    setPurpose(where === 'result' ? 'predict' : 'import_photos');
                    setAttachShown(true);
                  }
                  // 문장만 채운다. 초점은 옮기지 않는다 (사용자가 읽고 고친 뒤 직접 보낸다).
                }}
              >
                {s.text}
              </button>
            ))}
          </div>
        </div>
      )}

      {attachOpen && (
        <div className="cmp-attach" id={`${id}-attach`}>
          <DropZone compact className="cmp-drop" onFiles={choose}>
            <div className="cmp-attach-in">
              <strong>{M.attachTitle}</strong>
              <span className="small muted">{M.attachLead}</span>
              {!attachment && <span className="small muted">{M.attachDrop}</span>}
              <div className="cmp-attach-acts">
                {where !== 'start' && (
                  <div className="cmp-purpose" role="group" aria-label={M.attachTitle}>
                    <button
                      type="button"
                      aria-pressed={purpose === 'import_photos'}
                      onClick={() => setPurpose('import_photos')}
                    >
                      {M.attachPurposeTrain}
                    </button>
                    <button
                      type="button"
                      aria-pressed={purpose === 'predict'}
                      onClick={() => setPurpose('predict')}
                    >
                      {M.attachPurposeJudge}
                    </button>
                  </div>
                )}
                <Button
                  size="sm"
                  disabled={disabled || sending}
                  onClick={async () => choose(await pickFiles({ directory: true }))}
                >
                  {M.attachFolder}
                </Button>
                <Button
                  size="sm"
                  disabled={disabled || sending}
                  onClick={async () => choose(await pickFiles({ directory: false }))}
                >
                  {M.attachPhotos}
                </Button>
              </div>
              {plan && (
                <p className="small cmp-summary" role="status">
                  {plan.files > 0
                    ? M.attachSummary(plan.files, megabytes(plan.bytes))
                    : M.attachNone}
                  {plan.skipped.length > 0 && ` ${M.attachSkipped(plan.skipped.length)}`}
                  {attachment?.purpose === 'predict' &&
                    plan.files > 1 &&
                    ` ${M.attachPredictOne}`}{' '}
                  <button type="button" className="link" onClick={attach.clear} disabled={sending}>
                    {M.attachRemove}
                  </button>
                </p>
              )}
            </div>
          </DropZone>
          {uploading && (
            <div className="cmp-upload">
              <ProgressBar
                value={uploading.total > 0 ? uploading.loaded / uploading.total : 0}
                label={M.uploading(megabytes(uploading.loaded), megabytes(uploading.total))}
              />
              <p className="small">
                {M.uploading(megabytes(uploading.loaded), megabytes(uploading.total))}
              </p>
              <Button size="sm" onClick={attach.cancel}>
                {M.uploadCancel}
              </Button>
            </div>
          )}
        </div>
      )}

      <label className="cmp-label" htmlFor={`${id}-msg`}>
        {M.inputLabel}
      </label>
      <div className="cmp-row">
        <button
          type="button"
          className="iconbtn cmp-clip"
          aria-label={AU.attach}
          title={AU.attach}
          aria-expanded={attachOpen}
          aria-controls={`${id}-attach`}
          disabled={disabled || sending}
          onClick={() => setAttachShown((v) => !v)}
        >
          <ClipIcon />
        </button>
        <textarea
          id={`${id}-msg`}
          ref={input}
          className="cmp-text"
          rows={3}
          maxLength={4000}
          value={message}
          placeholder={M.inputPlaceholder}
          disabled={disabled}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={onKey}
          aria-describedby={`${id}-hint`}
        />
      </div>
      <p className="small muted" id={`${id}-hint`}>
        {M.inputHint}
      </p>
      <label className="cmp-follow">
        <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
        <span>
          {M.followLabel}
          <span className="small muted cmp-follow-hint">{M.followHint}</span>
        </span>
      </label>
      {(problem ?? startError) && (
        <p className="cmp-error" role="alert">
          {problem ?? startError}
        </p>
      )}
      <div className="cmp-send">
        <Button
          variant="primary"
          disabled={!message.trim() || sending || disabled || blocked}
          onClick={() => void submit()}
        >
          {sending ? M.sending : M.send}
        </Button>
      </div>
    </div>
  );
}
