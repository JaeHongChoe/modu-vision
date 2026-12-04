import { ApiError } from '../api/types';
import type { AssistantApi } from './types';

/** 연결 시험: 서버가 저장된 키·모델로 도구 없는 짧은 요청을 한 번 보낸다 (실행 기록을 만들지 않는다). */
export type TestResult =
  | { kind: 'ok'; model: string; answer: string; tokens: number | null }
  | { kind: 'no-key' }
  | { kind: 'fail' };

export async function testConnection(api: AssistantApi): Promise<TestResult> {
  try {
    const r = await api.testConnection();
    return { kind: 'ok', model: r.model, answer: r.answer.trim(), tokens: r.tokens };
  } catch (e) {
    return e instanceof ApiError && e.code === 'http-503' ? { kind: 'no-key' } : { kind: 'fail' };
  }
}
