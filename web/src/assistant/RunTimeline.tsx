import { CorrectionList } from '../components/CorrectionList';
import { PlaceNote } from '../screens/inspection/PlaceNote';
import { acted, confirmButtonHandlers, useConfirmGate } from '../screens/inspection/useConfirmGate';
import { shownFor } from '../api/inspection';
import { lowWindow as LW } from '../messages.lowwindow';
import { usePersonName } from '../screens/TeamSession';
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as KeyPress,
  type ReactNode,
  type WheelEvent,
} from 'react';
import { FilesRequest } from './FilesRequest';
import { DownloadAction } from './DownloadAction';
import { stepFile } from './downloads';
import { filePrompt, fileReceipt } from './filePrompt';
import { Link } from 'react-router-dom';
import { Button } from '../components/Button';
import { ProgressBar } from '../components/ProgressBar';
import { friendlyMessage } from '../api/errors';
import { record } from '../messages.record';
import { release } from '../messages.release';
import { type ActionProblem, spaceWarning } from '../api/storageWarning';
import { ActionMessage } from '../screens/StorageReadNotice';
import { assistant as M } from '../messages';
import { assistantLocal as L, assistantInputWarning } from '../messages.assistantLocal';
import { describeApproval, describeStep } from './describe';
import { reviewedStop } from './jobApproval';
import { JobStatusCheck } from './JobStatusCheck';
import { stoppingJob } from './jobProgress';
import { isInspectionReading } from './inspectionProgress';
import { cancelledAdvice } from './stopAdvice';
import { replyText, type ReplyText } from './reply';
import { serverScope, stepScope } from './settingsSummary';
import { removalNeedsAttention } from './removal';
import { copyNeedsAttention } from './operationApproval';
import { ownPageLink } from './ownPage';
import { approvalPreview, type WriteValue } from './approvalPreview';
import { cardValues, type CardValues } from './cardValues';
import { DecisionCheck } from './DecisionCheck';
import { BoxDrawing } from './BoxDrawing';
import { ApprovalTargets, ExcludedTargets, SelectionPhotos } from './ApprovalTargets';
import { isRevisionError, screenName, screenPath } from './sync';
import {
  answerFor,
  asksForLabel,
  pendingRequest,
  withLabels,
  type ApprovalItem,
  type ErrorItem,
  settingScreen,
  type QuestionItem,
  type StepItem,
  type Timeline,
  type TimelineItem,
} from './timeline';
import { isActive, type RunState } from './types';

interface Props {
  timeline: Timeline;
  state: RunState;
  project: string | null;
  projectName: string | undefined;
  choices: Record<string, string>;
  isAdmin: boolean;
  unavailable: boolean;
  checkingRemoval?: boolean;
  checkingDecision?: string;
  onAnswer: (requestId: string, text: string) => Promise<ActionProblem | null>;
  onDecide: (
    requestId: string,
    approve: boolean,
    visibleMs?: number,
  ) => Promise<ActionProblem | null>;
  /** 도우미가 요청한 사진을 올려 실행에 붙인다 */
  onAttach: (requestId: string, handles: string[]) => Promise<boolean>;
  /** 지금 중지할 수 있는 학습 작업 ID (도우미를 멈추는 것과 별개) */
  trainingJob: string | null;
  trainingStopRequested?: boolean;
  trainingStopPending?: boolean;
  onStopTraining: (jobId: string) => Promise<ActionProblem | null>;
  retryAction?: ReactNode;
  settingsHref: string;
}

function failure({ state, timeline }: Props) {
  const last = timeline.items.at(-1);
  return state === 'failed' && last?.kind === 'error' ? last : null;
}

// 같은 검사·같은 기간을 다시 조회하면 마지막 링크만 남긴다. 삭제한 대상에는 연결하지 않는다.
function linkedSteps(props: Props): Set<StepItem> {
  const { project, timeline } = props;
  if (!project) return new Set();
  const error = failure(props);
  const hideData =
    error &&
    (isRevisionError(error.code) ||
      error.code === 'assistant_normal_label_missing' ||
      error.code === 'assistant_deletion_unavailable');
  const inspections = screenPath(project, 'operate/inspect');
  const last = new Map<string, StepItem>();
  for (const item of timeline.items) {
    if (item.kind !== 'step' || item.status !== 'done') continue;
    if (item.tool === 'delete_project') return new Set();
    if (!item.link || (hideData && item.link === 'data')) continue;
    if (item.link === 'operate/inspect' && error?.code === 'assistant_copy_incomplete') continue;
    if (item.tool === 'delete_inspection') {
      const id = item.result?.id;
      if (typeof id === 'string' && /^[a-f0-9]{32}$/.test(id)) last.delete(inspections + '/' + id);
      else {
        for (const path of last.keys()) if (path.startsWith(inspections + '/')) last.delete(path);
      }
    }
    last.set(screenPath(project, item.link, item), item);
  }
  return new Set(last.values());
}

/** 서버 사건으로 만든 시간순 목록. 계획 → 단계들 → 질문·승인 → 답변 또는 끝맺음. */
export function RunTimeline(props: Props) {
  const { timeline, state } = props;
  const active = isActive(state);
  const pending = pendingRequest(timeline, state);
  let lastStepIndex = -1;
  timeline.items.forEach((item, i) => {
    if (item.kind === 'step') lastStepIndex = i;
  });
  const linked = linkedSteps(props);
  const hideFinal = state === 'budget' || state === 'cancelled' || state === 'interrupted';
  return (
    <ol className="tl" aria-label={M.timelineLabel}>
      {timeline.items.map((item, index) => {
        // 한도·중단·오류 때는 서버의 한 줄 대신 아래의 안내 카드를 쓴다.
        if ((item.kind === 'final' && hideFinal) || item.kind === 'error') return null;
        return (
          <li key={item.id} className={`tl-item ${item.kind}`}>
            <Item
              item={item}
              props={props}
              active={active}
              pending={item === pending}
              isLastStep={index === lastStepIndex}
              showLink={item.kind === 'step' && linked.has(item)}
            />
          </li>
        );
      })}
      <Ending {...props} />
    </ol>
  );
}

function Item({
  item,
  props,
  active,
  pending,
  isLastStep,
  showLink,
}: {
  pending: boolean;
  item: TimelineItem;
  props: Props;
  active: boolean;
  isLastStep: boolean;
  showLink: boolean;
}) {
  switch (item.kind) {
    case 'plan':
      return (
        <div className="tl-plan">
          <span className="tl-kicker">{M.planHeading}</span>
          <p>{item.text}</p>
        </div>
      );
    case 'step':
      return (
        <Step
          step={item}
          props={props}
          active={active}
          isLastStep={isLastStep}
          showLink={showLink}
        />
      );
    case 'question':
      return <Question key={item.requestId} item={item} props={props} pending={pending} />;
    case 'approval':
      return <Approval key={item.requestId} item={item} props={props} pending={pending} />;
    case 'files':
      return pending ? (
        <FilesRequest
          key={item.requestId}
          item={item}
          project={props.project ?? undefined}
          isAdmin={props.isAdmin}
          onAttach={props.onAttach}
          unavailable={props.unavailable}
        />
      ) : (
        <div className="tl-card question" data-files>
          <h3>{filePrompt(item.purpose).history}</h3>
          <p className="tl-answer">{fileReceipt(item.purpose, item.attached)}</p>
        </div>
      );
    case 'final': {
      const reply = replyText(props.timeline, item);
      const stop = reviewedStop(props.timeline, props.project);
      return (
        <div className={`tl-card final${reply.warning ? ' warn' : ''}`}>
          <h3>{M.final.heading}</h3>
          <Reply reply={reply} />
          {stop && <JobStatusCheck key={stop.job.id} job={stop.job} admin={props.isAdmin} />}
        </div>
      );
    }
    case 'error':
      return null;
  }
}

function Reply({
  reply,
  question = false,
  children,
}: {
  reply: ReplyText;
  question?: boolean;
  children?: ReactNode;
}) {
  return (
    <>
      <p className="tl-reply">{reply.body}</p>
      {reply.note && <p className="small tl-toolless">{reply.note}</p>}
      {reply.original ? (
        <details
          className="tl-original"
          onToggle={({ currentTarget: details }) => {
            if (!details.open) return;
            const panel = details.closest<HTMLElement>('.ap-body');
            if (!panel) return;
            const box = details.getBoundingClientRect();
            const frame = panel.getBoundingClientRect();
            if (box.bottom > frame.bottom)
              panel.scrollTop += Math.max(
                0,
                Math.min(box.bottom - frame.bottom + 12, box.top - frame.top),
              );
          }}
        >
          <summary>{question ? L.rawQuestion : L.rawAnswer}</summary>
          {reply.originalNote && <p>{reply.originalNote}</p>}
          <blockquote>{reply.original}</blockquote>
          {children}
        </details>
      ) : (
        children
      )}
    </>
  );
}

type ShownStatus = StepItem['status'] | 'attention' | 'accepted';

function StatusMark({ status }: { status: ShownStatus }) {
  return (
    <span className={`tl-mark ${status}`} aria-hidden="true">
      {status === 'done' ? '✓' : status === 'running' || status === 'accepted' ? '' : '!'}
    </span>
  );
}

const statusText = {
  attention: L.operation.checkCount,
  accepted: M.results.inspection.state.accepted!,
  running: M.statusRunning,
  done: M.statusDone,
  failed: M.statusFailed,
} as const;

function Step({
  step,
  props,
  active,
  isLastStep,
  showLink,
}: {
  step: StepItem;
  props: Props;
  active: boolean;
  isLastStep: boolean;
  showLink: boolean;
}) {
  const description = describeStep(step, props.timeline, true);
  const [stopFailed, setStopFailed] = useState<ActionProblem | null>(null);
  const on = stepScope(step, props.projectName, props.project);
  const link = showLink && step.link && props.project ? step.link : null;
  const p = step.progress;
  const inspection = isInspectionReading(step.tool);
  const blocked = step.result?.readProblem === 'disk_nearly_full';
  const live =
    p !== null &&
    (p.state === 'queued' ||
      p.state === 'running' ||
      p.state === null ||
      (inspection && (p.state === 'accepted' || p.state === 'stopping')));
  // 도우미의 답변이 끝나도 검사 자체는 계속 입력을 받을 수 있다.
  const snapshot =
    inspection && step.status === 'done' && props.state === 'done' && !props.unavailable;
  const stopping = props.trainingStopPending;
  const trainingHere =
    !inspection &&
    active &&
    isLastStep &&
    step.job === 'training' &&
    live &&
    props.trainingJob !== null &&
    p.jobId === props.trainingJob;
  const stopAccepted = trainingHere && props.trainingStopRequested && !blocked;
  const text = stopAccepted ? stoppingJob(description.title) : description;
  const showProgress = inspection
    ? (live && active) || p?.state === 'completed'
    : !text.attention && (live || p?.state === 'done');
  // 학습·가져오기를 기다리는 단계는 확인 호출이 끝나도 작업이 끝나기 전에는 '진행 중'으로 보인다
  const cleanup = removalNeedsAttention(step);
  const file = stepFile(step, props.project, props.timeline);
  const shown: ShownStatus =
    cleanup || file === null || copyNeedsAttention(step)
      ? 'attention'
      : inspection && step.result?.state === 'failed'
        ? 'failed'
        : text.attention
          ? 'attention'
          : text.accepted
            ? 'accepted'
            : live && active && step.status === 'done'
              ? 'running'
              : step.status;
  const statusLabel =
    shown === 'running' && step.tool === 'get_job' && p?.state === 'queued'
      ? M.jobState.queued
      : statusText[shown];
  const waiting = (live && !snapshot) || step.status === 'running';
  const stale = blocked || (waiting && (props.unavailable || !active));
  const error = failure(props);
  const explained =
    isLastStep &&
    error &&
    ((step.status === 'failed' && error.code?.startsWith('assistant_decision_')) ||
      (step.httpStatus === 409 && isRevisionError(error.code)) ||
      (step.httpStatus === 412 && error.reason === 'stale') ||
      (step.httpStatus === 403 && error.reason === 'forbidden') ||
      (step.httpStatus === 507 && (error.status === 507 || error.code === 'disk_nearly_full')));
  const canStopTraining = trainingHere && !text.attention && !stale;
  return (
    <div className={`tl-step ${stale ? 'failed' : shown}`}>
      <StatusMark status={stale ? 'failed' : shown} />
      <div className="tl-main">
        <div className="tl-title">
          <span>{text.title}</span>
          <span className={`tl-status ${stale ? 'failed' : shown}`}>
            {stale
              ? L.checkStatus
              : file === null
                ? L.download.unverified
                : file
                  ? L.download.ready
                  : shown === 'attention' && text.attention
                    ? text.attention
                    : inspection && shown === 'done'
                      ? L.inspectionStatus.received
                      : cleanup
                        ? L.removal.attention
                        : statusLabel}
          </span>
        </div>
        {on && <div className="tl-on">{on}</div>}
        {stale && !blocked && <p className="tl-note">{L.statusUnknown}</p>}
        {file === null && (
          <p role="alert" className="tl-note">
            {L.download.unavailable}
          </p>
        )}
        {file !== null && !explained && (!stale || blocked) && text.lines.length > 0 && (
          <ul className="tl-lines" aria-live={stopAccepted ? 'polite' : undefined}>
            {text.lines.map((line, i) => (
              <li key={i}>
                {text.warningLines?.includes(i) ? (
                  <strong className="as-warn">
                    {blocked ? (
                      <ActionMessage
                        problem={{ storage: line }}
                        admin={props.isAdmin}
                        project={props.project}
                      />
                    ) : (
                      line
                    )}
                  </strong>
                ) : (
                  line
                )}
              </li>
            ))}
          </ul>
        )}
        {!stale && showProgress && p && step.status !== 'failed' && p.value !== null && (
          <ProgressBar
            value={p.value}
            label={inspection ? L.inspectionStatus.progress : M.progressLabel}
            valueText={inspection ? text.lines[0] : undefined}
          />
        )}
        {p &&
          live &&
          active &&
          (!stale || blocked) &&
          (inspection || blocked || !text.attention) && (
            <p className="tl-note">{blocked ? L.readAgain : !stale && M.longJobNote}</p>
          )}
        {!stale && file && props.project && (
          <DownloadAction
            key={file.path}
            file={file}
            admin={props.isAdmin}
            project={props.project}
            name={props.projectName || props.project}
          />
        )}
        <div className="tl-acts">
          {link &&
            props.project &&
            step.status === 'done' &&
            (link === 'operate/drift' ? (
              <DriftLink project={props.project} />
            ) : (
              <Link className="link" to={screenPath(props.project, link, step)}>
                {screenName(link)}
              </Link>
            ))}
          {(step.tool === 'verify_photos' || step.tool === 'reindex_photos') &&
            step.status === 'done' &&
            props.isAdmin &&
            props.project && <OriginalsLink project={props.project} />}
          {step.tool === 'set_retention' &&
            step.status === 'done' &&
            props.isAdmin &&
            props.project && <RetentionLink project={props.project} />}
          {canStopTraining && (
            <Button
              size="sm"
              variant="danger"
              disabled={stopping}
              onClick={async () => {
                if (!props.trainingJob) return;
                setStopFailed(null);
                setStopFailed(await props.onStopTraining(props.trainingJob));
              }}
            >
              {stopping ? M.stoppingTraining : M.stopTraining}
            </Button>
          )}
        </div>
        {canStopTraining && stopFailed && (
          <p className="tl-note" role="alert">
            <ActionMessage problem={stopFailed} admin={props.isAdmin} project={props.project} />
          </p>
        )}
      </div>
    </div>
  );
}

function Question({
  item,
  props,
  pending,
}: {
  item: QuestionItem;
  props: Props;
  pending: boolean;
}) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<ActionProblem | null>(null);
  const limitId = useId();
  if (!pending) {
    return (
      <div className="tl-card question" data-question>
        <h3>{M.question.history}</h3>
        <Reply reply={replyText(props.timeline, item, true)} question />
        <p className="tl-answer">
          {item.answer === null
            ? M.question.closed
            : M.question.answered(withLabels(props.timeline, item.answer))}
        </p>
        {/* 연결 변경으로 거절된 답변은 전송하지 않고 복사할 수 있게 남긴다. */}
        {item.answer === null && failed === L.answerNotSent && text && (
          <>
            <label className="tl-label" htmlFor={limitId + '-unsent'}>
              {M.question.answerLabel}
            </label>
            <textarea
              id={limitId + '-unsent'}
              className="tl-input"
              rows={2}
              readOnly
              value={text}
            />
            <Button size="sm" disabled>
              {M.question.send}
            </Button>
            <p className="tl-note" role="alert">
              {L.answerNotSent}
            </p>
          </>
        )}
      </div>
    );
  }
  const limitNotice = assistantInputWarning(text);
  const choices = Object.entries(props.choices);
  const send = async (value: string) => {
    const trimmed = value.trim();
    if (!trimmed || busy || props.unavailable) return;
    setBusy(true);
    setFailed(await props.onAnswer(item.requestId, trimmed));
    setBusy(false);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!limitNotice) void send(answerFor(props.choices, text));
  };
  return (
    <div className="tl-card question" data-question data-pending>
      <h3>{M.question.heading}</h3>
      {item.invalid ? (
        <p role="alert" tabIndex={-1}>
          {L.invalidQuestion}
        </p>
      ) : (
        <Reply reply={replyText(props.timeline, item)} question>
          <form onSubmit={submit} className="tl-form">
            {choices.length > 0 && (
              <details className="tl-label-options" open={asksForLabel(item.text)}>
                <summary>{M.question.choices}</summary>
                <div className="tl-choices" role="group" aria-label={M.question.choices}>
                  {choices.map(([real, alias]) => (
                    <Button
                      key={alias}
                      size="sm"
                      disabled={busy || props.unavailable}
                      onClick={() => void send(alias)}
                    >
                      {real}
                    </Button>
                  ))}
                </div>
              </details>
            )}
            <div className="tl-label">
              <label htmlFor={limitId + '-answer'}>{M.question.answerLabel}</label>
              <textarea
                id={limitId + '-answer'}
                readOnly={props.unavailable}
                className="tl-input"
                rows={2}
                aria-invalid={limitNotice ? true : undefined}
                aria-describedby={limitNotice ? limitId : undefined}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing)
                    return;
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }}
                value={text}
                onChange={(e) => setText(e.target.value)}
                autoComplete="off"
              />
            </div>
            {limitNotice && (
              <p id={limitId} role="alert" className="cmp-error">
                {limitNotice}
              </p>
            )}
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={busy || props.unavailable || !text.trim() || !!limitNotice}
            >
              {M.question.send}
            </Button>
            {failed && (
              <p className="tl-note" role="alert">
                <ActionMessage problem={failed} admin={props.isAdmin} project={props.project} />
              </p>
            )}
          </form>
        </Reply>
      )}
    </div>
  );
}

/** 값 하나를 화면의 말로: 저장된 값이나 기본값과 다르면 이전 → 이후 */
function ValueRows({ rows }: { rows: readonly WriteValue[] }) {
  return (
    <dl>
      {rows.map(({ path, label, value, defaultValue, storedValue }) => (
        <div key={path}>
          <dt>{label}</dt>
          <dd>
            {storedValue !== undefined && storedValue !== value ? (
              <bdi>{L.writeChange.changed(storedValue, value)}</bdi>
            ) : storedValue === undefined &&
              defaultValue !== undefined &&
              defaultValue !== value ? (
              <bdi>{L.writeChange.fromDefault(defaultValue, value)}</bdi>
            ) : (
              <>
                <bdi>{value}</bdi>
                {(storedValue ?? defaultValue) !== undefined && (
                  <span className="small muted">
                    {storedValue === undefined ? L.writeChange.same : L.writeChange.kept}
                  </span>
                )}
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** 접어 두는 목록. 결정을 바꾸는 값은 여기에 넣지 않는다 (cardValues). */
function FoldedValues({
  rows,
  title,
  note,
  kind,
  expanded = false,
}: {
  rows: readonly WriteValue[];
  title: string;
  note?: string;
  kind: 'files' | 'rest' | 'technical';
  expanded?: boolean;
}) {
  const [start, setStart] = useState(0);
  const details = useRef<HTMLDetailsElement>(null);
  const size = 30;
  const end = Math.min(start + size, rows.length);
  const page = (next: number) => {
    setStart(next);
    const summary = details.current?.querySelector('summary');
    summary?.focus({ preventScroll: true });
    summary?.scrollIntoView({ block: 'start' });
  };
  if (!rows.length) return null;
  return (
    <details
      ref={details}
      className="tl-label-options tl-write-values"
      open={expanded}
      data-approval-rest={kind === 'rest' || undefined}
      data-approval-files={kind === 'files' || undefined}
      data-approval-technical={kind === 'technical' || undefined}
    >
      <summary>{title}</summary>
      {note && <p className="small muted">{note}</p>}
      <ValueRows rows={rows.slice(start, end)} />
      {rows.length > size && (
        <div className="tl-acts">
          <Button size="sm" disabled={!start} onClick={() => page(start - size)}>
            {L.writeChange.previous}
          </Button>
          <span role="status">{L.writeChange.range(start + 1, end, rows.length)}</span>
          <Button size="sm" disabled={end === rows.length} onClick={() => page(end)}>
            {L.writeChange.next}
          </Button>
        </div>
      )}
    </details>
  );
}

function WriteValues({ values, admin }: { values: CardValues; admin: boolean }) {
  const { open, rest, technical } = values;
  return (
    <>
      {open.length > 0 && (
        <div className="tl-write-values" data-approval-values>
          <b>{L.writeChange.values}</b>
          <ValueRows rows={open} />
        </div>
      )}
      <FoldedValues
        kind="rest"
        rows={rest}
        title={L.writeChange.rest}
        note={L.writeChange.restNote}
      />
      {admin && <FoldedValues kind="technical" rows={technical} title={L.writeChange.technical} />}
    </>
  );
}

/** 사진 한 장의 판정을 기록하거나 되돌리는 작업 */
/** 이른 누름을 받지 않은 까닭을 읽는 시간 */
const EARLY_NOTE_MS = 3000;
const RECORDS = ['review_inspection', 'undo_inspection', 'review_region', 'confirm_line'];
/** 그 작업에서 어느 사진의 몇 번째 기록인지만 말하는 값. 무엇을 기록하는지는 바꾸지 않는다. */
const WHICH_RECORD = [
  'modelLines',
  'jid',
  'pid',
  'index',
  'decision_id',
  'recordDigest',
  'evidenceHash',
  'revision',
  'policyRevision',
];

/** 열쇠의 순서와 상관없이 같은 값이면 같은 글 */
const stable = (value: unknown) =>
  JSON.stringify(value, (_key, v: unknown) =>
    v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1)))
      : v,
  );

/**
 * 승인 카드의 단추가 하는 일: 작업과, 그 작업이 하는 일을 정하는 대상의 값 전체. 값을 골라 적지 않으므로 새 작업이나
 * 새 값도 빠지지 않는다. 판정의 기록에서만 어느 사진인지를 뺀다: 같은 판정은 다음 사진에서도 같은 일이다.
 */
export function approvalAct(
  { tool, target, writeValues }: Pick<ApprovalItem, 'tool' | 'target' | 'writeValues'>,
  approve: boolean,
) {
  if (!approve) return 'decline';
  if (!RECORDS.includes(tool)) return `approve:${tool}:${stable([target, writeValues])}`;
  const { review, ...what } = target;
  const kept = Object.entries(what).filter(([key]) => !WHICH_RECORD.includes(key));
  // 되돌리기와 합격이 다른 의견으로 기록되면 다른 일이다
  return `approve:${tool}:${stable([Object.fromEntries(kept), review?.recordedAs])}`;
}

/** 단추 줄 앞의 글. 늦게 열린 섬네일과, 화면을 옮길 때 나왔다 없어지는 안내(data-passing)는 내용이 바뀐 것이 아니다. */
const contentOf = (bar: HTMLElement) =>
  [...(bar.parentElement?.children ?? [])]
    .filter((part) => part !== bar && !part.hasAttribute('data-passing'))
    .map((part) => part.textContent)
    .join('|');

/** 도우미 창에서 글이 보이는 자리. 창 아래에 따로 둔 단추 줄의 자리(아래 테두리)는 들어가지 않는다. */
export const viewOf = (area: HTMLElement) => {
  const top = area.getBoundingClientRect().top + area.clientTop;
  return { top, bottom: top + area.clientHeight, height: area.clientHeight };
};

/** 단추 줄에 초점을 둔 채 글을 옮기는 키. 줄은 스크롤되는 칸의 밖에 있어 브라우저가 대신 옮기지 않는다. */
const SCROLL_KEYS: Record<string, (area: HTMLElement) => number> = {
  End: (area) => area.scrollHeight,
  Home: () => 0,
  PageDown: (area) => area.scrollTop + Math.max(24, area.clientHeight - 24),
  PageUp: (area) => area.scrollTop - Math.max(24, area.clientHeight - 24),
  ArrowDown: (area) => area.scrollTop + 40,
  ArrowUp: (area) => area.scrollTop - 40,
};

/**
 * 승인 카드가 창보다 길면 단추 줄은 창의 아래에 자기 자리를 따로 가진다(docked). 스크롤되는 칸이 그만큼 낮아지므로 어떤
 * 배율에서도 글이 줄 밑에 놓이지 않는다. 창에 다 들어오는 카드에서는 글 바로 아래에 있다.
 * 승인은 글의 끝까지 내린 뒤부터 받는다. 한 번 끝까지 보았으면 같은 글에서는 다시 묻지 않고(V23), 글이 바뀌면 새 끝까지
 * 내릴 때까지 다시 받지 않는다. 거절은 언제나 받는다.
 */
function useReadEnd(pending: boolean, ready: boolean) {
  const row = useRef<HTMLDivElement>(null);
  const [read, setRead] = useState(false);
  const [docked, setDocked] = useState(false);
  useLayoutEffect(() => {
    const bar = row.current;
    const card = bar?.parentElement;
    const area = bar?.closest<HTMLElement>('.ap-body');
    const acts = bar?.querySelector<HTMLElement>('.tl-acts');
    if (!pending || !bar || !card || !area || !acts) return;
    let seen: string | null = null;
    const measure = () => {
      const end = () => bar.previousElementSibling?.getBoundingClientRect().bottom ?? 0;
      const { paddingTop, paddingBottom } = getComputedStyle(bar);
      const needed =
        end() -
        card.getBoundingClientRect().top +
        acts.offsetHeight +
        parseFloat(paddingTop) +
        parseFloat(paddingBottom);
      const dock = needed > area.offsetHeight;
      bar.classList.toggle('docked', dock);
      area.style.borderBottomWidth = dock ? `${bar.offsetHeight}px` : '';
      setDocked(dock);
      const content = contentOf(bar);
      // 안내가 줄에 들어오면 글의 자리가 더 낮아진다. 그 뒤에 잰 것만 끝을 본 것으로 친다.
      const settled = !dock || seen === content || !!bar.querySelector('[data-unread]');
      // 1px은 소수 자리의 어긋남이다.
      if (ready && settled && end() <= viewOf(area).bottom + 1) seen = content;
      setRead(seen === content);
    };
    // 처음에는 지켜보기를 시작할 때 잰다: 그때는 창이 카드의 자리로 이미 옮겨져 있다.
    const sizes = new ResizeObserver(measure);
    for (const part of [area, card, bar]) sizes.observe(part);
    const changes = new MutationObserver(measure);
    changes.observe(card, { childList: true, subtree: true, characterData: true });
    area.addEventListener('scroll', measure);
    return () => {
      sizes.disconnect();
      changes.disconnect();
      area.removeEventListener('scroll', measure);
      area.style.borderBottomWidth = '';
    };
  }, [pending, ready]);
  const onKeyDown = (event: KeyPress<HTMLElement>) => {
    const area = event.currentTarget.closest<HTMLElement>('.ap-body');
    const to = SCROLL_KEYS[event.key];
    if (!docked || !area || !to || event.ctrlKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    area.scrollTop = to(area);
  };
  // 포인터가 단추 줄 위에 있어도 휠은 글을 옮긴다.
  const onWheel = (event: WheelEvent<HTMLElement>) => {
    const area = event.currentTarget.closest<HTMLElement>('.ap-body');
    if (docked && area && !event.ctrlKey)
      area.scrollTop += event.deltaY * (event.deltaMode === 1 ? 16 : 1);
  };
  return { row, read: pending && ready && read, docked, moves: { onKeyDown, onWheel } };
}

function Approval({
  item,
  props,
  pending,
}: {
  item: ApprovalItem;
  props: Props;
  pending: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<ActionProblem | null>(null);
  const person = usePersonName();
  const [checked, setChecked] = useState(false);
  const {
    warning,
    lines,
    lists,
    photos,
    verification,
    values,
    attachments,
    transcript,
    outline,
    drawing,
    selection,
  } = approvalPreview(item, props.project, person);
  const checkingDecision = pending && props.checkingDecision === item.requestId;
  const checking = pending && item.tool === 'delete_project' && props.checkingRemoval;
  // 삭제 후 오늘 화면으로 돌아갈 때 작은 창에서도 정정 안내를 읽을 수 있어야 한다.
  const removal = item.target.removal;
  const keepPanel =
    pending &&
    item.tool === 'delete_project' &&
    removal &&
    typeof removal === 'object' &&
    'correctionMessage' in removal &&
    removal.correctionMessage;
  const summary = warning
    ? []
    : [
        ...(item.target.modelLines ?? []),
        ...(lines ?? describeApproval(item, props.timeline, person)).filter(
          (line) => !item.loss || line !== M.approval.irreversible,
        ),
      ];
  const loss = item.loss;
  const Targets = item.tool === 'purge_excluded' ? ExcludedTargets : ApprovalTargets;
  const projectEdit = item.tool === 'patch_project';
  const prompt = item.tool === 'cancel_job' ? L.jobApproval.ask : item.text;
  const projectName = item.target.projectName ?? props.projectName;
  const server = item.tool === 'set_gpu_settings';
  const [loaded, setLoaded] = useState(false);
  const picture = pending && verification?.url ? item.requestId + verification.url : null;
  // 사진이 없는 카드는 승인 단추가 놓인 줄이 화면에 나온 때부터 같은 시간을 잰다.
  const end = useReadEnd(pending, !(drawing || verification?.url) || loaded);
  const shown = picture ?? (pending && !warning && end.read ? item.requestId : null);
  const guard = useConfirmGate(picture && !loaded ? null : shown);
  // 끝을 재기 전의 아주 이른 누름도 까닭을 말하게, 재기 전에도 문에 묻는다. 문은 끝을 본 뒤에만 받는다.
  const asked = end.read
    ? shown
    : pending && !warning && !end.docked
      ? (picture ?? item.requestId)
      : null;
  // 사진이 있든 없든 이른 누름에는 까닭을 말한다 (V39). 시간이 차고 읽을 만큼 보였으면 글을 거두되 자리는 남긴다:
  // 누르는 동안 단추가 움직이면 그 누름을 잃는다.
  const [tooEarly, setTooEarly] = useState<'said' | 'gone' | null>(null);
  const presses = guard.earlyPresses;
  const [heard, setHeard] = useState(presses);
  if (presses !== heard) {
    setHeard(presses);
    setTooEarly('said');
  }
  const saidAt = useRef(0);
  useEffect(() => {
    saidAt.current = performance.now();
  }, [presses]);
  useEffect(() => {
    if (tooEarly !== 'said' || !guard.open) return;
    const left = EARLY_NOTE_MS - (performance.now() - saidAt.current);
    const timer = window.setTimeout(() => setTooEarly('gone'), Math.max(0, left));
    return () => window.clearTimeout(timer);
  }, [tooEarly, guard.open, presses]);
  // 같은 자리의 누름을 받지 않았다는 안내도 다음 누름을 받을 때까지 둔다. 누르는 순간에 지우면 카드가 줄어
  // 단추가 포인터 아래에서 벗어날 수 있고, 그러면 포인터를 옮겨 다시 누른 승인이나 거절이 사라진다.
  const [samePlace, setSamePlace] = useState(guard.refused);
  if (guard.refused && samePlace !== guard.refused) setSamePlace(guard.refused);
  const canApprove =
    !checkingDecision &&
    !props.unavailable &&
    !warning &&
    (!drawing || loaded) &&
    (!verification || checked);
  const decide = async (approve: boolean, visibleMs?: number) => {
    if (!pending || busy || checking || checkingDecision || (approve && !(canApprove && end.read)))
      return;
    acted(approvalAct(item, approve));
    setSamePlace(null);
    // 받은 누름과 받지 않았다는 말이 한 카드에 함께 서지 않는다
    setTooEarly((note) => note && 'gone');
    setBusy(true);
    setFailed(await props.onDecide(item.requestId, approve, visibleMs));
    setBusy(false);
  };
  const request = (
    <>
      {warning ? (
        <p className="tl-note" role={pending ? 'alert' : undefined}>
          {pending ? warning : M.approval.pastMissing}
        </p>
      ) : (
        <>
          {checking ? (
            <p role="status">{L.removal.pending}</p>
          ) : (
            <p>{pending && projectEdit ? L.project.approve : prompt}</p>
          )}
          {pending && drawing && props.project && item.target.photo_id && (
            <BoxDrawing
              key={item.requestId}
              project={props.project}
              id={item.target.photo_id}
              drawing={drawing}
              onLoaded={setLoaded}
            />
          )}
          {pending && props.project && selection && (
            <SelectionPhotos
              key={item.requestId}
              project={props.project}
              tool={item.tool}
              photos={selection}
            />
          )}
          {props.project && photos && (
            <Targets
              projectId={props.project}
              photos={photos}
              pending={pending}
              transcript={pending ? transcript : undefined}
              outline={pending ? outline : undefined}
            />
          )}
          {summary.length > 0 && (
            <ul className="tl-lines affected">
              {summary.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          )}
          {item.tool === 'delete_project' && <CorrectionList removal={removal} />}
          {pending && attachments && (
            <FoldedValues
              kind="files"
              rows={attachments}
              title={L.writeChange.files(attachments.length)}
              expanded
            />
          )}
          {values && (
            <WriteValues
              admin={props.isAdmin}
              values={cardValues(item.tool, values, {
                lines: [
                  ...summary,
                  ...(verification ? [verification.photo] : []),
                  projectName ?? '',
                ],
                ids: new Set([...(selection ?? []), ...(photos ?? [])].map((p) => p.id)),
                drawn: !!drawing && pending,
                texts: !!transcript && pending,
              })}
            />
          )}
        </>
      )}
      {lists?.map((list) => (
        <details key={list.title} className="tl-label-options">
          <summary>
            {list.title} · {L.access.list}
          </summary>
          <ul className="tl-lines affected">
            {list.users.map((user) => (
              <li key={user}>{user}</li>
            ))}
          </ul>
        </details>
      ))}
    </>
  );
  const gone = tooEarly === 'gone';
  const unread = end.docked && !end.read && !warning;
  // 창 아래에 둔 줄은 아래 끝이 정해져 있어 안내를 단추 위에, 글 아래의 줄은 단추 아래에 둔다: 어느 쪽도 단추를 옮기지 않는다.
  const notes = (
    <>
      {unread && (
        <p id={`ap-unread-${item.id}`} className="small muted" data-unread>
          {L.approvalUnread}
        </p>
      )}
      {samePlace && (
        <p className="tl-note" role="status">
          <PlaceNote by={samePlace} approval />
        </p>
      )}
      {/* 읽어 주는 칸은 처음부터 두고, 받지 않은 누름마다 글을 새로 넣어 한 번씩 읽힌다 */}
      <div role="status" data-early>
        {tooEarly && !samePlace && !warning && (
          <p key={presses} className="tl-note" style={gone ? { visibility: 'hidden' } : undefined}>
            {L.approvalTooEarly}
          </p>
        )}
      </div>
      {checkingDecision || (busy && !checking) ? (
        <p className="tl-note" role="status">
          {M.approval.checking}
        </p>
      ) : (
        failed && (
          <p className="tl-note" role="alert">
            <ActionMessage problem={failed} admin={props.isAdmin} project={props.project} />
          </p>
        )
      )}
    </>
  );
  return (
    <div
      className={pending ? 'tl-card approval' : 'tl-card'}
      role="group"
      aria-labelledby={`ap-${item.id}`}
      data-approval
      data-keeps-panel={keepPanel ? '' : undefined}
    >
      <h3 id={`ap-${item.id}`}>
        {checking
          ? L.removal.checking
          : !pending
            ? M.approval.history
            : warning
              ? M.approval.blocked
              : M.approval.heading}
      </h3>
      {server ? (
        <p>{M.approval.scope(serverScope)}</p>
      ) : (
        props.project &&
        item.target.project_id === props.project &&
        projectName && <p>{M.approval.scope(M.projectQuoted(projectName))}</p>
      )}
      {pending ? (
        <>
          {request}
          {verification && (
            <DecisionCheck
              verification={verification}
              viewport={guard.viewport}
              onLoaded={setLoaded}
              disabled={busy || props.unavailable}
              checked={checked}
              onCheck={setChecked}
            />
          )}
          {!warning && loss && !summary.some((line) => line.endsWith(loss)) && (
            <p className="tl-note">{loss}</p>
          )}
          {picture && guard.covered && (
            <p className="tl-note" data-passing>
              {LW.approvalNotInView}
            </p>
          )}
          <div className="tl-actbar" ref={end.row} {...end.moves}>
            {end.docked && notes}
            <div className="tl-acts" ref={picture ? undefined : guard.viewport}>
              <Button
                size="sm"
                disabled={busy || checking || checkingDecision}
                onClick={() => guard.takes(approvalAct(item, false)) && void decide(false)}
              >
                {M.approval.reject}
              </Button>
              <Button
                size="sm"
                variant="danger"
                disabled={busy || !canApprove}
                aria-disabled={!guard.open || !end.read || undefined}
                aria-describedby={unread ? `ap-unread-${item.id}` : undefined}
                {...confirmButtonHandlers(
                  { ...guard, photo: asked },
                  asked,
                  (token) => void decide(true, picture ? shownFor(token.visibleMs) : undefined),
                  { act: approvalAct(item, true) },
                )}
              >
                {M.approval.approve}
              </Button>
            </div>
            {!end.docked && notes}
          </div>
        </>
      ) : (
        <>
          <p className="tl-answer">
            {item.notExecuted
              ? M.approval[item.notExecuted]
              : item.decision === null
                ? M.approval.closed
                : item.decision === 'approved'
                  ? M.approval.approved
                  : M.approval.rejected}
          </p>
          <details>
            <summary>{M.approval.requestHistory}</summary>
            {request}
          </details>
        </>
      )}
    </div>
  );
}

function DriftLink({ project }: { project: string }) {
  return (
    <>
      <Link
        className="link"
        to={screenPath(project, 'operate/drift')}
        target="_blank"
        rel="noopener"
        title={L.settingsChange.newTab}
      >
        {screenName('operate/drift')}
      </Link>
      <span className="small muted">{L.settingsChange.newTab}</span>
    </>
  );
}

function OriginalsLink({ project }: { project: string }) {
  return (
    <Link
      className="link"
      to={'/admin/storage?project=' + encodeURIComponent(project) + '#originals-title'}
    >
      {record.originals.inspect}
    </Link>
  );
}

function RetentionLink({ project }: { project: string }) {
  return (
    <Link
      className="link"
      to={'/admin/storage?project=' + encodeURIComponent(project) + '#retention-title'}
    >
      {L.retentionLink}
    </Link>
  );
}

/** 실행이 끝난 이유 (한도·중단·오류) */
function Ending({ timeline, state, isAdmin, project, settingsHref, retryAction }: Props) {
  let last: ErrorItem | undefined;
  for (const item of timeline.items) if (item.kind === 'error') last = item;
  const endings = {
    ...M.endings,
    ...L.removal.endings,
    ...L.lineKey.endings,
    ...L.jobApproval.endings,
    ...L.ownPage.endings,
    reviewItem: { title: L.reviewItem.ending, body: L.reviewItem.endingBody },
  };
  let key: keyof typeof endings | null = null;
  if (state === 'cancelled') key = 'cancelled';
  else if (state === 'budget') key = 'budget';
  else if (state === 'interrupted') key = 'interrupted';
  else if (state === 'failed') {
    if (last?.code === 'label_folder_unavailable') key = 'labelFolderUnavailable';
    else if (last?.code === 'label_preview_changed') key = 'labelPreviewChanged';
    else if (last?.code === 'inspection_files_missing') key = 'inspectionFilesMissing';
    else if (last?.code === 'model_may_not_inspect') key = 'inspectionRefused';
    else if (last?.code === 'inspection_model_missing') key = 'inspectionModelMissing';
    else if (last?.code === 'assistant_job_unavailable') key = 'jobUnavailable';
    else if (last?.code === 'assistant_job_changed') key = 'jobChanged';
    else if (last?.code === 'assistant_job_unknown') key = 'jobUnknown';
    else if (last?.code === 'assistant_operation_changed') key = 'operationChanged';
    else if (last?.code === 'assistant_operation_unavailable') key = 'operationUnavailable';
    else if (last?.code === 'assistant_folder_unavailable') key = 'operationFolder';
    else if (last?.code === 'assistant_folder_ambiguous') key = 'ambiguousFolder';
    else if (last?.code === 'assistant_watch_model') key = 'operationWatchModel';
    else if (last?.code === 'assistant_watch_busy') key = 'operationWatchBusy';
    else if (last?.code === 'assistant_copy_review') key = 'operationReview';
    else if (last?.code === 'assistant_copy_incomplete') key = 'operationIncomplete';
    else if (last?.code === 'assistant_own_page') key = 'ownPage';
    else if (last?.code === 'assistant_missed_defect') key = 'missedDefect';
    else if (last?.code === 'assistant_review_item') key = 'reviewItem';
    else if (last?.code === 'assistant_decision_changed') key = 'decisionChanged';
    else if (last?.code === 'assistant_drawing_unavailable') key = 'drawingUnavailable';
    else if (last?.code === 'assistant_archive_first') key = 'operationArchiveFirst';
    else if (last?.code === 'assistant_inspection_deleted') key = 'operationInspectionDeleted';
    else if (last?.code === 'assistant_decision_unavailable') key = 'decisionUnavailable';
    else if (last?.code === 'assistant_decision_blocked') key = 'decisionBlocked';
    else if (last?.code === 'assistant_decision_claimed') key = 'decisionClaimed';
    else if (last?.code === 'assistant_decision_second_check') key = 'decisionSecondCheck';
    else if (last?.code === 'assistant_decision_image') key = 'decisionImage';
    else if (
      last?.code === 'assistant_removal_session_expired' &&
      last.status === 401 &&
      last.tool === 'delete_project'
    )
      key = 'removalExpired';
    else if (last?.code === 'assistant_removal_changed') key = 'removalChanged';
    else if (last?.code === 'assistant_removal_unavailable') key = 'removalUnavailable';
    else if (last?.code === 'assistant_removal_unknown') key = 'removalUnknown';
    else if (last?.code === 'assistant_reindex_changed') key = 'reindexChanged';
    else if (last?.code === 'assistant_photo_check_failed') key = 'photoCheckFailed';
    else if (last?.code === 'assistant_reindex_busy') key = 'reindexBusy';
    else if (last?.code === 'assistant_settings_changed') key = 'settingsChanged';
    else if (last?.code === 'assistant_same_settings') key = 'sameSettings';
    else if (last?.code === 'assistant_settings_incomplete') key = 'settingsIncomplete';
    else if (last?.code === 'assistant_key_changed') key = 'keyChanged';
    else if (last?.code === 'assistant_key_unavailable') key = 'keyUnavailable';
    else if (last?.code === 'assistant_key_unknown') key = 'keyUnknown';
    else if (last?.code === 'project_open_required') key = 'openFirst';
    else if (last?.code === 'webhook_changed') key = 'webhookChanged';
    else if (last?.code === 'webhook_missing') key = 'webhookMissing';
    else if (last?.code === 'webhook_disabled') key = 'webhookDisabled';
    else if (last?.code === 'webhook_invalid') key = 'webhookInvalid';
    else if (last?.code === 'gpu_settings_changed') key = 'gpuChanged';
    else if (last?.code === 'gpu_cpu_only') key = 'gpuCpuOnly';
    else if (last?.code === 'gpu_unavailable') key = 'gpuUnavailable';
    else if (last?.code === 'assistant_validation_only') key = 'validationOnly';
    else if (last?.code === 'assistant_not_comparable') key = 'notComparable';
    else if (last?.code === 'assistant_reading_task') key = 'readingTask';
    else if (last?.code === 'assistant_smart_task') key = 'smartTask';
    else if (last?.code === 'assistant_smart_engine') key = 'smartEngine';
    else if (last?.code === 'assistant_embedding_inactive') key = 'embeddingInactive';
    else if (last?.code === 'assistant_embedding_unknown') key = 'embeddingUnknown';
    else if (last?.code === 'assistant_reading_draft_changed') key = 'readingDraftChanged';
    else if (last?.code === 'assistant_reading_engine') key = 'readingEngine';
    else if (last?.code === 'assistant_reading_training') key = 'readingTraining';
    else if (last?.code === 'assistant_restoration_task') key = 'restorationTask';
    else if (last?.code === 'assistant_restoration_engine') key = 'restorationEngine';
    else if (last?.code === 'assistant_recipe_task') key = 'recipeTask';
    else if (last?.code === 'assistant_recipe_size') key = 'recipeSize';
    else if (last?.code === 'assistant_normal_label_missing') key = 'normalLabelMissing';
    else if (last?.code === 'assistant_label_in_use') key = 'labelInUse';
    else if (last?.code === 'assistant_label_unavailable') key = 'labelUnavailable';
    else if (last?.code === 'assistant_good_label_unread') key = 'goodLabelUnread';
    else if (last?.code === 'assistant_option_not_requested')
      key = last.tool === 'patch_project' ? 'directionNotRequested' : 'roleNotRequested';
    else if (last?.code === 'assistant_files_changed') key = 'attachmentChanged';
    else if (last?.code === 'assistant_transcript_changed') key = 'transcriptChanged';
    else if (last?.code === 'assistant_transcript_unavailable') key = 'transcriptUnavailable';
    else if (last?.code === 'assistant_prelabel_unavailable') key = 'prelabelUnavailable';
    else if (last?.code === 'assistant_destination_changed') key = 'destinationChanged';
    else if (last?.code === 'assistant_setting_unavailable') key = 'settingUnavailable';
    else if (last?.code === 'assistant_read_only_request') key = 'readOnly';
    else if (last?.code === 'assistant_deletion_unavailable') key = 'deletionUnavailable';
    else if (last?.code === 'assistant_reply_format') key = 'replyFormat';
    else if (last?.code === 'assistant_unconfirmed_action') key = 'unconfirmedAction';
    else key = last?.reason ?? 'other';
  }
  if (!key) return null;
  const ending = endings[key];
  const prior = timeline.items.at(-2);
  const copy =
    key === 'operationIncomplete' && prior?.kind === 'step' && copyNeedsAttention(prior)
      ? prior
      : undefined;
  const settingsError = key === 'settingsChanged' || key === 'settingsIncomplete';
  const roleScreen =
    last?.tool === 'set_access' ? 'settings#project-access' : 'settings#project-members';
  // 사진·모델의 이름은 서버가 보낸 문장에 있다. 화면의 문장은 그 문장이 없을 때만 쓴다.
  const onPage = key === 'ownPage' || key === 'missedDefect';
  const own = onPage ? ownPageLink(project, last?.place) : null;
  const told = (onPage || key === 'reviewItem') && last?.text ? last.text : undefined;
  const stop =
    key === 'jobChanged' || key === 'jobUnknown' ? reviewedStop(timeline, project) : null;
  const screen = stop
    ? stop.screen
    : settingsError
      ? settingScreen(last?.tool)
      : key === 'operationWatchModel' ||
          key === 'inspectionRefused' ||
          key === 'inspectionModelMissing' ||
          key === 'validationOnly' ||
          key === 'notComparable'
        ? 'operate/model'
        : key.startsWith('operation') && !(key === 'operationFolder' && isAdmin)
          ? 'operate/inspect'
          : key.startsWith('decision')
            ? last?.tool === 'confirm_line'
              ? 'operate/records'
              : 'operate/inspect'
            : null;
  if (
    state === 'failed' &&
    last &&
    (isRevisionError(last.code) || last.code === 'disk_nearly_full' || last.status === 507)
  ) {
    const storage = last.status === 507 || last.code === 'disk_nearly_full';
    return (
      <li className="tl-item ending">
        <div className="tl-card ending warn" role="alert">
          <h3>{storage ? L.storageRejected : L.labelsRejected}</h3>
          <p>
            {storage ? (
              <ActionMessage
                problem={{ storage: spaceWarning() }}
                admin={isAdmin}
                project={project}
              />
            ) : (
              friendlyMessage(last.code!, '')
            )}
          </p>
          {storage && <p>{L.checkBeforeRetry}</p>}
          {!storage && project && (
            <Link className="link" to={screenPath(project, 'data')}>
              {screenName('data')}
            </Link>
          )}
        </div>
      </li>
    );
  }
  // 사내 설치 모델 연결의 실패는 원인을 그대로 알린다 (구성원에게는 관리자에게 요청하라고 덧붙인다).
  const local = last?.code ? L.errors[last.code] : undefined;
  const permission =
    key === 'forbidden' &&
    (last?.code === 'project_creation_not_allowed'
      ? L.cannotCreate
      : last?.code === 'assistant_admin_required'
        ? L.adminRequired
        : last?.code === 'line_not_offered'
          ? release.line
          : undefined);
  const body =
    (key === 'cancelled' && cancelledAdvice(timeline)) ||
    told ||
    (key === 'drawingUnavailable' && last?.text) ||
    permission ||
    (local
      ? isAdmin
        ? local
        : `${local} ${L.errorMember}`
      : 'body' in ending
        ? ending.body
        : isAdmin
          ? ending.adminBody
          : ending.memberBody);
  return (
    <li className={`tl-item ending ${key}`}>
      <div
        className={`tl-card ending ${key === 'cancelled' || key === 'sameSettings' || onPage ? '' : 'warn'}`}
        role={last?.status === 412 ? 'alert' : undefined}
      >
        <h3>{ending.title}</h3>
        {((last?.status === 412 && !told) ||
          key === 'goodLabelUnread' ||
          key === 'inspectionRefused') &&
          last?.text && <p>{last.text}</p>}
        <p>{stop ? L.jobApproval.verify[key === 'jobChanged' ? 'changed' : 'unknown'] : body}</p>
        {stop && <JobStatusCheck key={stop.job.id} job={stop.job} admin={isAdmin} />}
        <div className="tl-acts">
          {own && (
            <Link className="link" to={own.to} state={own.state}>
              {own.label}
            </Link>
          )}
          {(key === 'removalUnknown' ||
            key === 'readingTask' ||
            key === 'restorationTask' ||
            key === 'recipeTask') && (
            <Link className="link" to="/">
              {L.removal.projects}
            </Link>
          )}
          {key === 'reviewItem' && (
            <Link className="link" to="/">
              {L.reviewItem.today}
            </Link>
          )}
          {(key === 'removalChanged' || key === 'removalUnavailable' || key === 'removalExpired') &&
            project && (
              <Link className="link" to={`/p/${project}/operate`}>
                {L.removal.overview}
              </Link>
            )}
          {screen &&
            project &&
            (screen === 'operate/drift' ? (
              <DriftLink project={project} />
            ) : (
              <Link className="link" to={screenPath(project, screen, copy)}>
                {screenName(screen)}
              </Link>
            ))}
          {(key === 'reindexChanged' || key === 'photoCheckFailed' || key === 'reindexBusy') &&
            isAdmin &&
            project && <OriginalsLink project={project} />}
          {settingsError && last?.tool === 'set_retention' && isAdmin && project && (
            <RetentionLink project={project} />
          )}
          {(key === 'keyChanged' || key === 'keyUnavailable' || key === 'keyUnknown') &&
            project && (
              <Link
                className="link"
                to={
                  isAdmin
                    ? '/admin/line-keys?project=' +
                      encodeURIComponent(project) +
                      '#issued-keys-title'
                    : '/p/' + encodeURIComponent(project) + '/settings#issued-keys-title'
                }
              >
                {L.lineKey.link}
              </Link>
            )}
          {(key === 'webhookChanged' ||
            key === 'webhookMissing' ||
            key === 'webhookDisabled' ||
            key === 'webhookInvalid') &&
            project && (
              <Link
                className="link"
                to={
                  isAdmin
                    ? '/admin/line-keys?project=' + encodeURIComponent(project) + '#webhook-title'
                    : '/p/' + encodeURIComponent(project) + '/settings#webhook-title'
                }
              >
                {M.endings.webhookChanged.link}
              </Link>
            )}
          {(key === 'gpuChanged' || key === 'gpuCpuOnly' || key === 'gpuUnavailable') &&
            isAdmin && (
              <Link className="link" to="/admin/gpus">
                {M.endings.gpuChanged.link}
              </Link>
            )}
          {key === 'roleNotRequested' && project && (
            <Link className="link" to={screenPath(project, roleScreen)}>
              {screenName(roleScreen)}
            </Link>
          )}
          {(key === 'directionNotRequested' ||
            key === 'normalLabelMissing' ||
            key === 'deletionUnavailable' ||
            key === 'labelInUse' ||
            key === 'goodLabelUnread' ||
            key === 'labelUnavailable') &&
            project && (
              <Link className="link" to={screenPath(project, 'data')}>
                {screenName('data')}
              </Link>
            )}
          {(key === 'labelFolderUnavailable' ||
            key === 'ambiguousFolder' ||
            key === 'operationFolder' ||
            key === 'operationChanged') &&
            isAdmin && (
              <Link className="link" to="/admin/folders">
                {M.endings.labelFolderUnavailable.link}
              </Link>
            )}
          {key === 'budget' && isAdmin && (
            <Link className="link" to={settingsHref}>
              {M.settingsLink}
            </Link>
          )}
          {(key === 'provider' || key === 'other') && retryAction}
        </div>
      </div>
    </li>
  );
}
