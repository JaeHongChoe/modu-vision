import type { QueryKey } from '@tanstack/react-query';
import { assistant as M } from '../messages';
import { toolOf, type Screen } from './timeline';
import type { ServerEvent } from './types';

/**
 * 도우미가 한 일을 화면이 따라가게 하는 규칙 (순수 함수).
 * 사진·이름표·학습·결과를 바꾼 작업이 끝나면 그 화면이 읽는 쿼리를 무효화한다.
 * 키 모양은 api/hooks.ts 의 keys 와 같다 (접두어로 지운다).
 */

const WRITES_DATA = new Set([
  'import_photos',
  'patch_photo',
  'delete_photo',
  'delete_photos',
  'create_label',
  'rename_label',
  'delete_label',
  'put_annotation',
  'put_mask',
]);

/** 폴더 검사를 바꾸거나 진행을 알려 주는 작업 (검사 화면이 읽는 쿼리를 다시 읽게 한다) */
const INSPECTION = new Set([
  'inspect_folder',
  'inspect_uploaded',
  'cancel_inspection',
  'review_inspection',
  'undo_inspection',
  'inspection_status',
  'list_inspections',
]);

/** 서버가 보내는 가져오기·학습 작업 상태 중 끝난 것 */
const FINISHED = new Set(['done', 'failed', 'stopped']);

export function invalidationsFor(
  events: readonly ServerEvent[],
  project: string | null,
): QueryKey[] {
  const out = new Map<string, QueryKey>();
  const add = (key: QueryKey) => out.set(JSON.stringify(key), key);
  let lastJobSignature = '';
  for (const ev of events) {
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
      continue;
    }
    if ((ev.type !== 'result' && ev.type !== 'progress') || !ev.result) continue;
    const tool = ev.type === 'progress' ? 'get_job' : toolOf(ev.operationId);
    if (tool === 'create_project' || tool === 'delete_project' || tool === 'patch_project') {
      add(['projects']);
      const id = tool === 'create_project' ? (ev.result.id as string | undefined) : project;
      if (id) add(['project', id]);
      if (tool === 'patch_project' && project) add(['results', project]);
      if (tool === 'delete_project' && project) {
        add(['dataset', project]);
        add(['results', project]);
      }
    } else if (project && WRITES_DATA.has(tool)) {
      add(['dataset', project]);
      add(['plan', project]);
      add(['project', project]);
      add(['projects']);
      if (tool === 'put_annotation' || tool === 'put_mask') add(['results', project]);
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
    } else if (project && tool === 'describe_model') {
      add(['models', project]);
    } else if (project && (tool === 'model_results' || tool === 'anomaly_auto_ok')) {
      add(['results', project]);
    } else if (project && INSPECTION.has(tool)) {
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

export const screenPath = (project: string, screen: Screen): string => `/p/${project}/${screen}`;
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
export type Where = 'start' | 'data' | 'train' | 'result';

/** 예시 요청은 프로젝트 안에서만 보인다. 첫 화면의 시작 경로는 새 검사 카드 하나로 둔다. */
export function startersFor(where: Where) {
  return where === 'start' ? [] : M.starterSets[where];
}
