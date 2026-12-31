import { ApiError } from '../../api';
import { inspection } from '../../messages';

const code = (error: unknown) => (error instanceof ApiError ? error.code : null);

/** 없는 검사: 다시 시도해도 열리지 않는다. */
export const missingRun = (error: unknown): boolean =>
  ['not_found', 'http-404'].includes(code(error) ?? '');

/**
 * 이미 읽은 화면을 그대로 둘 수 있는 오류인지. 연결이 끊겼거나 서버가 답하지 못한 때다.
 * 검사가 없어졌거나 볼 권한이 없으면 읽어 둔 내용도 보이지 않는다.
 */
export const keepsPage = (error: unknown): boolean =>
  !missingRun(error) &&
  !['forbidden', 'unauthorized', 'http-401', 'http-403'].includes(code(error) ?? '');

/** 서버가 준 문장을 역할과 관계없이 그대로 보인다. 문장이 없을 때만 일반 안내를 쓴다. */
export const runErrorMessage = (error: unknown): string =>
  missingRun(error)
    ? inspection.runNotFound
    : error instanceof ApiError && error.message
      ? error.message
      : inspection.runLoadFailed;
