import type { CandidateValidation, ComparedPhoto } from '../api/training';

/**
 * 모델 비교표의 줄 순서와 표시. 학습이 회차를 고르는 규칙(backend/engine/training_rounds.py)과 같다.
 * 놓친 불량, 과검출, 재검이 적은 순서이고, 양품을 모두 불량으로 본 모델은 맨 아래에 둔다.
 */
type Row = CandidateValidation;

/** 첫 기준: 놓친 불량. 종류 분류는 오분류 */
const first = (m: Row) => (m.missed === null ? (m.wrong ?? 0) : m.missed);
const rejects = (m: Row) => m.falseRejects ?? 0;

/**
 * 양품을 모두 불량으로 본 모델과 그 양품 수. 양품 수를 모르거나 판정하지 못한 사진이 있는 모델은 넣지 않는다.
 * `photos`는 모든 모델의 정답이 같을 때만 넘긴다 (서버는 첫 모델의 정답만 보낸다).
 * 분류 모델은 확신도가 낮아 재검으로 보낸 양품도 불량 이름표로 예측했으면 불량으로 본 것이다.
 */
export function rejectsEveryGood(
  models: readonly Row[],
  photos: readonly ComparedPhoto[] | null | undefined,
  total: number,
): Map<string, number> {
  const complete =
    photos && photos.length === total && photos.every((p) => p.defective !== null) ? photos : [];
  const goodPhotos = complete.filter((p) => !p.defective);
  const goodNames = new Set(goodPhotos.flatMap((p) => p.truth));
  const defectNames = new Set(
    complete.filter((p) => p.defective).flatMap((p) => p.truth.filter((t) => !goodNames.has(t))),
  );
  const found = new Map<string, number>();
  for (const m of models) {
    if (m.failed) continue;
    const goods =
      m.defects != null ? (m.total ?? total) - m.defects : complete.length ? goodPhotos.length : 0;
    if (goods <= 0) continue;
    const calls = new Map((m.photos ?? []).map((c) => [c.photoId, c]));
    const predicted =
      m.wrong !== null &&
      goodPhotos.length === goods &&
      goodPhotos.every((p) => {
        const call = calls.get(p.id);
        return (
          call?.modelVerdict === 'NG' || (!!call?.prediction && defectNames.has(call.prediction))
        );
      });
    if (m.falseRejects === goods || predicted) found.set(m.modelId, goods);
  }
  return found;
}

export function orderComparison<T extends Row>(
  models: readonly T[],
  everyGood: ReadonlyMap<string, number>,
): T[] {
  const last = (m: Row) => Number(everyGood.has(m.modelId));
  return [...models].sort(
    (a, b) =>
      last(a) - last(b) || first(a) - first(b) || rejects(a) - rejects(b) || a.review - b.review,
  );
}

export interface FewestMark {
  /** 첫 기준이 혼자 가장 적은가, 다른 모델과 같은가 */
  first: 'alone' | 'tied';
  /** 동률 중 첫 줄을 가른 수: 동률인 다른 모든 모델보다 적을 때만 */
  tieBreak?: 'rejects' | 'review';
}

/**
 * 정렬한 비교 행에서 첫 기준이 가장 적은 모델의 표시. 표에 보이는 모든 모델의 수와 견주므로 표시는 글자 그대로 맞다.
 * 양품을 모두 불량으로 본 모델은 표시를 받지 않는다. 그 모델의 놓친 불량이 더 적으면 아무도 받지 않는다.
 */
export function fewestMarks<T extends Row>(
  sorted: readonly T[],
  everyGood: ReadonlyMap<string, number>,
): Map<string, FewestMark> {
  const marks = new Map<string, FewestMark>();
  const top = sorted[0];
  if (!top || everyGood.has(top.modelId)) return marks;
  const least = Math.min(...sorted.map(first));
  const tied = sorted.filter((m) => first(m) === least);
  if (tied.length === 1 && tied[0] === top) {
    marks.set(top.modelId, { first: 'alone' });
    return marks;
  }
  for (const m of tied) if (!everyGood.has(m.modelId)) marks.set(m.modelId, { first: 'tied' });
  const others = tied.filter((m) => m !== top);
  if (marks.has(top.modelId)) {
    if (others.every((m) => rejects(top) < rejects(m)))
      marks.set(top.modelId, { first: 'tied', tieBreak: 'rejects' });
    else if (others.every((m) => top.review < m.review))
      marks.set(top.modelId, { first: 'tied', tieBreak: 'review' });
  }
  return marks;
}
