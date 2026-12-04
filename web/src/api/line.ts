import type {
  DecisionPage,
  DecisionRecord,
  DeliveryAttempt,
  DeliveryQueued,
  KeySummary,
  Operations,
  WebhookConfigured,
  WebhookState,
} from './generated';
import type { InspectionRow, InspectionRun } from './inspection';

/**
 * 생산 라인: 폴더 감시, 단일 사진 판정용 API 키, 결정 기록과 통보.
 * 서버 계약: docs/rebuild/api-v2.md "상시 폴더 검사", "생산 라인 단일 사진", "MES 결정 기록과 통보".
 */

/** 감시 시작 요청 본문 (생성 타입) */
export type WatchRequest =
  Operations['POST /api/v2/projects/{project_id}/models/{model_id}/inspections/watch']['body'];

export type WatchAction = 'pause' | 'resume';

/** 발급 응답. 키는 이때 한 번만 보인다. */
export interface InferenceKey {
  id: string;
  key: string;
}

/** 결정 기록 한 건. 서버가 선언한 기록 타입(생성). 단일 사진 판정 응답(LineDecision)과 필드가 같다. */
export type Decision = DecisionRecord;

export interface DecisionQuery {
  /** UTC ISO. 시작 포함 */
  start?: string;
  /** UTC ISO. 끝 제외 */
  end?: string;
  /** 이전 쪽의 nextCursor */
  after?: string;
  limit?: number;
}

export type { DecisionPage };

export type DecisionExportFormat = 'csv' | 'jsonl';

/** 통보 설정과 전달 상태 (서버 선언 타입). 관리자만 읽을 수 있다. */
export type { DeliveryAttempt, DeliveryQueued, KeySummary, WebhookConfigured, WebhookState };

export type RegionChoice = 'confirm' | 'dismiss';

export interface LineApi {
  /** 사진의 찾은 영역 하나를 확인(confirm)하거나 해제(dismiss)한다. 근거가 달라졌으면 ApiError('evidence_changed') */
  reviewRegion(
    projectId: string,
    runId: string,
    rowId: number,
    index: number,
    decision: RegionChoice,
    evidenceHash: string,
  ): Promise<InspectionRow>;
  /** 감시를 시작한다. 모델은 사용 중인 모델(없으면 가장 최근 학습한 모델). 등록 폴더가 아니면 ApiError('not_found') */
  startWatch(projectId: string, options: WatchRequest): Promise<InspectionRun>;
  controlWatch(projectId: string, runId: string, action: WatchAction): Promise<InspectionRun>;
  /** 관리자 전용. 키 번호·발급자·발급 시각·마지막 사용·사용 횟수·회수 여부. 키 원문은 없다. */
  listInferenceKeys(projectId: string): Promise<KeySummary[]>;
  /** 관리자 전용 (팀 HTTPS 서버) */
  createInferenceKey(projectId: string): Promise<InferenceKey>;
  revokeInferenceKey(projectId: string, keyId: string): Promise<void>;
  listDecisions(projectId: string, query: DecisionQuery): Promise<DecisionPage>;
  /** 한 쪽(최대 1,000건)을 파일로. 다음 쪽이 있으면 nextCursor */
  exportDecisions(
    projectId: string,
    query: DecisionQuery,
    format: DecisionExportFormat,
  ): Promise<{ blob: Blob; filename: string; nextCursor: string | null }>;
  /** 관리자 전용. url이 null이면 통보를 끈다. 켜면 secret을 한 번 준다. */
  setWebhook(projectId: string, url: string | null): Promise<WebhookConfigured>;
  /** 관리자 전용. 현재 주소, 대기 건수, 최근 전달 시도(최대 20건). */
  getWebhook(projectId: string): Promise<WebhookState>;
  /** 관리자 전용. 실제 판정과 구별되는 시험 본문을 보내도록 접수한다. 통보가 꺼져 있으면 ApiError('webhook_disabled') */
  testWebhook(projectId: string): Promise<DeliveryQueued>;
}
