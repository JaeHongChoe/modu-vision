import { annotatedPhoto } from './mapping';
import { readinessReason } from '../errors';
import { toPercent } from '../../domain/detectionGeometry';
import { candidateMark } from '../../domain/orientedMarks';
import { detection as M, server } from '../../messages';
import { weak as W } from '../../messages.weak';
import { denseReading } from '../../domain/denseReading';
import { heldReason } from '../../domain/heldReason';
import type { OrientedJudgment } from '../oriented';
import type { Annotation, DetectionDataset, JudgeResult, Mark, Photo, Results } from '../types';
import type {
  DetectionCounts,
  DetectionEvaluation,
  DetectionJudgment,
  DetectionPhoto,
} from './serverTypes';

export function detectionDataset(
  items: DetectionPhoto[],
  readiness: DetectionCounts,
  duplicateCount?: number,
): DetectionDataset {
  return {
    kind: 'detection',
    ...(duplicateCount === undefined ? {} : { duplicateCount }),
    classes: Object.keys(readiness.boxesPerClass),
    readiness: { ...readiness, reason: readinessReason(readiness.code, readiness.reason) },
    photos: items.map(annotatedPhoto),
    annotations: Object.fromEntries(items.map((p) => [p.id, detectionAnnotation(p)])),
  };
}

export function detectionAnnotation(p: DetectionPhoto): Annotation {
  return {
    reviewed: p.reviewed,
    revision: p.revision,
    boxes: p.boxes.map((b) => ({
      id: b.id,
      cls: b.cls,
      ...(b.rotated ? { rotated: b.rotated } : {}),
      ...toPercent(b, p),
    })),
  };
}

export function detectionFacts(
  perClass: NonNullable<DetectionEvaluation['perClass']>,
): Results['facts'] {
  return Object.entries(perClass).map(([cls, n]) => ({
    tone: n.missed || n.false ? 'bad' : 'ok',
    text: M.counts(cls, n.found, n.missed, n.false),
  }));
}

export function detectionResults(
  e: DetectionEvaluation,
  dataset: DetectionDataset | null,
  /** 자동 합격 근거의 보류 사유 (operatingEvidence.reason). 서버가 위치 부족을 판단한 값 */
  holdReason?: string | null,
  evidencePhoto?: (mistake: DetectionEvaluation['mistakes'][number]) => Photo,
): Results {
  const split = server.splitWord(e.split);
  const perClass = e.perClass ?? {};
  const photos = new Map(dataset?.photos.map((p) => [p.id, p]));
  // 0에 가까운 결과 위에 "평가했습니다" 같은 중립 제목을 두지 않는다. 다음 할 일은 하나만 따로 보인다.
  const incomplete = e.countsComplete === false || (e.truncatedPhotos ?? 0) > 0;
  const d = denseReading({
    model: e.trainingOptions?.model,
    incomplete,
    validationRecall: e.validationRecall,
    split: e.split,
    validationGood:
      e.split === 'test' && typeof e.defectivePhotos === 'number'
        ? e.totalPhotos - e.defectivePhotos
        : e.recallFirstSorting?.good,
    pretrainedWeights: e.pretrainedWeights,
    pretrainedRequired: e.pretrainedRequired,
    inspectionRefusal: e.inspectionRefusal,
    ...(holdReason !== undefined
      ? { insufficientLocalization: holdReason === 'insufficient_localization' }
      : {}),
    legacyPretrained: e.trainingOptions?.pretrained,
    perClass: e.perClass,
    legacyPhoto:
      typeof e.defectivePhotos === 'number' && typeof e.photosWithMatchedDefect === 'number'
        ? { hit: e.photosWithMatchedDefect, total: e.defectivePhotos }
        : null,
  });
  const located = d?.photo ? { defects: d.photo.total, found: d.photo.hit } : null;
  const noDefects =
    Object.keys(perClass).length > 0 &&
    !d?.weak &&
    Object.values(perClass).every((c) => c.found + c.missed === 0);
  const scratchHeadline =
    d?.weak && d.pretrained && d.pretrained !== 'used' ? W.headline.pretrained[d.pretrained] : null;
  const headline =
    d?.recall === 'zero' && d.object
      ? W.headline.zero(d.object.total, W.unit.detection, split)
      : d?.recall === 'low' && d.object
        ? W.headline.low(d.object.total, d.object.hit, W.unit.detection, split)
        : scratchHeadline
          ? scratchHeadline
          : noDefects
            ? M.noDefects(split)
            : located && located.defects > 0
              ? M.located(split, located.defects, located.found)
              : M.evaluated(split, e.totalPhotos);
  return {
    score: null,
    headline: {
      before: incomplete ? M.boxLimit(split, e.truncatedPhotos) : headline,
      highlight: '',
      after: '',
    },
    facts: [
      ...(located && located.defects > 0 && !d
        ? [
            {
              tone: located.found < located.defects ? ('bad' as const) : ('ok' as const),
              text: M.locatedFact(split, located.defects, located.found),
            },
          ]
        : []),
      ...detectionFacts(perClass).map((fact) =>
        incomplete ? { tone: 'bad' as const, text: M.partial(fact.text) } : fact,
      ),
    ],
    advice: [
      e.stale && M.stale,
      e.usedForSelection ? M.selectedSplit(split) : M.heldOut,
      e.usedForSelection && M.passFromField,
    ]
      .filter(Boolean)
      .join(' '),
    ...(d ? { dense: d } : {}),
    ...(d?.weak ? { weak: true } : {}),
    wrong: [],
    metrics: [],
    detection: {
      totalPhotos: e.totalPhotos,
      split: e.split,
      ...(e.legacyModel && !e.manifestDigest && !e.stale ? { currentLabels: true } : {}),
      sortingSummary: incomplete ? '' : W.sorting(e.recallFirstSorting),
      ...(e.orientedMetrics ? { oriented: e.orientedMetrics } : {}),
      mistakes: e.mistakes.map((m) => {
        const photo = (e.manifestDigest ? evidencePhoto?.(m) : photos.get(m.photoId)) ?? {
          id: m.photoId,
          file: m.name,
          url: '',
        };
        const truth: Mark[] = e.manifestDigest
          ? (m.truthBoxes ?? []).map((b) => candidateMark(b, m, { tone: 'accent' }))
          : e.stale
            ? []
            : (dataset?.annotations[m.photoId]?.boxes ?? []).map((b): Mark => {
                const accent = { tone: 'accent' } as const;
                return b.rotated
                  ? candidateMark({ ...b, ...pixelOf(b, m) }, m, accent)
                  : { shape: 'rect', ...b, ...accent };
              });
        return {
          photo,
          ...(e.manifestDigest && m.truthBoxes == null ? { truthUnavailable: true } : {}),
          missed: m.missed.length,
          false: m.false.length,
          classes: [...new Set([...m.missed, ...m.false].map((b) => b.cls))].sort(),
          marks: [
            ...m.false.map((b): Mark => candidateMark(b, m, { tone: 'bad', pattern: 'dotted' })),
            ...truth,
            ...m.missed.map((b): Mark => ({
              shape: 'rect',
              ...toPercent(b, m),
              tone: 'warn',
              dashed: true,
            })),
          ],
        };
      }),
    },
  };
}

export function detectionJudgment(
  j: DetectionJudgment,
  photo: Photo,
  seconds: number,
): JudgeResult {
  const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;
  const limitReached = j.truncated === true || j.reason === 'box_limit';
  return {
    ...(j.alignment || j.upright ? { oriented: orientedJudgment(j, limitReached) } : {}),
    photo: { ...photo, original: { url: photo.url, width: j.width, height: j.height } },
    marks: j.boxes.map((b): Mark =>
      candidateMark(b, j, { tone: 'bad', label: M.judgmentBox(b.cls, b.confidence) }),
    ),
    tone: tone[j.verdict],
    verdict: {
      OK: server.judgeVerdictOk,
      NG: server.judgeVerdictBad,
      REVIEW: server.judgeVerdictReview,
    }[j.verdict],
    reason: [
      limitReached ? M.judgmentPartial(j.boxes.length) : M.judgmentCount(j.boxes.length),
      limitReached
        ? M.judgeLimit
        : j.verdict !== 'REVIEW'
          ? null
          : j.heldModelGood
            ? [server.judgeHeld, heldReason(j.reason)].filter(Boolean).join(' ')
            : j.reason === 'unverified_empty_detection' || j.reason === 'pass_candidate_held'
              ? M.judgeUnverified
              : M.judgeCheck,
    ]
      .filter(Boolean)
      .join(' '),
    confidence: null,
    seconds,
  };
}

/** 편집기의 퍼센트 박스를 원본 픽셀로 (회전 박스는 rotated 자체가 픽셀이라 외접 사각형만 필요하다) */
function pixelOf(
  b: { x: number; y: number; w: number; h: number },
  size: { width: number; height: number },
) {
  return {
    x: (b.x / 100) * size.width,
    y: (b.y / 100) * size.height,
    w: (b.w / 100) * size.width,
    h: (b.h / 100) * size.height,
  };
}

function orientedJudgment(j: DetectionJudgment, limitReached: boolean): OrientedJudgment {
  return {
    limitReached,
    alignment: j.alignment ?? null,
    upright: j.upright ?? null,
    candidates: j.boxes
      .filter((b): b is typeof b & { rotated: NonNullable<typeof b.rotated> } => Boolean(b.rotated))
      .map((b) => ({
        cls: b.cls,
        confidence: b.confidence,
        axisConfidence: b.axisConfidence ?? null,
        headScore: b.headScore ?? null,
        rotated: b.rotated,
      })),
  };
}
