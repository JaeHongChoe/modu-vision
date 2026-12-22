import type { PassEvidence } from '../passEvidence';
import type { ValidationFacts } from '../designation';
import { fieldNeeded } from '../../domain/sequentialGate';
import type { SegmentationResults } from '../segmentation';
import type { DetectionDataset } from '../types';
import type { DetectionEvaluation } from '../http/serverTypes';

/**
 * 검출·영역 분할의 실데이터 모양 장면 (?record=dense-poor | dense-scratch | dense-moderate).
 * 실제 자료에서 관찰된 검출·분할 결과를 서버 계약 그대로(validationRecall, pretrainedWeights,
 * 종류별 found·missed·false, operatingEvidence의 보류 사유) 흉내 낸다. 숫자는 합성 값이다.
 *   dense-poor     사전 학습으로 시작했지만 사진 단위로도 낮고, 결함 대부분을 놓치고, 없는 결함 표시가 많다
 *   dense-scratch  승인된 사전 학습 파일이 서버에 없어 처음부터 학습했고 하나도 찾지 못했다
 *   dense-moderate 사전 학습으로 시작해 불량 사진은 대부분 알아보지만 결함 하나하나의 위치는 절반 남짓이다
 */
export type DenseScene = 'dense-poor' | 'dense-scratch' | 'dense-moderate';
export const DENSE_SCENES: DenseScene[] = ['dense-poor', 'dense-scratch', 'dense-moderate'];

/** 목록에는 없고 주소로만 여는 예시 프로젝트 */
export const DENSE_DETECTION_ID = 'sample-detection';
export const DENSE_SEGMENTATION_ID = 'sample-segmentation';

interface SceneNumbers {
  photo: { hit: number; total: number };
  perClass: Record<string, { found: number; missed: number; false: number }>;
  pretrained: {
    used: boolean;
    reason: 'file_missing' | 'hash_mismatch' | 'disabled' | 'server_disabled' | null;
  };
}

const DETECTION: Record<DenseScene, SceneNumbers> = {
  'dense-poor': {
    photo: { hit: 3, total: 19 },
    perClass: {
      긁힘: { found: 2, missed: 38, false: 96 },
      찍힘: { found: 2, missed: 20, false: 52 },
    },
    pretrained: { used: true, reason: null },
  },
  'dense-scratch': {
    photo: { hit: 0, total: 19 },
    perClass: {
      긁힘: { found: 0, missed: 40, false: 22 },
      찍힘: { found: 0, missed: 22, false: 15 },
    },
    pretrained: { used: false, reason: 'file_missing' },
  },
  'dense-moderate': {
    photo: { hit: 16, total: 19 },
    perClass: {
      긁힘: { found: 22, missed: 18, false: 9 },
      찍힘: { found: 13, missed: 9, false: 6 },
    },
    pretrained: { used: true, reason: null },
  },
};

const SEGMENTATION: Record<DenseScene, SceneNumbers> = {
  'dense-poor': {
    photo: { hit: 1, total: 12 },
    perClass: {
      균열: { found: 1, missed: 12, false: 27 },
      얼룩: { found: 0, missed: 6, false: 14 },
    },
    pretrained: { used: true, reason: null },
  },
  'dense-scratch': {
    photo: { hit: 0, total: 12 },
    perClass: { 균열: { found: 0, missed: 13, false: 6 }, 얼룩: { found: 0, missed: 6, false: 3 } },
    pretrained: { used: false, reason: 'file_missing' },
  },
  'dense-moderate': {
    photo: { hit: 10, total: 12 },
    perClass: { 균열: { found: 8, missed: 5, false: 4 }, 얼룩: { found: 3, missed: 3, false: 2 } },
    pretrained: { used: true, reason: null },
  },
};

/** 사진의 판정과 정답 위치의 일치 여부는 별개입니다. 없는 위치를 잘못 표시해도 불량으로 판정할 수 있습니다. */
export function savedDetectionFacts(scene: DenseScene) {
  const { total, hit } = DETECTION[scene].photo;
  return {
    split: 'val',
    total: 24,
    defects: total,
    missed: scene === 'dense-moderate' ? 0 : 1,
    missedLocations: total - hit,
    overcalls: null,
  } satisfies ValidationFacts;
}

export function denseSceneOf(record: string[] | undefined): DenseScene | null {
  return DENSE_SCENES.find((s) => record?.includes(s)) ?? null;
}

const recallOf = (n: SceneNumbers) => {
  let hit = 0;
  let total = 0;
  for (const c of Object.values(n.perClass)) {
    hit += c.found;
    total += c.found + c.missed;
  }
  const rate = (h: number, t: number) => (t > 0 ? h / t : null);
  return {
    photo: { ...n.photo, rate: rate(n.photo.hit, n.photo.total) },
    object: { hit, total, rate: rate(hit, total) },
  };
};

/** 서버 localization_gate.policy와 같은 사유: 위치를 충분히 찾지 못함 → 처음부터 학습 → 근거 부족 */
function reasonOf(n: SceneNumbers): string {
  const { object } = recallOf(n);
  if (object.hit <= object.total * 0.1) return 'insufficient_localization';
  return n.pretrained.used ? 'miss_bound_exceeded' : 'scratch_initialization';
}

/** 검출 결과 응답 (GET /models/{id}/results의 검출 평가) */
export function denseDetectionEvaluation(
  scene: DenseScene,
  dataset: DetectionDataset,
): DetectionEvaluation {
  const n = DETECTION[scene];
  const size = { width: 1000, height: 750 };
  const mistakes = dataset.photos.slice(0, 3).map((p, i) => ({
    photoId: p.id,
    name: p.file,
    ...size,
    missed: [{ cls: '긁힘', x: 560 + i * 20, y: 420, w: 120, h: 60, confidence: null }],
    false:
      scene === 'dense-scratch' && i > 0
        ? []
        : [
            { cls: '찍힘', x: 120, y: 140 + i * 40, w: 70, h: 64, confidence: 0.41 },
            { cls: '긁힘', x: 300, y: 520, w: 150, h: 40, confidence: 0.37 },
          ],
  }));
  return {
    split: 'val',
    usedForSelection: true,
    totalPhotos: 24,
    defectivePhotos: n.photo.total,
    photosWithMatchedDefect: n.photo.hit,
    perClass: n.perClass,
    trainingOptions: { pretrained: n.pretrained.used },
    validationRecall: recallOf(n),
    pretrainedWeights: n.pretrained,
    mistakes,
  };
}

/** 영역 분할 결과에 같은 계약 값을 얹는다. 새 기본 학습처럼 시험 사진 없이 검증 사진만 있다. */
export function withDenseSegmentation(
  results: SegmentationResults,
  scene: DenseScene,
): SegmentationResults {
  const n = SEGMENTATION[scene];
  const hits = n.photo.hit;
  let given = 0;
  const photos = results.photos.map((p) => {
    const perClass = Object.fromEntries(
      Object.entries(p.perClass).map(([cls, c]) => {
        const found = p.defective && given < hits ? 1 : 0;
        return [cls, { ...c, found, missed: p.defective ? (found ? 1 : 2) : 0 }];
      }),
    );
    if (p.defective && given < hits) given += 1;
    return { ...p, split: 'val' as const, perClass };
  });
  return {
    ...results,
    photos,
    perClass: Object.fromEntries(
      Object.entries(n.perClass).map(([cls, c]) => [
        cls,
        { ...c, intersection: 0, union: 0, pixelIoU: c.found > 0 ? 0.31 : 0 },
      ]),
    ),
    validationRecall: recallOf(n),
    pretrainedWeights: n.pretrained,
  };
}

/** 검출·분할의 자동 합격 근거 (서버 localization_gate + 현장 근거 없음): 늘 보류에서 시작한다 */
export function denseEvidence(
  task: 'location' | 'segmentation',
  scene: DenseScene,
  target: number,
  modelId: string | null,
  saved?: ValidationFacts,
): PassEvidence {
  const n = task === 'location' ? DETECTION[scene] : SEGMENTATION[scene];
  const reason = reasonOf(n);
  return {
    modelId,
    threshold: 0.5,
    reason,
    override: null,
    missRateTarget: target,
    defects: 0,
    misses: 0,
    upper95: null,
    needed: reason === 'miss_bound_exceeded' ? fieldNeeded(0, 0, target) : null,
    onlyGood: false,
    targetReviewShare: null,
    reviewRanking: [],
    validation: { defects: saved?.defects ?? 0, misses: saved?.missed ?? 0 },
    field: null,
    verified: false,
    closedAgainReason: null,
  };
}
