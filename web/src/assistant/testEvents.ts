import type { ServerEvent } from './types';

/** 시험용 사건 만들기. 서버가 만드는 모양과 같다 (backend/assistant/runtime.py). */
export const A = { good: 'label_3f9a1c20be71', bad: 'label_8d02e5a4c6f1' };
export const op = (tool: string) => `${tool}_api_v2_projects__project_id__x_post`;
export const call = (tool: string, usage = 10): ServerEvent => ({
  type: 'call',
  text: `${tool} 작업을 요청했습니다.`,
  operationId: op(tool),
  fields: [],
  usage,
});
export const ok = (tool: string, result: Record<string, unknown>, usage = 20): ServerEvent => ({
  type: 'result',
  text: `${tool} 작업을 마쳤습니다.`,
  operationId: op(tool),
  result,
  usage,
});
export const failed = (tool: string, status: number | null): ServerEvent => ({
  type: 'result',
  text: `${tool} 작업을 마치지 못했습니다.`,
  operationId: op(tool),
  status,
});
export const plan: ServerEvent = {
  type: 'plan',
  text: '요청을 확인하고 필요한 작업을 순서대로 진행합니다.',
};
