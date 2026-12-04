import { errors as M } from '../messages';
import { siteErrors } from '../messages.site';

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
  if (code === 'forbidden' && serverMessage === '이 작업에 필요한 권한이 없습니다.')
    return serverMessage;
  const known = M.byCode[code] ?? siteErrors[code];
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
  const known = code ? M.readiness[code] : undefined;
  return known ?? formal(reason);
}

/** 서버가 code 없이 보내는 안내 문장 중 화면 용어와 다른 것. code가 있으면 code로 고른다. */
export function serverNotice(text: string, code?: string | null): string {
  return (code ? M.warningCodes[code] : undefined) ?? M.notices[text] ?? formal(text);
}
