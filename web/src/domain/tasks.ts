import type { TaskKind } from '../api/types';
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

/** 이름을 비워 두면 쓰는 기본 이름 (예: "양품/불량 분류 12월 1일") */
export function defaultProjectName(task: TaskKind, date: Date): string {
  return projectName(TASKS[task].title, date.getMonth() + 1, date.getDate());
}

export const isDetection = (task: TaskKind): boolean => task === 'location';
