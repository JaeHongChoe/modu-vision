import type { CandidateValidation, ComparedPhoto } from '../api/training';
import { training as M } from '../messages';
import { ownReviews } from './reviewCount';

/**
 * 모델 비교표의 줄 순서와 표시. 학습이 회차를 고르는 규칙(backend/engine/training_rounds.py)과 같다.
 * 놓친 불량, 과검출, 모델이 확신하지 못한 사진이 적은 순서이고, 양품을 모두 불량으로 본 모델은 맨 아래에 둔다.
 */
type Row = CandidateValidation;

/**
 * 첫 기준: 놓친 불량. 종류 분류(`sorting`)는 오분류. 재지 않은 수는 0이 아니라 모르는 수(무한대)로 두어 맨 뒤에 놓는다.
 * 종류 분류인지는 프로젝트가 정한다: 불량을 가리는 프로젝트에서 놓친 불량을 재지 않은 것은 오분류로 견줄 까닭이 아니다.
 */
const firstOf = (sorting: boolean) =>
  sorting ? (m: Row) => m.wrong ?? Infinity : (m: Row) => m.missed ?? Infinity;
const rejects = (m: Row) => m.falseRejects ?? Infinity;
/** 모델이 확신하지 못한 사진. 전체만 준 모델은 이 수를 재지 않은 것이다: 전체로 대신하지 않는다 (V50). */
const own = (m: Row): number => ownReviews(m) ?? Infinity;
/** 사람이 확인할 사진 전체. 보류한 합격 후보가 들어 있어 많이 합격시키는 모델일수록 크다. */
const work = (m: Row): number => (m.review as number | null) ?? Infinity;
export const by = (a: number, b: number) => (a === b ? 0 : a - b);
/**
 * 마지막 기준: 모델이 확신하지 못한 사진이 적은 모델이 앞이다. 전체로는 순서를 정하지 않는다 (R739). 재지 않은 모델은 잰 모델
 * 뒤에 두고, 그런 모델끼리만 전체로 견준다. 아무 수도 없으면 맨 뒤다 (V3).
 */
export const byUnsure = (a: Row, b: Row): number =>
  by(own(a), own(b)) || (own(a) === Infinity ? by(work(a), work(b)) : 0);
const ownKnown = (rows: readonly Row[]) => rows.every((m) => own(m) !== Infinity);
/** 전체만 견줄 수 있는 모델들인가: 재검을 나눈 모델이 하나도 없고 전체는 모두 있다 */
const workOnly = (rows: readonly Row[]) =>
  rows.every((m) => own(m) === Infinity && work(m) !== Infinity);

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
  sorting = false,
): T[] {
  const first = firstOf(sorting);
  const last = (m: Row) => Number(everyGood.has(m.modelId));
  return [...models].sort(
    (a, b) =>
      last(a) - last(b) || by(first(a), first(b)) || by(rejects(a), rejects(b)) || byUnsure(a, b),
  );
}

export interface FewestMark {
  /** 첫 기준이 혼자 가장 적은가, 다른 모델과 같은가 */
  first: 'alone' | 'tied';
  /**
   * 동률 중 첫 줄을 가른 수: 동률인 다른 모든 모델보다 적을 때만. review는 재검, work는 재검을 나눈 모델이 없을 때의
   * 사람이 확인할 사진 전체다.
   */
  tieBreak?: 'rejects' | 'review' | 'work';
  /** 동률 중 재검을 재지 않은 모델이 있어 가장 적다고 말할 수 없다. 앞에 둔 까닭일 뿐이므로 화면에 적지 않는다 (V50) */
  partial?: true;
}

/**
 * 정렬한 비교 행에서 첫 기준이 가장 적은 모델의 표시. 표에 보이는 모든 모델의 수와 견주므로 표시는 글자 그대로 맞다.
 * 양품을 모두 불량으로 본 모델은 표시를 받지 않는다. 그 모델의 놓친 불량이 더 적으면 아무도 받지 않는다.
 * 첫 기준을 재지 않은 모델이 하나라도 있으면 어느 쪽이 적은지 모르므로 아무도 받지 않는다.
 */
export function fewestMarks<T extends Row>(
  sorted: readonly T[],
  everyGood: ReadonlyMap<string, number>,
  sorting = false,
): Map<string, FewestMark> {
  const marks = new Map<string, FewestMark>();
  const top = sorted[0];
  const first = firstOf(sorting);
  if (!top || everyGood.has(top.modelId) || sorted.some((m) => first(m) === Infinity)) return marks;
  const least = Math.min(...sorted.map(first));
  const tied = sorted.filter((m) => first(m) === least);
  if (tied.length === 1 && tied[0] === top) {
    marks.set(top.modelId, { first: 'alone' });
    return marks;
  }
  for (const m of tied) if (!everyGood.has(m.modelId)) marks.set(m.modelId, { first: 'tied' });
  const others = tied.filter((m) => m !== top);
  // 과검출을 일부 모델만 쟀으면 동률을 가를 수 없다.
  const comparable = new Set(tied.map((m) => m.falseRejects == null)).size === 1;
  if (comparable && marks.has(top.modelId)) {
    if (others.every((m) => rejects(top) < rejects(m)))
      marks.set(top.modelId, { first: 'tied', tieBreak: 'rejects' });
    else if (
      tied.every((m) => own(m) !== Infinity || work(m) !== Infinity) &&
      others.every((m) => byUnsure(top, m) < 0)
    )
      marks.set(top.modelId, {
        first: 'tied',
        tieBreak: workOnly(tied) ? 'work' : 'review',
        ...(!workOnly(tied) && !ownKnown(tied) ? { partial: true as const } : {}),
      });
  }
  return marks;
}

/**
 * 순위를 매길 수 있는 비교의 결론 한 문장: 놓친 불량(종류 분류는 오분류)이 어느 쪽이 적은지, 그리고 모델이 확신하지
 * 못한 사진이 어느 쪽이 적은지. 한쪽만 재검을 쟀으면 그렇다고 말하고 둘 다 가진 수만 견준다. 서버가 센 장수만 옮기고 새로 계산하지 않는다. 양품을 모두 불량으로 본 모델은 낫다고 하지 않는다.
 * 그 모델도 표에 있으므로, 빼고 견주었으면 어느 모델을 뺐는지 먼저 말하고 문장마다 견준 범위를 적는다.
 * 첫 기준을 재지 않은 모델이 있으면 순위를 말하지 않는다.
 */
export function comparisonConclusion(
  rows: readonly Row[],
  everyGood: ReadonlyMap<string, number>,
  name: (id: string) => string,
  defects: number | null,
  sorting = false,
): string {
  const usable = rows.filter((m) => !everyGood.has(m.modelId));
  if (!usable.length) return M.conclusionNoneUsable;
  const first = firstOf(sorting);
  if (usable.length > 1 && usable.some((m) => first(m) === Infinity))
    return M.conclusionUnmeasured(sorting);
  const least = (pick: (m: Row) => number, among: readonly Row[] = usable) => {
    const n = Math.min(...among.map(pick));
    const at = among.filter((m) => pick(m) === n);
    return { n, model: at.length === 1 && among.length > 1 ? name(at[0]!.modelId) : null };
  };
  const miss = least(first);
  const left = rows.filter((m) => everyGood.has(m.modelId)).map((m) => name(m.modelId));
  const compared = left.length ? usable.length : null;
  const parts =
    usable.length === 1
      ? [M.conclusionOnly(name(usable[0]!.modelId))]
      : [
          ...(left.length ? [M.conclusionRange(left, usable.length)] : []),
          miss.model
            ? M.conclusionLeast(miss.model, miss.n, defects, sorting, compared)
            : usable.every((m) => first(m) === miss.n)
              ? M.conclusionSame(miss.n, defects, sorting, compared)
              : M.conclusionShared(miss.n, defects, sorting, compared),
        ];
  // 어느 수도 없는 모델이 있으면 사람이 확인할 양은 말하지 않는다.
  if (
    !sorting &&
    usable.length > 1 &&
    usable.every((m) => own(m) !== Infinity || work(m) !== Infinity)
  ) {
    // 둘 다 가진 수만 견준다 (V50). 재검을 나누지 않은 모델이 섞였으면 나눈 모델끼리 재검을, 그럴 수 없으면 모두의 전체를.
    const split = usable.filter((m) => own(m) !== Infinity);
    const mixed = split.length > 0 && split.length < usable.length;
    const parted = !mixed || split.length > 1;
    const among = mixed && parted ? split : usable;
    const pick = split.length > 0 && parted ? own : work;
    const range = mixed && parted ? split.length : compared;
    if (mixed) parts.push(parted ? M.conclusionPartOnly(split.length) : M.conclusionWholeOnly);
    if (among.every((m) => pick(m) !== Infinity)) {
      const { n, model } = least(pick, among);
      // 보류한 합격 후보가 따로 있으면 재검은 사람이 확인할 사진 전체가 아니다.
      const whole = among.every((m) => pick(m) === m.review);
      if (model) parts.push(M.conclusionWork(model, n, among.map(pick), range, whole));
      else if (among.every((m) => pick(m) === n)) parts.push(M.conclusionSameWork(n, range, whole));
    }
  }
  return parts.join(' ');
}
