import { inspection } from '../messages';

/** 판정 문장이 이미 말하는 이유: 자동 합격 보류와 확신도 미달 */
const SAID = new Set([
  'pass_candidate_held',
  'automatic_pass_suspended',
  'unverified_empty_detection',
  'low_confidence',
]);

/** 단일 사진을 재검으로 보낸 이유 중 판정 문장에 없는 것. 검사 결과와 같은 말을 쓴다. */
export function heldReason(reason: string | null | undefined): string {
  if (!reason || SAID.has(reason)) return '';
  return (inspection.reasons as Record<string, string>)[reason] ?? '';
}
