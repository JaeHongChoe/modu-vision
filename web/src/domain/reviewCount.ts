import { num } from './num';

/**
 * 평가 사진 가운데 사람이 확인할 장수를 말하는 하나뿐인 자리 (V21, V26, V27, V32).
 *
 * 이름은 셋이고 뜻이 다르다. `재검`은 모델이 확신하지 못한 사진, `보류한 합격 후보`는 모델이 합격으로 보았지만 자동 합격을
 * 열지 않아 사람에게 가는 사진, `사람이 확인할 사진`은 둘을 합한 전체다. 서버가 준 것만 그 이름으로 말하고, 없는 것을 전체에서
 * 빼거나 더해 만들지 않는다. 모르는 수는 0이 아니라 미측정이고, 분모를 모르면 비율도 없다.
 *
 * 모델 목록, 상세, 평가 이력, 비교표, 후보 학습, 도우미의 요약이 모두 여기의 문장을 쓴다. reviewCount.test.ts가 이 밖에서
 * 같은 문장을 만드는 파일을 찾아 실패한다.
 */
export const reviewWords = {
  all: '사람이 확인할 사진',
  own: '재검',
  held: '보류한 합격 후보',
  unmeasured: '미측정',
} as const;

type Count = number | null | undefined;
export interface ReviewCounts {
  /** 사람이 확인할 사진 전체 */
  review?: Count;
  /** 모델이 확신하지 못한 사진 */
  modelReview?: Count;
  /** 보류를 넣지 않은 재검. 서버는 review와 다를 때만 준다 */
  recordedReview?: Count;
  /** 보류한 합격 후보 */
  heldPasses?: Count;
}

/** 모델 자신의 재검. 서버(review_counts.own_review)와 같은 순서로 찾는다. 모르면 null이고 전체로 대신하지 않는다 (V40). */
export const ownReviews = (c: ReviewCounts): number | null =>
  c.modelReview ?? c.recordedReview ?? null;

const parts = (c: ReviewCounts): string | null => {
  const own = ownReviews(c);
  const held = c.heldPasses ?? null;
  if (own !== null && held !== null)
    return c.review == null || own + held === c.review
      ? `${reviewWords.own} ${num(own)} + ${reviewWords.held} ${num(held)}`
      : null;
  if (own !== null) return `${reviewWords.own} ${num(own)}`;
  return held === null ? null : `${reviewWords.held} ${num(held)}`;
};

/** 한 구절: `사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5)` */
export function reviewText(c: ReviewCounts): string {
  const own = ownReviews(c);
  const all = c.review ?? null;
  const split = parts(c);
  if (all === null) return split ? `${split}장` : `${reviewWords.all} ${reviewWords.unmeasured}`;
  if (own === all && c.heldPasses === 0) return `${reviewWords.own} ${num(all)}장`;
  return `${reviewWords.all} ${num(all)}장${split ? `(${split})` : ''}`;
}

/** 분모를 알 때만 비율이 있다. 반올림으로 0%나 100%가 되지 않게 한다. */
export function reviewShare(review: Count, total: Count): number | string | null {
  if (review == null || total == null || total <= 0) return null;
  if (review <= 0) return 0;
  if (review >= total) return 100;
  const rounded = Math.round((review / total) * 100);
  return rounded === 0 ? '1% 미만' : rounded === 100 ? '99% 초과' : rounded;
}

/** 표의 전체 장수 아래에 두는 말: 두 부분을 다 알면 부분, 아니면 비율, 분모를 모르면 아무 말도 없다. */
export function reviewNote(c: ReviewCounts, total: Count): string | null {
  if (ownReviews(c) !== null && c.heldPasses != null) return parts(c);
  const share = reviewShare(c.review, total);
  return share === null ? null : `전체의 ${share}${typeof share === 'number' ? '%' : ''}`;
}

/** 절반 이상을 사람이 확인하는가. 분모를 모르면 그렇다고 하지 않는다. */
export const reviewsMost = (c: ReviewCounts, total: Count): total is number =>
  total != null && total > 0 && (c.review ?? 0) > 0 && c.review! * 2 >= total;
