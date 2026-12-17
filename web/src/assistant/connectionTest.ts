import { ApiError } from '../api/types';
import type { AssistantApi, SettingsInput } from './types';
import { matchesProbe } from './settingsState';

/**
 * 연결 시험: 서버가 저장된 설정으로 짧은 요청을 보낸다 (실행 기록을 만들지 않는다).
 * 사내 설치 모델은 도구 호출 지원 여부와 서버가 제공하는 모델 목록도 돌려준다.
 */
export type TestResult =
  | {
      kind: 'ok';
      revision?: string;
      provider: string;
      model: string;
      answer: string;
      tokens: number | null;
      tokensEstimated: boolean;
      toolCalling: boolean | null;
      models: string[] | null;
      modelsTotal: number | null;
    }
  | { kind: 'no-key' }
  | { kind: 'changed' }
  | { kind: 'outdated' }
  | { kind: 'unconfirmed' }
  /** code: 사내 설치 모델 연결의 실패 코드 (assistant_local_…), 그 밖의 실패는 null */
  | { kind: 'fail'; code: string | null };

export function unconfirmedSettings(error: unknown): boolean {
  return (
    !(error instanceof ApiError) ||
    [
      'invalid_assistant_settings',
      'unreachable',
      'http-500',
      'http-502',
      'http-503',
      'http-504',
    ].includes(error.code)
  );
}

export async function testConnection(
  api: AssistantApi,
  revision?: string,
  expected?: SettingsInput,
): Promise<TestResult> {
  try {
    const r = await api.testConnection(revision);
    if (!matchesProbe(r, expected)) return { kind: 'unconfirmed' };
    return {
      kind: 'ok',
      revision: r.revision,
      provider: r.provider,
      model: r.model,
      answer: r.answer.trim(),
      tokens:
        typeof r.tokens === 'number' && Number.isSafeInteger(r.tokens) && r.tokens >= 0
          ? r.tokens
          : null,
      tokensEstimated: r.tokensEstimated === true,
      toolCalling: r.toolCalling ?? null,
      models: r.models ?? null,
      modelsTotal: r.modelsTotal ?? null,
    };
  } catch (e) {
    if (e instanceof ApiError && e.code === 'http-503') return { kind: 'no-key' };
    if (e instanceof ApiError && e.code === 'http-409') return { kind: 'changed' };
    if (e instanceof ApiError && e.code === 'http-412') return { kind: 'outdated' };
    if (!(e instanceof ApiError && e.code === 'http-502') && unconfirmedSettings(e))
      return { kind: 'unconfirmed' };
    return {
      kind: 'fail',
      code:
        e instanceof ApiError &&
        (e.code.startsWith('assistant_local_') ||
          e.code === 'assistant_key_format' ||
          e.code === 'disk_nearly_full')
          ? e.code
          : null,
    };
  }
}
