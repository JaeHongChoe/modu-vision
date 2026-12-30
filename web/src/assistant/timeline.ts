import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { readableText } from '../domain/readableText';
import { jobKind, startJobKind, type JobKind } from './jobProgress';
import { inspectionSnapshot } from './inspectionProgress';
import { requestedPurpose, type UploadPurpose, type RunState, type ServerEvent } from './types';

/**
 * 서버 사건 → 화면의 시간순 목록. 순수 함수다 (화면·네트워크를 모른다).
 *
 * - call 사건이 단계를 열고, 같은 작업의 result 사건이 닫는다. 서버는 한 번에 도구 하나만 쓰므로 순서로 짝을 맞춘다.
 * - 학습·가져오기를 기다리는 동안 서버는 1초마다 get_job을 부른다. 이 반복은 한 단계로 합쳐 진행만 갱신한다.
 */

export type StepStatus = 'running' | 'done' | 'failed';
export type Screen =
  | 'data'
  | 'train'
  | 'result'
  | 'operate/inspect'
  | 'operate/records'
  | 'operate/model'
  | 'result/package'
  | 'settings#pass-targets'
  | 'settings#second-check'
  | 'operate/drift'
  | 'operate/trends'
  | 'settings#project-access'
  | 'settings#project-members';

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
  operationTitle?: string;
  status: StepStatus;
  /** 실패했을 때의 HTTP 상태 (알 수 없으면 null) */
  httpStatus: number | null;
  /** 오류 안내가 도착하기 전에도 서버가 확인하지 못한 결과를 구별한다. */
  failureCode?: string;
  result: Record<string, unknown> | null;
  /** 시작하거나 진행을 확인한 서버 작업의 종류 */
  job: JobKind | null;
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
  invalid?: boolean;
}
/** 도우미가 실행 도중 사진을 요청했다. 사용자가 첨부하면 실행이 이어진다. */
export interface FilesItem {
  kind: 'files';
  id: string;
  requestId: string;
  purpose: UploadPurpose | null;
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
  operationTitle?: string;
  target: NonNullable<ServerEvent['target']>;
  writeValues?: unknown;
  pendingFiles?: ServerEvent['pendingFiles'];
  pendingTranscript?: ServerEvent['pendingTranscript'];
  photoCount: number | null;
  modelCount: number | null;
  recoverable: boolean | null;
  loss?: string;
  decision: 'approved' | 'rejected' | null;
  notExecuted?: 'expired' | 'refused';
}
export interface FinalItem {
  kind: 'final';
  id: string;
  text: string;
  usage: number | null;
  usageSource?: ServerEvent['usageSource'];
  replyKind?: ServerEvent['replyKind'];
  invalid?: boolean;
  /** 도구 호출을 지원하지 않는 사내 설치 모델이 도구 없이 만든 답 */
  toolless?: boolean;
}
export type ErrorReason =
  'session' | 'rejected' | 'stale' | 'forbidden' | 'conflict' | 'invalid' | 'provider' | 'other';
export interface ErrorItem {
  kind: 'error';
  id: string;
  text: string;
  status: number | null;
  reason: ErrorReason;
  tool?: string;
  /** 사내 설치 모델 연결의 실패 코드 (assistant_local_…) */
  code?: string;
  /** 도우미가 하지 않고 사람이 직접 처리할 화면 (assistant_own_page) */
  place?: unknown;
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

export const toolTitle = (tool: string, operationTitle?: string): string =>
  Object.hasOwn(M.tool, tool) ? M.tool[tool]! : operationTitle?.trim() || M.unknownTool;

export function settingScreen(tool?: string): Screen | null {
  switch (tool) {
    case 'field_settings':
      return 'settings#pass-targets';
    case 'review_settings':
      return 'settings#second-check';
    case 'drift_thresholds':
      return 'operate/drift';
    default:
      return null;
  }
}

/** 완료한 단계의 근거와 변경 결과를 대조할 수 있는 화면. */
function linkFor(
  tool: string,
  result: Record<string, unknown> | null,
  job: StepItem['job'],
  approved?: ApprovalItem['target'],
): Screen | null {
  const settings = settingScreen(tool);
  if (settings) return settings;
  switch (tool) {
    case 'set_access':
      return 'settings#project-access';
    case 'assign_role':
      return 'settings#project-members';
    case 'patch_project':
      return approved &&
        ['missRateTarget', 'targetReviewShare', 'fieldSettings'].some((key) =>
          Object.hasOwn(approved, key),
        )
        ? 'settings#pass-targets'
        : 'data';
    case 'create_project':
    case 'patch_photo':
    case 'bulk_move':
    case 'delete_photo':
    case 'delete_photos':
    case 'reindex_photos':
    case 'create_label':
    case 'rename_label':
    case 'delete_label':
    case 'put_annotation':
    case 'list_photos':
      return 'data';
    case 'import_photos':
    case 'start_prelabel':
    case 'import_staged_labels':
      return 'data';
    case 'import_labels_folder':
      return result?.applied === true ? 'data' : null;
    case 'put_mask':
    case 'get_mask':
      return 'data';
    case 'search_models':
      return 'train';
    case 'start_training':
      return result?.state === 'done' ? 'result' : 'train';
    case 'cancel_job':
    case 'get_job': {
      if (job === 'import' || job === 'prelabel') return 'data';
      if (job === 'search') return 'train';
      if (job === 'comparison' || job === 'reevaluation') return 'result';
      if (job !== 'training') return null;
      return result?.state === 'done' ? 'result' : 'train';
    }
    case 'anomaly_auto_ok':
    case 'anomaly_heatmap':
    case 'model_results':
    case 'mask_overlay':
    case 'predict':
      return 'result';
    case 'inspect_folder':
    case 'inspect_uploaded':
    case 'list_inspections':
    case 'inspection_status':
    case 'inspection_results':
    case 'inspection_image':
    case 'start_watch':
    case 'watch_control':
    case 'archive_inspection':
    case 'delete_inspection':
    case 'cancel_inspection':
    case 'review_region':
    case 'review_inspection':
    case 'copy_inspection':
    case 'inspection_csv':
    case 'undo_inspection':
      return 'operate/inspect';
    case 'operation_trends':
      return 'operate/trends';
    case 'decisions':
    case 'search_decisions':
    case 'confirm_line':
      return 'operate/records';
    case 'download_model_package':
      return 'result/package';
    case 'project_models':
    case 'compare_models':
    case 'activate_model':
    case 'designations':
    case 'describe_model':
      return 'operate/model';
    case 'training_preflight':
    case 'candidate_training_estimate':
      return 'train';
    case 'mask_labelme':
      return 'data';
    default:
      return null;
  }
}

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);

export function progressTool(ev: ServerEvent) {
  return toolOf(ev.operationId) === 'inspection_status' ? 'inspection_status' : 'get_job';
}

function inspectionProgress(result: Record<string, unknown>): Progress {
  const { value } = inspectionSnapshot(result);
  return {
    state: str(result.state),
    stage: null,
    epoch: null,
    epochs: null,
    jobId: str(result.id),
    value,
  };
}

export function progressOf(result: Record<string, unknown>): Progress {
  let epoch = num(result.epoch);
  let epochs = num(result.epochs);
  if (
    epoch === null ||
    epochs === null ||
    !Number.isSafeInteger(epoch) ||
    !Number.isSafeInteger(epochs) ||
    epoch < 0 ||
    epochs <= 0 ||
    epoch > epochs
  ) {
    epoch = null;
    epochs = null;
  }
  const state = str(result.state);
  let value: number | null = null;
  if (state === 'done') value = 1;
  else if ((state === 'queued' || state === 'running') && epoch !== null && epochs !== null)
    value = epoch / epochs;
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

/** 질문이 이름표를 묻지 않으면 종류 목록을 접어 둔다. */
export function asksForLabel(text: string) {
  return /이름표|라벨|불량\s*종류|label_[0-9a-f]{12}/.test(text);
}

/** 일반 답변은 그대로 보내고 직접 입력한 이름표만 별칭으로 바꾼다. */
export function answerFor(choices: Record<string, string>, text: string) {
  const answer = text.trim();
  return Object.hasOwn(choices, answer) ? choices[answer]! : answer;
}

/** 사용자에게 보일 이름표: 알면 실제 이름, 모르면 순서대로 '이름표 1'. 별칭이 아니면 그대로. */
export function labelName(t: Pick<Timeline, 'aliases' | 'aliasOrder'>, value: string): string {
  const real = Object.hasOwn(t.aliases, value) ? t.aliases[value] : undefined;
  if (real !== undefined) return real;
  const i = t.aliasOrder.indexOf(value);
  return i >= 0 ? M.labelAlias(i + 1) : value;
}

/**
 * 본문 속의 별칭(label_…), 사진 ID(p_…), 모델 ID(job_…)를 화면에 보일 이름으로 바꾼다.
 * 모델은 서버가 준 표시 이름, 모르면 이름을 확인할 수 없다고 말한다 (내부 식별자를 그대로 보이지 않는다).
 */
export function withLabels(
  t: Pick<Timeline, 'aliases' | 'aliasOrder'> & Partial<Pick<Timeline, 'names'>>,
  text: string,
): string {
  return (
    text
      .replace(/label_[0-9a-f]{12}/g, (m) => labelName(t, m))
      .replace(/\bp_[0-9a-f]{32}\b/g, (m) => t.names?.[m] ?? L.unnamed.photo)
      .replace(/\bs_[0-9a-f]{32}\b/g, (m) => t.names?.[m] ?? L.unnamed.snapshot)
      .replace(/\bjob_(?:[a-z]+_)*[0-9a-f]{8,}\b/g, (m) => t.names?.[m] ?? L.unnamed.model)
      // 라인 키의 번호는 장비의 기록과 대조하는 값이라 화면처럼 그대로 보인다.
      .replace(/(키 번호[\s·:]*)?\b[0-9a-f]{32}\b/g, (m, key) =>
        key ? m : (t.names?.[m] ?? L.unnamed.thing),
      )
  );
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

/** 이전 버전에서 저장한 잘못된 질문·응답도 나머지 기록을 가리지 않도록 한다. */
function providerText(event: ServerEvent) {
  const text = typeof event.text === 'string' ? event.text : '';
  return event.reason === 'assistant_reply_format' || !readableText(text)
    ? { text, invalid: true }
    : { text };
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
      lastJob = startJobKind(item.tool) ?? lastJob;
    }
  }

  for (const ev of events) {
    const pending = openApproval(t);
    if (
      pending &&
      (pending.pendingFiles !== undefined || pending.pendingTranscript !== undefined)
    ) {
      const item = { ...pending };
      delete item.pendingFiles;
      delete item.pendingTranscript;
      replace(t.items.length - 1, item);
    }
    const amount =
      typeof ev.usage === 'number' &&
      Number.isSafeInteger(ev.usage) &&
      ev.usage >= 0 &&
      ev.usageSource !== 'missing' &&
      (ev.usage > 0 || ev.usageSource === 'reported')
        ? ev.usage
        : null;
    if (amount !== null) t.usage = amount;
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
        lastJob = startJobKind(tool) ?? lastJob;
        t.items.push({
          kind: 'step',
          id,
          tool,
          ...(ev.operationTitle ? { operationTitle: ev.operationTitle } : {}),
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
        const tool = progressTool(ev);
        const inspection = tool === 'inspection_status';
        if (inspection && result.mode === 'sorting') {
          registerNames(t, ev.displayNames);
          registerAliases(t, result.counts);
        }
        const index = lastIndex(
          (i) => key !== null && i.kind === 'step' && i.tool === tool && i.progress?.jobId === key,
        );
        const previous = index >= 0 ? (t.items[index] as StepItem) : null;
        const job = inspection ? null : jobKind(result, previous ? previous.job : lastJob);
        const progress = inspection ? inspectionProgress(result) : progressOf(result);
        progress.jobId = key;
        // 조회가 성공했으므로 진행 중인 검사도 실제 처리 수와 해당 검사 링크를 보여 준다.
        const finished = inspection || (progress.state !== null && !isLive(progress.state));
        if (previous) {
          replace(index, {
            ...previous,
            status: 'done',
            result,
            progress,
            job,
            link: linkFor(tool, result, job),
          });
        } else
          t.items.push({
            kind: 'step',
            id,
            tool,
            status: finished ? 'done' : 'running',
            httpStatus: null,
            result,
            job,
            progress,
            link: linkFor(tool, result, job),
          });
        break;
      }
      case 'files':
        t.items.push({
          kind: 'files',
          id,
          requestId: ev.requestId ?? '',
          purpose: requestedPurpose(ev),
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
          // 승인 직후 서버가 대상을 한 번 더 읽는다. 그 단계를 제외한 직전 카드만 사용한다.
          const check = t.items[index - 1];
          const previous =
            check?.kind === 'step' && check.tool === 'get_project' && check.status === 'done'
              ? t.items[index - 2]
              : check;
          const approved =
            previous?.kind === 'approval' &&
            previous.tool === tool &&
            previous.decision === 'approved'
              ? previous.target
              : undefined;
          const job =
            tool === 'get_job' || tool === 'cancel_job' || startJobKind(tool)
              ? jobKind(ev.result, step.job ?? startJobKind(tool))
              : null;
          replace(index, {
            ...step,
            status: 'done',
            result: ev.result,
            job,
            progress: tool === 'get_job' ? progressOf(ev.result) : null,
            link: linkFor(tool, ev.result, job, approved),
          });
        } else {
          replace(index, {
            ...step,
            status: 'failed',
            httpStatus: ev.status ?? null,
            ...(ev.reason ? { failureCode: ev.reason } : {}),
          });
        }
        break;
      }
      case 'question':
        t.items.push({
          kind: 'question',
          id,
          requestId: ev.requestId ?? '',
          ...providerText(ev),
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
          ...(ev.operationTitle ? { operationTitle: ev.operationTitle } : {}),
          target: ev.target ?? {},
          ...(ev.writeValues === undefined ? {} : { writeValues: ev.writeValues }),
          ...(ev.pendingFiles === undefined ? {} : { pendingFiles: ev.pendingFiles }),
          ...(ev.pendingTranscript === undefined
            ? {}
            : { pendingTranscript: ev.pendingTranscript }),
          photoCount: ev.projectPhotoCount ?? null,
          modelCount: ev.projectModelCount ?? null,
          recoverable: ev.recoverable ?? null,
          ...(ev.loss ? { loss: ev.loss } : {}),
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
            decision:
              ev.approved === true || (ev.approved == null && ev.text === '작업을 승인했습니다.')
                ? 'approved'
                : ev.approved === false || ev.text.includes('거절')
                  ? 'rejected'
                  : null,
          });
        break;
      }
      case 'final':
        t.items.push({
          kind: 'final',
          id,
          ...providerText(ev),
          ...(ev.replyKind ? { replyKind: ev.replyKind } : {}),
          usage: amount,
          usageSource: amount === null ? 'missing' : (ev.usageSource ?? 'legacy'),
          ...(ev.toolless ? { toolless: true } : {}),
        });
        break;
      case 'error': {
        const status = ev.status ?? null;
        // 승인 직후 실행 전에 프로젝트를 다시 읽는다. 그 조회에서 거부된 일도 카드에 알린다.
        // 승인한 작업 자체의 실행 기록이 있으면 그 뒤의 실패로 앞선 결정을 바꾸지 않는다.
        const index = lastIndex((item) => item.kind !== 'step' || item.tool !== 'get_project');
        const previous = t.items[index];
        if (
          previous?.kind === 'approval' &&
          previous.decision !== 'rejected' &&
          (status === 401 || status === 403 || status === 412 || status === 422)
        )
          replace(index, {
            ...previous,
            notExecuted: status === 401 ? 'expired' : 'refused',
          });
        t.items.push({
          kind: 'error',
          id,
          text: ev.text,
          status,
          reason: reasonFor(status, t.items[t.items.length - 1]),
          ...(ev.reason ? { code: ev.reason } : {}),
          ...(ev.tool ? { tool: ev.tool } : {}),
          ...(ev.place ? { place: ev.place } : {}),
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

/** 취소·만료 시에는 마지막 항목이 미응답인 채로 남을 수 있다. */
export function pendingRequest(t: Timeline, state: RunState) {
  if (state === 'approval') return openApproval(t);
  if (state === 'question') return openQuestion(t);
  if (state === 'files') return openFiles(t);
  return undefined;
}

/** 다른 화면을 보고 있더라도 도우미가 이 프로젝트에서 접수한 학습만 중지한다. */
export function runningTrainingJob(t: Timeline, project?: string): string | null {
  const key = /^[A-Za-z0-9_-]{1,100}$/;
  if (project !== undefined && !key.test(project)) return null;
  const start = t.items.findLast((i) => i.kind === 'step' && i.tool === 'start_training');
  if (start?.kind !== 'step' || start.status !== 'done') return null;
  const id = str(start.result?.id);
  if (!id || !key.test(id)) return null;
  const matches = (r: StepItem['result']) =>
    r?.id === id &&
    (r.kind === undefined || r.kind === 'training') &&
    (r.projectId === undefined || r.projectId === project) &&
    (r.state === 'queued' || r.state === 'running') &&
    !r.readProblem;
  if (!matches(start.result)) return null;
  const last = t.items.findLast((i) => i.kind === 'step');
  if (last === start) return id;
  return last?.tool === 'get_job' &&
    last.job === 'training' &&
    last.status !== 'failed' &&
    last.progress?.jobId === id &&
    matches(last.result)
    ? id
    : null;
}

const isLive = (state: string | null): boolean =>
  state === 'queued' || state === 'running' || state === null;
