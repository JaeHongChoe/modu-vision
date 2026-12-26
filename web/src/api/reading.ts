import type {
  Reader,
  ReadingRegionDraft_Input,
  ReadingRegionDraft_Output,
  TextRule,
  TranscriptResponse,
} from './generated';

/**
 * 문자 읽기(PP-OCR): 참조 사진의 읽을 영역, 영역별 규칙, 보정 정답으로 리더를 만들고 사진을 읽는다.
 * 서버 계약: docs/rebuild/ocr.md, backend/api/v2/ocr_family.py, ocr_learning.py.
 * 요청 본문(`Reader`, `TextRule`)은 생성 타입이고 응답은 서버가 스키마를 선언하지 않아 손으로 적었다.
 */

export type { TextRule };
export type ReaderRequest = Reader;
/** 픽셀 단위 [왼쪽, 위, 오른쪽, 아래]. 오른쪽·아래 경계는 제외한다. */
export type ReadingBox = [number, number, number, number];
export type ReadingVerdict = 'OK' | 'NG' | 'REVIEW';

export interface ReadingPhoto {
  id: string;
  name: string;
  thumbnailUrl: string;
  originalUrl: string;
  width: number;
  height: number;
}

/** 한 영역의 읽은 결과 (원본 좌표) */
export interface Reading {
  text: string;
  /** 문자마다의 확신도 (CTC 점수, 0~1) */
  characterConfidence: number[];
  /** 가장 낮은 문자 점수 */
  confidence: number;
  box: ReadingBox;
  verdict: ReadingVerdict;
}

export interface ReadingPrediction {
  /** 브라우저가 직접 열 수 없는 사진의 미리 보기 주소 */
  originalUrl?: string | null;
  verdict: ReadingVerdict;
  readings: Reading[];
  /** 재검의 이유 (region_count_changed, reference_size_changed, ocr_engine_error …) */
  reason: string | null;
  /** 글자는 규칙에 맞지만 자동 합격이 보류된 사진 */
  heldModelGood?: boolean;
  processingError?: string;
}

export interface ReadingProposal {
  text: string;
  characterConfidence: number[];
  confidence: number;
  box: ReadingBox;
  verdict: ReadingVerdict;
}

export interface ProposalResult {
  photoId: string;
  proposals: ReadingProposal[];
  processingError?: string | null;
}

export interface RegionCalibration {
  fit: number;
  audit: number;
  candidate: number | null;
  minimum: number;
  correctlyReadViolations: number;
  requiredAuditPasses: number;
  auditPassed: number;
  auditWrong: number;
  /** 독립 확인을 통과해 자동 판정을 켰다 */
  enabled: boolean;
}

export interface ReaderRegion {
  box: ReadingBox | null;
  rule: TextRule;
  /** null이면 이 영역의 자동 판정은 꺼져 있다 (읽은 결과는 모두 재검) */
  threshold: number | null;
}

export interface MetricRow {
  crops: number;
  characters: number;
  edits: number;
  exact: number;
  characterAccuracy: number;
  wholeStringAccuracy: number;
}

/** 리더(모델) 하나의 기록 */
export interface ReaderRecord {
  modelId: string;
  detector: 'mobile' | 'server';
  recognizer: 'mobile' | 'server';
  enhanced: boolean;
  automatic: boolean;
  size: [number, number];
  regions: ReaderRegion[];
  /** 모든 영역의 자동 판정이 켜졌을 때만 있다. 하나라도 꺼져 있으면 null */
  threshold: number | null;
  calibration?: RegionCalibration[];
  calibrationPhotos?: string[];
  referencePhotoId: string;
  /** 추가 학습한 리더의 부모 */
  parent?: string;
  metrics?: { before?: { all: MetricRow }; after?: { all: MetricRow } };
  splitDigest?: string;
}

export type Transcript = TranscriptResponse;

export interface ReaderChoice {
  id: string;
  engineAvailable: boolean;
  trainable: boolean;
  typicalUse: string;
  detectors: { mobile: boolean; server: boolean };
}

export interface ReaderCatalogue {
  models: ReaderChoice[];
}

export interface TuneJob {
  id: string;
  state: 'queued' | 'running' | 'stopping' | 'stopped' | 'done' | 'failed';
  error: string | null;
}

export interface ReaderComparison {
  splitDigest: string;
  models: ({ modelId: string } & MetricRow)[];
}

export interface ReadingModel {
  id: string;
  name: string | null;
  createdAt: number;
}

export interface ReadingApi {
  listPhotos(projectId: string): Promise<ReadingPhoto[]>;
  /** 자동 검출한 상자와 판독문 제안. 엔진이 없으면 ApiError('engine_unavailable') */
  getProposals(
    projectId: string,
    photoId: string,
    detector: 'mobile' | 'server',
    recognizer: 'mobile' | 'server',
  ): Promise<ProposalResult>;
  createReader(projectId: string, body: ReaderRequest): Promise<ReaderRecord>;
  getCatalogue(projectId: string): Promise<ReaderCatalogue>;
  listReaders(projectId: string): Promise<{ items: ReadingModel[]; activeModelId: string | null }>;
  getReader(projectId: string, modelId: string): Promise<ReaderRecord>;
  setActiveReader(projectId: string, modelId: string): Promise<void>;
  readPhoto(projectId: string, modelId: string, file: File): Promise<ReadingPrediction>;
  getTranscript(projectId: string, modelId: string, photoId: string): Promise<Transcript>;
  saveTranscript(
    projectId: string,
    modelId: string,
    photoId: string,
    texts: string[],
    revision: number,
  ): Promise<Transcript>;
  acceptTranscript(
    projectId: string,
    modelId: string,
    photoId: string,
    revision: number,
  ): Promise<Transcript>;
  importTranscripts(
    projectId: string,
    modelId: string,
    csv: string,
  ): Promise<{ draftPhotos: number }>;
  startTune(projectId: string, modelId: string, epochs: number): Promise<TuneJob>;
  getTune(projectId: string, jobId: string): Promise<TuneJob>;
  cancelTune(projectId: string, jobId: string): Promise<TuneJob>;
  compareReaders(projectId: string, models: string[]): Promise<ReaderComparison>;
  /** 리더를 만들기 전의 영역 초안: 사람마다 프로젝트에 하나, 다른 기기에서도 이어서 쓴다 */
  getRegionDraft(projectId: string): Promise<RegionDraftState>;
  /** revision이 서버와 다르면 409 revision_conflict */
  putRegionDraft(
    projectId: string,
    revision: string | null,
    draft: RegionDraftBody,
  ): Promise<RegionDraftState>;
}

/** 서버에 보관하는 영역 초안 (참조 사진, 영역과 규칙, 정답, 리더 설정) */
export type RegionDraftBody = ReadingRegionDraft_Input;
export type RegionDraftState = {
  revision: string | null;
  draft: ReadingRegionDraft_Output | null;
  expiresAt: string | null;
};

export const isTuneActive = (s: TuneJob['state']): boolean =>
  s === 'queued' || s === 'running' || s === 'stopping';
