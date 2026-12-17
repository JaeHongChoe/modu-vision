import type { Rotated } from '../domain/rotated';

/** 회전 박스 모델의 결과·판정. 서버 계약: docs/rebuild/oriented-detection.md. */

/** 회전 박스 모델의 평가 곡선 지표 (서버 oriented_metrics.summarize). 위치는 검출 후보 중심이 정답 안이거나 회전 IoU 0.1 이상. */
export interface OrientedBudgetRow {
  /** 사진당 허용한 오검출 수 */
  budget: number;
  threshold: number | null;
  falsePerPhoto: number;
  pointingRecall: number | null;
  iou50Recall: number | null;
  matched: number;
  meanRotatedIoU: number | null;
  /** 각도 오차: 위치가 맞고 정답 축이 정의된 쌍의 수, 중앙값, 90번째 백분위 (도, 180° 주기) */
  angleCount: number;
  angleMedian: number | null;
  angleP90: number | null;
}

export interface OrientedMetrics {
  photos: number;
  truthBoxes: number;
  budgets: OrientedBudgetRow[];
  /** inspection_policy: 후보는 검사 정책의 점수 하한을 통과한 것만 센다 */
  candidateFloor?: string;
}

/** 축 정렬 판정: 부품이 하나이고 길쭉하며 확신이 충분할 때만 ALIGNED. mode는 항상 axis(수평 정렬)다. */
export interface AlignmentVerdict {
  verdict: 'ALIGNED' | 'REVIEW';
  mode?: 'axis';
  angle?: number;
  confidence?: number;
  /** one_part_required, ambiguous_axis, direction_unverified */
  reason?: string;
}

/** 회전 후보 하나 (원본 픽셀). 점수는 검출 확신도이며 각도 오차를 보정한 확률이 아니다. */
export interface OrientedCandidate {
  cls: string;
  confidence: number | null;
  /** 축 확신도: 회귀 벡터의 길이를 1에서 자른 값 (보정된 확률이 아니다). 잘린 박스는 0 */
  axisConfidence: number | null;
  /** 부호 있는 머리 점수 (방향 있음 프로젝트). 검증되지 않은 값이다. */
  headScore: number | null;
  rotated: Rotated;
}

/** 새 사진 한 장의 회전 박스 판정 */
export interface OrientedJudgment {
  /** 수평 축 정렬 판정. 정방향(머리·꼬리까지 맞춘 방향)이 아니다. */
  alignment: AlignmentVerdict | null;
  /** 방향 있음 프로젝트의 정방향 판정. 방향 있음이 꺼져 있으면 null. 360° 정방향 자동 보정은 승인되지 않았다. */
  upright: AlignmentVerdict | null;
  /** 표시 한도를 넘어 서버가 후보 일부만 보냈을 때 참입니다. */
  limitReached?: boolean;
  candidates: OrientedCandidate[];
}

/** 수평으로 정렬한 원본 해상도 PNG. 머리·꼬리는 구별하지 않았다. */
export interface AlignedCrop {
  blob: Blob;
  /** 서버가 잰 축 각도(도)와 확신 (X-Axis-Angle, X-Axis-Confidence) */
  angle: number | null;
  confidence: number | null;
}
