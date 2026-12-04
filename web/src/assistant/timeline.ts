import { assistant as M } from '../messages';
import type { ServerEvent } from './types';

/**
 * 서버 사건 → 화면의 시간순 목록. 순수 함수다 (화면·네트워크를 모른다).
 *
 * - call 사건이 단계를 열고, 같은 작업의 result 사건이 닫는다. 서버는 한 번에 도구 하나만 쓰므로 순서로 짝을 맞춘다.
 * - 학습·가져오기를 기다리는 동안 서버는 1초마다 get_job을 부른다. 이 반복은 한 단계로 합쳐 진행만 갱신한다.
 */

export type StepStatus = 'running' | 'done' | 'failed';
export type Screen = 'data' | 'train' | 'result';

export interface Progress {
  state: string | null;
  stage: string | null;
  epoch: number | null;
  epochs: number | null;
  jobId: string | null;
  /** 0~1, 알 수 없으면 null */
  value: number | null;
}

export interface StepItem {
  kind: 'step';
  id: string;
  tool: string;
  status: StepStatus;
  /** 실패했을 때의 HTTP 상태 (알 수 없으면 null) */
  httpStatus: number | null;
  result: Record<string, unknown> | null;
  /** 가져오기·학습 중 어느 작업을 기다리는 get_job인가 */
  job: 'import' | 'training' | null;
  progress: Progress | null;
  /** 이 단계가 끝났을 때 사용자를 데려갈 만한 화면 */
  link: Screen | null;
}

export interface PlanItem {
  kind: 'plan';
  id: string;
  text: string;
}
export interface QuestionItem {
  kind: 'question';
  id: string;
  requestId: string;
  text: string;
  answer: string | null;
}
/** 도우미가 실행 도중 사진을 요청했다. 사용자가 첨부하면 실행이 이어진다. */
export interface FilesItem {
  kind: 'files';
  id: string;
  requestId: string;
  purpose: 'import_photos' | 'predict';
  text: string;
  /** 첨부한 묶음 수. 아직이면 null */
  attached: number | null;
}
export interface ApprovalItem {
  kind: 'approval';
  id: string;
  requestId: string;
  text: string;
  tool: string;
  target: NonNullable<ServerEvent['target']>;
  photoCount: number | null;
  modelCount: number | null;
  recoverable: boolean | null;
  decision: 'approved' | 'rejected' | null;
}
export interface FinalItem {
  kind: 'final';
  id: string;
  text: string;
  usage: number | null;
}
export type ErrorReason =
  'session' | 'rejected' | 'stale' | 'forbidden' | 'conflict' | 'invalid' | 'provider' | 'other';
export interface ErrorItem {
  kind: 'error';
  id: string;
  text: string;
  status: number | null;
  reason: ErrorReason;
}
export type TimelineItem =
  PlanItem | StepItem | QuestionItem | FilesItem | ApprovalItem | FinalItem | ErrorItem;

export interface Timeline {
  items: TimelineItem[];
  /** 별칭 → 실제 이름표 (질문 대기 중에 서버가 알려 준 것) */
  aliases: Record<string, string>;
  /** 이름표 별칭이 처음 나온 순서 (모르는 별칭에 번호를 붙이는 데 쓴다) */
  aliasOrder: string[];
  /** 사진 ID → 파일 이름 (서버가 결과와 함께 알려 준 것) */
  names: Record<string, string>;
  usage: number;
}

export const emptyTimeline = (): Timeline => ({
  items: [],
  aliases: {},
  aliasOrder: [],
  names: {},
  usage: 0,
});

/** `이름_api_v2_경로_메서드` → 이름. 서버 operationId의 앞부분이 도구 이름이다. */
export function toolOf(operationId: string | undefined): string {
  if (!operationId) return '';
  const i = operationId.indexOf('_api_v2_');
  return i < 0 ? operationId : operationId.slice(0, i);
}

export const toolTitle = (tool: string): string => M.tool[tool] ?? M.unknownTool;

/** 단계가 끝났을 때 보여 줄 화면 링크. 일이 실제로 바뀐 단계에만 단다. */
function linkFor(
  tool: string,
  result: Record<string, unknown> | null,
  job: StepItem['job'],
): Screen | null {
  switch (tool) {
    case 'create_project':
    case 'patch_project':
    case 'patch_photo':
    case 'delete_photo':
    case 'delete_photos':
    case 'create_label':
    case 'rename_label':
    case 'delete_label':
    case 'put_annotation':
    case 'list_photos':
      return 'data';
    case 'import_photos':
      return 'data';
    case 'put_mask':
    case 'get_mask':
      return 'data';
    case 'start_training':
      return 'train';
    case 'get_job': {
      if (job === 'import') return 'data';
      return result?.state === 'done' ? 'result' : 'train';
    }
    case 'anomaly_auto_ok':
    case 'anomaly_heatmap':
    case 'model_results':
    case 'mask_overlay':
    case 'predict':
    case 'inspect_folder':
    case 'inspect_uploaded':
    case 'list_inspections':
    case 'inspection_status':
    case 'inspection_results':
    case 'inspection_image':
    case 'cancel_inspection':
    case 'review_inspection':
    case 'copy_inspection':
    case 'inspection_csv':
    case 'download_model_package':
    case 'undo_inspection':
      return 'result';
    case 'training_preflight':
    case 'candidate_training_estimate':
    case 'describe_model':
      return 'train';
    case 'mask_labelme':
      return 'data';
    default:
      return null;
  }
}

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);

export function progressOf(result: Record<string, unknown>): Progress {
  const epoch = num(result.epoch);
  const epochs = num(result.epochs);
  const state = str(result.state);
  let value: number | null = null;
  if (state === 'done') value = 1;
  else if (epoch !== null && epochs !== null && epochs > 0) value = Math.min(1, epoch / epochs);
  return { state, stage: str(result.stage), epoch, epochs, jobId: str(result.id), value };
}

export function reasonFor(status: number | null, previous: TimelineItem | undefined): ErrorReason {
  if (status === 401) return 'session';
  if (status === 403 && previous?.kind === 'approval' && previous.decision === 'rejected')
    return 'rejected';
  if (status === 412) return 'stale';
  if (status === 403) return 'forbidden';
  if (status === 409) return 'conflict';
  if (status === 422) return 'invalid';
  if (status === null) return 'provider';
  return 'other';
}

function registerAliases(t: Timeline, value: unknown): void {
  if (typeof value === 'string') {
    if (/^label_[0-9a-f]{12}$/.test(value) && !t.aliasOrder.includes(value))
      t.aliasOrder.push(value);
  } else if (Array.isArray(value)) value.forEach((v) => registerAliases(t, v));
  else if (value && typeof value === 'object')
    for (const [k, v] of Object.entries(value)) {
      registerAliases(t, k);
      registerAliases(t, v);
    }
}

/** 사용자에게 보일 이름표: 알면 실제 이름, 모르면 순서대로 '이름표 1'. 별칭이 아니면 그대로. */
export function labelName(t: Pick<Timeline, 'aliases' | 'aliasOrder'>, value: string): string {
  const real = t.aliases[value];
  if (real !== undefined) return real;
  const i = t.aliasOrder.indexOf(value);
  return i >= 0 ? M.labelAlias(i + 1) : value;
}

/** 본문 속의 별칭(label_…)과 사진 ID(p_…)를 화면에 보일 이름으로 바꾼다. */
export function withLabels(
  t: Pick<Timeline, 'aliases' | 'aliasOrder'> & Partial<Pick<Timeline, 'names'>>,
  text: string,
): string {
  return text
    .replace(/label_[0-9a-f]{12}/g, (m) => labelName(t, m))
    .replace(/p_[0-9a-f]{32}/g, (m) => t.names?.[m] ?? m);
}

/** 서버가 결과와 함께 준 표시 이름: 별칭 → 이름표, 사진 ID → 파일 이름 */
function registerNames(t: Timeline, names: Record<string, string> | undefined): void {
  if (!names) return;
  for (const [key, name] of Object.entries(names)) {
    if (/^label_[0-9a-f]{12}$/.test(key)) {
      t.aliases[key] = name;
      if (!t.aliasOrder.includes(key)) t.aliasOrder.push(key);
    } else t.names[key] = name;
  }
}

/**
 * 새로 받은 사건을 목록에 반영한 새 Timeline을 돌려준다. 입력은 바꾸지 않는다.
 * choices: 질문 대기 중 서버가 알려 준 {실제 이름표: 별칭}.
 */
export function foldEvents(
  prev: Timeline,
  events: readonly ServerEvent[],
  choices: Record<string, string> = {},
): Timeline {
  const t: Timeline = {
    items: prev.items.slice(),
    aliases: { ...prev.aliases },
    aliasOrder: prev.aliasOrder.slice(),
    names: { ...prev.names },
    usage: prev.usage,
  };
  for (const [real, alias] of Object.entries(choices)) {
    t.aliases[alias] = real;
    if (!t.aliasOrder.includes(alias)) t.aliasOrder.push(alias);
  }
  const replace = (index: number, item: TimelineItem) => {
    t.items[index] = item;
  };
  const lastIndex = (pred: (i: TimelineItem) => boolean): number => {
    for (let i = t.items.length - 1; i >= 0; i--) if (pred(t.items[i] as TimelineItem)) return i;
    return -1;
  };
  let lastJob: StepItem['job'] = null;
  for (const item of t.items) {
    if (item.kind === 'step') {
      if (item.tool === 'import_photos') lastJob = 'import';
      else if (item.tool === 'start_training') lastJob = 'training';
    }
  }

  for (const ev of events) {
    if (typeof ev.usage === 'number') t.usage = ev.usage;
    const id = `e${t.items.length}`;
    switch (ev.type) {
      case 'plan':
        t.items.push({ kind: 'plan', id, text: ev.text });
        break;
      case 'call': {
        const tool = toolOf(ev.operationId);
        const lastItem = t.items[t.items.length - 1];
        if (tool === 'get_job' && lastItem?.kind === 'step' && lastItem.tool === 'get_job') {
          replace(t.items.length - 1, { ...lastItem, status: 'running' });
          break;
        }
        if (tool === 'import_photos') lastJob = 'import';
        if (tool === 'start_training') lastJob = 'training';
        t.items.push({
          kind: 'step',
          id,
          tool,
          status: 'running',
          httpStatus: null,
          result: null,
          job: tool === 'get_job' ? lastJob : null,
          progress: null,
          link: null,
        });
        break;
      }
      case 'progress': {
        // 서버는 같은 작업의 진행을 한 줄로 갱신한다 (progressId). 처음 보는 작업이면 단계를 새로 연다.
        const result = ev.result ?? {};
        const key = ev.progressId ?? str(result.id);
        const index = lastIndex(
          (i) => i.kind === 'step' && i.tool === 'get_job' && i.progress?.jobId === key,
        );
        const progress = progressOf(result);
        const finished = progress.state !== null && !isLive(progress.state);
        if (index >= 0) {
          const step = t.items[index] as StepItem;
          replace(index, {
            ...step,
            status: 'done',
            result,
            progress,
            link: linkFor('get_job', result, step.job),
          });
        } else
          t.items.push({
            kind: 'step',
            id,
            tool: 'get_job',
            status: finished ? 'done' : 'running',
            httpStatus: null,
            result,
            job: lastJob,
            progress,
            link: linkFor('get_job', result, lastJob),
          });
        break;
      }
      case 'files':
        t.items.push({
          kind: 'files',
          id,
          requestId: ev.requestId ?? '',
          purpose: ev.purpose ?? 'import_photos',
          text: ev.text,
          attached: null,
        });
        break;
      case 'attached': {
        const index = lastIndex((i) => i.kind === 'files' && i.attached === null);
        if (index >= 0)
          replace(index, { ...(t.items[index] as FilesItem), attached: ev.count ?? 1 });
        break;
      }
      case 'result': {
        registerNames(t, ev.displayNames);
        const tool = toolOf(ev.operationId);
        const index = lastIndex(
          (i) => i.kind === 'step' && i.tool === tool && i.status === 'running',
        );
        if (index < 0) break;
        const step = t.items[index] as StepItem;
        if (ev.result) {
          registerAliases(t, ev.result);
          replace(index, {
            ...step,
            status: 'done',
            result: ev.result,
            progress: tool === 'get_job' ? progressOf(ev.result) : null,
            link: linkFor(tool, ev.result, step.job),
          });
        } else {
          replace(index, {
            ...step,
            status: 'failed',
            httpStatus: ev.status ?? null,
          });
        }
        break;
      }
      case 'question':
        t.items.push({
          kind: 'question',
          id,
          requestId: ev.requestId ?? '',
          text: ev.text,
          answer: null,
        });
        break;
      case 'answer': {
        const index = lastIndex((i) => i.kind === 'question' && i.answer === null);
        if (index >= 0)
          replace(index, { ...(t.items[index] as QuestionItem), answer: ev.answer ?? ev.text });
        break;
      }
      case 'approval': {
        t.items.push({
          kind: 'approval',
          id,
          requestId: ev.requestId ?? '',
          text: ev.text,
          tool: approvalTool(ev),
          target: ev.target ?? {},
          photoCount: ev.projectPhotoCount ?? null,
          modelCount: ev.projectModelCount ?? null,
          recoverable: ev.recoverable ?? null,
          decision: null,
        });
        break;
      }
      case 'decision': {
        const index = lastIndex(
          (i) =>
            i.kind === 'approval' &&
            i.decision === null &&
            (!ev.requestId || i.requestId === ev.requestId),
        );
        if (index >= 0)
          replace(index, {
            ...(t.items[index] as ApprovalItem),
            decision: (ev.approved ?? !ev.text.includes('거절')) ? 'approved' : 'rejected',
          });
        break;
      }
      case 'final':
        t.items.push({ kind: 'final', id, text: ev.text, usage: ev.usage ?? null });
        break;
      case 'error': {
        const status = ev.status ?? null;
        t.items.push({
          kind: 'error',
          id,
          text: ev.text,
          status,
          reason: reasonFor(status, t.items[t.items.length - 1]),
        });
        break;
      }
    }
  }
  return t;
}

/** 서버가 도구 이름을 보내기 전의 승인 기록은 대상 필드로 읽는다. */
export function approvalTool(ev: ServerEvent): string {
  if (ev.tool) return ev.tool;
  const target = ev.target ?? {};
  if (target.model_id && typeof target.enabled === 'boolean') return 'anomaly_auto_ok';
  if (target.ids) return 'delete_photos';
  if (target.photo_id) return 'delete_photo';
  if (target.label) return 'delete_label';
  if (target.job_id) return 'cancel_job';
  return 'delete_project';
}

/** 현재 상태에서 사용자가 답해야 하는 항목 */
export function openQuestion(t: Timeline): QuestionItem | undefined {
  const last = t.items[t.items.length - 1];
  return last?.kind === 'question' && last.answer === null ? last : undefined;
}
export function openFiles(t: Timeline): FilesItem | undefined {
  const last = t.items[t.items.length - 1];
  return last?.kind === 'files' && last.attached === null ? last : undefined;
}
export function openApproval(t: Timeline): ApprovalItem | undefined {
  const last = t.items[t.items.length - 1];
  return last?.kind === 'approval' && last.decision === null ? last : undefined;
}

/** 지금 진행 중인 학습의 작업 ID (학습 중지 버튼용). 마지막 get_job/start_training 결과에서 얻는다. */
export function runningTrainingJob(t: Timeline): string | null {
  for (let i = t.items.length - 1; i >= 0; i--) {
    const item = t.items[i] as TimelineItem;
    if (item.kind !== 'step') continue;
    if (item.tool === 'get_job' && item.job === 'training')
      return item.status !== 'failed' && item.progress && isLive(item.progress.state)
        ? item.progress.jobId
        : null;
    if (item.tool === 'start_training')
      return item.status === 'done' && isLive(str(item.result?.state))
        ? str(item.result?.id)
        : null;
  }
  return null;
}

const isLive = (state: string | null): boolean =>
  state === 'queued' || state === 'running' || state === null;
