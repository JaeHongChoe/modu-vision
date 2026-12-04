import type { RegionReview } from './generated';
import type { Reading } from './reading';

export type { RegionReview };

/** 폴더 검사 화면 계약. 서버 계약은 docs/rebuild/api-v2.md "확인하고 쓰기 · 검사 레시피". */

export type InspectionState =
  | 'accepted'
  | 'running'
  | 'paused'
  | 'stopping'
  | 'completed'
  | 'aborted'
  | 'failed'
  | 'needs_review';
export type InspectionVerdict = 'OK' | 'NG' | 'REVIEW';
/** inspection: 합격/불합격/재검, sorting: 종류 분류(정상 이름표가 없는 분류기) */
export type InspectionMode = 'inspection' | 'sorting';

/** 접수 시점에 고정된 판정 기준 (이전 검사에서 기록되지 않은 값은 null) */
export interface InspectionPolicy {
  reviewThreshold: number;
  defectThreshold: number | null;
  normalLabel: string | null;
  /** 이상 영역: 접수 시점에 자동 합격을 보류했는가 */
  automaticPassSuspended: boolean | null;
  /** 판정에 쓴 모델을 학습한 시각 (UTC ISO) */
  modelCreatedAt: string | null;
  autoOkOverride: {
    modelId: string;
    enabled: boolean;
    reason: string;
    threshold: number;
    actor: string;
    at: number;
  } | null;
}

export interface InspectionRun {
  id: string;
  modelId: string;
  mode: InspectionMode;
  classes: string[];
  state: InspectionState;
  total: number;
  processed: number;
  /** 최종 판정별 수 (inspection: OK/NG/REVIEW, sorting: 종류별). 재검 대기 사진은 REVIEW로 센다. */
  counts: Record<string, number>;
  /** 사람이 아직 확정하지 않은 재검 수 */
  reviewCount: number;
  /** 접수한 시각 (UTC ISO). 이전 검사는 null */
  createdAt: string | null;
  /** 서버에 등록된 입력 폴더 이름. 사진을 올린 검사는 null */
  folder: string | null;
  /** 올린 사진 수. 폴더 검사는 null */
  uploadedCount: number | null;
  /** 확정·되돌리기를 보낼 때 함께 보낸다. 검사 기준이 바뀌면 달라진다. */
  policyRevision: string;
  /** 이 검사가 쓴 판정 기준. 기록이 없으면 null */
  policy: InspectionPolicy | null;
  /** 폴더 감시(실시간 검사)의 접수 설정. 폴더 검사·사진 올리기는 없다. */
  watch?: WatchSettings | null;
  /** 감시: 안정화·재시도·추론을 기다리는 파일 수 */
  queueLength?: number;
  /** 이전 판정을 이어받았지만 근거가 바뀌어 사람이 다시 봐야 하는 사진 수 */
  needsReviewCount?: number;
  /** 검사 당시 자동 합격이 보류였는가. 정책 기록이 없는 이전 검사는 null */
  automaticPassHeld?: boolean | null;
  /** 보류 때문에 재검으로 간 사진 수 (이후 확정과 무관). 알 수 없으면 null */
  heldGoodReviewCount?: number | null;
  /** 보관한 시각. 보관하지 않았으면 null/없음 (검사 목록 행에 있다) */
  archivedAt?: string | null;
  /** 삭제한 시각. 삭제 기록이면 값이 있고 사진 판정 파일은 없다 */
  deletedAt?: string | null;
}

/** 검사 목록의 보관 상태 필터. 서버 기본은 available(보관 전 + 보관함). */
export type InspectionArchiveFilter = 'available' | 'active' | 'archived' | 'deleted' | 'all';

/** 폴더 감시 접수 방식: 기본(크기·시각이 멈춘 뒤), 이름 바꾸기(임시 이름→최종 이름), 완료 표시(.ready 파일) */
export type ArrivalMode = 'settled' | 'rename' | 'marker';

export interface WatchSettings {
  folder: string;
  publication: ArrivalMode;
  quietSeconds: number;
  maxAttempts: number;
  temporaryPattern: string;
  /** 합격·불합격·재검 하위 폴더로 복사할 등록 출력 폴더 */
  copyTo: string | null;
}

export interface InspectionFolders {
  input: string[];
  output: string[];
}

export type InspectionSource =
  { kind: 'folder'; folder: string } | { kind: 'upload'; files: File[] };

/** 패치 모델이 찾은 검사 후보 (원본 사진 픽셀 좌표). 후보 안에 정상 배경이 들어갈 수 있다. */
export interface PatchCandidate {
  x: number;
  y: number;
  width: number;
  height: number;
  /** 양성 셀 합집합의 픽셀 수 */
  area: number;
  /** 이 후보의 가장 높은 점수 (0~1) */
  peakScore: number;
}

export interface InspectionBox {
  cls?: string;
  x: number;
  y: number;
  w: number;
  h: number;
  confidence?: number;
}

/** 이전 검사에서 사람이 내린 판정을 같은 근거로 이어받은 기록 (원래 판정자와 시각) */
export interface CarriedDecision {
  sourceRun: string;
  decision: string;
  reviewer: string | null;
  reviewedAt: string | null;
}

/** 검사한 사진 한 장 (서버 행). 모르는 필드는 비어 있다. */
export interface InspectionRow {
  id: number;
  name: string;
  /** 기계 판정. 종류 분류에서는 비어 있을 수 있다 (예측한 종류가 곧 답) */
  verdict: InspectionVerdict | null;
  prediction?: string;
  confidence?: number | null;
  score?: number | null;
  /** 판정에 쓴 기준 (검출·영역 분할·이상 영역). 분류 행에는 없다. */
  threshold?: number | null;
  /** 재검이 된 이유의 code (예: low_confidence, too_large) */
  reason?: string | null;
  /**
   * 서버가 매긴 불량 가능성 (분류: 양품 예측이면 1 − 확신도, 불량 예측이면 확신도, 이상 영역: 점수).
   * null은 점수가 없어 사람이 꼭 봐야 하는 사진(처리 오류 등), 없음(undefined)은 이전 서버다.
   */
  defectScore?: number | null;
  /** 사람이 확정한 값. 확정하지 않았으면 null */
  decision: string | null;
  reviewer: string | null;
  reviewedAt: string | null;
  boxes?: InspectionBox[];
  regions?: InspectionBox[];
  heatmapUrl?: string | null;
  /** 영역 분할의 예측 마스크 PNG */
  overlayUrl?: string | null;
  /** 이 사진의 확정 기록 번호. 확정·되돌리기를 보낼 때 그대로 보낸다 (성공하면 1 늘어난다). */
  decisionRevision: number;
  /** 서버가 줄인 사진 (긴 변 256 px) */
  thumbnailUrl?: string;
  /** 크게 볼 사진 (긴 변 2048 px, 원본 그대로) */
  previewUrl?: string;
  /** 같은 크기에 찾은 상자·영역·점수 분포를 겹쳐 그린 사진 */
  overlayPreviewUrl?: string;
  /** 처리하지 못한 이유 */
  processingError?: string;
  /** 이전 검사의 판정을 근거가 같아 이어받았다면 그 검사의 번호. 직접 판정이면 null */
  decisionSourceRun?: string | null;
  /**
   * 이어받은 판정 {sourceRun, decision, reviewer, reviewedAt} (서버 carriedDecision). 직접 판정이면 null.
   * 행에 이 값이 없는 서버는 decisionSourceRun과 행의 decision·reviewer·reviewedAt으로 같은 값을 만든다 (carriedDecisionOf).
   */
  carriedDecision?: CarriedDecision | null;
  /** 이전 판정을 이어받았지만 근거가 바뀌어 사람이 다시 판정해야 한다 (검사가 끝나지 않고 복사할 수 없다) */
  needsReview?: boolean;
  /** 이 사진의 판정 근거 해시 */
  evidenceHash?: string | null;
  /** 찾은 영역(후보·영역·상자 순서)마다의 확인·해제 기록 */
  regionDecisions?: RegionReview[];
  /** 문자 읽기: 영역마다 읽은 글자, 문자별 신뢰도, 영역별 판정 */
  readings?: Reading[];
  /** 실험용 패치 모델이 찾은 검사 후보. 이 값이 있으면 패치 모델의 결과다. */
  candidates?: PatchCandidate[];
  width?: number;
  height?: number;
  /**
   * 현장 근거의 배정 (서버 fieldAssignment). stream이 audit이면 자동 합격을 연 뒤 무작위로 뽑은 표본이다.
   * 그 밖의 값(당시 합격 여부 등)은 화면이 쓰지 않는다: 표본의 모델 판정을 다른 사진보다 드러내지 않는다.
   */
  fieldAssignment?: { stream?: 'held' | 'audit' | 'unsampled' | (string & {}) } | null;
}

/** 확정·되돌리기에 쓰는 서버 기록 번호. 오래되면 서버가 409로 거절한다. */
export interface DecisionGuard {
  /** 행의 decisionRevision */
  revision: number;
  /** 검사의 policyRevision */
  policyRevision: string;
}

export interface InspectionRowPage {
  items: InspectionRow[];
  /** 다음 쪽을 받을 때 after에 넣는다. 없으면 끝 */
  nextCursor: number | null;
}

export interface InspectionRowQuery {
  verdict?: InspectionVerdict;
  /** defect: 점수가 없는 사진(사람이 꼭 봐야 함) → defectScore 큰 순 → 번호 순. 기본은 번호 순 */
  order?: 'id' | 'defect';
  after?: number;
  limit?: number;
}

export interface InspectionCopy {
  folder: string;
  snapshot: string;
}

export const isActiveRun = (s: InspectionState): boolean =>
  s === 'accepted' || s === 'running' || s === 'paused' || s === 'stopping';
