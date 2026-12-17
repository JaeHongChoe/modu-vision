import { ApiError } from './types';
import { SessionError } from './session';
import { friendlyMessage } from './errors';

export const spaceWarning = () => friendlyMessage('disk_nearly_full', '');

/** 화면이 문자열을 해석하지 않고 작업 실패와 공간 부족을 구분한다. */
export type ActionProblem = string | { storage: string };

export function actionProblem(error: unknown, fallback: string): ActionProblem {
  const storage = storageWarning(error);
  return storage ? { storage } : fallback;
}

export function storageWarning(error: unknown) {
  if (error instanceof SessionError && (error.status === 507 || error.code === 'disk_nearly_full'))
    return spaceWarning();
  return error instanceof ApiError && error.code === 'disk_nearly_full'
    ? error.message || spaceWarning()
    : null;
}
