import { useId, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ApiError, useCanAdminister } from '../../api';
import { storageWarning } from '../../api/storageWarning';
import type { PretrainedFile } from '../../api/setup';
import { usePretrainedActions, usePretrainedFiles } from '../../api/setupHooks';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { FormError } from '../../components/FormError';
import { ProgressBar } from '../../components/ProgressBar';
import { LoadingBlock } from '../../components/StateMessage';
import { ActionMessage, ReadFailure } from '../StorageReadNotice';
import { Pill } from '../../components/Tag';
import { formatBytes, formatEventTime } from '../../domain/format';
import { readableText } from '../../domain/readableText';
import { lengthWarning } from '../../messages.input';
import { sbStart } from '../../messages.sbStart';
import { pretrained as M } from '../../messages.adminSetup';
import { install as I } from '../../messages.install';
import { optionalPretrained as O } from '../../messages.smallrows';
import './pretrained-install.css';

function fileSize(n: number) {
  return n < 1024 ? M.bytes(n) : formatBytes(n);
}

/** 없어도 두 검사 유형을 운영에 쓸 수 있는 파일. 관리 요약의 승인 수에도 들지 않는다. */
const isOptional = (item: PretrainedFile) =>
  item.recipe === 'yolox_s' || item.recipe === 'rfdetr_nano_obb';

function stateNote(item: PretrainedFile) {
  if (item.recipe === 'rfdetr_nano_obb' && item.state !== 'approved') return O.rotated[item.state];
  return isOptional(item) && item.state !== 'approved' ? O[item.state] : M.stateNote[item.state];
}

const tone = { approved: 'ok', unapproved: 'warn', invalid: 'bad', missing: 'warn' } as const;

/** 없어도 되는 파일이 없는 것은 할 일이 아니므로 색을 주지 않는다. */
const pillTone = (item: PretrainedFile) =>
  isOptional(item) && item.state === 'missing' ? {} : { tone: tone[item.state] };

/**
 * 관리 → 사전 학습 파일: 검출·분할이 쓰는 승인 파일의 상태, 올리기(나누어 보내기·이어 올리기), 승인 근거 기록.
 * 서버가 전체 SHA-256을 다시 계산해 승인 대상과 같을 때만 설치한다. 제품은 이 파일을 묶거나 받아 오지 않는다.
 */
export function PretrainedPanel() {
  const files = usePretrainedFiles();
  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      {files.isSuccess && !files.data.enabled && (
        <p role="status" className="prelabel-note warn">
          {M.disabled}
        </p>
      )}
      {files.isPending && <LoadingBlock text={M.loading} />}
      {files.isError && (
        <ReadFailure
          standalone
          error={files.error}
          message={files.error instanceof ApiError ? files.error.message : M.failed}
          onRetry={() => void files.refetch()}
        />
      )}
      {files.data && (
        <div className={files.isError ? undefined : 'stack'} hidden={files.isError}>
          {files.data.items.map((item) => (
            <FileCard
              key={item.recipe + '-' + item.sha256}
              item={item}
              installDir={files.data.installDir ?? null}
              refresh={() => void files.refetch()}
              reading={files.isFetching}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function FileCard({
  item,
  installDir,
  refresh,
  reading,
}: {
  item: PretrainedFile;
  installDir: string | null;
  refresh: () => void;
  reading: boolean;
}) {
  const actions = usePretrainedActions(item);
  const { change, action } = actions;
  const canUpload =
    item.recipe !== 'rfdetr_nano_obb' && (item.state === 'missing' || item.state === 'invalid');
  const problem = (
    <RegistrationProblem actions={actions} item={item} refresh={refresh} reading={reading} />
  );
  const direct = action?.kind === 'approve' && !action.upload;
  const installed = (
    <LicenceForm
      submitLabel={canUpload ? M.serverApprove : M.approve}
      busy={change.isPending}
      pending={change.isPending && direct}
      initialNote={
        item.state === 'unapproved' &&
        action?.kind === 'approve' &&
        (!action.upload || action.upload.sizeBytes === item.sizeBytes)
          ? action.licenceNote
          : ''
      }
      onSubmit={(licenceNote) => change.mutate({ kind: 'approve', licenceNote })}
    />
  );
  const purpose = M.purpose(item.task);
  const id = `pretrained-${item.recipe}`;
  const approved = item.state === 'approved';
  const facts = (
    <dl className="pretrained-facts small">
      <dt>{M.fields.file}</dt>
      <dd className="mono">{item.fileName}</dd>
      <dt>{M.fields.sha}</dt>
      <dd className="mono sha">{item.sha256}</dd>
      <dt>{M.fields.publisher}</dt>
      <dd>
        {item.publisher} · {item.notice}
      </dd>
      {item.source && (
        <>
          <dt>{I.pretrained.source}</dt>
          <dd className="mono source">
            <a className="link" href={item.source} target="_blank" rel="noreferrer noopener">
              {item.source}
            </a>
          </dd>
        </>
      )}
      <dt>{I.pretrained.sourcePage}</dt>
      <dd className="mono source">
        <a className="link" href={item.sourcePage} target="_blank" rel="noreferrer noopener">
          {item.sourcePage}
        </a>
      </dd>
      <dt>{I.pretrained.licence}</dt>
      <dd>
        {item.licence}{' '}
        <a className="link" href={item.licenceUrl} target="_blank" rel="noreferrer noopener">
          {item.licenceUrl}
        </a>
      </dd>
      {item.sizeBytes != null && item.state !== 'missing' && (
        <>
          <dt>{M.fields.size}</dt>
          <dd>{fileSize(item.sizeBytes)}</dd>
        </>
      )}
      {approved && (
        <>
          <dt>{M.fields.approved}</dt>
          <dd>
            {M.approvedLine(
              formatEventTime(item.approvedAt, true),
              typeof item.approvedBy === 'string' && readableText(item.approvedBy)
                ? item.approvedBy
                : null,
              item.approvedVia ? (M.via[item.approvedVia] ?? null) : null,
            )}
          </dd>
          {item.licenceNote && (
            <>
              <dt>{M.fields.note}</dt>
              <dd className="note-text">{item.licenceNote}</dd>
            </>
          )}
        </>
      )}
    </dl>
  );
  return (
    <Card pad className="stack pretrained-card" aria-labelledby={id}>
      <div className="row between">
        <h2 id={id} className="h3">
          {purpose} · {item.model}
        </h2>
        <Pill {...pillTone(item)}>{M.state[item.state]}</Pill>
      </div>
      {!approved && <p className="small">{stateNote(item)}</p>}
      {approved ? (
        <Fold summary={M.factsTitle}>
          <p className="small">{stateNote(item)}</p>
          {facts}
        </Fold>
      ) : (
        facts
      )}
      {actions.approved && (
        <p role="status" className="small form-ok">
          {isOptional(item)
            ? O.done(item.model, item.approvedVia === 'upload')
            : M.done(purpose, item.approvedVia === 'upload')}
        </p>
      )}
      {(!canUpload || direct) && problem}
      {item.state === 'unapproved' && (
        <section className="stack-sm" aria-label={M.unapprovedTitle}>
          {installed}
        </section>
      )}
      {canUpload && (
        <>
          <FetchSteps item={item} />
          <UploadBlock item={item} actions={actions} problem={direct ? null : problem} />
          {installDir && (
            <Fold summary={M.serverTitle}>
              <p className="small">{M.serverBody(installDir, item.fileName)}</p>
              {installed}
            </Fold>
          )}
        </>
      )}
    </Card>
  );
}

type FileActions = ReturnType<typeof usePretrainedActions>;

function RegistrationProblem({
  actions,
  item,
  refresh,
  reading,
}: {
  actions: FileActions;
  item: PretrainedFile;
  refresh: () => void;
  reading: boolean;
}) {
  const { action, change } = actions;
  const admin = useCanAdminister();
  if (!actions.problem || !action) return null;
  const error = change.error;
  const storage = storageWarning(error);
  if (
    !storage &&
    action.kind !== 'discard' &&
    error instanceof ApiError &&
    [
      'file_missing',
      'licence_note_required',
      'hash_mismatch',
      'invalid_size',
      'upload_incomplete',
      'forbidden',
      'too_large',
    ].includes(error.code)
  )
    return <FormError>{error.message}</FormError>;
  const code = error instanceof ApiError ? error.code : null;
  const discard =
    code === 'upload_delete_failed'
      ? M.discardFailed
      : code === 'upload_cleanup_failed'
        ? M.cleanupFailed
        : M.discardUnknown;
  const conflict =
    action.kind !== 'approve'
      ? null
      : code === 'approval_changed'
        ? M.approvalChanged
        : code === 'approval_busy'
          ? M.approvalBusy
          : null;
  const message =
    conflict ??
    (action.kind === 'approve'
      ? M.approvalUnknown + (change.isSuccess ? ' ' + M.receiptChanged : '')
      : action.kind === 'discard'
        ? discard
        : M.uploadUnknown);
  return (
    <div className="warn stack-sm" role="alert">
      <p>{message}</p>
      {storage && (
        <p>
          <ActionMessage problem={{ storage }} admin={admin} />
        </p>
      )}
      <p className="small">
        {M.current(M.state[item.state])}{' '}
        {item.state === 'approved'
          ? M.compareReceipt
          : conflict
            ? M.reviewAgain
            : item.state === 'unapproved'
              ? M.reviewInstalled
              : item.pendingUpload
                ? M.reviewPending
                : M.noPending}
      </p>
      <div className="row">
        <Button size="sm" onClick={refresh} disabled={reading}>
          {M.reread}
        </Button>
        <Button size="sm" onClick={() => change.reset()}>
          {M.dismiss}
        </Button>
      </div>
    </div>
  );
}

function UploadBlock({
  item,
  actions,
  problem,
}: {
  item: PretrainedFile;
  actions: FileActions;
  problem: ReactNode;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [pickError, setPickError] = useState('');
  const { change, action, received, sending, paused } = actions;
  const pending = sending ? null : item.pendingUpload;
  const complete = pending && pending.receivedBytes === pending.sizeBytes;
  const file = action?.kind === 'send' ? action.file : null;
  const fileName = pending?.fileName ?? (sending ? file?.name : null);
  const progress = sending ? actions.progress : paused || received ? pending : null;
  const pct = progress?.sizeBytes
    ? Math.floor((progress.receivedBytes / progress.sizeBytes) * 100)
    : 0;
  const busy = change.isPending;
  const purpose = M.purpose(item.task);
  const pick = (f?: File) => {
    if (!f || busy) return;
    if (f.name !== item.fileName) return setPickError(sbStart.fileName(item.fileName));
    // 모델 파일로 볼 수 없는 작은 조각과 서버의 업로드 한도를 넘는 파일만 거른다.
    // 설치된 파일의 크기는 잘못된 파일의 크기일 수도 있다. 승인 여부는 서버에서 확인한다.
    if (f.size < 1024 || f.size > 4 * 1024 ** 3) return setPickError(sbStart.fileSize);
    setPickError('');
    change.mutate({ kind: 'send', file: f });
  };
  return (
    <section className="stack-sm upload-block" aria-label={M.uploadTitle}>
      <h3 className="h4">{M.uploadTitle}</h3>
      <p className="small muted">{M.uploadHint}</p>
      {fileName && fileName !== item.fileName && (
        <p className="small muted">{M.nameWarning(item.fileName)}</p>
      )}
      {progress && (
        <div className="stack-sm">
          <ProgressBar
            value={progress.receivedBytes / progress.sizeBytes}
            label={`${M.uploadTitle} ${pct}%`}
          />
          <p className="small" role="status" aria-live="polite">
            {M.progress(fileSize(progress.receivedBytes), fileSize(progress.sizeBytes), pct)}
            {paused && !complete ? ` · ${M.paused}` : ''}
          </p>
        </div>
      )}
      {paused && !pending && (
        <p className="small" role="status">
          {M.pausedBeforeStart}
        </p>
      )}
      {pending && !complete && !paused && (
        <p className="small" role="status">
          {M.pending(
            pending.fileName,
            fileSize(pending.receivedBytes),
            fileSize(pending.sizeBytes),
          )}
        </p>
      )}
      {complete && actions.rejected && (
        <p className="small" role="status">
          {pending.fileName} · {fileSize(pending.sizeBytes)} · {M.rejectedUpload}
        </p>
      )}
      {complete && !actions.rejected && (
        <div className="stack-sm" data-testid="pretrained-received">
          <p className="small" role="status">
            {M.selected(pending.fileName)} · {fileSize(pending.sizeBytes)} ·{' '}
            {received ? M.received : I.pretrained.received}
          </p>
          <LicenceForm
            key={pending.uploadId}
            submitLabel={M.approve}
            busy={busy}
            pending={busy && action?.kind === 'approve' && !!action.upload}
            onSubmit={(licenceNote) =>
              change.mutate({ kind: 'approve', upload: pending, licenceNote })
            }
          />
        </div>
      )}
      {problem}
      <div className="row setup-actions">
        <input
          ref={input}
          type="file"
          tabIndex={-1}
          className="sr"
          aria-label={M.chooseAria(isOptional(item) ? `${purpose} ${item.model}` : purpose)}
          disabled={busy}
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = '';
          }}
        />
        {paused &&
          file &&
          !complete &&
          (!pending || (pending.fileName === file.name && pending.sizeBytes === file.size)) && (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => pick(file)}>
              {M.resume}
            </Button>
          )}
        <Button size="sm" disabled={busy} onClick={() => input.current?.click()}>
          {M.choose}
        </Button>
        {sending && (
          <Button size="sm" onClick={actions.pause}>
            {M.pause}
          </Button>
        )}
        {pending && (
          <Button
            size="sm"
            disabled={busy}
            onClick={() => change.mutate({ kind: 'discard', upload: pending })}
          >
            {busy && action?.kind === 'discard'
              ? M.discarding
              : complete
                ? M.discardReceived
                : M.discard}
          </Button>
        )}
      </div>
      {pickError && <FormError>{pickError}</FormError>}
    </section>
  );
}

/** 공식 배포처에서 받아 해시를 확인하는 명령. 제품은 파일을 받아 오지 않으며, 관리자가 이 절차로 직접 받는다. */
function FetchSteps({ item }: { item: PretrainedFile }) {
  if (!item.source) return null;
  const commands = [
    `curl -fL -o ${item.fileName} ${item.source}`,
    `sha256sum ${item.fileName}`,
    `# ${item.sha256}`,
  ].join('\n');
  return (
    <Fold summary={I.pretrained.stepsTitle}>
      <ol className="small pretrained-steps">
        {I.pretrained.steps.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      <pre
        className="code-block"
        tabIndex={0}
        aria-label={I.pretrained.commandsLabel(item.fileName)}
      >
        {commands}
      </pre>
    </Fold>
  );
}

function LicenceForm({
  submitLabel,
  busy,
  pending,
  initialNote = '',
  onSubmit,
}: {
  submitLabel: string;
  busy: boolean;
  pending: boolean;
  initialNote?: string;
  onSubmit: (note: string) => void;
}) {
  const id = useId();
  const [note, setNote] = useState(initialNote);
  const [tried, setTried] = useState(false);
  const missing = !note.trim();
  const invalid = note && !readableText(note) ? M.noteUnreadable : lengthWarning(note.trim(), 1000);
  const issue = invalid ?? (tried && missing ? M.noteMissing : null);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (!busy && !invalid && !missing) onSubmit(note.trim());
  };
  return (
    <form className="stack-sm" onSubmit={submit}>
      <div className="field">
        <label htmlFor={`${id}-note`}>{M.noteLabel}</label>
        <textarea
          id={`${id}-note`}
          className="input admin-evidence"
          rows={3}
          disabled={busy}
          value={note}
          placeholder={M.notePlaceholder}
          aria-describedby={issue ? `${id}-problem ${id}-hint` : `${id}-hint`}
          aria-invalid={!!issue}
          onChange={(e) => setNote(e.target.value)}
        />
        <span id={`${id}-hint`} className="hint">
          {M.noteHint}
        </span>
        {issue && (
          <p className="form-error" role="alert" id={`${id}-problem`}>
            {issue}
          </p>
        )}
      </div>
      <div className="row">
        <Button type="submit" size="sm" variant="primary" disabled={busy || !!invalid}>
          {pending ? M.approving : submitLabel}
        </Button>
      </div>
    </form>
  );
}
