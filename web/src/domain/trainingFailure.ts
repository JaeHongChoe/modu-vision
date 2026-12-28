import type { TrainingFailure } from '../api';
import { rounds } from '../messages.rounds';
import { trainingState as S } from '../messages.trainingState';

const HANGUL = /[가-힣]/;
/** 작업자 내부의 흔적: 예외 이름, 호출 기록, 파일 이름, 종료 코드 */
const INTERNAL =
  /\b[A-Z]\w*(?:Error|Exception)\b|Traceback|\b[\w.-]+\.(?:log|json|py|pt|pth|onnx|ya?ml|txt)\b|종료 코드|exit code|\bexit -?\d+/i;
/** 제품 문장의 끝 (합니다체·하십시오체) */
const FORMAL = /(?:니다|십시오)[.)]?$/;

/**
 * 서버가 고객에게 보이려고 한국어로 쓴 까닭 문장인가 (설정 거절, 서버 재시작 등).
 * 작업자의 원문(예외 이름, 내부 파일 이름, "확인하세요" 같은 다른 어미)은 까닭으로 보이지 않고 관리자용 접힘에만 남긴다.
 */
export function serverSentence(detail: string | null | undefined): string | null {
  const text = detail?.trim();
  if (!text || !HANGUL.test(text) || INTERNAL.test(text) || !FORMAL.test(text)) return null;
  return text;
}

/** 실패 까닭 한 줄: 분류하지 못한 실패는 서버가 쓴 문장이 있으면 그 문장, 아니면 까닭별 문장 */
export function failureReason(failure: TrainingFailure | null | undefined, admin = false): string {
  if (admin && failure?.code === 'training_package_missing') {
    const module = failure.detail?.match(/누락된 모듈: ([\w.]+)/)?.[1];
    if (module) return `${S.causes.training_package_missing.reason} (${module})`;
  }
  const own = failure?.code === 'unknown' ? serverSentence(failure.detail) : null;
  return own ?? S.causes[failure?.code ?? 'unknown'].reason;
}

/**
 * 배운 것이 없는 학습에서 서버가 고른 할 일. 원인 뒤에 이어 오며, 다른 실패에는 없다.
 * 파일 설치는 관리자가 하는 일이므로 관리자에게는 요청하라고 하지 않고 설치하라고 한다 (S484).
 */
export function learnedNothingNext(
  failure: TrainingFailure | null | undefined,
  admin: boolean,
): string | null {
  if (failure?.code !== 'nothing_learned') return null;
  const { reason, next, fromNothing } = rounds.failure;
  const detail = failure.detail?.trim() ?? '';
  const told = (detail.startsWith(reason) && detail.slice(reason.length).trim()) || next;
  return admin ? told.replace(fromNothing.member, fromNothing.admin) : told;
}

/** 원인 한 줄에 할 일까지 말해야 하는 자리: 할 일을 따로 두지 않는 상자 */
export function failureSentence(
  failure: TrainingFailure | null | undefined,
  admin: boolean,
): string {
  return [failureReason(failure, admin), learnedNothingNext(failure, admin)]
    .filter(Boolean)
    .join(' ');
}
