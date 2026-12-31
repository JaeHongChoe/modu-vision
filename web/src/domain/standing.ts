/**
 * 한 모델을 지금 어떻게 써도 되는가. 여러 조건이 겹치면 순서는 언제나 같다: 금지, 보류, 사용 범위의 제한, 주의.
 * 개별 모델의 결과, 일반 결과, 조회자의 결과와 모델 목록이 모두 이 함수로 가장 무거운 것을 고른다 (V1, V16).
 * 가벼운 것은 그 옆에 둘 수 있지만 그 자리를 대신하지 않는다.
 */
export const STANDINGS = ['forbidden', 'held', 'limited', 'warned'] as const;
export type Standing = (typeof STANDINGS)[number] | 'clear';

/** 조건마다 그 자리에서 쓸 까닭을 넘긴다. 해당하지 않으면 비운다. */
export type Conditions<T> = Partial<
  Record<(typeof STANDINGS)[number], T | null | undefined | false>
>;

export function standingOf<T>(conditions: Conditions<T>): { standing: Standing; reason: T | null } {
  for (const standing of STANDINGS) {
    const reason = conditions[standing];
    if (reason) return { standing, reason };
  }
  return { standing: 'clear', reason: null };
}
