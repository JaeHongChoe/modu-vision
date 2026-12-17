import type { ValidationFacts } from './generated';
import type { PassEvidence } from './passEvidence';

export type AnomalyRole = 'good' | 'defect';
export type AnomalyVerdict = 'OK' | 'NG' | 'REVIEW';
export type SuspensionReason =
  | 'insufficient_good_score_variation'
  | 'calibration_processing_failed'
  | 'miss_bound_exceeded'
  | 'independent_defect_missed'
  | 'no_independent_defect_check'
  | 'calibration_defect_missed';

export interface AnomalyReadiness {
  total: number;
  train: number;
  calibrationGood: number;
  defects: number;
  ready: boolean;
  /** 준비되지 않은 이유의 code (예: not_enough_good_groups) */
  code?: string | null;
  reason: string | null;
  warnings: string[];
  /** warnings와 같은 순서의 code (예: no_defect_validation). 이전 서버는 주지 않는다. */
  warningCodes?: string[];
  /** 서버가 센 역할별 사진 수. 있으면 칸을 서버에서 쪽으로 나눠 받는다. */
  roleCounts?: { good: number; defect: number; unlabeled: number };
}

export interface AnomalyCounts {
  good: number;
  defects: number;
  flaggedGood: number;
  missedDefects: number;
  processingFailures: number;
}

export interface OverrideInput {
  releaseRevision?: string;
  expectedRegionRevision?: number;
  enabled: boolean;
  writtenReason?: string;
  reason: SuspensionReason;
  threshold: number;
}

export interface AutoOkOverride extends OverrideInput {
  modelId: string;
  actor: string;
  at: number;
}

export interface AnomalyPhoto {
  photoId: string;
  name: string;
  label: AnomalyRole;
  split: 'test' | 'val';
  score: number | null;
  verdictAtThreshold: AnomalyVerdict;
  verdict: AnomalyVerdict;
  originalUrl: string | null;
  heatmapUrl: string | null;
  /** 어댑터가 채운다: 사진 id로 만든 섬네일·크게 보기 주소 (사진을 지웠으면 없음) */
  thumbnailUrl?: string;
  previewUrl?: string;
}

/** 이상 점수의 두 경계. 이전 모델은 threshold 하나만 사용한다. */
export interface AnomalyThresholds {
  policyVersion?: number;
  passThreshold?: number | null;
  /** null이면 자동 불합격이 없다. 없는 필드와 구별한다. */
  failThreshold?: number | null;
  onlyGoodCalibration?: boolean;
}

export interface AnomalyResults extends AnomalyThresholds {
  evaluationFacts?: ValidationFacts | null;
  modelId: string;
  threshold: number;
  calibration: AnomalyCounts & {
    threshold: number;
    warning: string | null;
    /** warning의 code (no_valid_defect_scores). 이전 서버는 주지 않는다. */
    warningCode?: string | null;
  };
  calibrationAtThreshold: AnomalyCounts;
  independent: AnomalyCounts;
  independentParts: AnomalyCounts & { missRateUpper95: number | null };
  reason: SuspensionReason | null;
  autoOkOverride: AutoOkOverride | null;
  photos: AnomalyPhoto[];
  /** 어댑터가 채운다: 위험 상한을 계산하는 정책(3판)이거나 양품만으로 정한 모델의 근거. 이전 모델은 없음 */
  passEvidence?: PassEvidence | null;
  /** passEvidence가 요청한 모델에 지금 목표를 적용한 운영 근거다 (프로젝트 상세의 값보다 먼저 쓴다) */
  passEvidenceCurrent?: boolean;
}

export interface AnomalyPrediction extends AnomalyThresholds {
  score: number | null;
  verdict: AnomalyVerdict;
  threshold: number | null;
  reason: SuspensionReason | 'model_evidence_unavailable' | null;
  autoOkOverride: AutoOkOverride | null;
  heatmapUrl: string | null;
  width?: number;
  height?: number;
  regions: { x: number; y: number; w: number; h: number; pixels: number }[];
  processingError?: string;
}
