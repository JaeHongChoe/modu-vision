import type { PassEvidence } from '../../api/passEvidence';
import { fieldUpper95 } from '../../domain/sequentialGate';

const count = (v: number | null): v is number => v !== null && Number.isSafeInteger(v) && v >= 0;

/** 이전 서버가 현장 확인 항목 자체를 보내지 않은 때만 독립 검증 수치를 사용한다. */
export function fieldSample(e: PassEvidence) {
  if (e.field === undefined) {
    if (!count(e.defects) || !count(e.misses) || e.misses > e.defects) return null;
    return { defects: e.defects, caught: e.defects - e.misses, missed: e.misses };
  }
  if (!e.field) return null;
  const { caught, missed } = e.field;
  if (!count(caught) || !count(missed) || !count(caught + missed)) return null;
  if (caught + missed !== e.defects || missed !== e.misses) return null;
  return { defects: caught + missed, caught, missed };
}

/** 화면에는 서버가 보낸 상한만 쓴다. 현장 확인 수로 같은 상한이 나오는지 먼저 대조한다. */
export function readableUpper(e: PassEvidence, sample = fieldSample(e)) {
  const bound = e.upper95;
  if (
    !sample ||
    !sample.defects ||
    bound === null ||
    !Number.isFinite(bound) ||
    bound <= 0 ||
    bound > 1 ||
    bound < sample.missed / sample.defects
  )
    return null;
  if (e.field !== undefined) {
    const expected = fieldUpper95(sample.missed, sample.defects);
    if (expected === null || Math.abs(expected - bound) > expected * 1e-9) return null;
  } else {
    // 이전 서버의 고정 표본 상한도 같은 수의 불량을 하나도 놓치지 않은 때보다 작을 수 없다.
    const minimum = -Math.expm1(Math.log(0.05) / sample.defects);
    if (bound < minimum * (1 - 1e-9)) return null;
  }
  return bound;
}

/** 0.1% 단위로 올리면 충족한 목표를 넘는 경우에만 자릿수를 늘린다. */
export function roundedUpper(upper: number, target: number | null) {
  for (let scale = 1_000; scale <= 1e8; scale *= 10) {
    if (Math.round(upper * scale) / scale === upper) return upper;
    const up = Math.ceil(upper * scale) / scale;
    if (up >= upper && (target === null || upper > target || up <= target)) return up;
  }
  return upper;
}

export function readableTarget(e: PassEvidence) {
  return e.missRateTargetKnown !== false && e.missRateTarget >= 0.001 && e.missRateTarget <= 0.5
    ? e.missRateTarget
    : null;
}

/** 서버의 합격 판정은 바꾸지 않는다. 근거가 어긋나면 목표를 충족했다고 안내하지 않는다. */
export function supportsOpenSummary(e: PassEvidence, projectTarget?: number) {
  const upper = readableUpper(e);
  return (
    upper !== null &&
    !e.incompleteOpenPolicy &&
    e.reason === null &&
    !e.closedAgainReason &&
    (e.needed === null || e.needed === 0) &&
    e.passCriterion?.rule !== 'held' &&
    (e.field === undefined ? e.verified === undefined : e.verified === true) &&
    readableTarget(e) !== null &&
    (projectTarget === undefined || projectTarget === e.missRateTarget) &&
    upper <= e.missRateTarget
  );
}
