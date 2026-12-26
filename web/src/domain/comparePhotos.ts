import type { ComparedCall, ComparedPhoto } from '../api/training';
import { comparePhotos as M } from '../messages.compare';
import { classReview } from '../messages.routing';
import { scorePercentText } from './thresholdText';
import { patchScore, patchThreshold } from './patchScore';
import type { Mark } from '../api/types';
import { toPercent } from './detectionGeometry';

const measured = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

/** 불량 수는 모델별로 동결한 정답에서 읽는다. 두 번째 모델에 첫 번째 모델의 정답을 적용하지 않는다. */
export function classificationCounts(
  row: {
    defects?: unknown;
    misclassifiedDefects?: unknown;
    missed?: unknown;
    wrong?: unknown;
    total?: unknown;
    failed?: unknown;
  },
  size: number,
) {
  const { defects, misclassifiedDefects: errors, missed, wrong, total } = row;
  if (
    row.failed ||
    !measured(total) ||
    total !== size ||
    !measured(defects) ||
    !defects ||
    defects > total ||
    !measured(errors) ||
    errors > defects ||
    !measured(missed) ||
    missed > errors ||
    !measured(wrong) ||
    wrong < errors ||
    wrong > total
  )
    return null;
  return { errors, missed, defects };
}

/** 첫 모델의 정답만 내려오므로 정답과 사진이 같고 모든 사진이 포함될 때만 표본 부재를 단정한다. */
export function comparisonEvidence(
  photos: readonly ComparedPhoto[] | null | undefined,
  total: number,
  inspection: boolean,
  sameTruth: boolean,
) {
  const complete = inspection && sameTruth && total > 0 && photos?.length === total;
  const noDefects = complete && photos.every((p) => p.defective === false);
  const noGood = complete && photos.every((p) => p.defective === true);
  return { noDefects, noGood, ranked: sameTruth && total > 0 && !noDefects && !noGood };
}

/** 사진 한 장에 대한 두 모델의 판정 */
export interface PairRow {
  photo: ComparedPhoto;
  a: ComparedCall | null;
  b: ComparedCall | null;
  /** 종류 분류는 예측한 종류, 양불 판정은 자동 합격 보류 전 판정이 서로 다르다. */
  differs: boolean;
}

const byPhoto = (calls: readonly ComparedCall[] | null | undefined) =>
  new Map((calls ?? []).map((c) => [c.photoId, c]));

/** 두 모델의 사진별 판정을 같은 사진끼리 묶는다. 판정이 다른 사진을 앞에 둔다. */
export function pairRows(
  photos: readonly ComparedPhoto[],
  a: readonly ComparedCall[] | null | undefined,
  b: readonly ComparedCall[] | null | undefined,
): PairRow[] {
  const ma = byPhoto(a);
  const mb = byPhoto(b);
  const rows = photos.map((photo) => {
    const ca = ma.get(photo.id) ?? null;
    const cb = mb.get(photo.id) ?? null;
    return {
      photo,
      a: ca,
      b: cb,
      differs:
        photo.defective === null && !ca?.modelVerdict && !cb?.modelVerdict
          ? (ca?.prediction ?? null) !== (cb?.prediction ?? null)
          : (ca?.modelVerdict ?? null) !== (cb?.modelVerdict ?? null),
    };
  });
  return [...rows.filter((r) => r.differs), ...rows.filter((r) => !r.differs)];
}

/** 이 판정이 불량 사진을 합격으로 보냈는지(놓친 불량) 또는 양품을 불합격으로 보냈는지(과검출) */
export function callOutcome(
  photo: ComparedPhoto,
  call: ComparedCall | null,
): 'miss' | 'over' | null {
  if (!call || photo.defective === null) return null;
  if (call.missed ?? (photo.defective && call.modelVerdict === 'OK')) return 'miss';
  if (!photo.defective && call.modelVerdict === 'NG') return 'over';
  return null;
}

export function callProblem(photo: ComparedPhoto, call: ComparedCall | null, sorting: boolean) {
  if (sorting) {
    return call?.prediction && photo.truth.length && !photo.truth.includes(call.prediction)
      ? M.incorrect
      : null;
  }
  const outcome = callOutcome(photo, call);
  if (call?.misclassifiedDefect)
    return outcome === 'miss'
      ? `${classReview.errors} · ${classReview.criterion}`
      : classReview.errors;
  return outcome === 'miss' ? M.miss : outcome === 'over' ? M.over : null;
}

/** 판정과 점수를 따로 읽게 한다. 박스가 없을 때 0은 양품 확신도가 아니다. */
export function callLabel(call: ComparedCall | null): string {
  if (!call?.modelVerdict) return call?.prediction || M.noCall;
  if (call.modelVerdict === 'OK' && call.verdict === 'REVIEW') return M.held;
  return M.verdict[call.modelVerdict] ?? M.noCall;
}

export function callEvidence(call: ComparedCall | null, anomaly: boolean): string {
  if (!call) return '';
  if (call.patchScore != null && Number.isFinite(call.patchScore)) {
    const count = call.regions ?? call.boxes?.length;
    return [
      call.prediction && call.modelVerdict ? M.prediction(call.prediction) : null,
      M.patchPhoto(patchScore(call.patchScore, call.patchThreshold)),
      count == null ? null : M.patchCandidates(count, call.regions == null && count >= 20),
    ]
      .filter(Boolean)
      .join(' · ');
  }
  const score =
    call.score != null && Number.isFinite(call.score) ? scorePercentText(call.score) : null;
  const areas = call.regions != null;
  const count = areas ? call.regions : call.boxes?.length;
  const size =
    count == null
      ? null
      : areas
        ? count
          ? M.regions(count)
          : M.noRegions
        : count
          ? M.boxes(count)
          : M.noBoxes;
  const detail = anomaly
    ? call.anomalyScore != null && Number.isFinite(call.anomalyScore)
      ? M.distance(call.anomalyScore.toLocaleString('ko-KR', { maximumSignificantDigits: 5 }))
      : M.distanceUnknown
    : !score
      ? null
      : count == null
        ? M.score(score)
        : !count
          ? null
          : areas
            ? M.areaScore(score)
            : M.boxScore(score);
  return [call.prediction && call.modelVerdict ? M.prediction(call.prediction) : null, size, detail]
    .filter(Boolean)
    .join(' · ');
}

export function patchRule(model: string, calls?: readonly ComparedCall[] | null) {
  const threshold = calls?.find((call) => call.patchScore != null)?.patchThreshold;
  return threshold != null && Number.isFinite(threshold)
    ? M.patchRule(model, patchThreshold(threshold))
    : '';
}

export function markScore(call: ComparedCall | null, score: number) {
  return call?.patchScore != null
    ? patchScore(score, call.patchThreshold)
    : scorePercentText(score);
}

/**
 * 두 모델의 검출 박스를 사진 위 표시로: A는 실선, B는 점선. 사진 크기를 모르면 그리지 않는다
 * (서버의 박스는 픽셀 좌표이다).
 */
export function pairMarks(
  photo: ComparedPhoto,
  a: ComparedCall | null,
  b: ComparedCall | null,
): Mark[] {
  if (!photo.width || !photo.height) return [];
  const size = { width: photo.width, height: photo.height };
  const of = (call: ComparedCall | null, who: 'A' | 'B'): Mark[] =>
    (call?.boxes ?? []).map((box) => ({
      shape: 'rect',
      ...toPercent(box, size),
      tone: who === 'A' ? 'bad' : 'warn',
      ...(who === 'B' ? { dashed: true } : {}),
      label:
        box.confidence === null || box.confidence === undefined
          ? who
          : `${who} ${markScore(call, box.confidence)}`,
    }));
  return [...of(a, 'A'), ...of(b, 'B')];
}
