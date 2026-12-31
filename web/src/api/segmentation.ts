import type {
  InspectionRefusal,
  PretrainedWeights,
  ValidationFacts,
  ValidationRecall,
} from './generated';
/** 영역 분할(결함 영역 칠하기) 화면 계약. 서버 계약은 docs/rebuild/api-v2.md "영역 분할 화면 계약". */
import type { SynthesisCounts, SynthesisSettings } from '../domain/synthesis';

export type SegmentationVerdict = 'OK' | 'NG' | 'REVIEW';

/** 사진 한 장의 마스크 상태. 픽셀 0은 배경, n은 classes[n-1]이다. */
export interface MaskInfo {
  revision: number;
  /** 사람이 확인했다 (결함이 없다고 확인한 사진도 포함) */
  reviewed: boolean;
  /** 이 마스크에 쓰인 결함 종류 (순서가 픽셀 값을 정한다) */
  classes: string[];
  /** 실제로 남은 영역만 센다. 이전 서버는 주지 않을 수 있다. */
  defectPixels?: Record<string, number>;
  width: number;
  height: number;
  /** 단일 채널 PNG (원본과 같은 크기) */
  maskUrl: string;
  /** LabelMe JSON 내보내기 주소. 확인하지 않은 사진은 서버가 409 mask_unreviewed로 거절한다. */
  labelMeUrl?: string;
}

/** 사진 한 장의 라벨 내보내기 형식: 인덱스 PNG(픽셀 0은 배경) 또는 LabelMe JSON */
export type MaskExportFormat = 'png' | 'labelme';

export interface MaskExport {
  blob: Blob;
  filename: string;
}

/** 마스크 편집 한 획. 좌표는 원본 픽셀, 왼쪽 위가 (0,0). cls가 null이면 배경으로 지운다. */
export interface MaskStroke {
  kind: 'polygon' | 'brush' | 'rectangle';
  cls: string | null;
  points: [number, number][];
  /** brush의 지름(원본 픽셀) */
  diameter?: number;
}

export interface MaskEdit {
  pngBase64?: string;
  maskClasses?: string[];
  revision: number;
  reviewed: boolean;
  /** current: 서버에 있는 마스크 위에 더한다. empty: 빈 마스크에서 다시 그린다. */
  base: 'empty' | 'current';
  strokes: MaskStroke[];
}

export interface SegmentationReadiness {
  ready: boolean;
  code: string | null;
  reason: string | null;
  warnings: { cls: string; count: number }[];
  reviewed: number;
  total: number;
  /** 결함 종류별로 그 종류가 칠해진 확인 사진 수 */
  photosPerClass: Record<string, number>;
  train: number;
  val: number;
  test: number;
}

export interface SegmentationRegion {
  cls: string;
  x: number;
  y: number;
  w: number;
  h: number;
  area: number;
  /** 모델이 예측한 영역에만 있다 */
  confidence?: number;
}

export interface SegmentationClassResult {
  found: number;
  missed: number;
  false: number;
  intersection: number;
  union: number;
  /** 합친 픽셀이 없으면 null */
  pixelIoU: number | null;
}

export interface SegmentationPhoto {
  photoId: string;
  name: string;
  split: 'val' | 'test';
  /** 정답 마스크에 결함이 있는 사진 */
  defective: boolean;
  /** 영역을 찾으면 그중 최대 확률(0~1), 없으면 판정 계산용 0 */
  score: number;
  /** 보류 전 판정 */
  verdictAtThreshold: SegmentationVerdict;
  /** 실제 판정 (자동 합격을 보류하면 합격이 재검이 된다) */
  verdict: SegmentationVerdict;
  perClass: Record<string, Omit<SegmentationClassResult, 'pixelIoU'>>;
  /** 정답에는 있지만 모델이 찾지 못한 영역 */
  missedRegions: SegmentationRegion[];
  /** 모델이 표시했지만 정답에 없는 영역 */
  falseRegions: SegmentationRegion[];
  /** 어댑터가 채운다 (사진 id로 만든 주소) */
  thumbnailUrl?: string;
  previewUrl?: string;
  /** 학습 입력 기록에 보관된 정답 마스크의 종류 순서. 예측 마스크 순서와 다를 수 있다. */
  truthMaskClasses?: string[] | null;
  originalUrl?: string;
  /** 정답 마스크 PNG */
  maskUrl?: string;
  /** 원본 크기. 이전 학습의 결과에는 null이다. */
  width?: number | null;
  height?: number | null;
  /** 예측 마스크의 픽셀 n이 가리키는 종류 */
  maskClasses?: string[] | null;
  /** 모델이 찾은 영역의 투명 PNG (긴 변 2560 이하, 원본 비율). 이전 학습의 결과에는 null이다. */
  predictionUrl?: string | null;
  /** 정답과 대응된 모델의 예측 영역. 이전 학습의 결과에는 null이다. */
  foundRegions?: SegmentationRegion[] | null;
}

export interface SegmentationResults {
  manifestDigest?: string | null;
  legacyModel?: boolean;
  evaluationFacts?: ValidationFacts | null;
  modelId: string;
  /** true: 학습 뒤에 사진이나 마스크가 바뀌었다. 숫자는 학습 때의 사진 기준이다. */
  stale: boolean;
  /** 판정 기준 (0~1). 영역의 확률이 이 값 이상이면 불합격 */
  threshold: number;
  passEvidence: {
    defectiveValidationPhotos: number;
    falsePasses: number;
    zeroMissUpper95AtFixedThreshold: number | null;
    /** false이면 서버가 자동 합격을 보류하고 합격이 될 사진을 재검으로 보낸다 */
    allowAutomaticPass: boolean;
  };
  perClass: Record<string, SegmentationClassResult>;
  photos: SegmentationPhoto[];
  /** 결함 생성으로 학습했다면 그 설정과 서버가 센 사진 수 */
  synthesis?: SynthesisSettings | null;
  synthesisCounts?: SynthesisCounts | null;
  /** 검증 재현율 (사진 단위, 영역 단위). 이전 서버는 없다 */
  validationRecall?: ValidationRecall | null;
  recallFirstSorting?: {
    defects: number;
    good: number;
    goodSaved: number;
    threshold: number;
  } | null;
  /** 사전 학습 파일을 썼는지와 쓰지 못한 이유. 이전 서버는 없다 */
  pretrainedRequired?: boolean;
  /** 검출·분할: 이 모델로 검사할 수 없는 이유 (서버 localization_gate.inspection_refusal). null이면 검사할 수 있다 */
  inspectionRefusal?: InspectionRefusal | null;
  pretrainedWeights?: PretrainedWeights | null;
}

export interface SegmentationPrediction {
  width: number;
  height: number;
  regions: SegmentationRegion[];
  threshold: number;
  verdictAtThreshold: SegmentationVerdict;
  verdict: SegmentationVerdict;
  reason?: string | null;
  /** 예측 마스크의 투명 PNG */
  overlayUrl: string;
}

/** 저장된 마스크에 칠한 영역이 있는가. 픽셀 수를 주지 않는 이전 서버이면 쓰인 종류로 본다. */
export const hasAreas = (mask: MaskInfo | undefined): boolean =>
  mask?.defectPixels
    ? Object.values(mask.defectPixels).some((n) => n > 0)
    : Boolean(mask?.classes.length);
