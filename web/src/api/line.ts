import type { Press } from './useOnePress';
import type {
  DecisionPage,
  DecisionRecord,
  DecisionSummary,
  DeliveryAttempt,
  DeliveryQueued,
  KeySummary,
  OperationDay,
  Operations,
  WebhookConfigured,
  WebhookState,
} from './generated';
import type { DecisionSearchQuery } from './trends';
import type { InspectionChoice, InspectionRow, InspectionRun } from './inspection';
import { ApiError } from './types';
import { storageWarning } from './storageWarning';

/** 서버가 처리했어도 응답이 끊길 수 있다. 같은 명령을 다시 보내기 전에 현재 상태를 대조한다. */
export function lineChangeUnconfirmed(error: unknown) {
  return (
    error != null &&
    (!(error instanceof ApiError) ||
      error.code === 'unreachable' ||
      error.code === 'line_key_unconfirmed' ||
      error.code.startsWith('http-5') ||
      !!storageWarning(error))
  );
}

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
  /** 기록과 CSV에 표시할 설치 현장 시간대 */
  timeZone?: string;
  /** UTC ISO. 시작 포함 */
  start?: string;
  /** UTC ISO. 끝 제외 */
  end?: string;
  /** 이전 쪽의 nextCursor */
  after?: string;
  limit?: number;
  /** 원본을 보관하는 검사에서 사람이 판정한 사진만, 최근 판정부터. */
  reviewedOnly?: boolean;
  /** 최신 결정 시각부터. 쪽 이동과 내보내기에도 같은 순서를 쓴다. */
  newestFirst?: boolean;
}

export type { DecisionPage };

export type DecisionExportQuery = DecisionQuery & { search?: DecisionSearchQuery };
export type DecisionExportFormat = 'csv' | 'jsonl';

/** 통보 설정과 전송 상태 (서버 선언 타입). 관리자만 읽을 수 있다. */
export type KeySettings = { name: string; monitor: boolean };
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
    shown: RegionChoice | null,
  ): Promise<InspectionRow>;
  /** 실시간 검사를 시작한다. 모델은 운영 모델(없으면 가장 최근 학습한 모델). 등록 폴더가 아니면 ApiError('not_found') */
  startWatch(
    projectId: string,
    options: WatchRequest,
    expected?: InspectionChoice,
    act?: Press,
  ): Promise<InspectionRun>;
  controlWatch(
    projectId: string,
    runId: string,
    action: WatchAction,
    expectedStop?: number,
  ): Promise<InspectionRun>;
  /** 프로젝트 관리 권한 필요. 키 번호·발급자·발급 시각·마지막 사용·사용 횟수·회수 여부. 키 원문은 없다. */
  listInferenceKeys(projectId: string): Promise<KeySummary[]>;
  /** 프로젝트 관리 권한 필요. 장비 연결에는 팀 HTTPS 서버가 필요하다. */
  createInferenceKey(projectId: string, settings: KeySettings): Promise<InferenceKey>;
  configureInferenceKey(
    projectId: string,
    keyId: string,
    settings: KeySettings,
    revision?: string,
  ): Promise<void>;
  resumeInferenceKey(projectId: string, keyId: string, expectedError?: number): Promise<void>;
  revokeInferenceKey(projectId: string, keyId: string, revision?: string): Promise<void>;
  listDecisions(projectId: string, query: DecisionQuery): Promise<DecisionPage>;
  operationDay(projectId: string): Promise<OperationDay>;
  decisionSummary(
    projectId: string,
    range: { start: string; end: string },
  ): Promise<DecisionSummary>;
  /** 한 쪽(최대 1,000건, 검색하면 200건)을 파일로. 다음 쪽이 있으면 nextCursor */
  exportDecisions(
    projectId: string,
    query: DecisionExportQuery,
    format: DecisionExportFormat,
  ): Promise<{ blob: Blob; filename: string; nextCursor: string | null; count: number | null }>;
  /** 관리자 전용. url이 null이면 통보를 끈다. 켜면 secret을 한 번 준다. */
  setWebhook(
    projectId: string,
    url: string | null,
    revision?: string,
    queueRevision?: string,
  ): Promise<WebhookConfigured>;
  /** 관리자 전용. 현재 주소, 대기 건수, 최근 전송 시도(최대 20건). */
  getWebhook(
    projectId: string,
  ): Promise<WebhookState & { revision?: string; queueRevision?: string }>;
  /** 관리자 전용. 실제 판정과 구별되는 시험 본문을 보내도록 접수한다. 통보가 꺼져 있으면 ApiError('webhook_disabled') */
  testWebhook(projectId: string, revision?: string): Promise<DeliveryQueued>;
}
