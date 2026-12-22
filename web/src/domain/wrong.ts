import type { WrongPhoto } from '../api/types';

/** 오판정의 종류. missed: 불량을 양품으로 판정 (라인에서 가장 비용이 큰 오류), falseAlarm: 양품을 불량으로 판정 */
export type WrongKind = 'missed' | 'falseAlarm' | 'other';

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

export function wrongKind(w: WrongPhoto, normalLabel: string | null): WrongKind {
  if (w.kind) return w.kind;
  if (!normalLabel) return 'other';
  const truthOk = same(w.truth.label, normalLabel);
  const aiOk = same(w.ai.label, normalLabel);
  if (!truthOk && aiOk) return 'missed';
  if (truthOk && !aiOk) return 'falseAlarm';
  // 답한 이름표가 지금은 없어 양품이었는지 알 수 없으면 가장 위험한 쪽에 둔다
  if (w.predictionGone) return 'missed';
  return 'other';
}

export interface WrongGroup {
  kind: WrongKind;
  items: WrongPhoto[];
}

/**
 * 오판정을 비용 순서로 묶는다: 놓친 불량 → 과검출 → 그 밖(종류 혼동). 묶음 안에서는 확신도가 높은 것부터
 * (모델이 자신 있게 틀린 사진이 이름표 오류이거나 가장 위험한 경우가 많다). 빈 묶음은 뺀다.
 */
export function groupWrong(wrong: readonly WrongPhoto[], normalLabel: string | null): WrongGroup[] {
  const order: WrongKind[] = ['missed', 'falseAlarm', 'other'];
  return order
    .map((kind) => ({
      kind,
      items: wrong
        .filter((w) => wrongKind(w, normalLabel) === kind)
        .sort((a, b) => b.confidence - a.confidence),
    }))
    .filter((g) => g.items.length > 0);
}
