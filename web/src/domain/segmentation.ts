import { own } from './own';
/**
 * 영역 분할 결과의 순수 계산. 서버(backend/engine/segmentation_runtime.py, api/v2/verdict.py)의 규칙을 그대로 따른다.
 * 판정: 영역의 최대 확률 score가 기준 이상이면 불합격, max(0.30, 기준−0.20) 이상이면 재검, 그 밖에는 합격이다.
 * 자동 합격 보류: 검증 불량 사진이 없거나 하나라도 재검 기준 아래이면, 또는 독립 시험의 불량 중 합격이 나오면
 * 합격이 될 사진은 모두 재검이 된다.
 */
import type {
  SegmentationPhoto,
  SegmentationResults,
  SegmentationVerdict,
} from '../api/segmentation';

/** 영역이 없을 때도 판정에 쓰는 점수는 0이다. 이전 결과에 표시 개수도 없으면 알 수 없다. */
export function hasDetectedRegion(photo: SegmentationPhoto): boolean | null {
  const counts = Object.values(photo.perClass);
  if (
    photo.score > 0 ||
    photo.foundRegions?.length ||
    photo.falseRegions.length ||
    counts.some((c) => c.found > 0 || c.false > 0)
  )
    return true;
  if (
    photo.foundRegions?.length === 0 ||
    (counts.length > 0 && counts.every((c) => c.found === 0 && c.false === 0))
  )
    return false;
  return null;
}

/** 재검이 시작되는 확률 */
export const reviewFloor = (threshold: number): number =>
  Math.min(threshold, Math.max(0.3, threshold - 0.2));

export function rawVerdict(score: number, threshold: number): SegmentationVerdict {
  if (!score) return 'OK';
  if (score >= threshold) return 'NG';
  if (score >= reviewFloor(threshold)) return 'REVIEW';
  return 'OK';
}

export type Suspension = 'noValidationDefects' | 'validationMissed' | 'independentMissed';

/** 서버가 자동 합격을 보류했다면 이유를 서버가 준 숫자에서 가려낸다. 허용이면 null. */
export function suspensionOf(facts: Pick<SegmentationResults, 'passEvidence'>): Suspension | null {
  const e = facts.passEvidence;
  if (e.allowAutomaticPass) return null;
  if (e.defectiveValidationPhotos === 0) return 'noValidationDefects';
  if (e.falsePasses > 0) return 'validationMissed';
  return 'independentMissed';
}

export interface IndependentCounts {
  good: number;
  defects: number;
  /**
   * 놓친 불량: 판정 기준으로는 합격인 불량 사진. 자동 합격을 보류하면 실제 판정은 재검이 되지만
   * 모델이 찾지 못한 불량이라는 사실은 그대로다.
   */
  missedDefects: number;
  /** 놓친 불량 중 자동 합격 보류로 재검이 된 사진 */
  heldDefects: number;
  /** 불량을 실제로 합격으로 판정한 사진 (자동 합격이 허용된 경우에만 생긴다) */
  passedDefects: number;
  /** 불량을 불합격으로 판정 */
  failedDefects: number;
  /** 불량을 재검으로 판정 (놓쳐서 보류된 사진 포함) */
  reviewDefects: number;
  /** 양품을 합격으로 판정 */
  passedGood: number;
  /** 양품을 불합격으로 판정 (과검출) */
  flaggedGood: number;
  reviewGood: number;
}

/** 검증용 양품만 있는 경우 과검출은 측정할 수 있습니다. 시험 사진이나 확인하지 못한 판정은 섞지 않습니다. */
export function validationGoodOnly(
  facts: Pick<
    SegmentationResults,
    'photos' | 'evaluationFacts' | 'validationRecall' | 'passEvidence'
  >,
) {
  if (
    facts.passEvidence.defectiveValidationPhotos !== 0 ||
    facts.validationRecall?.photo?.total ||
    facts.evaluationFacts?.defects ||
    !facts.photos.length
  )
    return null;
  let rejected = 0;
  let review = 0;
  for (const p of facts.photos) {
    if (
      p.split !== 'val' ||
      p.defective !== false ||
      !Number.isFinite(p.score) ||
      p.score < 0 ||
      p.score > 1
    )
      return null;
    if (p.verdict === 'NG') rejected++;
    else if (p.verdict === 'REVIEW') review++;
    else if (p.verdict !== 'OK') return null;
  }
  return { good: facts.photos.length, rejected, review };
}

/** 독립 시험(split=test) 사진의 판정 집계. 검증 사진은 기준을 고르는 데 쓰였으므로 세지 않는다. */
export function independentCounts(photos: readonly SegmentationPhoto[]): IndependentCounts {
  const c: IndependentCounts = {
    good: 0,
    defects: 0,
    missedDefects: 0,
    heldDefects: 0,
    passedDefects: 0,
    failedDefects: 0,
    reviewDefects: 0,
    passedGood: 0,
    flaggedGood: 0,
    reviewGood: 0,
  };
  for (const p of photos) {
    if (p.split !== 'test') continue;
    if (p.defective) {
      c.defects += 1;
      if (p.verdictAtThreshold === 'OK') {
        c.missedDefects += 1;
        if (p.verdict === 'REVIEW') c.heldDefects += 1;
      }
      if (p.verdict === 'OK') c.passedDefects += 1;
      else if (p.verdict === 'NG') c.failedDefects += 1;
      else c.reviewDefects += 1;
    } else {
      c.good += 1;
      if (p.verdict === 'OK') c.passedGood += 1;
      else if (p.verdict === 'NG') c.flaggedGood += 1;
      else c.reviewGood += 1;
    }
  }
  return c;
}

/** 막대를 움직였을 때의 합격 후보와 과검출 수. 시험과 검증을 한 분모에 섞지 않는다. */
export function segmentationPreview(photos: readonly SegmentationPhoto[], threshold: number) {
  const split = photos.some((p) => p.split === 'test') ? ('test' as const) : ('val' as const);
  const counts = { split, defects: 0, missedDefects: 0, good: 0, flaggedGood: 0 };
  for (const p of photos) {
    if (p.split !== split) continue;
    const verdict = rawVerdict(p.score, threshold);
    if (p.defective) {
      counts.defects++;
      if (verdict === 'OK') counts.missedDefects++;
    } else {
      counts.good++;
      if (verdict === 'NG') counts.flaggedGood++;
    }
  }
  return counts;
}

export type SegmentationGroupKind =
  'missed' | 'review' | 'falseAlarm' | 'missedRegions' | 'correct';

export interface SegmentationGroup {
  kind: SegmentationGroupKind;
  items: SegmentationPhoto[];
}

/** 지금 쓰는 판정 기준에서 찾지 못한 정답 영역 수 (countedAt이 다시 센 수). 학습 때의 목록보다 많을 수 있다. */
export const missedAreas = (p: SegmentationPhoto): number =>
  Object.values(p.perClass).reduce((n, c) => n + c.missed, 0);

/** 놓친 불량(기준으로는 합격인 불량) → 재검 → 과검출 → 영역을 놓친 사진 → 맞게 판정한 사진 */
export function groupKind(p: SegmentationPhoto): SegmentationGroupKind {
  if (p.defective && p.verdictAtThreshold === 'OK') return 'missed';
  if (p.verdict === 'REVIEW') return 'review';
  if (p.verdict === 'NG' && !p.defective) return 'falseAlarm';
  if (p.defective && missedAreas(p) > 0) return 'missedRegions';
  return 'correct';
}

const ORDER: SegmentationGroupKind[] = [
  'missed',
  'review',
  'falseAlarm',
  'missedRegions',
  'correct',
];

export function groupSegmentationPhotos(photos: readonly SegmentationPhoto[]): SegmentationGroup[] {
  const groups: SegmentationGroup[] = ORDER.map((kind) => ({ kind, items: [] }));
  for (const p of photos) groups[ORDER.indexOf(groupKind(p))]?.items.push(p);
  for (const g of groups)
    g.items.sort(
      (a, b) =>
        // 시험 사진을 검증 사진보다 먼저, 놓친 불량은 점수가 낮은(기준에서 먼) 것부터, 나머지는 점수가 높은 것부터
        Number(a.split === 'val') - Number(b.split === 'val') ||
        (g.kind === 'missed' ? a.score - b.score : b.score - a.score) ||
        a.name.localeCompare(b.name),
    );
  return groups.filter((g) => g.items.length > 0);
}

/**
 * 기준을 바꿨을 때의 판정을 서버와 같은 규칙으로 다시 계산한다 (저장하기 전 미리 보기).
 * 서버는 저장한 기준으로 모델의 기존 점수에서 다시 계산하므로 저장 뒤 숫자와 같아야 한다.
 */
export function reassess(photos: readonly SegmentationPhoto[], threshold: number) {
  const floor = reviewFloor(threshold);
  const val = photos.filter((p) => p.defective && p.split === 'val').map((p) => p.score);
  let allow = val.length > 0 && val.every((s) => !(s === 0 || s < floor));
  const rows = photos.map((p) => ({ ...p, verdictAtThreshold: rawVerdict(p.score, threshold) }));
  if (rows.some((p) => p.split === 'test' && p.defective && p.verdictAtThreshold === 'OK'))
    allow = false;
  const decided = rows.map((p) => ({
    ...p,
    verdict: p.verdictAtThreshold === 'OK' && !allow ? ('REVIEW' as const) : p.verdictAtThreshold,
  }));
  return { photos: decided, allowAutomaticPass: allow, counts: independentCounts(decided) };
}

/**
 * 저장된 평가를 지금 쓰는 판정 기준에서 센다. 사진 판정과 찾은 영역을 서버(localization_gate.counted_at)와 같은
 * 규칙으로 다시 세므로 화면의 수가 서버가 준 수(evaluationFacts, validationRecall)와 같다.
 * 확신도가 기준 아래인 영역은 찾은 것으로 세지 않는다. 확신도 기록이 없으면 사진의 점수로 본다.
 */
export function countedAt(facts: SegmentationResults, threshold: number): SegmentationResults {
  const same = threshold === facts.threshold;
  const held = !facts.passEvidence.allowAutomaticPass;
  const photos = facts.photos.map((p) => {
    const perClass = Object.fromEntries(
      Object.entries(p.perClass).map(([cls, c]) => {
        const sure = (p.foundRegions ?? [])
          .filter((r) => r.cls === cls)
          .map((r) => r.confidence ?? null);
        const found =
          sure.length === c.found && !sure.includes(null)
            ? sure.filter((s) => s !== null && s >= threshold).length
            : p.score < threshold
              ? 0
              : c.found;
        return [cls, { ...c, found, missed: c.missed + c.found - found }];
      }),
    );
    // 점수와 맞지 않는 판정은 기록된 말을 그대로 둔다. 기록된 놓침을 지우지 않는다.
    if (same || rawVerdict(p.score, facts.threshold) !== p.verdictAtThreshold)
      return { ...p, perClass };
    const raw = rawVerdict(p.score, threshold);
    const verdict = raw === 'OK' && held ? ('REVIEW' as const) : raw;
    return { ...p, perClass, verdictAtThreshold: raw, verdict };
  });
  const split = photos.some((p) => p.split === 'test') ? 'test' : 'val';
  const shown = photos.filter((p) => p.split === split);
  const total = (cls: string, key: 'found' | 'missed') =>
    shown.reduce((n, p) => n + (own(p.perClass, cls)?.[key] ?? 0), 0);
  return {
    ...facts,
    threshold,
    photos,
    perClass: shown.length
      ? Object.fromEntries(
          Object.entries(facts.perClass).map(([cls, c]) => [
            cls,
            { ...c, found: total(cls, 'found'), missed: total(cls, 'missed') },
          ]),
        )
      : facts.perClass,
  };
}

/** 확률(0~1)을 정수 퍼센트로 */
export const percent = (v: number): number => Math.round(v * 100);
