import { readableText } from '../domain/readableText';
import type { AssistantSettings, ConnectionTestResult, SettingsInput } from './types';

export const LIMITS = {
  steps: [1, 100],
  tokens: [1, 500000],
  seconds: [1, 14400],
} as const;

export function validLimits(form: Pick<SettingsInput, keyof typeof LIMITS>) {
  return (['steps', 'tokens', 'seconds'] as const).every((k) => {
    const [min, max] = LIMITS[k];
    const v = form[k];
    return Number.isInteger(v) && v >= min && v <= max;
  });
}

const name = (value: unknown): value is string =>
  typeof value === 'string' && !!value.trim() && readableText(value);
const names = (values: unknown): values is string[] =>
  Array.isArray(values) && values.every(name) && new Set(values).size === values.length;

export function companyKeyStatus(data: AssistantSettings) {
  return data.stored_key_status === 'missing'
    ? data.environment_key_status
    : data.stored_key_status;
}

/** 키와 전송 범위를 확인할 수 없으면 편집을 중지한다. 누락을 ‘없음’으로 읽지 않는다. */
export function knownSettings(data: AssistantSettings): boolean {
  if (
    !data ||
    !validLimits(data) ||
    typeof data.allow_filenames !== 'boolean' ||
    typeof data.configured !== 'boolean' ||
    !names(data.models) ||
    !data.models.includes(data.model) ||
    !Array.isArray(data.local_networks) ||
    !data.local_networks.every(name) ||
    (data.local_ca !== null && !name(data.local_ca)) ||
    (data.local_model !== null && !name(data.local_model)) ||
    (data.local_url !== null && !name(data.local_url)) ||
    (data.local_tools !== null && typeof data.local_tools !== 'boolean') ||
    ![data.stored_key_status, data.environment_key_status, data.local_key_status].every(
      (v) => v === 'present' || v === 'missing' || v === 'invalid',
    ) ||
    data.local_key_set !== (data.local_key_status !== 'missing')
  )
    return false;
  if (data.provider === 'openai') return data.configured === (companyKeyStatus(data) === 'present');
  return (
    data.provider === 'local' &&
    (!data.configured ||
      !!(data.local_url && data.local_model && data.local_key_status !== 'invalid'))
  );
}

export function matchesProbe(result: ConnectionTestResult, expected?: SettingsInput) {
  if (
    !result ||
    !name(result.answer) ||
    !name(result.model) ||
    /[\p{Cc}\p{Cs}]/u.test(result.answer.replace(/[\t\r\n]/gu, ''))
  )
    return false;
  if (
    expected &&
    (result.provider !== expected.provider ||
      result.model !== (expected.provider === 'local' ? expected.local_model : expected.model))
  )
    return false;
  if (result.tokensEstimated !== undefined && typeof result.tokensEstimated !== 'boolean')
    return false;
  if (
    result.modelsTotal != null &&
    (result.provider !== 'local' ||
      !Number.isSafeInteger(result.modelsTotal) ||
      result.models?.length !== 50 ||
      result.modelsTotal <= result.models.length)
  )
    return false;
  if (result.provider === 'openai') return result.toolCalling == null && result.models == null;
  return (
    result.provider === 'local' &&
    typeof result.toolCalling === 'boolean' &&
    (result.models === null || (names(result.models) && result.models.length <= 50))
  );
}
