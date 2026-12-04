import { usePersonName } from '../screens/TeamSession';
import { useState, type FormEvent } from 'react';
import { DropZone } from '../components/DropZone';
import { pickFiles } from '../components/files';
import { Link } from 'react-router-dom';
import { Button } from '../components/Button';
import { ProgressBar } from '../components/ProgressBar';
import { assistant as M } from '../messages';
import { describeApproval, describeStep } from './describe';
import { ApprovalTargets, targetPhotoIds } from './ApprovalTargets';
import { screenName, screenPath } from './sync';
import {
  withLabels,
  type ApprovalItem,
  type ErrorItem,
  type FilesItem,
  type QuestionItem,
  type StepItem,
  type Timeline,
  type TimelineItem,
} from './timeline';
import { isActive, type RunState } from './types';
import { useAttachment } from './useAttachment';

interface Props {
  timeline: Timeline;
  state: RunState;
  project: string | null;
  projectName: string | undefined;
  choices: Record<string, string>;
  isAdmin: boolean;
  onAnswer: (requestId: string, text: string) => Promise<boolean>;
  onDecide: (requestId: string, approve: boolean) => Promise<boolean>;
  /** 도우미가 요청한 사진을 올려 실행에 붙인다 */
  onAttach: (requestId: string, handles: string[]) => Promise<boolean>;
  /** 첨부할 사진을 묶을 때 쓰는 현재 화면의 프로젝트와 작업 종류 */
  attachProject: string | undefined;
  detection: boolean;
  /** 지금 중지할 수 있는 학습 작업 ID (도우미를 멈추는 것과 별개) */
  trainingJob: string | null;
  onStopTraining: (jobId: string) => Promise<boolean>;
  onRetry?: (() => void) | undefined;
  settingsHref: string;
}

/** 서버 사건으로 만든 시간순 목록. 계획 → 단계들 → 질문·승인 → 답변 또는 끝맺음. */
export function RunTimeline(props: Props) {
  const { timeline, state } = props;
  const active = isActive(state);
  let lastStepIndex = -1;
  timeline.items.forEach((item, i) => {
    if (item.kind === 'step') lastStepIndex = i;
  });
  // 같은 화면으로 가는 링크는 가장 나중 단계에만 단다 (학습 시작과 진행이 같은 링크를 되풀이하지 않게)
  const lastLink = new Map<string, number>();
  timeline.items.forEach((item, i) => {
    if (item.kind === 'step' && item.link) lastLink.set(item.link, i);
  });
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
              isLastStep={index === lastStepIndex}
              showLink={
                item.kind === 'step' && item.link !== null && lastLink.get(item.link) === index
              }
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
  isLastStep,
  showLink,
}: {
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
      return <Question item={item} props={props} />;
    case 'approval':
      return <Approval item={item} props={props} />;
    case 'files':
      return <FilesRequest item={item} props={props} />;
    case 'final':
      return (
        <div className="tl-card final">
          <h3>{M.final.heading}</h3>
          <p>{withLabels(props.timeline, item.text)}</p>
          {item.usage !== null && <p className="muted small">{M.final.tokens(item.usage)}</p>}
        </div>
      );
    case 'error':
      return null;
  }
}

function StatusMark({ status }: { status: StepItem['status'] }) {
  return (
    <span className={`tl-mark ${status}`} aria-hidden="true">
      {status === 'done' ? '✓' : status === 'failed' ? '!' : ''}
    </span>
  );
}

const statusText = {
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
  const text = describeStep(step, props.timeline);
  const [stopping, setStopping] = useState(false);
  const [stopFailed, setStopFailed] = useState(false);
  const on = props.projectName
    ? M.stepOn(props.projectName)
    : props.project
      ? M.stepOnUnknown
      : M.stepOnNew;
  const link = showLink && step.link && props.project ? step.link : null;
  const p = step.progress;
  const live = p !== null && (p.state === 'queued' || p.state === 'running' || p.state === null);
  // 학습·가져오기를 기다리는 단계는 확인 호출이 끝나도 작업이 끝나기 전에는 '진행 중'으로 보인다
  const shown: StepItem['status'] =
    live && active && step.status === 'done' ? 'running' : step.status;
  const canStopTraining =
    active && isLastStep && step.job === 'training' && live && props.trainingJob !== null;
  return (
    <div className={`tl-step ${shown}`}>
      <StatusMark status={shown} />
      <div className="tl-main">
        <div className="tl-title">
          <span>{text.title}</span>
          <span className={`tl-status ${shown}`}>{statusText[shown]}</span>
        </div>
        <div className="tl-on">{on}</div>
        {text.lines.length > 0 && (
          <ul className="tl-lines">
            {text.lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        )}
        {p && step.status !== 'failed' && p.value !== null && (
          <ProgressBar value={p.value} label={M.progressLabel} />
        )}
        {p && live && active && <p className="tl-note">{M.longJobNote}</p>}
        <div className="tl-acts">
          {link && props.project && step.status === 'done' && (
            <Link className="link" to={screenPath(props.project, link)}>
              {screenName(link)}
            </Link>
          )}
          {canStopTraining && (
            <Button
              size="sm"
              variant="danger"
              disabled={stopping}
              onClick={async () => {
                if (!props.trainingJob) return;
                setStopping(true);
                setStopFailed(!(await props.onStopTraining(props.trainingJob)));
                setStopping(false);
              }}
            >
              {stopping ? M.stoppingTraining : M.stopTraining}
            </Button>
          )}
        </div>
        {stopFailed && (
          <p className="tl-note" role="alert">
            {M.stopTrainingFailed}
          </p>
        )}
      </div>
    </div>
  );
}

function Question({ item, props }: { item: QuestionItem; props: Props }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const choices = Object.entries(props.choices);
  const send = async (value: string) => {
    const trimmed = value.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    // 사용자가 실제 이름표를 그대로 적었다면 도우미에게는 별칭으로 전한다.
    const answer = props.choices[trimmed] ?? trimmed;
    const ok = await props.onAnswer(item.requestId, answer);
    setFailed(!ok);
    setBusy(false);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void send(text);
  };
  return (
    <div className="tl-card question" data-question>
      <h3>{M.question.heading}</h3>
      <p>{withLabels(props.timeline, item.text)}</p>
      {item.answer !== null ? (
        <p className="tl-answer">{M.question.answered(withLabels(props.timeline, item.answer))}</p>
      ) : (
        <form onSubmit={submit} className="tl-form">
          {choices.length > 0 && (
            <div className="tl-choices" role="group" aria-label={M.question.choices}>
              {choices.map(([real, alias]) => (
                <Button key={alias} size="sm" disabled={busy} onClick={() => void send(alias)}>
                  {real}
                </Button>
              ))}
            </div>
          )}
          <label className="tl-label">
            {M.question.answerLabel}
            <input
              className="tl-input"
              value={text}
              onChange={(e) => setText(e.target.value)}
              maxLength={4000}
              autoComplete="off"
            />
          </label>
          <Button type="submit" variant="primary" size="sm" disabled={busy || !text.trim()}>
            {M.question.send}
          </Button>
          {failed && (
            <p className="tl-note" role="alert">
              {M.question.sendFailed}
            </p>
          )}
        </form>
      )}
    </div>
  );
}

/** 도우미가 실행 도중 사진을 요청했다. 고른 사진을 서버로 올리고 그 핸들을 실행에 붙인다. */
function FilesRequest({ item, props }: { item: FilesItem; props: Props }) {
  const attach = useAttachment(props.project ?? props.attachProject, props.detection);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const plan = attach.attachment?.plan;
  const choose = (files: File[]) => {
    if (files.length === 0) return;
    attach.choose(files, item.purpose);
    setFailed(false);
  };
  const send = async () => {
    if (!plan || plan.files === 0 || busy) return;
    setBusy(true);
    try {
      const handles = await attach.upload();
      setFailed(!(await props.onAttach(item.requestId, handles)));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  const megabytes = (bytes: number) => Math.max(1, Math.round(bytes / (1024 * 1024)));
  return (
    <div className="tl-card question" data-files>
      <h3>{M.files.heading}</h3>
      <p>{M.files.lead(item.purpose)}</p>
      {item.attached !== null ? (
        <p className="tl-answer">{M.files.attachedCount(item.attached)}</p>
      ) : (
        <DropZone compact className="cmp-drop" onFiles={choose}>
          <div className="cmp-attach-in">
            <div className="cmp-attach-acts">
              {item.purpose === 'import_photos' && (
                <Button
                  size="sm"
                  disabled={busy}
                  onClick={async () => choose(await pickFiles({ directory: true }))}
                >
                  {M.attachFolder}
                </Button>
              )}
              <Button
                size="sm"
                disabled={busy}
                onClick={async () =>
                  choose(
                    await pickFiles({ directory: false, multiple: item.purpose !== 'predict' }),
                  )
                }
              >
                {M.attachPhotos}
              </Button>
            </div>
            {plan && (
              <p className="small" role="status">
                {plan.files > 0 ? M.attachSummary(plan.files, megabytes(plan.bytes)) : M.attachNone}
                {plan.skipped.length > 0 && ` ${M.attachSkipped(plan.skipped.length)}`}
              </p>
            )}
            {attach.progress && (
              <ProgressBar
                value={
                  attach.progress.total > 0 ? attach.progress.loaded / attach.progress.total : 0
                }
                label={M.uploading(
                  megabytes(attach.progress.loaded),
                  megabytes(attach.progress.total),
                )}
              />
            )}
            <div className="tl-acts">
              <Button
                size="sm"
                variant="primary"
                disabled={busy || !plan || plan.files === 0}
                onClick={() => void send()}
              >
                {busy ? M.files.sending : M.files.send}
              </Button>
            </div>
            {failed && (
              <p className="tl-note" role="alert">
                {M.files.sendFailed}
              </p>
            )}
          </div>
        </DropZone>
      )}
    </div>
  );
}

function Approval({ item, props }: { item: ApprovalItem; props: Props }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const person = usePersonName();
  const lines = describeApproval(item, props.timeline, person);
  const projectName = item.target.projectName ?? props.projectName;
  const targets = targetPhotoIds(item);
  const decide = async (approve: boolean) => {
    setBusy(true);
    const ok = await props.onDecide(item.requestId, approve);
    setFailed(!ok);
    setBusy(false);
  };
  return (
    <div className="tl-card approval" role="group" aria-labelledby={`ap-${item.id}`} data-approval>
      <h3 id={`ap-${item.id}`}>{M.approval.heading}</h3>
      <p>{item.text}</p>
      <ul className="tl-lines affected">
        {projectName && <li>{M.approval.scope(M.projectQuoted(projectName))}</li>}
        {lines.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
      {props.project && targets.length > 0 && (
        <ApprovalTargets projectId={props.project} ids={targets} pending={item.decision === null} />
      )}
      {item.decision === null ? (
        <>
          <p className="tl-note">{M.approval.lead}</p>
          <div className="tl-acts">
            <Button size="sm" disabled={busy} onClick={() => void decide(false)}>
              {M.approval.reject}
            </Button>
            <Button size="sm" variant="danger" disabled={busy} onClick={() => void decide(true)}>
              {M.approval.approve}
            </Button>
          </div>
          {failed && (
            <p className="tl-note" role="alert">
              {M.approval.sendFailed}
            </p>
          )}
        </>
      ) : (
        <p className="tl-answer">
          {item.decision === 'approved' ? M.approval.approved : M.approval.rejected}
        </p>
      )}
    </div>
  );
}

/** 실행이 끝난 이유 (한도·중단·오류) */
function Ending({ timeline, state, isAdmin, settingsHref, onRetry }: Props) {
  let last: ErrorItem | undefined;
  for (const item of timeline.items) if (item.kind === 'error') last = item;
  let key: keyof typeof M.endings | null = null;
  if (state === 'cancelled') key = 'cancelled';
  else if (state === 'budget') key = 'budget';
  else if (state === 'interrupted') key = 'interrupted';
  else if (state === 'failed') key = last?.reason ?? 'other';
  if (!key) return null;
  const ending = M.endings[key];
  const body = 'body' in ending ? ending.body : isAdmin ? ending.adminBody : ending.memberBody;
  return (
    <li className={`tl-item ending ${key}`}>
      <div className={`tl-card ending ${key === 'cancelled' ? '' : 'warn'}`}>
        <h3>{ending.title}</h3>
        <p>{body}</p>
        <div className="tl-acts">
          {key === 'budget' && isAdmin && (
            <Link className="link" to={settingsHref}>
              {M.settingsLink}
            </Link>
          )}
          {(key === 'provider' || key === 'other') && onRetry && (
            <Button size="sm" onClick={onRetry}>
              {M.retry}
            </Button>
          )}
        </div>
      </div>
    </li>
  );
}
