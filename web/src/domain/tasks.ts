import type { Project, TaskKind } from '../api/types';
import { defaultProjectName as projectName, tasks } from '../messages';

export interface TaskInfo {
  title: string;
  desc: string;
  example: string;
}

export const TASK_ORDER: TaskKind[] = [
  'goodbad',
  'kinds',
  'location',
  'segmentation',
  'anomaly',
  'reading',
  'enhancement',
];

export const TASKS: Record<TaskKind, TaskInfo> = tasks;

/** 학습할 판정 방식은 시작할 때 고른 분류 유형과 다를 수 있습니다. */
export function trainingTask(
  project: Pick<Project, 'task' | 'normalLabel' | 'legacyNormalLabels'>,
): TaskKind {
  if (project.task !== 'goodbad' && project.task !== 'kinds') return project.task;
  return project.normalLabel || project.legacyNormalLabels?.length ? 'goodbad' : 'kinds';
}

/** 양품/불량 분류에서 처음 두 이름표를 준비하는 동안에는 처음 고른 유형을 유지한다.
 * 제목에만 사용한다. 실제 판정 방식은 양품 이름표와 운영 모델을 따른다.
 */
export function setupTask(
  project: Pick<
    Project,
    | 'task'
    | 'normalLabel'
    | 'legacyNormalLabels'
    | 'normalLabelCleared'
    | 'normalLabelRequired'
    | 'latestModelId'
    | 'activeModelId'
  >,
  labelCount: number,
): TaskKind {
  if (project.normalLabelRequired) return 'goodbad';
  if (
    project.task === 'goodbad' &&
    project.legacyNormalLabels == null &&
    !project.normalLabelCleared &&
    !project.latestModelId &&
    !project.activeModelId &&
    labelCount < 2
  )
    return project.task;
  return trainingTask(project);
}

/** 저장한 검사는 접수 당시의 방식, 새 검사는 지정된 모델의 방식이 처음 고른 분류 유형보다 우선한다. */
export function inspectionTask(
  project: Pick<Project, 'task' | 'classificationMode' | 'normalLabel' | 'legacyNormalLabels'>,
  mode = project.classificationMode,
): TaskKind {
  if (project.task !== 'goodbad' && project.task !== 'kinds') return project.task;
  if (mode) return mode === 'sorting' ? 'kinds' : 'goodbad';
  return trainingTask(project);
}

/** 이름을 비워 두면 쓰는 기본 이름 (예: "양품/불량 분류 12월 1일") */
export function defaultProjectName(task: TaskKind, date: Date): string {
  return projectName(TASKS[task].title, date.getMonth() + 1, date.getDate());
}

export function trainingInProgress(project: Project) {
  // 자동 학습은 한 후보가 끝나도 후보 선택이 남아 있다.
  const state = project.lastTraining?.state;
  return (
    project.status === 'training' ||
    state === 'queued' ||
    state === 'running' ||
    state === 'stopping'
  );
}

/** 새 학습의 진행 상태와 이전에 완성한 모델의 유무는 별개다. 검사·지정 가능 여부는 서버가 따로 확인한다. */
export function hasTrainedModel(
  project: Pick<Project, 'status' | 'latestModelId' | 'activeModelId'>,
): boolean {
  return Boolean(project.latestModelId || project.activeModelId) || project.status === 'trained';
}

/** 이전 모델의 사용 중지가 새로 지정한 모델의 검사를 막지 않도록 현재 대상만 살핀다. */
export function modelInputBlocked(
  project: Pick<Project, 'activeModelId' | 'latestModelId' | 'blockedModelIds'>,
): boolean {
  const model = project.activeModelId ?? project.latestModelId;
  return !!model && !!project.blockedModelIds?.includes(model);
}

/** 양품을 지정한 분류만 첫날 기준을 맞출 수 있다. 저장한 모델의 판정 방식이 프로젝트 종류보다 우선한다. */
export function supportsCalibration(
  project: Pick<Project, 'task' | 'classificationMode'>,
): boolean {
  if (project.task !== 'goodbad' && project.task !== 'kinds') return false;
  return project.classificationMode
    ? project.classificationMode === 'inspection'
    : project.task === 'goodbad';
}

/** 양품과 불량을 판정하는 검사. 문자 읽기·복원과 종류만 나누는 분류에는 합격 후보와 놓친 불량이 없다. */
export function judgesQuality(project: Pick<Project, 'task' | 'classificationMode'>): boolean {
  if (project.task === 'goodbad' || project.task === 'kinds') return supportsCalibration(project);
  return ['anomaly', 'location', 'segmentation'].includes(project.task);
}

export const isDetection = (task: TaskKind): boolean => task === 'location';
