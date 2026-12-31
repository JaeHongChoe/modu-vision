import type { AnomalyThresholds } from './anomaly';
import type {
  AppliedInspectionRegion,
  DuplicateFrames,
  InspectionInput,
  InspectionModelSwitch,
  InspectionStatus,
  PassCriterion,
  RegionReview,
  ReplacedPhotos,
  SettlementState,
} from './generated';
import type { SeenRecord } from '../domain/seenRecord';
import type { Reading } from './reading';

export type { RegionReview, SettlementState };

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
/** inspection: 합격/불합격/재검, sorting: 종류 분류(양품 이름표가 없는 분류기) */
export type InspectionMode = 'inspection' | 'sorting';

/** 접수 시점에 고정된 판정 기준 (이전 검사에서 기록되지 않은 값은 null) */
export interface InspectionPolicy {
  reviewThreshold: number;
  defectThreshold: number | null;
  normalLabel: string | null;
  /** 이상 영역: 접수 시점에 자동 합격을 보류했는가 */
  automaticPassSuspended: boolean | null;
  /** 검사 접수 시점에 운영 모델의 자동 불합격이 중지되었는가 */
  automaticRejectHeld?: boolean | null;
  /** 판정에 쓴 모델을 학습한 시각 (UTC ISO) */
  modelCreatedAt: string | null;
  passCriterion?: PassCriterion;
  autoOkOverride: {
    writtenReason?: string;
    modelId: string;
    enabled: boolean;
    reason: string;
    threshold: number;
    actor: string;
    at: number;
  } | null;
}

/**
 * measured: 처리한 사진으로 잰 속도, estimating: 아직 근거가 부족함, idle: 실시간 검사에 기다리는 사진이 없음.
 * 사진 올리기·폴더 검사의 waiting은 남은 사진 수, 실시간 검사는 처리를 기다리는 파일 수다.
 */
export interface InspectionPace {
  elapsedSeconds?: number | null;
  photosPerMinute?: number | null;
  remainingSeconds?: number | null;
  waiting?: number | null;
  basis: 'measured' | 'estimating' | 'idle';
}

export interface InspectionRun {
  /** 합격을 취소했지만 아직 양품으로 나갈 수 있다는 서버의 문장. 화면은 domain/withdrawal.ts를 거쳐서만 읽는다. */
  passCopyWarning?: InspectionStatus['passCopyWarning'];
  correctionWarning?: InspectionStatus['correctionWarning'];
  uncheckedRejects?: InspectionStatus['uncheckedRejects'];
  /** 실시간 검사는 가장 최근 묶음에 적용한 규칙입니다. 각 사진은 자신의 접수 시점을 따릅니다. */
  appliedRegion?: AppliedInspectionRegion | null;
  /** 결과를 지금 저장할 수 없어 기다린다. 저장할 수 있게 되면 서버가 이어서 한다. */
  waitsForFile?: InspectionStatus['waitsForFile'];
  /** 사람이 불합격으로 판정한 사진의 번호에 이제 다른 사진이 있다 (검사 하나를 읽을 때만) */
  displacedRejects?: InspectionStatus['displacedRejects'];
  /** 그 사진의 전체 장수 (목록은 최근 것만 담는다) */
  displacedRejectCount?: InspectionStatus['displacedRejectCount'];
  id: string;
  modelId: string;
  /** 검사 내용에 함께 저장한 이름. 목록의 현재 이름과 다를 수 있다. */
  modelDisplayName?: string | null;
  mode: InspectionMode;
  classes: string[];
  state: InspectionState;
  total: number;
  processed: number;
  /** 최종 판정별 수 (inspection: OK/NG/REVIEW, sorting: 종류별). 재검 대기 사진은 REVIEW로 센다. */
  counts: Record<string, number>;
  /** 종류 분류의 counts.NG 중 처리 불가 사유를 남기고 불합격으로 마감한 사진 */
  closedFailureCount?: number | null;
  /** 사람을 기다리는 재검 수: 아직 판정하지 않은 사진과 두 번째 사람이 확인하지 않은 합격 */
  reviewCount: number;
  /** reviewCount 가운데 두 번째 사람의 확인만 남은 합격. 그 사진이 일반 재검으로 나오는 검사자에게는 오지 않는다. */
  unconfirmedPassCount?: number | null;
  /** 사진이 화면에 나온 지 1초 안에 판정한 장수 (두 번째 확인 포함) */
  quickDecisionCount?: number | null;
  /** reviewCount 가운데 합격으로 판정했지만 다른 사람이 같은 사진에 준 불합격으로 보류한 사진. 그 사람만 끝낼 수 있다. */
  othersRejectCount?: number | null;
  /** 사진 없이 남아 사람이 처리 완료로 닫은 기록 수. counts.REVIEW와 processed에 그대로 들어 있고 reviewCount에는 없다. */
  handledCount?: number;
  /** 합계가 그대로여도 다른 사람이 확인하거나 처리 완료로 닫은 기록이 있으면 달라지는 검사별 변경 번호 */
  decisionVersion?: number;
  /** 검사 상세에서 같은 판정에 두 번째 확인이 추가되면 달라지는 이력 번호 */
  secondCheckVersion?: number | null;
  /** 현재 판정과 표본 기준에 해당하는 사진만 집계한다. 과거 차수는 보고서 이력에서 따로 본다. */
  secondChecks?: {
    pending: number;
    agreed: number;
    disagreed: number;
    unmatched: number;
  } | null;
  /** 함께 쓰기에서 판정 권한이 있는 사람에게만 검사 상세에 현재 맡은 사진 번호를 보낸다. */
  reviewClaims?: Record<string, 'mine' | 'other'> | null;
  /** 접수한 시각 (UTC ISO). 이전 검사는 null */
  createdAt: string | null;
  /** 서버에 등록된 입력 폴더 이름. 사진을 올린 검사는 null */
  folder: string | null;
  /** 이 검사를 시작한 입력 폴더 등록에 딸린 복사 폴더의 지금 이름. 서버가 등록 번호로 찾으며, 알 수 없으면 null */
  ownOutput?: string | null;
  ownOutputMark?: string | null;
  /** 올린 사진 수. 폴더 검사는 null */
  uploadedCount: number | null;
  /** 확정·되돌리기를 보낼 때 함께 보낸다. 검사 기준이 바뀌면 달라진다. */
  policyRevision: string;
  /** 이 검사가 쓴 판정 기준. 기록이 없으면 null */
  policy: InspectionPolicy | null;
  /** 폴더 감시(실시간 검사)의 접수 설정. 폴더 검사·사진 올리기는 없다. */
  watch?: WatchSettings | null;
  modelSwitches?: InspectionModelSwitch[] | null;
  stopNumber?: number | null;
  stopReason?: string | null;
  /** 비운영 검사: 운영 모델이 아닌 모델로 한 일회 검사. 결과는 현장 근거가 되지 않는다. */
  trial?: boolean;
  /** 감시: 안정화·재시도·추론을 기다리는 파일 수 */
  queueLength?: number;
  /** 완료 표시 전이라 위 대기열에 들어가지 않은 파일 수. 폴더를 다 읽지 못한 때는 알 수 없다. */
  waitingForMarker?: number | null;
  duplicateFrames?: DuplicateFrames | null;
  /** 검사하기 전에 같은 이름의 새 사진으로 바뀐 사진. 재검과 처리한 수에도 들어 있지만 검사한 것은 아니다. */
  replacedPhotos?: ReplacedPhotos | null;
  /** 진행 중인 검사의 처리 속도와 남은 시간 (서버가 잰 값, backend/api/v2/progress_estimate.py) */
  pace?: InspectionPace | null;
  /** 판정 근거가 달라졌거나 더는 유효하지 않아 사람이 다시 봐야 하는 사진 수 */
  needsReviewCount?: number;
  /** 재검토 대상 중 사진을 볼 수 없거나 기록이 답을 받지 않아 아무도 판정할 수 없는 사진 수. 결과 복사를 막지 않는다 */
  undecidableReviewCount?: number | null;
  /** 재검토 대상 중 이전 버전이 원본을 온전히 읽지 못해 판정을 쓸 수 없는 사진 수 */
  invalidatedReviewCount?: number;
  /** 재검토 대상 중 모델의 학습·평가 사진에 문제가 있어 원본을 직접 확인할 사진 수 */
  modelInputReviewCount?: number;
  /** 검사 당시 자동 합격이 보류였는가. 정책 기록이 없는 이전 검사는 null */
  automaticPassHeld?: boolean | null;
  /** 보류 때문에 재검으로 간 사진 수 (이후 확정과 무관). 알 수 없으면 null */
  heldGoodReviewCount?: number | null;
  /** 접수 뒤 중지된 경우를 포함하여, 중지 때문에 재검으로 간 사진 수 */
  heldRejectReviewCount?: number | null;
  /** 보관한 시각. 보관하지 않았으면 null/없음 (검사 목록 행에 있다) */
  archivedAt?: string | null;
  /** 보관 후에도 현장 근거와 표본 확인에 필요한 재검을 대기 목록에 둔다. */
  pendingFieldReview?: boolean;
  /** 삭제한 시각. 파일 정리가 끝나지 않았더라도 검사는 다시 열 수 없다. */
  deletedAt?: string | null;
  cleanupPending?: boolean;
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
  /** 양불 판정 또는 분류한 종류에 따라 하위 폴더로 복사할 등록 폴더 */
  copyTo: string | null;
}

export interface InspectionFolders {
  inputMarks?: Record<string, string>;
  outputMarks?: Record<string, string>;
  input: string[];
  /** 입력 폴더마다 경로(관리자에게만), 열 수 있는지, 학습 사진을 가져온 폴더인지. 이전 서버에는 없다. */
  inputs?: InspectionInput[];
  output: string[];
  outputNames?: Record<string, string>;
  /** 지금 사본을 넣지 않는 판정별 복사 폴더와 까닭. 모두 넣을 수 있으면 서버가 보내지 않는다. */
  outputHolds?: Record<string, 'no_answer' | 'unconfirmed' | 'missing' | 'other'>;
}

/** 결과 확인·검사 시작·패키지에서 사용자가 확인한 모델과 프로젝트 설정. */
export interface InspectionChoice {
  modelId: string | null;
  trial: boolean;
  revision?: string;
}

export function sameInspectionChoice(expected: InspectionChoice, current: InspectionChoice) {
  return (
    expected.modelId === current.modelId &&
    expected.trial === current.trial &&
    (!expected.revision || expected.revision === current.revision)
  );
}

export type InspectionSource =
  | { kind: 'folder'; folder: string; folderMark?: string | undefined }
  | { kind: 'upload'; files: File[] };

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
export interface InspectionRow extends AnomalyThresholds {
  /** 이 사진의 합격을 취소했지만 아직 양품으로 나갈 수 있다는 서버의 문장 (domain/withdrawal.ts) */
  passCopyWarning?: string | null;
  correctionWarning?: string | null;
  /** 감시 중 기준이 바뀌어도 이 사진에 실제로 적용한 모델과 양품 이름표입니다. */
  modelId?: string | null;
  appliedNormalLabel?: string | null;
  heldModelGood?: boolean;
  appliedRegion?: AppliedInspectionRegion | null;
  modelInputUrl?: string | null;
  passCriterion?: PassCriterion;
  id: number;
  name: string;
  /** 자동 판정. 종류 분류에서는 비어 있을 수 있다 (예측한 종류가 곧 답) */
  verdict: InspectionVerdict | null;
  prediction?: string;
  confidence?: number | null;
  score?: number | null;
  /** 판정에 쓴 기준 (검출·영역 분할·이상 영역). 분류 행에는 없다. */
  threshold?: number | null;
  /** 재검이 된 이유의 code (예: low_confidence, too_large) */
  reason?: string | null;
  /** 현재 판정에 대한 서버 설명. 사람이 확정한 뒤에는 처음 재검으로 온 이유와 다를 수 있다. */
  reasonCode?: string | null;
  reasonMessage?: string | null;
  /** 모델이 양품으로 본 사진을 재검으로 보낸 까닭이 모델에 있을 때: 합격 기준을 정하지 못하는 모델이라 근거가 쌓여도 열리지 않는다 */
  passHoldReason?:
    | 'trained_from_nothing'
    | 'model_without_pass_cutoff'
    | 'more_than_two_labels'
    | 'no_training_pass_cutoff'
    | null;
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
  /** 분류: 모델이 본 곳을 묻는 주소 (열 때만 계산한다. 판정·점수·순서와 무관) */
  explanationUrl?: string | null;
  /** 영역 분할의 예측 마스크 PNG */
  overlayUrl?: string | null;
  /** 이 사진의 확정 기록 번호. 확정·되돌리기를 보낼 때 그대로 보낸다 (성공하면 1 늘어난다). */
  decisionRevision: number;
  /** 두 사람의 판정이 갈려 바로 전 확정이 풀린 재검에만 해당합니다. */
  returnedForDisagreement?: boolean;
  /** 읽는 사람의 합격이 판정이 아니라 다른 의견으로 기록되는 재검 사진 (다른 사람의 불합격이 남아 있다) */
  passRecords?: 'disagreement' | null;
  /** 이 사진의 의견이 갈린 것이 읽는 사람 본인의 의견 때문이다. 다른 사람에게는 알리지 않는다. */
  differenceOwn?: boolean;
  /** 두 사람이 확인한 합격에 동의한 사람 (담당자와 관리자에게만) */
  secondReviewer?: string | null;
  /** 이 합격의 사본이 합격 폴더가 아니라 이 폴더에 있다. 서버가 되돌리지 않으며 다시 합격으로 확정하면 옮긴다. */
  copyFolder?: string | null;
  /**
   * 판정을 거두어 재검으로 되돌린 이유. 이어받은 판정의 원래 판정이 바뀌었거나 취소되었을 때, 같은 사진에
   * 사람이 내린 판정이 서로 다를 때, 이 사진에 사람들의 의견이 갈렸을 때, 앞선 검사의 판정이 아직 두 사람 확인을 기다릴 때(그 판정은 알리지 않는다),
   * 사람이 내린 판정을 되돌려 자동 판정으로 돌아가지 않을 때, 이전 버전의 판정 기록으로 되돌린 판정을 알 수
   * 없을 때, 검사 파일이 결정 기록보다 오래되었거나 두 기록이 서로 다를 때, 담당자가 양품으로 정리했지만 불량 의견이 남아 있을 때, 같은 사진을 불합격으로 판정한 검사가 삭제되었을 때, 판정 기록을 확인할 수 없을 때 온다. 그 밖의 재검토에는 없다.
   */
  returnedFor?:
    | 'source_decision_changed'
    | 'conflicting_decisions'
    | 'opinions_differ'
    | 'source_decision_waiting'
    | 'carried_pass_ended'
    | 'decision_undone'
    | 'legacy_history'
    | 'record_behind'
    | 'settlement_open'
    | 'region_defect'
    | 'deleted_inspection_reject'
    | 'record_unmatched'
    | null;
  /** 현재 확정 차수에서 두 사람 확인 대상으로 뽑힌 사진입니다. */
  secondCheck?: 'pending' | 'agreed' | 'disagreed' | 'unmatched' | null;
  /** 두 번째 의견을 저장할 때까지 그 계정에 첫 확인자의 이름과 의견을 표시했는지 (서버가 의견과 함께 저장한 사실) */
  secondOpinionBasis?: 'hidden' | 'readable' | 'unknown' | null;
  /** 요청한 본인이 두 번째 사람으로 한 동의가 이 확정의 근거이다. 다른 사람에게는 누구의 동의인지 보내지 않는다. */
  secondOpinionOwn?: boolean;
  /** 담당자가 합격으로 정리한 사진이 한 사람의 합격을 더 기다리고, 요청한 사람이 그 판정을 할 수 있다. */
  settledPassAsks?: boolean;
  /** 다른 사람의 합격을 이 사람이 같은 사진에 준 불합격이 보류하고 있다. 이 사람이 다시 판정해야 끝난다. */
  rejectIsOwn?: boolean;
  /** 답한 뒤의 변경으로 합격이 재검이 된 까닭. 없으면 없다. */
  handoutStop?: { code: string; message: string } | null;
  /** 이 사진의 합격을 막는 같은 사진의 다른 기록. 첫 의견을 가린 채 답할 사람에게는 보내지 않는다. */
  rejectElsewhere?: {
    run?: string | null;
    runDisplayName?: string | null;
    photoId?: number | null;
    lineDecisionId?: string | null;
    photoName?: string | null;
    /** 불합격 하나가 아니라 사람들의 판정이 서로 다르다 */
    disputed?: boolean;
  } | null;
  /** 지금은 재검인 합격이 판정 당시에 받은 판정(OK). verdict와 decision은 지금의 판정(REVIEW)이다. */
  recordedVerdict?: string | null;
  /**
   * 요청한 사람이 이 확정을 되돌리면 남는 기록. undo는 자기 확정을 되돌린 기록이고, disagreement는 다른
   * 사람의 확정에 대한 다른 의견이다 (되돌리지 않으며 사진은 재검 대기가 된다). 확정이 없거나 이전 서버면 비어 있다.
   */
  undoRecords?: 'undo' | 'disagreement' | null;
  /**
   * 검사 이력에 해석할 수 없거나 판정 기록과 다른 항목이 있는 사진. 서버는 불합격만 저장하고, 저장한 불합격은 되돌리지 않는다. 합격,
   * 되돌리기, 이견 정리, 영역 확인, 합격에 대한 동의는 거절한다(record_unmatched).
   */
  rejectOnly?: boolean;
  /**
   * 모델이 재검으로 보낸 사진의 확정을 되돌려 다시 모델의 재검이 되었다. 다른 재검에는 없고, 첫 판정을 가린
   * 사람에게는 되돌린 것인지 알리지 않는다.
   */
  undoneToRecheck?: boolean | null;
  /**
   * 사진이 기다리는 이견: 먼저 기록한 의견(disputedDecision)과 다른 사람의 의견(disputedOpinion, 다른
   * 사람의 확정을 되돌리려 해 기록된 이견이면 없다). 담당자가 이견 정리로 남길 판정과 사유를 기록한다.
   */
  disputedDecision?: string | null;
  disputedOpinion?: string | null;
  /** 담당자와 관리자에게만: 정리할 이견이 있는지와 마지막 이견 정리. 이견도 정리도 없으면 없다. */
  settlement?: SettlementState | null;
  /**
   * 사람이 불합격으로 판정했거나, 이견이 있었거나, 담당자가 이견을 정리한 적이 있다 (판정한 사람이 되돌린 것도 센다).
   * 누구의 판정인지와 몇 번인지는 보내지 않으며, 첫 의견이 있다는 뜻도 아니다. 이전 서버면 없다.
   */
  rejectedBefore?: boolean;
  /** 사람을 기다리는 이 사진에 요청한 사람이 앞서 직접 내린 판정. 다른 사람의 판정은 보내지 않는다. */
  ownEarlierVerdict?: 'OK' | 'NG' | null;
  /** 서버가 줄인 사진 (긴 변 256 px) */
  thumbnailUrl?: string;
  /** 크게 볼 사진 (긴 변 2048 px, 원본 그대로) */
  previewUrl?: string;
  /** 같은 크기에 찾은 상자·영역·점수 분포를 겹쳐 그린 사진 */
  overlayPreviewUrl?: string;
  /** 처리하지 못한 이유 */
  processingError?: string;
  closureReason?: string | null;
  /** 지금 판정을 도우미의 승인 카드로 기록했는가. 없으면 알 수 없다 */
  viaAssistant?: boolean | null;
  /** 사진을 보지 않고 부품을 직접 확인해 합격으로 확정한 기록 (외부 요청만 보낸다) */
  partCheck?: { by?: string | null; at?: string | null; note: string } | null;
  /** 사진 없이 남은 기록을 닫은 내용. 판정이 아니며 어떤 비율에도 들어가지 않는다. */
  handled?: { note: string; by: string; at: string } | null;
  /** 이전 검사의 판정을 근거가 같아 이어받았다면 그 검사의 번호. 직접 판정이면 null */
  decisionSourceRun?: string | null;
  decisionSourcePhotoId?: number | null;
  /**
   * 이어받은 판정 {sourceRun, decision, reviewer, reviewedAt} (서버 carriedDecision). 직접 판정이면 null.
   * 행에 이 값이 없는 서버는 decisionSourceRun과 행의 decision·reviewer·reviewedAt으로 같은 값을 만든다 (carriedDecisionOf).
   */
  carriedDecision?: CarriedDecision | null;
  /** 이전 판정을 이어받았지만 근거가 바뀌어 사람이 다시 판정해야 한다 (검사가 끝나지 않고 복사할 수 없다) */
  needsReview?: boolean;
  /**
   * 재검토가 필요한 사진이 이어받지 못한 이전 판정: 그 판정을 내린 검사와 값(영역만 확인했으면 null).
   * 재검토가 필요하지 않거나 이를 기록하지 않은 이전 서버는 비어 있다.
   */
  previousDecision?: {
    sourceRun: string;
    sourcePhotoId?: number | null;
    sourceSorting?: boolean | null;
    decision: string | null;
  } | null;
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
   * rejected는 보류 중 모델이 불합격으로 본 사진이며, sampled이면 사람이 확인하도록 재검으로 보낸 표본이다.
   * 그 밖의 값(당시 합격 여부 등)은 화면이 쓰지 않는다: 표본의 모델 판정을 다른 사진보다 드러내지 않는다.
   */
  rejectSample?: { percent: number; receivedAt: number; assignedAt: number } | null;
  fieldAssignment?: {
    stream?: 'held' | 'audit' | 'unsampled' | 'rejected' | (string & {});
    sampled?: boolean;
    /** 같은 부품에서 이어받은 경우를 포함해 검사 때 실제 적용한 확인 비율 */
    percent?: number;
  } | null;
}

/** 확정·되돌리기에 쓰는 서버 기록 번호. 오래되면 서버가 409로 거절한다. */
export interface DecisionGuard {
  /** 행의 decisionRevision */
  revision: number;
  /** 검사의 policyRevision */
  policyRevision: string;
  closureReason?: string;
  override?: boolean;
  /** 되돌리기에만: 화면이 알린 기록(행의 undoRecords). 서버가 다른 것을 기록하게 되면 409로 거절한다. */
  records?: 'undo' | 'disagreement';
  /**
   * 확정을 누른 순간까지 사진이 화면에 다 그려져 보인 시간(ms). 화면이 재서 넣고, 서버가 확정과 같은 기록에
   * 남긴다. 없으면 잰 값이 없는 확정으로 센다 (API·도우미·이전 화면).
   */
  visibleMs?: number;
  /** 누른 순간 화면에 있던 것 (domain/seenRecord.ts) */
  seen?: SeenRecord;
}

/** 접수했으나 판정하지 않은 사진. 번호는 접수한 순서다. */
export interface UnjudgedPhotos {
  items: { id: number; name: string }[];
  nextCursor: number | null;
  /** 첫 쪽에만 있다 */
  total: number | null;
}

export interface InspectionRowPage {
  items: InspectionRow[];
  /** 다음 쪽을 받을 때 after에 넣는다. 없으면 끝 */
  nextCursor: number | null;
  /** 판정별 목록의 첫 쪽과 두 사람 확인 대기의 각 쪽에 제공하는 전체 장수 */
  total?: number | null;
  /** 이 쪽 앞에서 여전히 두 번째 확인을 기다리는 장수 */
  pendingBefore?: number | null;
}

export interface InspectionRowQuery {
  /** 직전 검사 상태의 decisionVersion 뒤에 확정하거나 되돌린 사진만 번호순으로 돌려준다. */
  changedAfter?: number;
  /** 첫 판정이나 맡은 사람에 관계없이 두 번째 확인을 기다리는 사진을 번호순으로 읽습니다. */
  awaitingSecond?: boolean;
  /** 두 사람 확인 대기에서 이 사진 번호 바로 앞까지 읽습니다. */
  before?: number;
  /** HANDLED는 current와 함께 쓴다: 처리 완료로 닫은 기록은 어느 판정의 현재 목록에도 없다. */
  verdict?: InspectionVerdict | 'HANDLED';
  /** 사람이 내린 확정과 재검토 여부까지 반영한 현재 판정으로 거른다. 기본값은 기계의 원래 판정이다. */
  current?: boolean;
  /** defect: 점수가 없는 사진(사람이 꼭 봐야 함) → defectScore 큰 순 → 번호 순. 기본은 번호 순 */
  order?: 'id' | 'defect';
  after?: number;
  limit?: number;
}

export interface InspectionCopy {
  folder: string;
  /** 판정별 복사 폴더 안에 만든 하위 폴더 (프로젝트_검사 시각_검사 이름_복사 시각) */
  snapshot: string;
  /** 하위 폴더(합격·불합격·재검 또는 종류)마다 복사한 사진 수 */
  copied?: Record<string, number>;
  /** 판정한 뒤 검사 영역이 바뀌었거나 가린 곳이 있어 합격 대신 재검 폴더에 넣은 사진 수 */
  regionHeld?: number;
  /** 복원한 뒤 사람이 다시 판정하지 않아 합격이나 종류 대신 재검 폴더에 넣은 사진 수 */
  restoredHeld?: number;
  /** 복사하지 않은 사진과 까닭 (파일 없음, 판정 뒤 바뀜, 판정한 사진인지 확인할 수 없음, 기록을 읽을 수 없음) */
  notCopied?: { id: number; name: string; message: string }[];
}

export const isActiveRun = (s: InspectionState): boolean =>
  s === 'accepted' || s === 'running' || s === 'paused' || s === 'stopping';

/** 서버가 중단 원인을 보관하는 동안 폴더는 예약되어 있고 같은 검사에서 재개할 수 있다. */
export const isInterruptedWatch = (run: InspectionRun): boolean =>
  Boolean(run.watch && run.state === 'failed' && run.stopReason);

export const isOpenRun = (run: InspectionRun): boolean =>
  isActiveRun(run.state) || isInterruptedWatch(run);

/** 사진이 보인 시간(ms)을 서버가 받는 정수로. 잰 값이 없으면 보내지 않는다 (잰 값이 없는 확정으로 센다). */
export const shownFor = (ms: number | undefined) =>
  typeof ms === 'number' && Number.isFinite(ms) && ms >= 0
    ? Math.min(Math.floor(ms), 86_400_000)
    : undefined;
