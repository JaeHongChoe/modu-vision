import type { QueryClient, QueryKey } from '@tanstack/react-query';
import { storeWrite } from '../api/cacheWrite';
import type { KeySummary } from '../api/line';
import { revokedKey } from './deliveryApproval';
import { trendPeriod } from './trendSummary';
import { assistantFile } from './downloads';
import type { TaskKind } from '../api/types';
import { comparisonIds } from '../domain/modelNames';
import { assistant as M } from '../messages';
import { taskRequests as R } from '../messages.assistantLocal';
import { toolOf, progressTool, type Screen, type StepItem } from './timeline';
import type { ServerEvent } from './types';

/**
 * 도우미가 한 일을 화면이 따라가게 하는 규칙 (순수 함수).
 * 사진·이름표·학습·결과를 바꾼 작업이 끝나면 그 화면이 읽는 쿼리를 무효화한다.
 * 키 모양은 api/hooks.ts 의 keys 와 같다 (접두어로 지운다).
 */

const WRITES_DATA = new Set([
  'import_photos',
  'import_staged_labels',
  'patch_photo',
  'bulk_move',
  'delete_photo',
  'delete_photos',
  'exclude_photos',
  'restore_photos',
  'purge_excluded',
  'reindex_photos',
  'create_label',
  'rename_label',
  'delete_label',
  'put_annotation',
  'put_mask',
  'review_prelabel',
]);

/** 폴더 검사를 바꾸거나 진행을 알려 주는 작업 (검사 화면이 읽는 쿼리를 다시 읽게 한다) */
const DECISIONS = new Set([
  'review_inspection',
  'undo_inspection',
  'review_region',
  'confirm_line',
]);
const INSPECTION_CHANGES = new Set([
  'start_watch',
  'watch_control',
  'cancel_inspection',
  'archive_inspection',
  'delete_inspection',
  'copy_inspection',
]);
const INSPECTION = new Set([
  ...INSPECTION_CHANGES,
  'inspect_folder',
  'inspect_uploaded',
  'inspection_status',
  'list_inspections',
]);

/** 서버가 보내는 가져오기·학습 작업 상태 중 끝난 것 */
const FINISHED = new Set(['done', 'failed', 'stopped']);

export const isRevisionError = (code?: string) =>
  code === 'revision_conflict' || code === 'revision_required';

/** 회수 결과를 받으면 발급 목록을 다시 읽는 중에도 이전 상태를 표시하지 않는다. */
export function applyKeyReceipts(
  client: QueryClient,
  events: readonly ServerEvent[],
  project: string,
) {
  const revoked = new Set<string>();
  for (const event of events) {
    if (
      event.type !== 'result' ||
      event.status != null ||
      toolOf(event.operationId) !== 'revoke_inference_key'
    )
      continue;
    const id = revokedKey(event.result);
    if (id) revoked.add(id);
  }
  if (revoked.size)
    storeWrite<KeySummary[]>(
      client,
      ['inferenceKeys', project],
      (list) => list?.map((key) => (revoked.has(key.id) ? { ...key, revoked: true } : key)),
      // 회수는 되돌릴 수 없는 사실이어서 언제 물었는지와 관계없다.
      { since: 'now' },
    );
}

export function invalidationsFor(
  events: readonly ServerEvent[],
  project: string | null,
): QueryKey[] {
  const out = new Map<string, QueryKey>();
  const add = (key: QueryKey) => out.set(JSON.stringify(key), key);
  const refreshKeys = (id: string) => {
    add(['inferenceKeys', id]);
    add(['operations-status', id]);
  };
  const refreshPhotos = (id: string) => {
    for (const key of [
      'organize',
      'fieldPending',
      'prelabelPhoto',
      'search',
      'results',
      'models',
      'disk',
      'retention',
    ])
      add([key, id]);
    add(['serverDisk']);
  };
  const refreshSettings = (id: string, tool?: string) => {
    switch (tool) {
      case 'field_settings':
      case 'review_settings':
        add(['fieldSettings', id]);
        add(['access', id, 'second-check']);
        add(['operations-status', id]);
        add(['project', id]);
        break;
      case 'drift_thresholds':
        add(['drift', id]);
        add(['operations-status', id]);
        break;
      case 'set_retention':
        add(['retention', id]);
        break;
    }
  };
  const refreshDecisions = (id: string) => {
    for (const key of [
      'decisions',
      'operations-status',
      'review-queue',
      'field',
      'fieldPending',
      'drift',
      'webhook',
      'inspections',
      'inspection',
      'inspectionRows',
      'project',
    ])
      add([key, id]);
    add(['home']);
  };
  const refreshInspections = (id: string) => {
    refreshDecisions(id);
    for (const key of ['inspectionFolders', 'archive', 'disk', 'models']) add([key, id]);
    add(['serverFolders']);
    add(['serverDisk']);
  };
  const refreshRemoval = (id: string) => {
    refreshInspections(id);
    add(['alertMail', id]);
    add(['alertMailFailures', id]);
    add(['assistant', 'runs']);
  };
  let lastJobSignature = '';
  for (const ev of events) {
    // 제안을 제외해도 사진의 수정 번호는 그대로다. 열려 있는 검수 기록을 별도로 갱신한다.
    const edit =
      ev.type === 'result' ? toolOf(ev.operationId) : ev.type === 'error' ? ev.tool : null;
    if (project && (edit === 'review_prelabel' || edit === 'put_annotation')) {
      add(['prelabelPhoto', project]);
      add(['review-queue', project, 'label-claim']);
    }
    if (ev.type === 'final' || ev.type === 'error') {
      // 실행이 끝나면 이 프로젝트가 읽는 것을 모두 다시 읽는다 (놓친 변화를 메우는 안전망).
      add(['projects']);
      if (project)
        for (const key of [
          'project',
          'dataset',
          'plan',
          'results',
          'samples',
          'inspections',
          'inspection',
          'inspectionRows',
        ])
          add([key, project]);
      add(['job']);
      add(['assistant', 'usage']);
      if (project && ev.type === 'error' && ev.tool && INSPECTION.has(ev.tool))
        refreshInspections(project);
      if (project && ev.type === 'error' && ev.reason?.startsWith('assistant_decision_'))
        refreshDecisions(project);
      if (project && ev.type === 'error' && ev.tool === 'revoke_inference_key')
        refreshKeys(project);
      if (project && ev.type === 'error' && ev.tool === 'delete_project') refreshRemoval(project);
      if (project && ev.type === 'error' && ev.tool === 'reindex_photos') refreshPhotos(project);
      if (project && ev.type === 'error' && ev.reason === 'assistant_settings_changed')
        refreshSettings(project, ev.tool);
      if (project && ev.type === 'error' && ev.reason?.startsWith('webhook_'))
        add(['webhook', project]);
      if (project && ev.type === 'error' && isRevisionError(ev.reason))
        for (const key of ['organize', 'fieldPending', 'prelabelPhoto']) add([key, project]);
      continue;
    }
    if (project && ev.type === 'result' && toolOf(ev.operationId) === 'revoke_inference_key')
      refreshKeys(project);
    if ((ev.type !== 'result' && ev.type !== 'progress') || !ev.result) continue;
    const tool = ev.type === 'progress' ? progressTool(ev) : toolOf(ev.operationId);
    if (project && ev.type === 'result') refreshSettings(project, tool);
    if (tool === 'set_gpu_settings') {
      add(['gpus']);
      add(['serverQueue']);
    } else if (project && (tool === 'set_access' || tool === 'assign_role')) {
      add(['access', project]);
      add(['project', project]);
      add(['projects']);
    } else if (project && tool === 'configure') {
      add(['webhook', project]);
    } else if (project && (tool === 'create_snapshot' || tool === 'delete_snapshot')) {
      add(['organize', project]);
    } else if (tool === 'create_project' || tool === 'delete_project' || tool === 'patch_project') {
      add(['projects']);
      const id = tool === 'create_project' ? (ev.result.id as string | undefined) : project;
      if (id) add(['project', id]);
      if (tool === 'patch_project' && project) add(['results', project]);
      if (tool === 'delete_project' && project) {
        refreshRemoval(project);
        add(['dataset', project]);
        add(['results', project]);
      }
    } else if (
      project &&
      (WRITES_DATA.has(tool) || (tool === 'import_labels_folder' && ev.result.applied === true))
    ) {
      add(['dataset', project]);
      if (['reindex_photos', 'exclude_photos', 'restore_photos', 'purge_excluded'].includes(tool))
        refreshPhotos(project);
      if (tool === 'patch_photo' || tool === 'bulk_move')
        for (const key of ['organize', 'fieldPending', 'prelabelPhoto', 'results'])
          add([key, project]);
      add(['plan', project]);
      add(['project', project]);
      add(['projects']);
      if (tool === 'put_annotation' || tool === 'put_mask' || tool === 'review_prelabel')
        add(['results', project]);
    } else if (project && (tool === 'start_training' || tool === 'cancel_job')) {
      add(['project', project]);
      add(['projects']);
      add(['plan', project]);
      add(['job']);
    } else if (project && tool === 'get_job') {
      // 1초마다 오는 진행 확인은 상태나 회차가 바뀔 때만 다시 읽게 한다.
      const r = ev.result;
      const signature = `${String(r.state)}|${String(r.stage)}|${String(r.epoch)}`;
      if (signature !== lastJobSignature) {
        lastJobSignature = signature;
        add(['job']);
        add(['project', project]);
      }
      if (typeof r.state === 'string' && FINISHED.has(r.state)) {
        for (const key of [
          'project',
          'dataset',
          'plan',
          'results',
          'samples',
          'inspections',
          'inspection',
          'inspectionRows',
        ])
          add([key, project]);
        add(['projects']);
      }
    } else if (project && tool === 'activate_model') {
      for (const key of ['project', 'models', 'designations', 'operations-status', 'results'])
        add([key, project]);
    } else if (project && (tool === 'describe_model' || tool === 'compare_models')) {
      add(['models', project]);
    } else if (project && (tool === 'model_results' || tool === 'anomaly_auto_ok')) {
      add(['results', project]);
      if (tool === 'model_results') add(['models', project]);
    } else if (project && DECISIONS.has(tool)) {
      refreshDecisions(project);
    } else if (project && INSPECTION_CHANGES.has(tool)) {
      refreshInspections(project);
    } else if (project && INSPECTION.has(tool)) {
      add(['operations-status', project]);
      add(['inspections', project]);
      add(['inspection', project]);
      add(['inspectionRows', project]);
    } else if (project && tool === 'predict') {
      add(['samples', project]);
      add(['results', project]);
    }
  }
  return [...out.values()];
}

/* ---------- 화면 안내 ---------- */

export function screenPath(project: string, screen: Screen, step?: StepItem): string {
  const path = `/p/${project}/${screen}`;
  if (screen === 'operate/model' && step?.tool === 'compare_models' && step.status === 'done') {
    const models = step.result?.models;
    const ids = Array.isArray(models) && comparisonIds(models.map((m) => m?.modelId));
    if (ids) return `${path}?compare=${ids.join(',')}`;
  }
  if (screen === 'operate/inspect' && step?.tool === 'inspection_csv') {
    const run = assistantFile(project, step.tool, step.result?.downloadUrl)?.run;
    return run ? path + '/' + run : path;
  }
  if (screen === 'operate/trends' && step?.tool === 'operation_trends') {
    const days = trendPeriod(step.result);
    return days ? `${path}?days=${days}` : path;
  }
  if (
    screen === 'operate/inspect' &&
    step &&
    (DECISIONS.has(step.tool) ||
      step.tool === 'inspection_results' ||
      (INSPECTION.has(step.tool) && !['delete_inspection', 'list_inspections'].includes(step.tool)))
  ) {
    const id =
      DECISIONS.has(step.tool) ||
      step.tool === 'copy_inspection' ||
      step.tool === 'inspection_results'
        ? step.result?.runId
        : step.result?.id;
    if (typeof id === 'string' && /^[a-f0-9]{32}$/.test(id)) return path + '/' + id;
  }
  return path;
}
export const screenName = (screen: Screen): string => M.open[screen];

export interface FollowInput {
  /** 사용자가 이번 요청에서 '단계마다 안내'를 골랐는가 */
  follow: boolean;
  /** 사용자가 지금 입력 중이거나 방금 조작했는가 */
  busy: boolean;
  /** 이미 그 화면에 있는가 */
  here: boolean;
  /** 이미 이 단계로는 이동했는가 */
  alreadyDone: boolean;
}

/** 사용자가 요청했고, 지금 방해가 되지 않을 때만 이동한다. */
export function shouldNavigate({ follow, busy, here, alreadyDone }: FollowInput): boolean {
  return follow && !busy && !here && !alreadyDone;
}

/** 화면에서 지금 사용자가 편집 중인가를 판단하는 데 쓰는 입력 칸 종류 */
export function isEditable(el: Element | null): boolean {
  if (!el) return false;
  const tag = el.tagName;
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag === 'INPUT') {
    const type = (el as HTMLInputElement).type;
    return !['button', 'checkbox', 'radio', 'submit', 'file', 'range'].includes(type);
  }
  return (el as HTMLElement).isContentEditable === true;
}

/** 지금 보는 화면의 단계 */
export type Where = 'start' | 'data' | 'train' | 'result' | 'operate';

/** 예시 요청은 프로젝트 안에서만 보인다. 첫 화면의 시작 경로는 새 검사 카드 하나로 둔다. */
export function startersFor(
  where: Where,
  task: TaskKind | undefined,
): readonly { text: string; photos: boolean }[] {
  if (!task || where === 'start') return [];
  if (where === 'operate') return task === 'enhancement' ? [] : R.operate;
  if (task === 'reading' || task === 'enhancement') return R[task][where];
  if (where === 'data' && task !== 'goodbad') return [...R[task], R.readiness];
  return M.starterSets[where];
}
