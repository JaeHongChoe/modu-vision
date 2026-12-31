import { own } from '../domain/own';
import { errors as M } from '../messages';
import { copyResult } from '../messages.inspect';
import { siteErrors } from '../messages.site';
import { ApiError } from './types';

/** 오류 안내에서 같은 프로젝트 안의 기록을 열 때 필요한 번호만 전달한다. */
export function errorReferences(code: string, details?: Record<string, unknown>): string[] {
  if (code === 'model_inspection_reference') {
    const ids = details?.inspectionIds;
    if (!Array.isArray(ids)) return [];
    return [
      ...new Set(
        ids.filter((id): id is string => typeof id === 'string' && /^[a-z0-9]{32}$/.test(id)),
      ),
    ];
  }
  if (code === 'label_confirmation_required') {
    const ids = details?.photoIds;
    return Array.isArray(ids) ? ids.filter((id): id is string => typeof id === 'string') : [];
  }
  if (Array.isArray(details?.notCopied)) {
    return details.notCopied.flatMap((photo: { name?: unknown; message?: unknown } | null) =>
      typeof photo?.name === 'string' && typeof photo.message === 'string'
        ? [copyResult.notCopiedOne(photo.name, photo.message)]
        : [],
    );
  }
  const stale = details?.staleDecisionId;
  return typeof stale === 'string' ? [stale] : [];
}

/** 507은 진행 여부를 알 수 없다는 뜻이다. 특정 작업의 실패로 바꾸지 않는다. */
export function storageWarning(error: unknown): string | null {
  return error instanceof ApiError && error.code === 'disk_nearly_full' ? error.message : null;
}

export function recordWarning(error: unknown): string | null {
  return error instanceof ApiError && error.code === 'record_file_in_use'
    ? error.message
    : storageWarning(error);
}

export function isRevisionConflict(
  error: unknown,
): error is ApiError & { code: 'revision_conflict' | 'revision_required' } {
  return (
    error instanceof ApiError &&
    (error.code === 'revision_conflict' || error.code === 'revision_required')
  );
}

/**
 * 서버 오류를 사용자에게 보일 문장으로. 서버의 {code, message} 중 알려진 code는 화면의 문장으로 바꾸고,
 * 모르는 code는 서버 문장을 쓰되 어조만 합니다체로 맞춘다 ("확인하세요." → "확인하십시오.").
 * 서버 문장은 바꾸지 않고 details로 남긴다 (관리자가 원인을 볼 때 쓴다).
 */
export function friendlyMessage(
  code: string,
  serverMessage: string,
  details?: Record<string, unknown>,
): string {
  if (code === 'forbidden') return formal(serverMessage);
  const known = own(M.byCode, code) ?? own(siteErrors, code);
  if (typeof known === 'string') return known;
  if (typeof known === 'function') return known(serverMessage, details);
  return formal(serverMessage);
}

/** "하세요" 꼴의 권유를 "하십시오"로. 문장 끝에서만 바꾼다. */
export function formal(text: string): string {
  return text.replace(/세요(?=[.!?]|\s*$)/g, '십시오').replace(/주세요/g, '주십시오');
}

/** 서버가 준비 상태의 이유로 보내는 문장을 code로 바꿔 보인다 (모르는 code는 어조만 맞춘다). */
export function readinessReason(
  code: string | null | undefined,
  reason: string | null,
): string | null {
  if (reason === null) return null;
  const known = code ? own(M.readiness, code) : undefined;
  return known ?? formal(reason);
}

/** 서버가 code 없이 보내는 안내 문장 중 화면 용어와 다른 것. code가 있으면 code로 고른다. */
export function serverNotice(text: string, code?: string | null): string {
  return (code ? own(M.warningCodes, code) : undefined) ?? own(M.notices, text) ?? formal(text);
}
