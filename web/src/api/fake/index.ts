import { classificationReadiness, detectionReadiness } from '../../domain/checks';
import { hasTrainedModel } from '../../domain/tasks';
import { fakeHeldOut } from './heldOut';
import { decodeMask } from '../../components/maskImage';
import { fakeSmart } from './smart';
import { fakeDraftHost } from './labelDraftsHost';
import { fakeLabelDrafts } from './labelDrafts';
import { simulatedAccess, fakeProjectAccess } from './access';
import { isOpenRun, type InspectionRun } from '../inspection';
import type { QueueItem } from '../projectAccess';
import type { PassCopyIssue, PassCopyIssues, PassCopyRef } from '../generated';
import { fakeSmallestDefect } from '../smallestDefect';
import { fakeLabelQuality } from './labelQuality';
import { fakeLabelRequests } from './labelRequests';
import { createFakeField } from './field';
import { createFakeTrends } from './trends';
import { createFakeLineResponse } from './lineResponse';
import { createFakeLineOriginals } from './lineOriginals';
import { createFakeAcceleration, sceneFromLocation } from './acceleration';
import {
  addLabel,
  movePhotos,
  removeDuplicates,
  removePhotos,
  reviewDuplicates,
} from '../../domain/dataset';
import {
  ApiError,
  ConfirmationRequired,
  type Annotation,
  type Api,
  type ClassificationDataset,
  type Dataset,
  type DetectionDataset,
  type ImportInput,
  type ImportResult,
  type JudgeInput,
  type Photo,
  type Project,
  type ProjectSummary,
  type Reevaluation,
  type Speed,
  type Step,
  type TaskKind,
  type TrainingDeviceState,
  type TrainingJob,
  type TrainingRun,
  type Unsubscribe,
  type WrongAction,
} from '../types';
import {
  common,
  patch as patchMessages,
  result as resultMessages,
  server as serverMessages,
} from '../../messages';
import { trainingState } from '../../messages.trainingState';
import { rounds } from '../../messages.rounds';
import { friendlyMessage } from '../errors';
import { createFakePrelabel } from './prelabel';
import { changedWhileWritten } from './line';
import { createFakeSite } from './site';
import { createFakeOrganize } from './organize';
import { createFakeSetup } from './setup';
import { createFakeRegion } from './region';
import { createFakeEnhancement } from './enhancement';
import { createFakeReading } from './reading';
import { createFakeGpu } from './gpu';
import { binaryEvaluation } from './binaryEvaluation';
import { fakeEvaluationCharts } from './evaluationCharts';
import { fakeExplanation } from './explanation';
import { fakeRoutingForecast } from './routingForecast';
import { createFakeCalibration } from './calibration';
import { closedCharts, closedEvidence, closedForecast } from './closedRelease';
import { fakePatchPrediction, fakePatchResults } from './patch';
import { fake as F } from './messages';
import { photoDataUrl, type PhotoSpec } from './photoArt';
import { comparedCalls, comparedPhotos } from './comparePhotos';
import { fakeCrop, fakeOrientedJudgment, fakeOrientedResults } from './oriented';
import { buildResults, judgeSpec, resolutionText, testSampleSpecs } from './results';
import { binaryGate, OPEN_GATE, fakeEvidence, rankedCapture } from './evidence';
import {
  DENSE_DETECTION_ID,
  DENSE_SEGMENTATION_ID,
  denseDetectionEvaluation,
  denseEvidence,
  denseSceneOf,
  savedDetectionFacts,
  withDenseSegmentation,
} from './denseScenes';
import { isActive } from '../http/mapping';
import { detectionResults } from '../http/detectionMapping';
import { noticeFor, permission, summarize, type FieldRow } from './fieldEvidence';
import type { PassEvidence } from '../passEvidence';
import type { FieldSettings, FieldSettingsChange } from '../types';
import type { HomeProject } from '../gpu';
import { independentCounts } from '../../domain/segmentation';
import { evidenceState } from '../../domain/passEvidence';
import {
  ANOMALY_ID,
  ANOMALY_NAME,
  fakeAnomalyDataset,
  fakeAnomalyEvidence,
  fakeAnomalyResults,
} from './anomaly';
import {
  PhotoFactory,
  buildSampleDataset,
  buildServerSample,
  emptyDataset,
  extraPhotos,
} from './sampleData';
import { fakeInputs, withOwnOutput } from './folders';
import { FOLDERS, FakeInspections, fakePackageBlob } from './inspection';
import {
  buildFakeSegmentationResults,
  buildSegmentationSample,
  emptySegmentation,
  fakeSegmentationPrediction,
  readinessOf,
  exportFakeMask,
  saveFakeMask,
  type MaskState,
} from './segmentation';
import { readPackage } from '../../domain/zip';
import type { AdvancedOptions, MetricSummary } from '../training';
import type { EvaluationRequired } from '../generated';
import { FakeTraining, fakeCatalogue, noPassLine } from './training';
import { createFakeTrainingInsight } from './trainingInsight';
import { pixelsPerClass } from '../../domain/mask';
import { firstPages, manyPhotos, pageAt, withReadiness } from './many';

/**
 * 메모리 안에서만 사는 가짜 백엔드. 옛 목업의 샘플 데이터와 시간을 그대로 재현한다.
 * 주소의 ?fake=… 로 상태를 고른다 (쉼표로 여러 개):
 *   import-error  사진 가져오기가 항상 실패한다 (2화면의 오류 상태)
 *   slow          가져오기·불러오기를 느리게 해서 로딩 상태를 오래 보여 준다
 *   fast          만들기·검사 시간을 10배 빠르게 (자동 시험용)
 *   package-fail  모델 패키지 만들기가 실패한다 (모델 파일 없음)
 *   slow-save     박스·마스크 저장이 300 ms 걸린다 (저장 중 입력을 버리지 않는지 보는 시험용)
 *   many          '브래킷' 검출 프로젝트에 사진 5,000장(앞 4,000장 확인함)을 넣고 500장씩 쪽으로 준다
 *   train-fail    학습이 모델 학습 단계에서 실패한다 (작업자가 결과 없이 끝남, exit -9)
 *   gpu-off       서버가 설정된 GPU를 쓸 수 없다 (GPU 화면·오늘·학습 화면이 알리고 학습을 거절한다)
 *   no-pretrained 검출·영역 분할의 사전 학습 파일이 서버에 없다
 *   rotated-unapproved RF-DETR 회전 박스 환경은 있고 그 사전 학습 파일은 승인되지 않았다
 */
export interface FakeOptions {
  /** 재검 장면: second-inspection… 두 사람 확인 · kinds-4 종류 넷을 고르는 검사 (수는 마음대로) */
  reviewScene?: string;
  /** 현장 학습·변화 감지 장면 (fake/field.ts) */
  fieldScene?: string;
  /** 라인 사진 보관 장면 (주소의 `line-photos=`, fake/lineOriginals.ts) */
  linePhotoScene?: string;
  /** 운영 현황 변화 감지 장면 (fake/driftWatch.ts) */
  watchScene?: string;
  role?: string;
  /**
   * 라인 연동과 자동 합격을 여는 서버 (`?fake=opened`). 기본은 나가는 값대로 둘 다 닫혀 있다. 자동 합격이 열린 예시
   * (record=auto-pass-open, field-evidence)는 연 서버의 것이고, `?fake=closed`이면 업그레이드한 뒤의 그 프로젝트다.
   */
  opened?: boolean;
  importError: boolean;
  slow: boolean;
  /** 시간을 이 숫자로 나눈다 */
  speedUp: number;
  /** 모델 패키지 만들기가 항상 실패한다 (모델 파일 없음) */
  packageFail: boolean;
  /** 첫 재검 확정을 보낼 때 검사 기준이 다른 곳에서 바뀐 것처럼 된다 (409 policy_changed) */
  stalePolicy: boolean;
  /** 첫 재검 확정을 보낼 때 다른 사용자가 먼저 확정한 것처럼 된다 (409 revision_conflict) */
  decidedElsewhere: boolean;
  /** 사전 박스: 검증 사진이 부족하다 */
  prelabelInsufficient: boolean;
  /** 사전 박스: 어느 예산에도 기준값이 없는 모델 */
  prelabelNone?: boolean;
  /** 사전 박스: 첫 검수가 오래된 사진으로 거절된다 (409 prelabel_stale) */
  prelabelStale: boolean;
  /** 서버 저장 공간이 거의 찼다 (507 disk_nearly_full) */
  diskFull: boolean;
  /** 문자 읽기 엔진이 설치되지 않은 서버 (409 engine_unavailable) */
  ocrMissing: boolean;
  ocrTrainingMissing: boolean;
  /** 초안 작업이 서버 재시작으로 멈춘 뒤 다시 연 편집기 (목록이 멈춘 작업을 알려 준다) */
  draftJobInterrupted: boolean;
  /** GPU 상태를 읽을 수 없다 (503 gpu_inventory_unavailable) */
  gpuUnavailable: boolean;
  /** 학습이 모델 학습 단계에서 실패한다 (작업자가 결과 없이 끝남) */
  trainFail?: boolean;
  /** 학습 엔진이 오류로 끝난다 (작업자의 원문이 내부 문장이다: 예외 이름, 내부 파일 이름) */
  trainFailRaw?: boolean;
  /** 파일 없이 끝까지 돌았지만 배운 것이 없는 학습 */
  trainFailNothing?: boolean;
  /** 서버가 설정된 GPU를 쓸 수 없다 */
  gpuOff?: boolean;
  /** 검출·영역 분할의 사전 학습 파일이 서버에 없다 */
  noPretrained?: boolean;
  /** RF-DETR 회전 박스 환경은 있고 그 사전 학습 파일은 승인되지 않았다 */
  rotatedUnapproved?: boolean;
  /** 서버 프로세스에 GPU가 하나도 보이지 않는다 (물리 장치는 조회되지만 logicalIndex가 모두 null) */
  gpuHidden: boolean;
  /** 학습이 처음 몇 초 동안 GPU를 기다린다 (대기 이유 no_free_gpu) */
  gpuWait: boolean;
  /** 학습이 멈출 때까지 GPU를 기다린다 (gpu-held 장면) */
  gpuHeld?: boolean;
  /** 사진 쌍 복원 학습 환경이 없는 서버 (409 enhancement_engine_unavailable) */
  enhancementEngineMissing: boolean;
  /** RealESRNet ONNX를 설치한 서버 (기본은 설치하지 않음) */
  realesrnetInstalled: boolean;
  /** 박스·마스크 저장에 걸리는 시간(ms) */
  saveDelayMs: number;
  /** 검출 프로젝트의 사진 수 (0이면 예시 24장) */
  manyPhotos: number;
  /**
   * 학습 자료 기록·허용량 장면 (?record=, 쉼표로 여러 개):
   *   changed 운영 모델 뒤에 고친 사진 3장 · legacy 기록 없는 이전 모델 · partial 일부 사진으로 다시 평가한 기록
   *   labels 정답 이름표가 다른 비교 · same-photos 같은 시험 사진의 비교 · slow-eval 비교·다시 평가가 작업으로 넘어감
   *   saved-evaluation 검출 결과(dense-*)에 사진 판정과 위치별 누락을 구분한 저장 평가가 있다
   *   retry-training 첫 학습에서 후보가 실패하고 두 번째 학습은 진행 상태 조회가 한 번 끊긴다
   *   integrity 학습이 원본 확인에서 실패 · transfer 학습 준비가 기존 원본 보관부터
   *   transfer-partial 관리자 화면의 원본 옮기기가 일부 실패 · upload-quota 사진 올리기 허용량 · job-quota 작업 허용량
   *   auto-pass-open 양품/불량 결과가 독립 불량 60개를 모두 막아 자동 합격이 열린 예시 (기본은 7개 중 1개 놓침, 보류)
   *   field-evidence 현장 근거: 검증 불량 60개(놓침 0)·목표 4.8%로 보류에서 시작해 현장 확인 불량 1개로 열리고,
   *                  연 뒤 표본 확인(20장마다 1장)에서 놓친 불량이 나오면 다시 닫힌다. 첫 화면 요약(보류 여부·현장 알림)도 준다.
   *   exception-unavailable 어떤 유형에도 자동 합격 예외가 없다고 서버가 알린다 · exception-withdrawn 올린 뒤 이전 예외를 해제하고 보류한 합격 후보 14장
   *   miss-target-reset 기본값보다 느슨하게 저장된 놓친 불량 비율 목표를 되돌렸다 · minimum-reset 30장보다 적게 저장된 최소 불량 장수를 올렸다 · field-recount 저장된 현장 확인을 다시 세어 자동 합격 2개를 닫았다
   *   today 결정 기록을 오늘 0시부터 쌓인 것으로 둔다 (운영 현황의 오늘 검사·마지막 시각)
   *   closed-release 결정 기록에 라인 기록이 없고 합격은 모두 사람이 확정한 것이다 (이번 버전에서 쌓이는 모양)
   *   training-cutoff 양품/불량 결과의 판정 기준이 학습 때 정한 값이라 미리 보기만 되고 저장할 수 없다
   *   team-backups 팀 서버 설치처럼 백업 예약·기록과 사용자 수를 관리 요약과 저장 공간에 준다
   *   upgrade-blocked 새로 합격한 사진이 나와 업그레이드 전환이 막힌 보고서 (team-backups와 함께)
   *   copies-question 한 번에 지울 사본이 많아 관리자의 확인을 기다리는 사본 정리 (team-backups와 함께)
   *   storage-unreadable 읽을 수 없어 대조하지 못한 기록과, 성공한 기록이 없거나 손상된 백업 파일 (team-backups와 함께)
   *   team-people 팀 서버처럼 사진을 맡길 수 있는 라벨러 두 사람을 준다 (사진 화면의 `맡기기`)
   *   label-spellings 이름표 미리보기에 공백만 다른 두 철자를 준다 · foreign-labels 지원하지 않는 이름표 형식을 거절한다
   *   csv-refused 검사 결과 파일을 만드는 동안 합격 여부가 바뀌어 서버가 내려받기를 거절한다
   *   decisions-refused 판정 기록 파일을 만드는 동안 판정이 바뀌어 서버가 내려받기를 거절한다
   *   pass-unknown 운영 모델의 평가가 끝나지 않아 자동 합격 상태를 모른다 · pass-failed 평가하지 못해 보류한다
   *   normal-unknown 검사한 사진에 적용한 양품 이름표를 확인할 수 없다
   *   results-checking 결과를 내기 전에 사진을 학습 당시 기록과 비교하는 작업이 3초 걸린다
   *   files-changed 지정한 뒤에 운영 모델의 파일이 바뀌어 다시 지정할 때까지 판정하지 않는다
   *   training-cutoff 양품/불량 모델이 학습 때 합격 기준을 정하지 못해 미리 보기만 되고 저장할 수 없다
   */
  record?: string[];
}

export function parseFakeOptions(search: string): FakeOptions {
  const flags = new Set(
    (new URLSearchParams(search).get('fake') ?? '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
  );
  return {
    reviewScene: new URLSearchParams(search).get('review') ?? '',
    fieldScene: new URLSearchParams(search).get('field') ?? '',
    linePhotoScene: new URLSearchParams(search).get('line-photos') ?? '',
    watchScene: new URLSearchParams(search).get('watch') ?? '',
    role: new URLSearchParams(search).get('role') ?? 'admin',
    ...(flags.has('closed') ? { opened: false } : flags.has('opened') ? { opened: true } : {}),
    importError: flags.has('import-error'),
    slow: flags.has('slow'),
    speedUp: flags.has('fast') ? 10 : 1,
    packageFail: flags.has('package-fail'),
    stalePolicy: flags.has('stale-policy'),
    decidedElsewhere: flags.has('decided-elsewhere'),
    prelabelInsufficient: flags.has('prelabel-insufficient'),
    prelabelNone: flags.has('prelabel-none'),
    prelabelStale: flags.has('prelabel-stale'),
    diskFull: flags.has('disk-full'),
    ocrMissing: flags.has('ocr-missing'),
    ocrTrainingMissing: flags.has('ocr-training-missing'),
    draftJobInterrupted: flags.has('draft-job-interrupted'),
    gpuUnavailable: flags.has('gpu-unavailable'),
    trainFail: flags.has('train-fail'),
    trainFailRaw: flags.has('train-fail-raw'),
    trainFailNothing: flags.has('train-fail-nothing'),
    gpuOff: flags.has('gpu-off'),
    noPretrained: flags.has('no-pretrained'),
    rotatedUnapproved: flags.has('rotated-unapproved'),
    gpuHidden: flags.has('gpu-hidden'),
    gpuWait: flags.has('gpu-wait'),
    gpuHeld: flags.has('gpu-held'),
    enhancementEngineMissing: flags.has('enhancement-engine-missing'),
    realesrnetInstalled: flags.has('realesrnet'),
    saveDelayMs: flags.has('slow-save') ? 300 : 0,
    manyPhotos: flags.has('many') ? 5000 : 0,
    record: (new URLSearchParams(search).get('record') ?? '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
  };
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/* 만들기 4단계의 시간(초) — 옛 목업과 같다 */
const STAGE_SECONDS = [1.6, 1.6, 7, 1.8];
const TOTAL_SECONDS = STAGE_SECONDS.reduce((a, b) => a + b, 0);
const SIMULATED_FACTOR = 20; // 화면에 보이는 시간 = 실제 × 20
const TOTAL_ROUNDS = 30;
/** 멈춤 접수 뒤 작업자 종료와 장치 예약 반환을 확인하기까지 (화면 시간, 초) */
const STOP_CONFIRM_SECONDS = 1.5;

const ESTIMATE: Record<Speed, number> = { 빠르게: 2, 보통: 4, 꼼꼼하게: 15 };

/** 작업자가 결과를 남기지 않고 끝났을 때 서버가 남기는 원문 (train-fail 장면) */
const KILLED = 'Owned worker exited before terminal publication (exit -9)';
/** 서버의 문장 (backend/engine/training_rounds.py의 NOTHING_LEARNED). 관리자가 아닌 사람에게 하는 말이다 */
const NOTHING_LEARNED = [
  rounds.failure.reason,
  rounds.failure.fromNothing.member,
  '그다음',
  rounds.failure.next,
].join(' ');

/** 학습 엔진이 오류로 끝났을 때의 원문 (train-fail-raw 장면, 서버 getitune_adapter의 문장과 같은 꼴) */
const ENGINE_FAILED =
  'RuntimeError: getitune 학습 엔진이 오류로 끝났습니다 (종료 코드 1). 자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다.';
/** 서버가 설정된 GPU를 쓸 수 없을 때의 상태 (gpu-off 장면, 서버 training_device와 같은 문장) */
export const FAKE_DEVICE_OFF: TrainingDeviceState = {
  state: 'unavailable',
  preference: 'cuda',
  visibleDevices: 0,
  message: '서버가 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없습니다.',
  action:
    '관리자는 서버에서 GPU 드라이버와 장치 상태를 확인하고, 서버 시작 설정의 장치 지정을 점검한 뒤 서버를 다시 시작하십시오.',
};

/** 사람이 시작한 학습 한 번 (빠르게·고급 설정 학습은 작업, 자동 학습·후보 시험은 탐색) */
interface RunLogEntry {
  id: string;
  kind: TrainingRun['kind'];
  createdAt: string;
  createdBy: string;
  job?: string;
  search?: string;
  finishedAt?: string;
}

interface ProjectRecord {
  project: Project;
  factory: PhotoFactory;
  dataset: Dataset;
  resolved: Record<string, string>;
  /** 영역 분할: 사진 id → 지금의 마스크 */
  masks: Map<string, MaskState>;
  /** 판정 기준 (0~1) */
  threshold: number;
  /** 학습한 뒤 마스크를 고쳤다 */
  stale: boolean;
}

/** 서버처럼 첫 학습 전에는 비율별 수를, 그 뒤에는 모자란 시험 불량 수를 알린다. 양품 이름표를 모르면 불량 수도 모른다. */
function heldOutOf({ project, dataset: d }: ProjectRecord, chosen?: number[]) {
  const fixed = hasTrainedModel(project) || !!project.lastTraining;
  if (d.kind === 'classification') {
    if (d.anomaly) return fakeHeldOut(d.anomaly.total, d.anomaly.defects, true, chosen, fixed);
    if (!project.normalLabel) return undefined;
    const count = (labels: typeof d.labels) => labels.reduce((n, l) => n + l.photoIds.length, 0);
    const bad = d.labels.filter((l) => l.name !== project.normalLabel);
    return fakeHeldOut(count(d.labels), count(bad), false, chosen, fixed);
  }
  const reviewed =
    d.kind === 'detection'
      ? Object.values(d.annotations).filter((a) => a.reviewed)
      : Object.values(d.masks).filter((m) => m.reviewed);
  const bad = reviewed.filter((r) => ('boxes' in r ? r.boxes : r.classes).length > 0);
  return fakeHeldOut(reviewed.length, bad.length, false, chosen, fixed);
}

/** 양품 이름표가 있는 종류 분류: 이 가짜 서버의 후보는 모두 합격선을 정할 수 없는 모델이다 */
const withoutPassLine = ({ project }: ProjectRecord) =>
  project.task === 'kinds' && Boolean(project.normalLabel);

interface JobRecord {
  id: string;
  sourceId?: string;
  projectId: string;
  startedAt: number;
  cancelled: boolean;
  /** 멈춤을 접수한 시각 (performance.now). 서버처럼 작업자 종료·예약 반환을 확인한 뒤에야 멈춤이 끝난다. */
  stopAt?: number;
  finalized: boolean;
  timer?: ReturnType<typeof setInterval>;
  watchers: Set<(job: TrainingJob) => void>;
}

const SAMPLE_NAME = F.sampleName;

export function createFakeApi(options: Partial<FakeOptions> = {}): Api {
  const opts: FakeOptions = {
    saveDelayMs: 0,
    manyPhotos: 0,
    importError: false,
    slow: false,
    speedUp: 1,
    packageFail: false,
    stalePolicy: false,
    decidedElsewhere: false,
    prelabelInsufficient: false,
    prelabelStale: false,
    diskFull: false,
    ocrMissing: false,
    ocrTrainingMissing: false,
    draftJobInterrupted: false,
    gpuUnavailable: false,
    gpuHidden: false,
    gpuWait: false,
    enhancementEngineMissing: false,
    realesrnetInstalled: false,
    ...options,
  };
  const records = new Map<string, ProjectRecord>();
  const jobs = new Map<string, JobRecord>();
  /** 프로젝트마다 사람이 시작한 학습 (서버의 학습 기록 흉내) */
  const runLog = new Map<string, RunLogEntry[]>();
  const logRun = (projectId: string, entry: Omit<RunLogEntry, 'createdAt' | 'createdBy'>) => {
    const list = runLog.get(projectId) ?? [];
    list.push({ ...entry, createdAt: new Date().toISOString(), createdBy: 'admin' });
    runLog.set(projectId, list);
  };
  const runOf = (projectId: string, e: RunLogEntry): TrainingRun => {
    let state: TrainingRun['state'] = 'running';
    let failure: TrainingRun['failure'] = null;
    let modelId: string | null = null;
    let failedCandidates = 0;
    if (e.job) {
      const j = jobs.get(e.job);
      const snap = j ? jobSnapshot(j) : null;
      state =
        snap?.status === 'cancelled'
          ? 'stopped'
          : snap?.status === 'failed'
            ? 'failed'
            : (snap?.status ?? 'running');
      failure = snap?.status === 'failed' ? (snap.failureCause ?? { code: 'unknown' }) : null;
      if (state === 'done') modelId = e.job;
    } else if (e.search) {
      const s = training.getSearch(projectId, e.search);
      state = s.state;
      if (s.state === 'failed') {
        if (scene.has('retry-training'))
          failedCandidates = s.candidates.filter(
            (candidate) => candidate.state === 'failed',
          ).length;
        const child = s.candidates.find((c) => c.state === 'failed')?.jobId;
        const j = child ? jobs.get(child) : undefined;
        failure = (j && jobSnapshot(j).failureCause) ?? { code: 'unknown', detail: s.error };
      }
      modelId = s.state === 'done' ? s.selectedModelId : null;
    }
    const ended = state === 'done' || state === 'failed' || state === 'stopped';
    if (ended) e.finishedAt ??= new Date().toISOString();
    const finishedAt = ended ? (e.finishedAt ?? null) : null;
    return {
      id: e.id,
      kind: e.kind,
      state,
      createdAt: e.createdAt,
      finishedAt,
      durationSeconds: finishedAt
        ? Math.max(1, (Date.parse(finishedAt) - Date.parse(e.createdAt)) / 1000) * SIMULATED_FACTOR
        : null,
      createdBy: e.createdBy,
      modelId,
      failure,
      ...(failedCandidates ? { failedCandidates } : {}),
    };
  };
  const lastRun = (projectId: string): TrainingRun | null => {
    const e = runLog.get(projectId)?.at(-1);
    return e ? runOf(projectId, e) : null;
  };
  const scene = new Set(opts.record ?? []);
  const opened = opts.opened ?? (scene.has('auto-pass-open') || scene.has('field-evidence'));
  const retriedAlerts = new Set<string>();
  /** 담당자가 확인 내용을 기록한 사본 (검사 ID-사진 번호-사본 번호-확인할 일의 번호) */
  const acknowledgedCopies = new Set<string>();
  const passCopyKey = (item: PassCopyRef) =>
    `${item.run}-${item.photoId}-${item.publication ?? ''}-${item.finding ?? ''}`;
  /**
   * 확인할 합격 사본. 사진에 경고를 띄울 사본부터 보여 준다. (record=pass-copy-missing, pass-copy-many, pass-copy-found,
   * pass-copy-replaced, pass-copy-leaving)
   */
  const openPassCopies = (): PassCopyIssue[] => {
    const waitingInPass = scene.has('pass-copy-leaving');
    const copy = (
      state: PassCopyIssue['state'],
      run: string,
      photoId: number,
      name: string,
      at: string,
      warnsPhoto = state === 'waiting' && waitingInPass,
      path?: string,
    ): PassCopyIssue => ({
      run,
      warnsPhoto,
      inPassFolder: warnsPhoto && state !== 'missing',
      ...(state === 'missing' && { passFolderMissing: false }),
      photoId,
      publication: `.${run}-${photoId}`,
      name,
      folder: run === 'run-live-2' ? '1라인 입고' : '2라인 입고',
      state,
      at,
      file: `${run}-${photoId}-${name}`,
      path,
      ...(state === 'waiting' && {
        place: '합격',
        target: '불합격',
      }),
    });
    const few = scene.has('pass-copy-missing')
      ? [
          copy(
            'released',
            'run-live-2',
            8,
            'cam1-000219.png',
            '2026-12-01T05:20:00Z',
            true,
            '/srv/vision/line1/out',
          ),
          copy('missing', 'run-live-3', 14, 'cam2-000482.png', '2026-12-01T05:12:00Z', true),
          copy('waiting', 'run-live-3', 21, 'cam2-000517.png', '2026-12-01T05:14:00Z'),
        ]
      : [];
    const many = scene.has('pass-copy-many')
      ? [
          copy(
            'unconfirmed',
            'run-live-2',
            31,
            'cam1-000031.png',
            '2026-11-28T05:20:00Z',
            true,
            '/srv/vision/line1/out',
          ),
          copy(
            'unclear',
            'run-live-3',
            32,
            'cam2-000032.png',
            '2026-11-28T05:10:00Z',
            false,
            '/srv/vision/line2/out',
          ),
          ...Array.from({ length: 23 }, (_, i) =>
            copy(
              'waiting',
              'run-live-3',
              100 + i,
              `cam2-${String(100 + i).padStart(6, '0')}.png`,
              '2026-12-01T05:14:00Z',
            ),
          ),
        ]
      : [];
    const found: PassCopyIssue[] = scene.has('pass-copy-found')
      ? [
          {
            ...copy('found', 'run-live-3', 41, 'cam2-000041.png', '2026-12-01T05:16:00Z'),
            file: '재검/run-live-3-41-합격에서_옮김-cam2-000041.png',
            place: '재검',
            other: 'run-live-3-41-cam2-000041.png',
            finding: 1,
          },
          {
            ...copy('found', 'run-live-3', 42, 'cam2-000042.png', '2026-12-01T05:15:00Z', true),
            file: '합격/run-live-3-42-cam2-000042.png',
            place: '합격',
            finding: 2,
          },
          {
            ...copy('elsewhere', 'run-live-2', 43, 'cam1-000043.png', '2026-12-01T05:14:00Z'),
            file: '불합격/run-live-2-43-cam1-000043.png',
            place: '불합격',
            target: '합격',
            finding: 3,
          },
        ]
      : [];
    const replaced: PassCopyIssue[] = scene.has('pass-copy-replaced')
      ? [
          {
            ...copy('replaced', 'run-live-3', 44, 'cam2-000044.png', '2026-12-01T05:13:00Z'),
            file: '불합격/run-live-3-44-합격에서_옮김-cam2-000044.png',
            place: '불합격',
            other: 'run-live-3-44-cam2-000044.png',
            finding: 1,
          },
        ]
      : [];
    // 합격이 한꺼번에 끝난 뒤: 앞의 것은 이미 합격 폴더 밖으로 옮겨 기록만 남았고 여기 있는 것은 아직 합격 폴더에 있다
    const leaving =
      scene.has('pass-copy-leaving') || scene.has('long-copies')
        ? Array.from({ length: scene.has('long-copies') ? 12 : 24 }, (_, i) =>
            copy(
              'waiting',
              'run-live-3',
              200 + i,
              scene.has('long-copies')
                ? `${'가'.repeat(83)}${i.toString().padStart(2, '0')}.png`
                : `cam2-${String(200 + i).padStart(6, '0')}.png`,
              '2026-12-01T05:14:00Z',
            ),
          )
        : [];
    const noted: PassCopyIssue[] = scene.has('pass-copy-noted')
      ? [
          {
            ...copy('noted', 'run-live-3', 25, 'cam2-000531.png', '2026-12-01T05:16:00Z'),
            finding: 101,
            reason: 'copy_name_taken',
            place: '불합격',
            file: '불합격/run-live-3-25-cam2-000531 (보존 4f1c2ab0).png',
            other: '불합격/run-live-3-25-cam2-000531.png',
          },
          {
            ...copy('noted', 'run-live-2', 26, 'cam2-000102.png', '2026-12-01T05:15:00Z'),
            finding: 102,
            reason: 'stage_left',
            file: '.a21b7de6',
          },
          {
            ...copy('waiting', 'run-live-3', 23, 'cam2-000523.png', '2026-12-01T05:17:00Z'),
            reason: 'copy_not_on_record',
          },
          ...[27, 28].map((id) => ({
            ...copy('waiting', 'run-live-2', id, `cam2-0001${id}.png`, '2026-12-01T05:18:00Z'),
            reason: 'folder_changed' as const,
            folderChanged: true,
          })),
        ]
      : [];
    return [...few, ...many, ...found, ...replaced, ...leaving, ...noted]
      .filter((item) => !acknowledgedCopies.has(passCopyKey(item)))
      .sort(
        (a, b) =>
          Number(b.inPassFolder) - Number(a.inPassFolder) ||
          Number(b.warnsPhoto) - Number(a.warnsPhoto) ||
          Number(a.state === 'waiting') - Number(b.state === 'waiting'),
      );
  };
  const passCopies = (offset: number): PassCopyIssues & { passFolderMissing: number } => {
    const open = openPassCopies();
    const count = (state: PassCopyIssue['state']) =>
      open.filter((item) => item.state === state).length;
    const items = open.slice(offset, offset + 20);
    return {
      passFolderMissing: 0,
      missing: count('missing'),
      waiting: count('waiting'),
      released: count('released'),
      unconfirmed: count('unconfirmed'),
      unclear: count('unclear'),
      found: count('found'),
      elsewhere: count('elsewhere'),
      foreign: count('foreign'),
      replaced: count('replaced'),
      unlisted: count('unlisted'),
      noted: count('noted'),
      folderChanged: open.filter((item) => item.folderChanged).length,
      inPassFolder: open.filter((item) => item.inPassFolder).length,
      warnsPhoto: open.filter((item) => item.warnsPhoto).length,
      ...(scene.has('copy-folder-held') && {
        notCompared: {
          since: '2026-12-01T05:10:00Z',
          folders: [{ folder: FOLDERS.output[0] ?? '', reason: 'unconfirmed' as const }],
          inspections: 0,
        },
      }),
      moved: 2,
      acknowledged: acknowledgedCopies.size,
      items,
      next: offset + items.length < open.length ? offset + items.length : null,
    };
  };
  /** 담당자가 읽었다고 기록한 업데이트 알림 (프로젝트) */
  let noticeRead = 0;
  const ledgerLost = scene.has('lost-ledger') || scene.has('lost-ledger-address');
  const readLoss = new Set<string>();
  const ledgerLoss = (id: string) =>
    ledgerLost && id === 'recent-screw' && !readLoss.has(id)
      ? { foundAt: '2026-12-27T01:12:00Z', hadAddress: scene.has('lost-ledger-address') }
      : null;
  const acknowledgedNotices = new Set<string>();
  /** 현장 근거 장면 (record=field-evidence) */
  const fieldScene = scene.has('field-evidence');
  /** 운영 모델의 평가가 아직 없는 두 상태 */
  const passScene = scene.has('pass-unknown')
    ? 'unknown'
    : scene.has('pass-failed')
      ? 'held'
      : null;
  const openExample = scene.has('auto-pass-open') || fieldScene;
  /** 프로젝트별 현장 근거의 상태: 한 번이라도 열렸는가, 마지막 알림 */
  const fieldState = new Map<
    string,
    { everOpen: boolean; notice: Record<string, unknown> | null }
  >();
  const fieldStateOf = (id: string) => {
    let st = fieldState.get(id);
    if (!st) fieldState.set(id, (st = { everOpen: false, notice: null }));
    return st;
  };
  /** 프로젝트별 현장 근거 설정 (서버 기본: 표본 5%, 기한 24시간, 양품만 시작은 검증될 때까지 보류) */
  const fieldSettings = new Map<string, FieldSettings>();
  /** 목표를 강화하기 전에 자동 합격한 판정 번호 (담당자에게만 보인다) */
  const passesBefore = new Map<string, string[]>();
  const fieldSettingsOf = (id: string): FieldSettings =>
    fieldSettings.get(id) ?? {
      fieldAuditPercent: 5,
      fieldPendingHours: 24,
      goodOnlyStartingMode: 'hold_until_verified',
    };
  const secondPercent = new Map<string, number>();
  const samplePercent = (id: string) =>
    secondPercent.get(id) ? 100 : fieldSettingsOf(id).fieldAuditPercent;
  function saveFieldSettings(projectId: string, { expected, ...settings }: FieldSettingsChange) {
    rec(projectId);
    // 서버처럼 담당자(또는 관리자)만 바꾸고, 비율은 1~100의 정수다.
    if (!access.actions.includes('manage'))
      throw new ApiError('forbidden', '관리 담당자만 자동 합격 기준을 변경할 수 있습니다.');
    const current = fieldSettingsOf(projectId);
    if (
      expected &&
      (expected.fieldAuditPercent !== current.fieldAuditPercent ||
        expected.fieldPendingHours !== current.fieldPendingHours ||
        expected.goodOnlyStartingMode !== current.goodOnlyStartingMode)
    )
      throw new ApiError(
        'field_settings_changed',
        '다른 담당자가 기준을 변경했습니다. 화면을 새로 고친 뒤 변경할 값을 다시 입력하십시오.',
      );
    const p = settings.fieldAuditPercent;
    if (!Number.isInteger(p) || p < 1 || p > 100)
      throw new ApiError('invalid_request', '표본 비율은 1~100 사이의 정수여야 합니다.');
    const h = settings.fieldPendingHours;
    if (h !== undefined && (!Number.isInteger(h) || h < 1 || h > 168))
      throw new ApiError('invalid_request', '표본 확인 기한은 1~168 사이의 정수(시간)여야 합니다.');
    fieldSettings.set(projectId, { ...fieldSettingsOf(projectId), ...settings });
    return { ...settings };
  }
  // 앞선 후보의 실패 기록을 펼쳐 둔 채 다음 학습을 중지하거나 끝내는 장면.
  let firstCandidate: string | undefined;
  let interrupted = false;
  /** 승인되지 않은 파일로 시작하는 회전 박스 모델은 사람이 확인해야 시작한다 (서버의 409 confirmation_required) */
  const confirmRotated = (
    asked: (AdvancedOptions | undefined)[] | undefined,
    confirmations: string[] | undefined,
  ) => {
    if (
      opts.rotatedUnapproved &&
      asked?.some((o) => o?.model === 'rfdetr_nano_obb') &&
      !confirmations?.includes('pretrained_required')
    )
      throw new ConfirmationRequired({
        code: 'pretrained_required',
        message:
          '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 지정할 수 없습니다. 학습은 시작할 수 있지만 결과는 시험용으로만 볼 수 있습니다.',
        howToRegister:
          '서버 관리자가 관리 → 사전 학습 파일 화면이나 deploy/register-pretrained 명령으로 회전 박스 모델의 사전 학습 파일을 승인하면 운영에 지정할 수 있습니다.',
      });
  };
  const training = new FakeTraining(
    opts.speedUp,
    (projectId, child, stopping) => {
      if (scene.has('retry-training')) firstCandidate ??= child;
      const p = rec(projectId).project;
      let j = jobs.get(child);
      if (!j) {
        if (p.status !== 'training') editsOf(projectId).sinceRun = new Set();
        j = {
          id: child,
          projectId,
          startedAt: performance.now(),
          cancelled: false,
          finalized: false,
          watchers: new Set(),
        };
        jobs.set(child, j);
        p.jobId = child;
        p.status = 'training';
        reach(p, 'train');
      }
      if (stopping) j.stopAt ??= performance.now();
      const snapshot = jobSnapshot(j);
      j.finalized = snapshot.status !== 'running' && snapshot.status !== 'stopping';
      for (const watcher of j.watchers) watcher(snapshot);
      return snapshot;
    },
    (projectId, state) => {
      const p = rec(projectId).project;
      const edits = editsOf(projectId);
      // 후보 시험은 후보마다 끝을 알린다: 첫 후보가 이미 넘긴 편집 기록을 빈 것으로 덮지 않는다.
      if (state === 'done' && edits.sinceRun) edits.sinceModel = new Set(edits.sinceRun);
      edits.sinceRun = null;
      p.status =
        state === 'done' || (state === 'failed' && training.latest(projectId))
          ? 'trained'
          : state === 'stopped'
            ? 'cancelled'
            : 'draft';
    },
    // 저장한 검증 결과는 운영 보류와 표본 확인을 적용하기 전의 판정이다.
    (id) =>
      records.get(id)?.project.task === 'goodbad'
        ? binaryEvaluation(openExample, 0.6, false)
        : undefined,
  );
  training.legacy = scene.has('legacy');
  training.scene = scene;
  /** 이 어댑터가 만들어지기 전부터 있던 모델(시작 화면 예시)은 잰 기록을 지닌다 */
  const insightStart = Date.now() / 1000 - 60;
  const trainingInsight = createFakeTrainingInsight({
    speedUp: opts.speedUp,
    task: (projectId) => rec(projectId).project.task,
    job: (projectId, jobId) => {
      const j = jobs.get(jobId);
      if (!j || j.projectId !== projectId) return null;
      const snap = jobSnapshot(j);
      const stage = snap.stage;
      const done =
        stage < 2 ? 0 : stage === 2 ? Math.floor(snap.stageFraction * TOTAL_ROUNDS) : TOTAL_ROUNDS;
      const adv = pendingModel.get(jobId) ?? null;
      const task = rec(projectId).project.task;
      return {
        state:
          snap.status === 'cancelled'
            ? 'stopped'
            : snap.status === 'done' || snap.status === 'failed' || snap.status === 'stopping'
              ? snap.status
              : 'running',
        done: snap.status === 'done' ? TOTAL_ROUNDS : done,
        total: TOTAL_ROUNDS,
        singleFit: (task === 'goodbad' && !adv) || adv?.model === 'frozen_resnet18',
      };
    },
    search: (projectId, searchId) => {
      try {
        return training.getSearch(projectId, searchId);
      } catch {
        return null;
      }
    },
    model: (projectId, modelId) => {
      const item = training.list(projectId).items.find((i) => i.id === modelId);
      if (!item) return null;
      const epochs = item.trainingOptions?.epochs;
      return {
        singleFit: item.model === 'frozen_resnet18',
        epochs: typeof epochs === 'number' && epochs > 0 ? epochs : TOTAL_ROUNDS,
      };
    },
    seeded: (projectId, modelId) =>
      (training.list(projectId).items.find((i) => i.id === modelId)?.createdAt ?? Infinity) <
      insightStart,
  });
  /**
   * 학습 자료와 지금의 차이: 운영 모델 뒤에 바뀐 사진, 학습 중인 작업 뒤에 바뀐 사진.
   * 학습이 끝나면 학습 중에 바뀐 사진이 새 모델 뒤의 변경이 된다 (다음 학습부터 반영).
   */
  const edits = new Map<string, { sinceModel: Set<string>; sinceRun: Set<string> | null }>();
  const editsOf = (id: string) => {
    let e = edits.get(id);
    if (!e) {
      e = { sinceModel: new Set(), sinceRun: null };
      edits.set(id, e);
    }
    return e;
  };
  const touch = (projectId: string, photoIds: readonly string[]) => {
    const e = editsOf(projectId);
    for (const id of photoIds) {
      e.sinceModel.add(id);
      e.sinceRun?.add(id);
    }
  };
  const listWithFigures = async (projectId: string) => {
    const listed = training.list(projectId);
    const models = {
      ...listed,
      items: listed.items.map((item) => ({
        ...item,
        timing: trainingInsight.timingOf(projectId, item.id),
      })),
    };
    if (!models.items.length) return models;
    const facts = await fakeTestFacts(projectId);
    if (!facts) return models;
    return {
      ...models,
      items: models.items.map((item) => ({
        ...item,
        metrics: {
          ...item.metrics,
          test: item.validationOnly
            ? null
            : {
                total: facts.total,
                missed: facts.missed,
                failed: 0,
              },
        },
      })),
    };
  };
  /**
   * 이전 버전에서 방향 정보가 있는 사진을 그대로 읽은 모델. 서버(evaluation_orientation)와 같은 답을 모든 화면에 준다.
   * turned-photos: 평가 사진만, turned-learned: 학습 사진만, turned-training: 둘 다,
   * turned-checking: 서버가 아직 확인하고 있다. 다시 평가하면 평가 안내만 없어지고 저장된 수치는 돌아오지 않는다.
   */
  const orientationOf = () => {
    const checking = scene.has('turned-checking');
    const fact = (photos: number) =>
      checking
        ? { status: 'unknown' as const, photos: 0, unread: photos, checking }
        : { status: 'affected' as const, photos, unread: 0 };
    const measured = [...reevaluations.values()].flat().some((e) => !e.partial);
    const required: EvaluationRequired | null =
      checking ||
      scene.has('turned-photos') ||
      scene.has('turned-training') ||
      scene.has('changed-inputs')
        ? {
            ...fact(3),
            ...(scene.has('changed-inputs') ? { status: 'inputs' as const } : {}),
            canReevaluate: true,
            evaluatedAt: '2026-12-01T00:00:00+00:00',
            reevaluatedAt: measured ? '2026-12-23T00:00:00+00:00' : null,
          }
        : null;
    const learned =
      checking || scene.has('turned-learned') || scene.has('turned-training') ? fact(12) : null;
    return { required, learned };
  };
  /** 다시 평가한 기록 (모델 id → 최신 순) */
  const reevaluations = new Map<string, Reevaluation[]>();
  let evaluationSeq = 0;
  const archives = new Map<string, { at: string; deletedAt: string | null }>();
  /** 끝낸 두 사람 확인 (프로젝트/항목) */
  const secondDone = new Set<string>();
  const reopenSecond = (projectId: string, item: string) =>
    secondDone.delete(`${projectId}/${item}`);
  const inspections = new FakeInspections(
    opts.speedUp,
    (id) => rec(id).project.task,
    (id) => training.isPatch(id),
    // 서버처럼: 자동 합격이 보류면(담당자가 먼저 허용하지 않았으면) 합격 판정을 재검으로 보낸다.
    (id) => {
      // 현장 근거 장면의 보류는 아래 field 갈고리가 정한다 (모든 사진을 현장 확인으로 보낸다).
      if (fieldTracked(rec(id).project)) return null;
      const e = evidenceOf(rec(id).project);
      if (!e || evidenceState(e) !== 'held') return null;
      // 잠금만으로 막힌 합격에는 사진의 사유를 적는다 (pass_invariant.decide).
      return e.reason === 'automatic_pass_not_offered'
        ? 'pass_candidate_held'
        : (e.reason ?? 'miss_bound_exceeded');
    },
    {
      samplePercent,
      mode: (id) => {
        const p = rec(id).project;
        if (!fieldTracked(p)) return null;
        const e = fieldEvidenceOf(p);
        return {
          suspended: !opened || evidenceState(e) === 'held',
          everOpen: fieldStateOf(id).everOpen,
          percent: samplePercent(id),
          stride: Math.max(1, Math.round(100 / samplePercent(id))),
        };
      },
      changed: (id, change) => {
        const p = rec(id).project;
        const target = p.missRateTarget ?? FIELD_TARGET;
        const rows = inspections.fieldRows(id);
        const row = rows.find((r) => r.runId === change.runId && r.rowId === change.rowId);
        if (!row) return;
        const before: FieldRow[] = rows.map((r) =>
          r === row ? { ...r, decision: change.before } : r,
        );
        const now = permission(fieldSummary(rows), target);
        const prior = permission(fieldSummary(before), target);
        const st = fieldStateOf(id);
        if (!now.reviewAllNormal) st.everOpen = true;
        const notice = noticeFor(prior, now, {
          ...change,
          stream: row.stream,
          wouldPass: row.wouldPass,
          modelId: training.latest(id) ?? null,
          time: new Date().toISOString(),
        });
        if (notice) st.notice = notice;
      },
    },
  );
  const kindCount = /^kinds-(\d+)$/.exec(opts.reviewScene ?? '')?.[1];
  if (kindCount)
    inspections.kinds = Array.from({ length: Number(kindCount) }, (_, i) => `불량 종류 ${i + 1}`);
  /** 프로젝트 id → 가장 최근 사전 박스 작업 */
  const prelabelLatest = new Map<string, string>();
  /** 문자 읽기 프로젝트의 운영 리더 */
  const readingActive = new Map<string, string>();
  const reading = createFakeReading({
    speedUp: opts.speedUp,
    engineMissing: opts.ocrMissing,
    trainingMissing: opts.ocrTrainingMissing,
    activate: (id, modelId) => {
      training.firstReader(id, modelId);
      readingActive.set(id, modelId);
      const r = rec(id);
      r.project.status = 'trained';
      for (const step of ['data', 'train'] as const)
        if (!r.project.reached.includes(step)) r.project.reached = [...r.project.reached, step];
    },
  });
  const enhancement = createFakeEnhancement({
    speedUp: opts.speedUp,
    graphInstalled: opts.realesrnetInstalled,
    engineMissing: opts.enhancementEngineMissing,
    taskOf: (id) => rec(id).project.task,
    photosOf: (id) => {
      const d = rec(id).dataset;
      const list =
        d.kind === 'classification'
          ? Object.values(d.photos)
          : d.kind === 'detection' || d.kind === 'segmentation'
            ? d.photos
            : [];
      return list.map((p) => ({ id: p.id, name: p.file, url: p.url }));
    },
    finished: (id) => {
      const r = rec(id);
      r.project.status = 'trained';
      for (const step of ['data', 'train'] as const)
        if (!r.project.reached.includes(step)) r.project.reached = [...r.project.reached, step];
    },
  });
  const pendingModel = new Map<string, AdvancedOptions | null>();
  /** 시험용 경합을 한 번만 일으킨다 */
  const raced = new Set<string>();
  let projectSeq = 0;
  let jobSeq = 0;
  let labelSeq = 0;

  function newRecord(
    id: string,
    name: string,
    task: TaskKind,
    filled: boolean,
    status: Project['status'],
    reached: Step[],
  ): ProjectRecord {
    const factory = new PhotoFactory(id);
    const masks = new Map<string, MaskState>();
    const dataset =
      task === 'segmentation'
        ? filled
          ? buildSegmentationSample(factory, masks)
          : emptySegmentation()
        : filled
          ? buildSampleDataset(task, factory)
          : emptyDataset(task);
    const rec: ProjectRecord = {
      project: { id, name, task, status, normalLabel: null, reached },
      factory,
      dataset,
      resolved: {},
      masks,
      threshold: 0.6,
      stale: false,
    };
    records.set(id, rec);
    return rec;
  }

  // 시작 화면의 "최근 프로젝트" 세 개
  const RECENT: {
    id: string;
    name: string;
    task: TaskKind;
    statusText: string;
    badge: ProjectSummary['badge'];
    resumeAt: 'data' | 'result';
    cover: PhotoSpec;
  }[] = [
    {
      id: 'recent-screw',
      name: F.projects[0].name,
      task: 'goodbad',
      statusText: F.projects[0].status,
      badge: { tone: 'plain', text: F.projects[0].badge },
      resumeAt: 'result',
      cover: { kind: 'bolt', defect: 'rust', seed: 300 },
    },
    {
      id: 'recent-parts',
      name: F.projects[1].name,
      task: 'kinds',
      statusText: F.projects[1].status,
      badge: { tone: 'plain', text: F.projects[1].badge },
      resumeAt: 'data',
      cover: { kind: 'nut', seed: 612 },
    },
    {
      id: 'recent-bracket',
      name: F.projects[2].name,
      task: 'location',
      statusText: F.projects[2].status,
      badge: { tone: 'plain', text: F.projects[2].badge },
      resumeAt: 'data',
      cover: { kind: 'plate', seed: 905, defects: [{ t: '찍힘', x: 60, y: 58, w: 9, h: 8 }] },
    },
  ];
  const recent = RECENT.map((x) => ({ ...x }));
  for (const r of recent) {
    const done = r.resumeAt === 'result';
    const record = newRecord(
      r.id,
      r.name,
      r.task,
      true,
      done ? 'trained' : 'draft',
      done ? ['start', 'data', 'train', 'result'] : ['start', 'data'],
    );
    // 이미 학습한 양품·불량 예시의 기준은 사진 화면을 열기 전부터 정해져 있다.
    if (done && r.task === 'goodbad') record.project.normalLabel = F.labels.good;
    if (done) training.seed(r.id, r.task);
  }
  if (scene.has('changed')) touch('recent-screw', ['p1', 'p2', 'p3']);
  if (fieldScene)
    for (const r of records.values())
      if (r.project.task === 'goodbad') r.project.missRateTarget = FIELD_TARGET;
  // 이상 영역 예시: 목록에는 없고 주소로만 연다 (결과·근거·입력 방식 화면을 찍으려고 둔다).
  const anomalyGoodOnly = scene.has('anomaly-good-only');
  {
    const r = newRecord(ANOMALY_ID, ANOMALY_NAME, 'anomaly', false, 'trained', [
      'start',
      'data',
      'train',
      'result',
    ]);
    r.dataset = fakeAnomalyDataset(r.factory, anomalyGoodOnly);
    r.project.normalLabel = null;
    training.seed(ANOMALY_ID, 'anomaly');
  }
  // 검출·영역 분할 실데이터 모양 장면 (record=dense-*): 목록에는 없고 주소로만 여는 예시 둘
  const denseScene = denseSceneOf(opts.record);
  const savedDetection =
    denseScene && scene.has('saved-evaluation') ? savedDetectionFacts(denseScene) : undefined;
  if (denseScene) {
    const done: Step[] = ['start', 'data', 'train', 'result'];
    newRecord(DENSE_DETECTION_ID, F.denseNames.detection, 'location', true, 'trained', done);
    training.seed(DENSE_DETECTION_ID, 'location', savedDetection);
    newRecord(
      DENSE_SEGMENTATION_ID,
      F.denseNames.segmentation,
      'segmentation',
      true,
      'trained',
      done,
    );
    training.seed(DENSE_SEGMENTATION_ID, 'segmentation');
  }
  if (opts.manyPhotos > 0) {
    const r = records.get('recent-bracket');
    if (r && r.dataset.kind === 'detection') r.dataset = manyPhotos(r.dataset, opts.manyPhotos);
  }

  const rec = (id: string): ProjectRecord => {
    const r = records.get(id);
    if (!r) throw new ApiError('not-found', common.projectNotFound);
    return r;
  };
  const classification = (id: string): ClassificationDataset => {
    const d = rec(id).dataset;
    if (d.kind !== 'classification') throw new ApiError('wrong-task', F.taskNotFound.noLabels);
    return d;
  };
  const detection = (id: string): DetectionDataset => {
    const d = rec(id).dataset;
    if (d.kind !== 'detection') throw new ApiError('wrong-task', F.taskNotFound.noBoxes);
    return d;
  };
  const inputChangesOf = (id: string, latest = false): Project['inputChanges'] => {
    const e = edits.get(id);
    const out: NonNullable<Project['inputChanges']> = [];
    const running = [...jobs.values()].find((j) => j.projectId === id && !j.finalized);
    if (running && e?.sinceRun)
      out.push({
        modelId: running.id,
        running: true,
        active: false,
        added: 0,
        removed: 0,
        edited: e.sinceRun.size,
        count: e.sinceRun.size,
      });
    const used = (latest ? null : training.activeOf(id)) ?? training.latest(id);
    if (used && e && e.sinceModel.size > 0)
      out.push({
        modelId: used,
        running: false,
        active: true,
        added: 0,
        removed: 0,
        edited: e.sinceModel.size,
        count: e.sinceModel.size,
      });
    return out;
  };
  /** 담당자가 근거 부족을 알고 먼저 허용한 기록 (프로젝트 id → 계정·시각). 목표를 바꾸면 지운다. */
  const autoOk = new Map<string, { actor: string; at: number; writtenReason?: string }>();
  /** 양품/불량 분류의 학습한 모델에만 근거가 있다 (실험용 패치 모델은 따로 보류한다). */
  const evidenceOf = (p: Project) => {
    const e = openedEvidenceOf(p);
    return e && !opened ? closedEvidence(e) : e;
  };
  /** 자동 합격을 여는 서버의 근거. 닫힌 서버의 답은 위에서 이 값을 비워 만든다. */
  const openedEvidenceOf = (p: Project) =>
    denseScene && (p.id === DENSE_DETECTION_ID || p.id === DENSE_SEGMENTATION_ID)
      ? denseEvidence(
          p.task === 'location' ? 'location' : 'segmentation',
          denseScene,
          p.missRateTarget ?? 0.05,
          training.latest(p.id) ?? null,
          p.id === DENSE_DETECTION_ID ? savedDetection : undefined,
        )
      : fieldTracked(p)
        ? fieldEvidenceOf(p)
        : p.id === ANOMALY_ID
          ? fakeAnomalyEvidence(
              anomalyGoodOnly,
              p.missRateTarget ?? 0.05,
              fieldSettingsOf(p.id).goodOnlyStartingMode,
            )
          : p.task === 'goodbad' && p.status === 'trained' && !training.isPatch(p.id)
            ? fakeEvidence(
                binaryGate(openExample, rec(p.id).threshold, !openExample && !autoOk.has(p.id)),
                p.missRateTarget ?? 0.05,
                autoOk.get(p.id) ?? null,
                training.latest(p.id) ?? null,
                rec(p.id).threshold,
              )
            : null;
  /** 현장 근거 장면에서 근거를 따르는 프로젝트: 학습한 양품/불량 분류 (패치 모델 제외) */
  function fieldTracked(p: Project): boolean {
    return fieldScene && p.task === 'goodbad' && p.status === 'trained' && !training.isPatch(p.id);
  }
  /** 검증 근거(가짜 결과의 60개와 같다) + 현장 확인 → 지금의 근거 (서버 operatingEvidence와 같은 모양) */
  function fieldEvidenceOf(p: Project): PassEvidence {
    const target = p.missRateTarget ?? FIELD_TARGET;
    const field = fieldSummary(inspections.fieldRows(p.id));
    const gate = permission(field, target);
    const st = fieldStateOf(p.id);
    const override = gate.reason ? (autoOk.get(p.id) ?? null) : null;
    if (!gate.reviewAllNormal || override) st.everOpen = true;
    const noticeType = typeof st.notice?.type === 'string' ? st.notice.type : null;
    return {
      modelId: training.latest(p.id) ?? null,
      threshold: rec(p.id).threshold,
      reason: scene.has('unmeasured-miss') ? 'unmeasured_pass_miss' : gate.reason,
      override,
      missRateTarget: target,
      defects: gate.independentDefects,
      misses: gate.independentMisses,
      upper95: gate.missRateUpper95,
      needed: gate.additionalZeroMissDefectsNeeded,
      onlyGood: false,
      targetReviewShare: 0.1,
      reviewRanking: rankedCapture(
        binaryGate(true, rec(p.id).threshold, gate.reviewAllNormal && !override).reviewList,
      ),
      validation: OPEN_GATE.validation ?? null,
      field,
      verified: gate.verified,
      closedAgainReason: gate.reviewAllNormal
        ? (noticeType ?? (field.observedPassMiss ? 'confirmed_pass_miss' : null))
        : null,
    };
  }
  /** 이름표의 생성·이름 변경·삭제와 양품 이름표 변경마다 달라지는 설정 번호 (실제 서버의 설정 ETag에 해당) */
  const settingsRevisionOf = (r: ProjectRecord): string =>
    JSON.stringify([
      r.dataset.kind === 'classification' ? r.dataset.labels.map((l) => [l.id, l.name]) : [],
      r.project.normalLabel,
      !!r.project.normalLabelCleared,
    ]);
  /** 화면에 주는 데이터에는 그때의 설정 번호가 들어간다. 받은 뒤에 바뀌면 번호가 어긋난다. */
  const seenDataset = (r: ProjectRecord): Dataset =>
    r.dataset.kind === 'classification'
      ? { ...r.dataset, settingsRevision: settingsRevisionOf(r) }
      : r.dataset;

  const snapshot = (p: Project): Project => ({
    ...p,
    settingsRevision: settingsRevisionOf(rec(p.id)),
    photoCount: Object.keys(rec(p.id).dataset.photos).length,
    ...(passesBefore.has(p.id) && access.actions.includes('manage')
      ? { passesBeforeTightening: passesBefore.get(p.id)! }
      : {}),
    passEvidence: evidenceOf(p),
    missRateTarget: p.missRateTarget ?? 0.05,
    targetReviewShare: p.targetReviewShare ?? 0.1,
    inputChanges: inputChangesOf(p.id),
    reached: [...p.reached],
    activeModelId: training.activeOf(p.id) ?? readingActive.get(p.id) ?? null,
    modelFilesChangedAt: training.filesChangedAt(p.id),
    latestModelId: training.latest(p.id) ?? readingActive.get(p.id) ?? null,
    latestSearchId: training.latestSearch(p.id),
    latestPrelabelJobId: prelabelLatest.get(p.id) ?? null,
    lastTraining: lastRun(p.id),
  });
  const reach = (p: Project, step: Step) => {
    if (!p.reached.includes(step)) p.reached = [...p.reached, step];
  };

  /* ---------- 만들기 ---------- */
  function jobSnapshot(j: JobRecord): TrainingJob {
    const r = rec(j.projectId);
    const total =
      r.dataset.kind === 'classification'
        ? r.dataset.labels.reduce((n, l) => n + l.photoIds.length, 0)
        : r.dataset.photos.length;
    const trainCount = Math.round(total * 0.8);
    // 멈춤을 접수하면 진행이 그 자리에 머문다.
    const raw = opts.gpuHeld
      ? 0
      : (((j.stopAt ?? performance.now()) - j.startedAt) / 1000) * opts.speedUp;
    // 원본 보관 장면: 첫 칸(자료 준비)을 네 배로 늘려 진행이 보이게 한다
    const slowFirst = scene.has('transfer') ? 4 : 1;
    const first = STAGE_SECONDS[0] as number;
    const elapsed =
      raw < first * slowFirst
        ? raw / slowFirst
        : Math.min(TOTAL_SECONDS, raw - first * (slowFirst - 1));
    let stage = 4;
    let fraction = 1;
    let acc = 0;
    for (let i = 0; i < STAGE_SECONDS.length; i++) {
      const len = STAGE_SECONDS[i] as number;
      if (elapsed < acc + len) {
        stage = i;
        fraction = (elapsed - acc) / len;
        break;
      }
      acc += len;
    }
    // 원본 확인 장면: 첫 칸(사진 정리)이 끝날 때 원본이 맞지 않는 사진 세 장으로 실패한다.
    const integrity = scene.has('integrity') && stage >= 1;
    // 학습 실패 장면: 모델 학습 칸에 들어서면 작업자가 결과 없이 끝난다.
    const killed =
      Boolean(
        opts.trainFail || opts.trainFailRaw || opts.trainFailNothing || j.id === firstCandidate,
      ) &&
      stage >= 2 &&
      j.stopAt === undefined &&
      !j.cancelled;
    // 접수 → 확인의 두 단계: 확인(STOP_CONFIRM_SECONDS 뒤) 전에는 stopping이다.
    const confirmed =
      j.stopAt !== undefined &&
      ((performance.now() - j.stopAt) / 1000) * opts.speedUp >= STOP_CONFIRM_SECONDS;
    const status: TrainingJob['status'] = j.cancelled
      ? 'cancelled'
      : j.stopAt !== undefined
        ? confirmed
          ? 'cancelled'
          : 'stopping'
        : integrity || killed
          ? 'failed'
          : stage >= 4
            ? 'done'
            : 'running';
    const photoIds =
      r.dataset.kind === 'classification'
        ? Object.keys(r.dataset.photos)
        : r.dataset.photos.map((p) => p.id);
    if (killed)
      return {
        id: j.id,
        projectId: j.projectId,
        status,
        stage: 2,
        stageFraction: 0,
        round: 1,
        totalRounds: TOTAL_ROUNDS,
        trainCount,
        validationCount: total - trainCount,
        deviceNote: F.deviceNote,
        elapsedSeconds: elapsed * SIMULATED_FACTOR,
        timeLeft: { seconds: null, basis: 'done' },
        error: opts.trainFailNothing ? NOTHING_LEARNED : opts.trainFailRaw ? ENGINE_FAILED : KILLED,
        failureCause: opts.trainFailNothing
          ? { code: 'nothing_learned', detail: NOTHING_LEARNED }
          : opts.trainFailRaw
            ? { code: 'unknown', detail: ENGINE_FAILED }
            : { code: 'worker_stopped', detail: KILLED },
      };
    if (integrity)
      return {
        id: j.id,
        projectId: j.projectId,
        status,
        stage: 0,
        stageFraction: 1,
        round: 0,
        totalRounds: TOTAL_ROUNDS,
        trainCount,
        validationCount: total - trainCount,
        deviceNote: F.deviceNote,
        elapsedSeconds: elapsed * SIMULATED_FACTOR,
        timeLeft: { seconds: null, basis: 'done' },
        error: '보존 원본이 없거나 해시가 다릅니다.',
        failure: { code: 'photo_integrity', photoIds: photoIds.slice(0, 3) },
      };
    // 접수는 바로 끝나고, 첫 칸에서 서버가 학습 자료를 준비한다 (transfer: 기존 원본 보관 → 원본 확인).
    const preparation: TrainingJob['preparation'] | undefined =
      stage === 0 && status === 'running'
        ? scene.has('transfer') && fraction < 0.6
          ? {
              kind: 'transferring',
              checked: Math.round((fraction / 0.6) * 4800),
              total: 4800,
              seconds: Math.max(1, Math.round((1 - fraction / 0.6) * 120)),
            }
          : {
              kind: 'verifying',
              checked: Math.round(fraction * photoIds.length),
              total: photoIds.length,
              seconds: null,
            }
        : undefined;
    // GPU 대기 장면: 처음 몇 초는 장치를 기다린다 (시험용)
    const waiting = (opts.gpuHeld || (opts.gpuWait && elapsed < 2)) && status === 'running';
    return {
      ...(waiting ? { waitReason: 'no_free_gpu' } : {}),
      ...(preparation ? { preparation } : {}),
      id: j.id,
      sourceId: j.sourceId,
      projectId: j.projectId,
      status,
      stage: waiting ? 1 : stage,
      stageFraction: fraction,
      round: Math.min(TOTAL_ROUNDS, Math.floor(fraction * TOTAL_ROUNDS) + 1),
      totalRounds: TOTAL_ROUNDS,
      trainCount,
      validationCount: total - trainCount,
      deviceNote: waiting
        ? (serverMessages.waitReasons['no_free_gpu'] as string)
        : status === 'stopping'
          ? serverMessages.deviceStopping
          : F.deviceNote,
      elapsedSeconds: elapsed * SIMULATED_FACTOR,
      // 서버처럼 진행이 조금 쌓인 뒤에만 남은 시간을 말한다 (그 전에는 "계산 중").
      timeLeft:
        status === 'stopping'
          ? { seconds: null, basis: 'stopping' }
          : stage >= 4 || status !== 'running'
            ? { seconds: null, basis: 'done' }
            : stage === 3
              ? { seconds: null, basis: 'finishing' }
              : fraction > 0.1 || stage === 2
                ? {
                    seconds: Math.max(0, (TOTAL_SECONDS - elapsed) * SIMULATED_FACTOR),
                    basis: 'pace',
                  }
                : { seconds: null, basis: 'estimating' },
      note: F.demoNote(Math.round(TOTAL_SECONDS / opts.speedUp)),
    };
  }

  function tickJob(j: JobRecord) {
    const snap = jobSnapshot(j);
    if (snap.status !== 'running' && snap.status !== 'stopping' && !j.finalized) {
      j.finalized = true;
      if (j.timer) clearInterval(j.timer);
      const p = rec(j.projectId).project;
      const e = editsOf(j.projectId);
      // 새 학습이 실패해도 이전 모델은 남는다 (서버처럼 모델이 있으면 trained).
      if (snap.status === 'failed') p.status = training.latest(p.id) ? 'trained' : 'draft';
      if (snap.status === 'cancelled') p.status = 'cancelled';
      if (snap.status === 'done') {
        // 학습 중에 고친 사진은 새 모델의 자료에 없다: 다음 학습부터 반영된다.
        e.sinceModel = new Set(e.sinceRun ?? []);
        p.status = 'trained';
        const adv = pendingModel.get(j.id) ?? null;
        // 서버처럼 두 이름표 분류의 기본은 빠른 분류(동결 특징): 이어 학습 가중치가 없고 걸린 시간을 기록한다.
        if (p.task === 'goodbad' && !adv)
          j.sourceId = training.add(
            j.projectId,
            'frozen_resnet18',
            'fast',
            // 모델 기록에는 실제 엔진과 걸린 시간이 함께 남는다 (학습 옵션이 아니라 기록 값)
            {
              model: 'frozen_resnet18',
              pretrained: true,
              trainingSeconds: 12.4,
            } as AdvancedOptions,
            false,
          );
        else
          j.sourceId = training.add(
            j.projectId,
            adv?.model ?? fakeCatalogue(p.task).default,
            'fast',
            adv,
            !adv?.pretrained,
          );
        snap.sourceId = j.sourceId;
      }
      e.sinceRun = null;
    }
    for (const w of [...j.watchers]) w(snap);
  }

  async function importFill(r: ProjectRecord, input: ImportInput): Promise<ImportResult> {
    const step = opts.slow ? 400 : 110;
    const fresh = new PhotoFactory(r.project.id + '-i');
    const filled =
      r.project.task === 'segmentation'
        ? buildSegmentationSample(fresh, r.masks)
        : buildSampleDataset(r.project.task, fresh);
    const total =
      filled.kind === 'classification' ? Object.keys(filled.photos).length : filled.photos.length;
    await sleep(150 / opts.speedUp);
    let done = 0;
    while (done < total) {
      if (input.signal?.aborted) return { added: 0, unlabeled: 0, cancelled: true };
      done = Math.min(total, done + 4);
      input.onProgress?.({ done, total, current: `IMG_${String(done).padStart(4, '0')}.jpg` });
      await sleep(step / opts.speedUp);
    }
    if (input.signal?.aborted) return { added: 0, unlabeled: 0, cancelled: true };
    r.dataset = filled;
    return {
      added: total,
      unlabeled: filled.kind === 'classification' ? filled.unlabeled.length : 0,
    };
  }

  const unavailableTasks = {
    reading: opts.ocrMissing
      ? '문자 읽기 모델이 설치되지 않았습니다. 관리자에게 문자 읽기 모델 설치를 요청하십시오.'
      : undefined,
    enhancement: opts.enhancementEngineMissing
      ? '사진 복원 학습 환경이 설치되지 않았습니다. 관리자에게 사진 복원 학습 환경 설치를 요청하십시오.'
      : undefined,
  };
  const access = simulatedAccess(opts.role ?? 'admin');
  const organize = createFakeOrganize((id) => rec(id).dataset, {
    speedUp: opts.speedUp,
    actor: 'admin',
    ...(scene.has('team-people') ? { people: FAKE_PEOPLE } : {}),
    setDataset: (id, dataset) => {
      rec(id).dataset = dataset;
    },
  });
  const labelQuality = fakeLabelQuality((id) => rec(id).dataset, organize);
  const labelRequests = fakeLabelRequests(
    (id) => rec(id).dataset,
    (id) => api.getResults(id),
    (id) => rec(id).project.normalLabel,
  );
  const fieldReservations = new Map<string, Map<string, 'training' | 'holdout'>>();
  const reservations = (id: string) => {
    let rows = fieldReservations.get(id);
    if (!rows) fieldReservations.set(id, (rows = new Map()));
    return rows;
  };
  function removalCounts(id: string) {
    const r = rec(id);
    const photos =
      r.dataset.kind === 'classification'
        ? Object.keys(r.dataset.photos).length
        : r.dataset.photos.length;
    const models = r.project.status === 'trained' ? 1 : 0;
    const unknown = scene.has('holds-unavailable');
    const lost = scene.has('undelivered-corrections');
    const correctionIds = lost ? ['inspection-1', 'inspection-2'] : [];
    const correctionMessage = unknown
      ? '수신처에 전달되지 않는 판정 정정 통보가 몇 건인지 확인할 수 없습니다.'
      : lost
        ? `수신처에 전달되지 않는 판정 정정 통보가 2건 있습니다. 판정 번호 ${correctionIds.join(', ')}.`
        : '';
    return {
      name: r.project.name,
      photos,
      models,
      secondChecks: unknown ? null : 0,
      undecided: unknown ? null : 0,
      undeliveredCorrections: unknown ? null : lost ? 2 : 0,
      correctionIds,
      correctionMessage:
        correctionMessage && correctionMessage + ' 변경된 판정을 수신처에 직접 알려 주십시오.',
    };
  }

  const api: Api = {
    drafts: fakeLabelDrafts(
      fakeDraftHost({
        record: (p) => rec(p),
        saveAnnotation: (p, photo, a) => api.saveAnnotation(p, photo, a),
        saveMask: (p, f, edit) => api.saveMask(p, f, edit),
      }),
      60 / opts.speedUp,
      { interrupted: opts.draftJobInterrupted },
    ),
    smart: fakeSmart(
      (p, f) => {
        if (!access.actions.includes('label'))
          throw new ApiError('forbidden', '이 작업에 필요한 권한이 없습니다.');
        const ds = rec(p).dataset;
        if (ds.kind !== 'detection' && ds.kind !== 'segmentation')
          throw new Error(F.taskNotFound.noMasks);
        const size = ds.photos.find((photo) => photo.id === f)!.original!;
        return {
          ...size,
          revision:
            (ds.kind === 'detection' ? ds.annotations[f]?.revision : ds.masks[f]?.revision) ?? 0,
        };
      },
      async (p, f, s, label) => {
        const ds = rec(p).dataset;
        const [x, y, w, h] = s.tightBox;
        if (ds.kind === 'detection') {
          const photo = ds.photos.find((photo) => photo.id === f)!;
          const size = photo.original!;
          await api.saveAnnotation(p, photo, {
            reviewed: false,
            revision: s.revision + 1,
            boxes: [
              ...(ds.annotations[f]?.boxes ?? []),
              {
                id: s.id,
                cls: label,
                x: (100 * x) / size.width,
                y: (100 * y) / size.height,
                w: (100 * w) / size.width,
                h: (100 * h) / size.height,
              },
            ],
          });
        } else if (ds.kind === 'segmentation') {
          await api.saveMask(p, f, {
            reviewed: false,
            revision: s.revision,
            base: 'current',
            strokes: [
              {
                kind: 'rectangle',
                cls: label,
                points: [
                  [x, y],
                  [x + w - 1, y + h - 1],
                ],
              },
            ],
          });
        }
      },
    ),
    async explanation(url) {
      await sleep(40);
      return fakeExplanation(url);
    },
    async evaluationCharts(projectId) {
      const r = rec(projectId);
      if (training.isPatch(projectId) || !['goodbad', 'kinds', 'location'].includes(r.project.task))
        throw new ApiError(
          'unsupported_task',
          '점수 분포는 분류와 불량 위치 검출 모델에서 볼 수 있습니다.',
        );
      const evidence = evidenceOf(r.project);
      const charts = fakeEvaluationCharts(
        r.project.task,
        r.threshold,
        evidence ? !!evidence.reason && !evidence.override : !openExample,
        !scene.has('training-cutoff'),
        openExample,
      );
      const { required } = orientationOf();
      if (required && required.status !== 'inputs') {
        charts.preview = null;
        charts.previewUnavailable = 'evaluation_not_upright';
        charts.evaluationOrientation = required;
      }
      return opened ? charts : closedCharts(charts);
    },
    async routingForecast(projectId, modelId) {
      const r = rec(projectId);
      const evidence = evidenceOf(r.project);
      const trial = training.activeOf(projectId) !== modelId;
      const labelled =
        r.project.task === 'goodbad' && r.dataset.kind === 'classification' && r.project.normalLabel
          ? r.dataset.labels.reduce(
              (n, label) => (label.name === r.project.normalLabel ? n : n + label.photoIds.length),
              0,
            )
          : undefined;
      const forecast = fakeRoutingForecast(
        modelId,
        trial && evidence?.override ? { ...evidence, override: null } : evidence,
        samplePercent(projectId),
        projectId === DENSE_DETECTION_ID && modelId === training.latest(projectId)
          ? savedDetection
          : undefined,
        openExample,
        labelled,
      );
      const { required, learned } = orientationOf();
      return {
        ...(opened ? forecast : closedForecast(forecast)),
        settingsRevision: settingsRevisionOf(r),
        evaluationId: reevaluations.get(modelId)?.[0]?.id ?? null,
        ...(required
          ? { held: true, evaluationOrientation: required, evaluation: null, daily: null }
          : {}),
        ...(learned ? { held: true, trainingOrientation: learned, stored: null, fastest: [] } : {}),
      };
    },
    async labelQueue(projectId, modelId) {
      const ds = rec(projectId).dataset;
      const photos =
        ds.kind === 'detection'
          ? ds.photos.filter((p) => !ds.annotations[p.id]?.reviewed)
          : ds.kind === 'classification'
            ? ds.unlabeled.flatMap((id) => ds.photos[id] ?? [])
            : [];
      return {
        modelId,
        comparisonModelId: null,
        referencePhotos: 0,
        totalCandidates: photos.length,
        items: photos
          .slice()
          .reverse()
          .slice(0, 50)
          .map((p) => ({
            photoId: p.id,
            name: p.file,
            thumbnailUrl: p.url,
            reasons: ['등록된 사진에 확인할 이름표가 남아 있습니다.'],
            uncertainty: 0,
            disagreement: false,
            novelty: null,
            diversity: null,
          })),
      };
    },
    lineResponse: createFakeLineResponse(opts.fieldScene ?? ''),
    lineOriginals: createFakeLineOriginals({
      scene: opts.linePhotoScene ?? '',
      speedUp: opts.speedUp,
      isAdmin: () => (opts.role ?? 'admin') === 'admin',
      photoUrls: (id) => {
        const photos = rec(id).dataset.photos;
        return (Array.isArray(photos) ? photos : Object.values(photos)).map((p) => p.url);
      },
      reservations,
    }),
    trends: createFakeTrends({
      scene: opts.fieldScene ?? '',
      speedUp: opts.speedUp,
      activeModel: (id) => {
        try {
          return training.list(id).activeModelId ?? null;
        } catch {
          return null;
        }
      },
      photoUrls: (id) => {
        const photos = rec(id).dataset.photos;
        return (Array.isArray(photos) ? photos : Object.values(photos)).map((p) => p.url);
      },
    }),
    acceleration: createFakeAcceleration({ scene: sceneFromLocation(), speedUp: opts.speedUp }),
    field: createFakeField({
      reservations,
      scene: opts.fieldScene ?? '',
      watchScene: opts.watchScene ?? '',
      canManage: (opts.role ?? 'admin') === 'admin',
      speedUp: opts.speedUp,
      dataset: (id) => rec(id).dataset,
      activeModel: (id) => {
        try {
          return training.list(id).activeModelId ?? null;
        } catch {
          return null;
        }
      },
    }),
    smallestDefect: fakeSmallestDefect((opts.role ?? 'admin') === 'admin'),
    projectAccess: fakeProjectAccess(
      access,
      (id) => rec(id).dataset,
      (id) =>
        // 서버처럼 불량 가능성이 큰 재검부터 놓는다 (모델이 양품으로 봤으면 1 − 확신도).
        (
          inspections
            .list(id)
            .flatMap((run) =>
              inspections
                .rows(id, run.id, { verdict: 'REVIEW' })
                .items.filter((r) => !r.decision || r.needsReview)
                .map((r) => ({
                  id: (r.needsReview ? 'blocked/' : 'inspection/') + run.id + '-' + r.id,
                  kind: (r.needsReview ? 'blocked' : 'inspection') as 'blocked' | 'inspection',
                  run: run.id,
                  photoId: String(r.id),
                  photoName: r.name,
                  defectScore:
                    r.fieldAssignment?.stream === 'audit'
                      ? null
                      : typeof r.confidence === 'number' && r.prediction
                        ? r.prediction === (rec(id).project.normalLabel ?? '')
                          ? 1 - r.confidence
                          : r.confidence
                        : (r.score ?? null),
                  claimedBy: null,
                })),
            )
            .sort(
              (a, b) =>
                (b.defectScore ?? Number.POSITIVE_INFINITY) -
                (a.defectScore ?? Number.POSITIVE_INFINITY),
            ) as QueueItem[]
        ).concat(
          // ?review=second-inspection: 사람이 확정한 검사 사진마다 두 사람 확인 (민수가 먼저 확정한 것으로 본다)
          opts.reviewScene?.startsWith('second-inspection')
            ? inspections.list(id).flatMap((run) =>
                inspections
                  .rows(id, run.id, { limit: 10_000 })
                  .items.filter((r) => r.decision && !r.needsReview && !r.closureReason)
                  .map((r) => ({
                    id: `second/inspection/${run.id}-${r.id}/${r.decisionRevision}`,
                    kind: 'second' as const,
                    source: 'inspection' as const,
                    firstReviewer: '민수',
                    decision: r.decision ?? '',
                    confirmsReject: r.decision === 'NG' && run.mode !== 'sorting',
                    sorting: run.mode === 'sorting',
                    run: run.id,
                    photoId: String(r.id),
                    photoName: r.name,
                    claimedBy: null,
                  })),
              )
            : [],
        ),
      opts.reviewScene,
      {
        ...labelQuality.hooks,
        decided(id, item, action, reasons, note) {
          labelQuality.hooks.decided(id, item, action, reasons, note);
          // 서버처럼: 검사 사진의 다른 의견은 첫 확정을 풀어 재검으로 되돌린다.
          const photo = /^second\/inspection\/(.+)-(\d+)\/\d+$/.exec(item);
          if (photo?.[1] && photo[2])
            inspections[action === 'disagree' ? 'disagreed' : 'agreed'](
              id,
              photo[1],
              Number(photo[2]),
            );
        },
      },
      secondDone,
      secondPercent,
    ),
    labelQuality: labelQuality.api,
    labelRequests,
    capabilities: {
      teamSettings: true,
      simulatedAdministrator: access.role === 'admin',
      readFiles: false,
      removePhotos: true,
      removeDuplicates: true,
      emptyLabels: true,
      locationTask: true,
      segmentationTask: true,
      sampleProject: true,
      trainingEstimate: true,
      trainingOptions: true,
      speeds: ['빠르게', '보통', '꼼꼼하게'],
      inspection: true,
      modelPackage: true,
      projectManagement: true,
      normalLabel: true,
    },

    async listProjects() {
      // 직접 만들거나 샘플로 시작한 프로젝트는 목록 맨 위에 둔다.
      const created: ProjectSummary[] = [...records.values()]
        .filter((r) => r.project.id.startsWith('project-'))
        .reverse()
        .map((r) => {
          const count = Object.keys(r.dataset.photos).length;
          return {
            access,
            id: r.project.id,
            name: r.project.name,
            task: r.project.task,
            statusText: r.project.sample
              ? F.sampleStatus(count)
              : count
                ? serverMessages.status.arranging(count, '')
                : serverMessages.status.noPhotos(''),
            badge: {
              tone: 'plain',
              text: r.project.sample ? F.sampleBadge : serverMessages.status.resumeBadge,
            },
            resumeAt: r.project.status === 'trained' ? 'result' : 'data',
            cover: null,
            ...(r.project.sample ? { sample: true } : {}),
            latestModelId: training.latest(r.project.id),
            activeModelId: training.activeOf(r.project.id),
            modelFilesChangedAt: training.filesChangedAt(r.project.id),
            lastTraining: lastRun(r.project.id),
          };
        });
      const rows: ProjectSummary[] = [
        ...created,
        ...recent.map((x) => {
          const last = lastRun(x.id);
          return {
            access,
            id: x.id,
            name: x.name,
            task: x.task,
            // 서버 요약처럼 새 학습이 실패했으면 "모델 완성"이라 하지 않는다.
            statusText:
              last?.state === 'failed'
                ? trainingState.status.failed('')
                : last?.state === 'stopped' && x.resumeAt === 'result'
                  ? trainingState.status.stopped('')
                  : x.statusText,
            badge:
              last?.state === 'failed'
                ? { tone: 'plain' as const, text: trainingState.status.failedBadge }
                : x.badge,
            resumeAt: x.resumeAt,
            latestModelId: training.latest(x.id),
            activeModelId: training.activeOf(x.id),
            modelFilesChangedAt: training.filesChangedAt(x.id),
            cover: { id: `${x.id}-cover`, file: 'cover.jpg', url: photoDataUrl(x.cover) },
            lastTraining: last,
          };
        }),
      ];
      return rows.map((row) => {
        const state = row.lastTraining?.state;
        if (isActive(state))
          return {
            ...row,
            statusText: serverMessages.status.training(''),
            badge: { tone: 'plain', text: serverMessages.status.trainingBadge },
            resumeAt: 'train',
          };
        if (state === 'done' && row.latestModelId)
          return {
            ...row,
            statusText: serverMessages.status.trained(''),
            badge: { tone: 'plain', text: serverMessages.status.trainedBadge },
            resumeAt: 'result',
          };
        return row;
      });
    },

    async getSampleInfo() {
      const f = new PhotoFactory('sample');
      const ds = buildServerSample(f);
      const defects = ['', 'rust', '', 'scratch'];
      return {
        release: { line: opened, automaticPass: opened },
        available: true,
        unavailableTasks,
        name: SAMPLE_NAME,
        photoCount: ds.kind === 'classification' ? Object.keys(ds.photos).length : 0,
        thumbs: defects.map((d, i): Photo => ({
          id: `sample-thumb-${i}`,
          file: `sample-${i}.jpg`,
          url: photoDataUrl({ kind: 'bolt', defect: d, seed: 120 + i }),
        })),
      };
    },

    async renameProject(id, name) {
      const r = rec(id);
      r.project.name = name.trim();
      const item = recent.find((x) => x.id === id);
      if (item) item.name = r.project.name;
      return { ...snapshot(r.project), access };
    },

    async deleteProject(id) {
      const r = rec(id);
      if (r.project.status === 'training') throw new ApiError('training_running', F.projectBusy);
      const removed = removalCounts(id);
      records.delete(id);
      const i = recent.findIndex((x) => x.id === id);
      if (i >= 0) recent.splice(i, 1);
      return removed;
    },

    async setNormalLabel(id, label, revision) {
      const r = rec(id);
      // 실제 서버와 같은 순서로 거절한다: 번호 없음, 달라진 번호, 없는 이름표.
      if (revision === null)
        throw new ApiError('revision_required', friendlyMessage('revision_required', ''));
      if (revision !== settingsRevisionOf(r))
        throw new ApiError('policy_changed', friendlyMessage('policy_changed', ''));
      if (label !== null) {
        const known =
          r.dataset.kind === 'classification' && r.dataset.labels.some((l) => l.name === label);
        if (!known) throw new ApiError('not-found', common.labelNotFound);
      }
      r.project.normalLabel = label;
      r.project.normalLabelCleared = label === null;
      return { ...snapshot(r.project), access };
    },

    async setDirectionEnabled(id, enabled) {
      const r = rec(id);
      if (r.project.task !== 'location') throw new ApiError('not_available', common.labelNotFound);
      r.project.directionEnabled = enabled;
      return { ...snapshot(r.project), access };
    },

    async createProject({ task, name }) {
      const reason =
        task === 'reading' || task === 'enhancement' ? unavailableTasks[task] : undefined;
      if (reason) throw new ApiError('task_engine_unavailable', reason);
      projectSeq += 1;
      const r = newRecord(`project-${projectSeq}`, name, task, false, 'draft', ['start', 'data']);
      return { ...snapshot(r.project), access };
    },

    async createSampleProject() {
      projectSeq += 1;
      const r = newRecord(`project-${projectSeq}`, SAMPLE_NAME, 'goodbad', false, 'draft', [
        'start',
        'data',
      ]);
      // 서버처럼: 양품 12 · 불량 12, 모두 이름표가 있고 양품 이름표가 정해져 있다.
      r.dataset = buildServerSample(r.factory);
      if (scene.has('move-page')) {
        const good = r.dataset.labels[0]!;
        while (good.photoIds.length < 60) {
          const p = r.factory.make({ kind: 'bolt', seed: good.photoIds.length });
          r.dataset.photos[p.id] = p;
          good.photoIds.push(p.id);
        }
        for (const photo of Object.values(r.dataset.photos)) photo.revision = 1;
      }
      r.project.normalLabel = F.labels.good;
      r.project.sample = true;
      return { ...snapshot(r.project), access };
    },

    async getProject(id) {
      if (opts.slow) await sleep(600);
      const r = rec(id);
      const project = { ...snapshot(r.project), access };
      if (passScene && project.status === 'trained')
        Object.assign(project, { passEvidence: null, passState: passScene });
      return project;
    },

    async markStep(id, step) {
      const r = rec(id);
      reach(r.project, step);
      return { ...snapshot(r.project), access };
    },

    async getDataset(projectId, targetPhoto) {
      if (opts.slow) await sleep(600);
      const d = seenDataset(rec(projectId));
      // 실제 서버처럼 첫 쪽과 첫 미확인 사진이 든 쪽까지만 주고 나머지는 이어 받게 한다 (many).
      if (!targetPhoto && opts.manyPhotos > 0 && d.kind === 'detection') return firstPages(d);
      return d;
    },

    async getDatasetMore(projectId, cursor) {
      const d = rec(projectId).dataset;
      if (d.kind !== 'detection') throw new ApiError('wrong-task', F.taskNotFound.noBoxes);
      await sleep(40);
      return pageAt(d, Number(cursor));
    },

    async importPhotos(projectId, input) {
      const r = rec(projectId);
      if (r.project.task === 'reading') {
        await sleep(300 / opts.speedUp);
        return { added: reading.addSamples(projectId), unlabeled: 0 };
      }
      if (r.project.task === 'enhancement') {
        await sleep(300 / opts.speedUp);
        return { added: enhancement.addSamples(projectId), unlabeled: 0 };
      }
      if (opts.importError) {
        await sleep(500 / opts.speedUp);
        throw new ApiError('import-failed', F.importError.message, [...F.importError.details]);
      }
      if (scene.has('upload-quota')) {
        await sleep(300 / opts.speedUp);
        throw new ApiError(
          'upload_quota',
          friendlyMessage('upload_quota', '', { retryAfterSeconds: 3 * 3600 + 20 * 60 }),
        );
      }
      const empty =
        r.dataset.kind === 'classification'
          ? Object.keys(r.dataset.photos).length === 0
          : r.dataset.photos.length === 0;
      if (empty) return importFill(r, input);
      if (r.dataset.kind !== 'classification') return { added: 0, unlabeled: 0 };
      const ds = r.dataset;
      const target = input.labelId ? ds.labels.find((l) => l.id === input.labelId) : ds.labels[0];
      const partKind = guessKind(r, target?.id);
      if (input.labelId && target) {
        const defects =
          target.tone === 'bad' ? ['scratch', 'rust', 'crack', 'thread', 'chip'] : undefined;
        const added = extraPhotos(r.factory, partKind, 14, defects);
        r.dataset = {
          ...ds,
          photos: { ...ds.photos, ...Object.fromEntries(added.map((p) => [p.id, p])) },
          labels: ds.labels.map((l) =>
            l.id === target.id ? { ...l, photoIds: [...l.photoIds, ...added.map((p) => p.id)] } : l,
          ),
        };
        return { added: added.length, unlabeled: 0 };
      }
      const added = extraPhotos(r.factory, partKind, 5);
      r.dataset = {
        ...ds,
        photos: { ...ds.photos, ...Object.fromEntries(added.map((p) => [p.id, p])) },
        unlabeled: [...ds.unlabeled, ...added.map((p) => p.id)],
      };
      return { added: added.length, unlabeled: added.length };
    },

    ...(scene.has('move-page') && {
      async loadBin(projectId: string) {
        return seenDataset(rec(projectId));
      },
    }),
    async movePhotos(projectId, photoIds, target, onProgress, revisions) {
      const r = rec(projectId);
      if (scene.has('move-page') && photoIds.some((id) => revisions?.[id] !== 1))
        throw new ApiError('revision_required', friendlyMessage('revision_required', ''));
      onProgress?.(photoIds.length, photoIds.length);
      r.dataset = movePhotos(classification(projectId), photoIds, target);
      touch(projectId, photoIds);
      // 첫 칸 맨 앞에 들어간 사진 때문에 60번째 사진이 다음 쪽으로 밀린다.
      if (scene.has('move-page') && target === r.dataset.labels[0]?.id) {
        const d = r.dataset;
        const good = d.labels[0]!;
        good.photoIds.unshift(good.photoIds.pop()!);
        const photos = { ...d.photos };
        delete photos[good.photoIds[60]!];
        return {
          ...d,
          photos,
          labels: [
            { ...good, count: good.photoIds.length, photoIds: good.photoIds.slice(0, 60) },
            ...d.labels.slice(1),
          ],
        };
      }
      return seenDataset(r);
    },

    async removePhotos(projectId, photoIds) {
      const r = rec(projectId);
      r.dataset = removePhotos(classification(projectId), photoIds);
      touch(projectId, photoIds);
      return seenDataset(r);
    },

    async listDuplicates(projectId) {
      return reviewDuplicates(classification(projectId));
    },

    async removeDuplicates(projectId, choice) {
      const r = rec(projectId);
      const out = removeDuplicates(classification(projectId), choice);
      r.dataset = out.dataset;
      return {
        removed: out.removed,
        dataset: { ...out.dataset, settingsRevision: settingsRevisionOf(r) },
      };
    },

    async addLabel(projectId, name) {
      const r = rec(projectId);
      if (r.dataset.kind === 'segmentation') {
        const next = name.trim();
        if (r.dataset.classes.includes(next))
          throw new ApiError('duplicate-label', F.duplicateLabel(next));
        r.dataset = { ...r.dataset, classes: [...r.dataset.classes, next] };
        r.dataset.readiness = readinessOf(r.dataset, r.masks);
        return seenDataset(r);
      }
      const ds = classification(projectId);
      if (ds.labels.some((l) => l.name === name.trim()))
        throw new ApiError('duplicate-label', F.duplicateLabel(name.trim()));
      labelSeq += 1;
      r.dataset = addLabel(ds, name, `L-new-${labelSeq}`);
      return seenDataset(r);
    },

    async renameLabel(projectId, labelId, name) {
      const r = rec(projectId);
      if (r.dataset.kind === 'segmentation') {
        const from = labelId.replace(/^l:/, '');
        const next = name.trim();
        if (r.dataset.classes.some((c) => c === next && c !== from))
          throw new ApiError('duplicate-label', F.duplicateLabel(next));
        for (const m of r.masks.values()) m.palette = m.palette.map((c) => (c === from ? next : c));
        r.dataset = {
          ...r.dataset,
          classes: r.dataset.classes.map((c) => (c === from ? next : c)),
          masks: Object.fromEntries(
            Object.entries(r.dataset.masks).map(([id, m]) => [
              id,
              { ...m, classes: m.classes.map((c) => (c === from ? next : c)) },
            ]),
          ),
        };
        r.dataset.readiness = readinessOf(r.dataset, r.masks);
        return seenDataset(r);
      }
      const ds = classification(projectId);
      const next = name.trim();
      if (ds.labels.some((l) => l.name === next && l.id !== labelId))
        throw new ApiError('duplicate-label', F.duplicateLabel(next));
      r.dataset = {
        ...ds,
        labels: ds.labels.map((l) => (l.id === labelId ? { ...l, name: next } : l)),
      };
      return seenDataset(r);
    },

    async deleteLabel(projectId, labelId) {
      const r = rec(projectId);
      if (r.dataset.kind === 'segmentation') {
        const name = labelId.replace(/^l:/, '');
        const used = [...r.masks.values()].some((m) => name in pixelsPerClass(m.raster, m.palette));
        if (used) throw new ApiError('label-not-empty', F.labelNotEmpty);
        r.dataset = { ...r.dataset, classes: r.dataset.classes.filter((c) => c !== name) };
        r.dataset.readiness = readinessOf(r.dataset, r.masks);
        return seenDataset(r);
      }
      const ds = classification(projectId);
      const l = ds.labels.find((x) => x.id === labelId);
      if (l && l.photoIds.length > 0) throw new ApiError('label-not-empty', F.labelNotEmpty);
      r.dataset = { ...ds, labels: ds.labels.filter((x) => x.id !== labelId) };
      return seenDataset(r);
    },

    async saveAnnotation(projectId, photo, annotation: Annotation) {
      const r = rec(projectId);
      // 서버 규칙: 방향은 방향 있음 설정을 켠 프로젝트에서만, 방향은 길쭉한 상자에만
      if (
        !r.project.directionEnabled &&
        annotation.boxes.some((b) => b.rotated && b.rotated.direction != null)
      )
        throw new ApiError('direction_disabled', friendlyMessage('direction_disabled', ''));
      if (opts.saveDelayMs) await sleep(opts.saveDelayMs);
      const ds = detection(projectId);
      r.dataset = { ...ds, annotations: { ...ds.annotations, [photo.id]: annotation } };
      touch(projectId, [photo.id]);
      if (opts.manyPhotos > 0 && r.dataset.kind === 'detection') {
        r.dataset = withReadiness(r.dataset);
        return { annotation, readiness: r.dataset.readiness };
      }
      return { annotation };
    },

    async getTrainingHistory(projectId, limit = 50, before) {
      const rows = [...(runLog.get(projectId) ?? [])].reverse();
      const start = before ? rows.findIndex((row) => row.id === before) + 1 : 0;
      if (before && !start) throw new ApiError('not_found', '학습 기록을 찾을 수 없습니다.');
      return rows.slice(start, start + limit).map((e) => runOf(projectId, e));
    },

    async getTrainingPlan(projectId, speed) {
      const r = rec(projectId);
      const d = r.dataset;
      const heldOutOutlook = heldOutOf(r);
      const extra = {
        ...(heldOutOutlook ? { heldOutOutlook } : {}),
        ...(withoutPassLine(r) ? { passLineNotice: noPassLine(opened) } : {}),
        ...(opts.gpuOff ? { deviceProblem: FAKE_DEVICE_OFF } : {}),
        ...(opts.noPretrained && d.kind !== 'classification'
          ? {
              initializationReason: 'file_missing' as const,
              designationBlocker: {
                code: 'pretrained_required' as const,
                message:
                  '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 지정할 수 없습니다. 학습은 시작할 수 있지만 결과는 시험용으로만 볼 수 있습니다.' +
                  (d.kind === 'detection'
                    ? ' 파일 없이 학습한 모델은 불량을 거의 찾지 못할 수 있으며, 그 결과로 검출 성능을 판단할 수 없습니다.'
                    : ''),
                howToRegister:
                  '서버 관리자가 관리 → 사전 학습 파일 화면에서 승인한 파일을 등록하면 운영에 지정할 수 있는 모델을 학습할 수 있습니다.',
              },
            }
          : {}),
      };
      if (d.kind === 'segmentation')
        return {
          ...extra,
          photoCount: d.readiness.reviewed,
          classCount: d.classes.length,
          estimatedMinutes: ESTIMATE[speed],
          ...(d.readiness.reason ? { blockedReason: d.readiness.reason } : {}),
        };
      const readiness =
        d.kind === 'classification'
          ? (d.anomaly ?? classificationReadiness(d))
          : detectionReadiness(d);
      return {
        ...(!readiness.ready && readiness.reason ? { blockedReason: readiness.reason } : {}),
        photoCount:
          d.kind === 'classification'
            ? d.labels.reduce((n, l) => n + l.photoIds.length, 0)
            : d.photos.length,
        classCount: d.kind === 'classification' ? d.labels.length : d.classes.length,
        estimatedMinutes: ESTIMATE[speed],
        ...extra,
      };
    },

    async startTraining(projectId, options) {
      const r = rec(projectId);
      await sleep(150 / opts.speedUp);
      // 서버는 시작하기 전에 설정을 검사한다 (GPU 메모리, 이어 학습의 계약). 거절하면 학습은 시작되지 않는다.
      training.admit(projectId, r.project.task, options.advanced);
      confirmRotated([options.advanced], options.confirmations);
      if (scene.has('job-quota')) throw new ApiError('job_quota', friendlyMessage('job_quota', ''));
      if (opts.gpuOff) throw new ApiError('engine_unavailable', FAKE_DEVICE_OFF.message ?? '');
      jobSeq += 1;
      editsOf(projectId).sinceRun = new Set();
      const j: JobRecord = {
        id: `job-${jobSeq}`,
        projectId,
        startedAt: performance.now(),
        cancelled: false,
        finalized: false,
        watchers: new Set(),
      };
      jobs.set(j.id, j);
      logRun(projectId, { id: j.id, kind: options.advanced ? 'advanced' : 'quick', job: j.id });
      pendingModel.set(j.id, options.advanced ?? null);
      r.project.status = 'training';
      r.project.jobId = j.id;
      reach(r.project, 'train');
      j.timer = setInterval(() => tickJob(j), 150);
      return jobSnapshot(j);
    },

    async getTrainingJob(jobId) {
      const j = jobs.get(jobId);
      if (!j) throw new ApiError('not-found', common.jobNotFound);
      return jobSnapshot(j);
    },

    watchTrainingJob(jobId, onUpdate): Unsubscribe {
      const j = jobs.get(jobId);
      if (!j) return () => undefined;
      j.watchers.add(onUpdate);
      onUpdate(jobSnapshot(j));
      return () => {
        j.watchers.delete(onUpdate);
      };
    },

    async cancelTrainingJob(jobId) {
      const j = jobs.get(jobId);
      if (!j) throw new ApiError('not-found', common.jobNotFound);
      // 접수만 한다: 응답은 stopping이고, 확인이 끝나야 cancelled가 된다 (서버의 두 단계 멈춤과 같다).
      if (jobSnapshot(j).status === 'running') {
        j.stopAt = performance.now();
        tickJob(j);
      }
      return jobSnapshot(j);
    },

    async getResults(projectId, onWait, requested) {
      if (opts.slow) await sleep(600);
      if (opts.record?.includes('evaluation-files-changed')) {
        const code = 'evaluation_files_changed';
        throw new ApiError(code, friendlyMessage(code, ''));
      }
      if (opts.record?.includes('results-checking')) {
        onWait?.('evaluating');
        await sleep(3000);
      }
      const r = rec(projectId);
      if (training.isPatch(projectId, requested))
        return {
          patch: fakePatchResults(
            r.project.task,
            (r.dataset.kind === 'classification'
              ? Object.values(r.dataset.photos)
              : r.dataset.photos
            ).map((p) => p.file),
          ),
          score: null,
          headline: { before: '', highlight: '', after: '' },
          facts: [],
          advice: '',
          wrong: [],
          metrics: [],
        };
      if (denseScene && projectId === DENSE_DETECTION_ID && r.dataset.kind === 'detection')
        return {
          ...detectionResults(
            denseDetectionEvaluation(denseScene, r.dataset),
            r.dataset,
            evidenceOf(r.project)?.reason ?? null,
          ),
          evaluationFacts: savedDetection,
          passEvidence: evidenceOf(r.project),
        };
      if (r.dataset.kind === 'segmentation' && denseScene && projectId === DENSE_SEGMENTATION_ID)
        return {
          segmentation: withDenseSegmentation(
            buildFakeSegmentationResults(r.dataset, r.masks, r.threshold, r.stale),
            denseScene,
          ),
          passEvidence: evidenceOf(r.project),
          score: null,
          headline: { before: '', highlight: '', after: '' },
          facts: [],
          advice: '',
          wrong: [],
          metrics: [],
        };
      if (r.dataset.kind === 'segmentation')
        return {
          segmentation: buildFakeSegmentationResults(r.dataset, r.masks, r.threshold, r.stale),
          score: null,
          headline: { before: '', highlight: '', after: '' },
          facts: [],
          advice: '',
          wrong: [],
          metrics: [],
        };
      if (projectId === ANOMALY_ID)
        return {
          anomaly: fakeAnomalyResults(
            anomalyGoodOnly,
            r.project.missRateTarget ?? 0.05,
            fieldSettingsOf(r.project.id).goodOnlyStartingMode,
          ),
          score: null,
          headline: { before: '', highlight: '', after: '' },
          facts: [],
          advice: '',
          wrong: [],
          metrics: [],
        };
      const results = buildResults(r.project.task, r.resolved, openExample);
      const evidence = evidenceOf(r.project);
      if (evidence) results.passEvidence = evidence;
      const { required, learned } = orientationOf();
      if (learned || (required && !required.reevaluatedAt))
        results.evaluationOrientation = {
          ...(required && !required.reevaluatedAt
            ? {
                status: required.status === 'files' ? 'unknown' : required.status,
                photos: required.photos,
                unread: required.unread,
                checking: required.checking,
              }
            : { status: 'unaffected' as const, photos: 0, unread: 0 }),
          canReevaluate: true,
          ...(learned ? { training: learned } : {}),
        };
      if (required) results.evaluationRequired = required;
      if (opts.record?.includes('region-lost')) results.regionLostInTraining = true;
      if (opts.record?.includes('uncompared')) results.designatedUncompared = true;
      return training.isOriented(projectId, requested) ? fakeOrientedResults(results) : results;
    },

    async resolveWrongPhoto(projectId, wrongId, action: WrongAction) {
      const r = rec(projectId);
      r.resolved[wrongId] = resolutionText(action);
      const results = buildResults(r.project.task, r.resolved, openExample);
      const evidence = evidenceOf(r.project);
      if (evidence) results.passEvidence = evidence;
      return results;
    },

    async listTestSamples(projectId) {
      const task = rec(projectId).project.task;
      return testSampleSpecs(task).map((spec, i) => ({
        id: `sample-${i}`,
        file: F.sampleFile(i + 1),
        url: photoDataUrl(spec),
      }));
    },

    async judgePhoto(projectId, input: JudgeInput) {
      const task = rec(projectId).project.task;
      if (training.isPatch(projectId)) {
        await sleep(600 / opts.speedUp);
        const { prediction, seed } = fakePatchPrediction(input.file?.size ?? 40);
        return {
          patch: prediction,
          photo: { id: 'judged', file: F.judgedFile, url: photoDataUrl({ kind: 'plate', seed }) },
          marks: [],
          verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' }[prediction.verdict],
          tone: prediction.verdict === 'NG' ? 'bad' : 'recheck',
          confidence: null,
          reason: prediction.reason ? (patchMessages.reasons[prediction.reason] ?? '') : '',
          seconds: 0.6,
        };
      }
      if (task === 'segmentation') {
        await sleep(600 / opts.speedUp);
        const size = input.file?.size ?? 40;
        const prediction = fakeSegmentationPrediction(size, rec(projectId).threshold);
        const verdict = { OK: '합격', NG: '불합격', REVIEW: '재검' }[prediction.verdict];
        return {
          segmentation: prediction,
          photo: {
            id: 'judged',
            file: F.judgedFile,
            url: photoDataUrl({ kind: 'plate', seed: 3000 + (size % 999) }),
            original: {
              url: photoDataUrl({ kind: 'plate', seed: 3000 + (size % 999) }),
              width: prediction.width,
              height: prediction.height,
            },
          },
          marks: [],
          verdict,
          tone:
            prediction.verdict === 'OK' ? 'ok' : prediction.verdict === 'NG' ? 'bad' : 'recheck',
          confidence: null,
          reason: '',
          seconds: 0.6,
        };
      }
      const specs = testSampleSpecs(task);
      let spec: PhotoSpec;
      if (input.file) {
        // 가짜: 끌어놓은 파일은 읽지 않고, 크기로 예시 하나를 골라 같은 사진으로 보여 준다.
        const base = specs[input.file.size % specs.length] as PhotoSpec;
        spec = { ...base, seed: 3000 + (input.file.size % 999) };
      } else {
        const i = Number((input.sampleId ?? 'sample-0').replace('sample-', ''));
        spec = (specs[i] ?? specs[0]) as PhotoSpec;
      }
      await sleep(600 / opts.speedUp);
      const verdict = judgeSpec(task, spec);
      return {
        ...verdict,
        reason:
          verdict.confidence === null
            ? verdict.reason
            : `${verdict.reason} ${resultMessages.confidenceTail(verdict.confidence)}`,
        ...(task === 'location' && training.isOriented(projectId)
          ? {
              oriented: fakeOrientedJudgment(
                input.file?.size ?? 0,
                Boolean(rec(projectId).project.directionEnabled),
              ),
            }
          : {}),
        photo: { id: 'judged', file: F.judgedFile, url: photoDataUrl(spec) },
      };
    },

    async alignedCrop(projectId, input) {
      await sleep(300 / opts.speedUp);
      if (!training.isOriented(projectId) || (input.file?.size ?? 0) % 2 !== 0)
        throw new ApiError('alignment_review', friendlyMessage('alignment_review', ''));
      return fakeCrop();
    },

    async getTrainingCatalogue(projectId) {
      await sleep(100 / opts.speedUp);
      const r = rec(projectId);
      const catalogue = fakeCatalogue(r.project.task, opts.rotatedUnapproved);
      if (!withoutPassLine(r)) return catalogue;
      return {
        ...catalogue,
        models: catalogue.models.map((m) => ({ ...m, passLineNotice: noPassLine(opened) })),
      };
    },
    async listModels(projectId) {
      const known = await listWithFigures(projectId);
      const { required } = orientationOf();
      if (!required) return known;
      const bare = (m: MetricSummary | null) =>
        m && { total: m.total, correct: null, failed: null };
      return {
        ...known,
        items: known.items.map((item) => ({
          ...item,
          evaluationRequired: required,
          metrics: {
            val: bare(item.metrics.val),
            test: required.checking ? { total: 4, earlierMissed: 2 } : bare(item.metrics.test),
          },
        })),
      };
    },
    async preflightTraining(projectId, _speed, advanced) {
      await sleep(250 / opts.speedUp);
      return {
        ...training.preflight(advanced),
        heldOutOutlook: heldOutOf(rec(projectId), advanced?.splitRatios),
      };
    },
    async estimateCandidate(projectId, advanced) {
      void projectId;
      await sleep(120 / opts.speedUp);
      return training.estimateCandidate(advanced);
    },
    async estimateAutomatic(projectId) {
      void projectId;
      await sleep(120 / opts.speedUp);
      return { estimatedSeconds: null, basis: null };
    },
    async describeModel(projectId, modelId, description) {
      await sleep(100 / opts.speedUp);
      return training.describe(projectId, modelId, description);
    },
    async setActiveModel(projectId, modelId, input) {
      if (!access.canDesignate)
        throw new ApiError('designation_forbidden', friendlyMessage('designation_forbidden', ''));
      const reader = rec(projectId).project.task === 'reading';
      if (reader) await reading.getReader(projectId, modelId);
      const active = training.setActive(projectId, modelId, input, reader);
      autoOk.delete(projectId);
      if (reader) await reading.setActiveReader(projectId, active);
      return active;
    },
    async getDesignationPreview(projectId, modelId) {
      await sleep(80 / opts.speedUp);
      const reader = rec(projectId).project.task === 'reading';
      if (reader) await reading.getReader(projectId, modelId);
      const preview = training.preview(projectId, modelId, reader);
      const facts = await fakeTestFacts(projectId);
      const models = training.list(projectId).items;
      const forModel = (id: string | null) =>
        models.some((item) => item.id === id && !item.validationOnly) ? facts : null;
      const { required, learned } = orientationOf();
      const current = !!preview.currentModelId && preview.currentModelId !== modelId;
      return {
        ...preview,
        candidateTest: forModel(modelId),
        currentTest: forModel(preview.currentModelId),
        ...(required || learned
          ? { passCriterion: { rule: 'held' as const, minimumDefects: 30, reason: null } }
          : {}),
        ...(required
          ? {
              candidate: null,
              current: null,
              candidateTest: null,
              currentTest: null,
              warning: 'evaluation_not_upright' as const,
              reasonRequired: true,
              candidateReevaluation: required,
              ...(current ? { currentReevaluation: required } : {}),
            }
          : {}),
        ...(learned
          ? {
              candidateTrainingOrientation: learned,
              ...(current ? { currentTrainingOrientation: learned } : {}),
            }
          : {}),
      };
    },
    async retryOperationalAlert(projectId, deliveryId) {
      if (!scene.has('failed-alert') || deliveryId !== 42 || retriedAlerts.has(projectId))
        throw new ApiError('not_found', '전송 실패 알림을 찾을 수 없습니다.');
      retriedAlerts.add(projectId);
    },
    async acknowledgeLedgerLoss(projectId, loss) {
      if (!access.actions.includes('manage') || ledgerLoss(projectId)?.foundAt !== loss.foundAt)
        throw new ApiError('forbidden', '운영 현황을 다시 확인하십시오.');
      readLoss.add(projectId);
    },
    async acknowledgeUpgradeNotices(projectId) {
      if (!access.actions.includes('manage'))
        throw new ApiError(
          'forbidden',
          '프로젝트 담당자 또는 서버 관리자만 이 작업을 할 수 있습니다.',
        );
      acknowledgedNotices.add(projectId);
    },
    async listPassCopies(projectId, offset) {
      void projectId;
      return passCopies(offset);
    },
    async acknowledgePassCopies(projectId, input) {
      void projectId;
      if (!access.actions.includes('manage'))
        throw new ApiError(
          'forbidden',
          '프로젝트 담당자 또는 서버 관리자만 이 작업을 할 수 있습니다.',
        );
      if (!input.note.trim()) throw new ApiError('note_required', '확인한 내용을 입력하십시오.');
      const open = new Map(openPassCopies().map((item) => [passCopyKey(item), item]));
      const keys = input.items.map(passCopyKey);
      const chosen = keys.map((key) => open.get(key));
      if (chosen.some((item) => !item || item.state === 'waiting'))
        throw new ApiError(
          'pass_copy_changed',
          '사본의 상태가 달라졌습니다. 화면을 새로 고친 뒤 다시 확인하십시오.',
        );
      if (
        chosen.some(
          (item) =>
            item?.state === 'released' ||
            item?.state === 'unconfirmed' ||
            (item?.state === 'found' && item.place === '합격'),
        ) &&
        !input.removed
      )
        throw new ApiError(
          'copy_removal_required',
          '서버가 옮길 수 없는 사본은 합격 폴더에서 꺼냈는지 확인한 뒤 기록하십시오.',
        );
      keys.forEach((key) => acknowledgedCopies.add(key));
    },
    async operationsStatus(projectId) {
      if (scene.has('notice-error')) throw new ApiError('network', '운영 상태를 읽지 못했습니다.');
      const at = '2026-12-01T05:10:00Z';
      const read = scene.has('notice-refresh') ? ++noticeRead : 0;
      return {
        passCopyWarning: scene.has('pass-copy-leaving') ? COPY_LEFT : null,
        dailyRejections: scene.has('daily-rejections')
          ? '오늘 검사한 20장 중 18장이 불합격입니다. 촬영 조건과 모델을 확인하십시오.'
          : null,
        omittedInspectionCount: read > 1 ? read : scene.has('omitted-inspections') ? 2 : 0,
        ...(scene.has('many-rejects') && {
          unlinkedRejects: {
            count: 97,
            items: Array.from({ length: 97 }, (_, i) => ({
              decisionId: 'sample-' + i,
              run: 'sample',
              photoId: i + 1,
              name: null,
              why: i % 2 ? ('record' as const) : ('picture' as const),
              openable: i % 2 === 0,
              at,
            })),
          },
        }),
        ...(scene.has('pass-changes') && {
          passesChanged: Array.from({ length: 3 }, (_, i) => ({
            change: 'change-' + i,
            kind: 'setting' as const,
            at: new Date(Date.parse(at) - i * 3600000).toISOString(),
            ended: i + 1,
            standing: 1,
            lines: 1,
            notices: 1,
            items: [{ decisionId: 'sample-' + i, verdict: '재검' as const }],
          })),
        }),
        ...(scene.has('many-notices') && {
          designationRemoval: '이전 운영 모델 지정을 해제했습니다.',
          displacedRejects: { count: 1, items: [{ run: 'sample', photoId: 1, name: null, at }] },
          stopped: {
            noticeKey: 'sample',
            projectId,
            name: null,
            since: at,
            reason: 'inspections_unreadable' as const,
            message: '검사 파일을 확인하십시오.',
            inspections: ['sample'],
          },
          waitingInspections: (['locked', 'full'] as const).map((reason) => ({
            reason,
            since: at,
            message: '저장 상태를 확인하십시오.',
            inspections: [reason],
          })),
          heldNotices: {
            count: 2,
            reason: 'project_unreadable' as const,
            message: '프로젝트 상태를 확인하십시오.',
          },
          lineCommissioning: { openedAt: 1796140000, expiresAt: 1796143600 },
          ...(!acknowledgedNotices.has(projectId) && {
            unreadNotices: {
              count: 1,
              items: [{ deliveryId: 8, channel: 'webhook' as const, foundAt: at }],
            },
          }),
        }),
        ledgerLoss: ledgerLoss(projectId),
        activeModelId: training.designations(projectId).activeModelId,
        ...(training.filesChangedAt(projectId)
          ? {
              modelFilesChangedAt: training.filesChangedAt(projectId),
              storageIssues: ['model_files_changed' as const],
            }
          : {}),
        ...(scene.has('late-files-changed') && read > 1 && { modelFilesChangedAt: at }),
        // 서버와 같이 지켜보는 검사마다 새 사진이 오는지 답한다. 가짜 검사에는 사진이 끊기지 않는다.
        watches: inspections
          .list(projectId)
          .filter((run) => run.watch && !run.deletedAt && isOpenRun(run))
          .map((run) => ({
            id: run.id,
            state: run.state === 'paused' ? ('paused' as const) : ('running' as const),
            modelId: run.modelId,
            modelMismatch: false,
            lastPhotoAt: null,
            inputStopped: false,
            expectedIntervalSeconds: 600,
          })),
        lineKeys: [],
        ...(reentry.held > 0
          ? {
              receiverReentry: {
                message:
                  '판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오.',
                heldCount: reentry.held,
              },
            }
          : {}),
        ...(scene.has('restored-passes')
          ? {
              restoredPasses: {
                count: 21,
                reason: 'restored_pass_held' as const,
                message:
                  '복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 21건이 합격이나 분류 결과로 읽히지만 확인을 기다립니다. 이 프로젝트에는 통보 주소가 없어 판정을 통보하지 않으며, 이 사진을 판정별로 복사하면 재검 폴더에 넣습니다. 백업 뒤에 원래 서버에서 이 부품을 불합격이나 다른 종류로 판정했을 수 있습니다. 사진을 사람이 다시 판정하면 합격의 사본은 그 판정을 따릅니다. 분류 결과는 판정한 뒤 다시 복사하십시오.',
                items: [
                  {
                    decisionId: '7c1e40aa9b2d4f0e8a6b5c3d2e1f0a9b-1829999000123',
                    name: 'part-000731.png',
                    line: false,
                  },
                  { decisionId: 'line-0f3a', name: 'part-000698.png', line: true },
                ],
              },
            }
          : {}),
        ...(scene.has('returned-inherited')
          ? { returnedInheritedDecisions: { count: 3, at: '2026-12-01T05:10:00Z' } }
          : {}),
        ...(scene.has('unlinked-reject')
          ? {
              unlinkedRejects: {
                count: 22,
                items: [
                  {
                    decisionId: '7c1e40aa9b2d4f0e8a6b5c3d2e1f0a9b-14',
                    run: '7c1e40aa9b2d4f0e8a6b5c3d2e1f0a9b',
                    photoId: 14,
                    name: 'part-000731.png',
                    why: 'picture' as const,
                    at: '2026-12-01T05:10:00Z',
                    openable: true,
                  },
                  {
                    decisionId: '19d0b3c4e5f6478899aabbccddeeff00-3',
                    run: '19d0b3c4e5f6478899aabbccddeeff00',
                    photoId: 3,
                    name: null,
                    why: 'record' as const,
                    at: '2026-12-01T05:10:00Z',
                    openable: false,
                  },
                  {
                    decisionId: 'line-0f3a',
                    run: null,
                    photoId: null,
                    name: 'part-000698.png',
                    why: 'line' as const,
                    at: '2026-12-01T05:10:00Z',
                    openable: true,
                  },
                ],
              },
            }
          : {}),
        ...(scene.has('line-pass-withdrawn')
          ? {
              pendingInheritedReturns: 2,
              upgradedLinePasses: {
                tracked: 14,
                withdrawn: 1,
                unverified: 1,
                at: '2026-12-01T05:10:00Z',
              },
              legacyHistoryHeld: { photos: 2, lines: 1, at: '2026-12-01T05:10:00Z' },
              singlePersonLinePasses: {
                count: 21,
                at: '2026-12-01T05:10:00Z',
                items: [
                  {
                    decisionId: 'line-0e11',
                    name: 'part-000702.png',
                    partId: 'P-000702',
                    reviewer: 'inspector-1',
                    at: '2026-11-30T08:40:00Z',
                  },
                ],
              },
              withdrawnLinePasses: {
                count: 2,
                items: [
                  {
                    decisionId: 'line-0f3a',
                    name: 'part-000731.png',
                    partId: 'P-000731',
                    reason: 'source_decision_changed' as const,
                    at: '2026-12-01T05:16:00Z',
                    reviewable: true,
                  },
                  {
                    decisionId: 'line-0f3b',
                    name: 'part-000698.png',
                    reason: 'unverified_source' as const,
                    at: '2026-12-01T05:11:00Z',
                    reviewable: false,
                  },
                ],
              },
            }
          : {}),
        ...(scene.has('pass-copy-many') ||
        scene.has('pass-copy-found') ||
        scene.has('pass-copy-noted') ||
        scene.has('long-copies') ||
        scene.has('pass-copy-leaving') ||
        scene.has('copy-folder-held') ||
        scene.has('pass-copy-replaced')
          ? { passCopyIssues: passCopies(0) }
          : {}),
        ...(scene.has('pass-copy-missing')
          ? {
              passCopyIssues: passCopies(0),
              upgradedPassCopies: { moved: 2, missing: 1, waiting: 0, at: '2026-12-01T05:10:00Z' },
            }
          : {}),
        ...(scene.has('pilot-readiness')
          ? {
              backupScheduleRequired: true,
              passCriterion: {
                minimumDefects: 30,
                facts: { defects: 18, missed: 0 },
                rule: 'held' as const,
              },
            }
          : {}),
        ...(scene.has('exception-unavailable')
          ? {
              passCriterion: {
                minimumDefects: 30,
                facts: { defects: 18, missed: 0 },
                rule: 'held' as const,
                exceptionAvailable: false,
                exceptionNotice:
                  '자동 합격 예외는 허용하지 않습니다. 합격 후보는 저장 평가와 현장 확인 조건을 모두 충족할 때까지 사람이 확인합니다.',
              },
            }
          : {}),
        ...(scene.has('miss-target-reset') && !acknowledgedNotices.has(projectId)
          ? {
              missTargetReset: {
                at: '2026-12-17T01:00:00Z',
                previousTarget: 0.1,
                target: 0.05,
                message:
                  '불량을 놓칠 수 있는 비율의 목표가 기본값(5%)보다 느슨하게(10%) 저장되어 있어 기본값으로 되돌렸습니다. 이 목표에서만 열려 있던 자동 합격은 닫았고, 합격 후보는 사람이 확인합니다.',
                passedEarlier: 3,
              },
            }
          : {}),
        ...(scene.has('minimum-reset') && !acknowledgedNotices.has(projectId)
          ? {
              minimumReset: {
                at: '2026-12-17T01:00:00Z',
                previousMinimum: 5,
                minimum: 30,
                message:
                  '저장 평가의 최소 불량 장수가 30장보다 적게(5장) 저장되어 있어 30장으로 올렸습니다. 이 기준에서만 열려 있던 자동 합격은 닫았고, 합격 후보는 사람이 확인합니다.',
                passedEarlier: 3,
              },
            }
          : {}),
        ...(scene.has('field-recount')
          ? {
              fieldEvidenceRecount: {
                at: '2026-12-17T01:00:00Z',
                units: 4,
                gatesClosed: 2,
                message:
                  '저장된 현장 확인 결과를 다시 세어 보니 근거가 맞지 않아 열려 있던 자동 합격 2개를 닫았습니다. 닫힌 동안 합격 후보는 사람이 확인합니다.',
              },
            }
          : {}),
        ...(scene.has('exception-withdrawn') && !acknowledgedNotices.has(projectId)
          ? {
              exceptionWithdrawal: {
                modelId: training.designations(projectId).activeModelId ?? 'job_fake',
                at: '2026-12-17T01:00:00Z',
                message:
                  '이 유형에서는 자동 합격 예외를 허용하지 않아 이전에 허용한 예외를 해제했습니다. 합격 후보는 사람이 확인합니다.',
                heldOpenCount: 14,
                releasesWithdrawn: 2,
              },
            }
          : {}),
        failedAlerts:
          scene.has('failed-alert') && !retriedAlerts.has(projectId)
            ? [
                {
                  deliveryId: 42,
                  type: 'backup_failed',
                  failedAt: '2026-12-01T05:10:00Z',
                  attempts: 10,
                },
              ]
            : [],
      };
    },
    // 가짜 서버에는 지켜보는 폴더가 없어 기준을 보일 자리도 없다. 받은 값을 그대로 답한다.
    async saveWatchLimit(_projectId, input) {
      return { seconds: input.seconds };
    },
    async listDesignations(projectId) {
      if (scene.has('history-error'))
        throw new ApiError('unreachable', '지정 이력을 불러오지 못했습니다.');
      return training.designations(projectId);
    },
    async startSearch(projectId, input, key) {
      await sleep(150 / opts.speedUp);
      if (scene.has('job-quota')) throw new ApiError('job_quota', friendlyMessage('job_quota', ''));
      if (opts.gpuOff) throw new ApiError('engine_unavailable', FAKE_DEVICE_OFF.message ?? '');
      confirmRotated(input.candidates, input.confirmations);
      const job = training.startSearch(projectId, rec(projectId).project.task, input, key);
      if (!runLog.get(projectId)?.some((e) => e.search === job.id))
        logRun(projectId, {
          id: job.id,
          kind: input.automatic ? 'automatic' : 'search',
          search: job.id,
        });
      return job;
    },
    async getSearch(projectId, searchId) {
      const job = training.getSearch(projectId, searchId);
      if (
        scene.has('retry-training') &&
        !interrupted &&
        runLog.get(projectId)?.[1]?.search === searchId &&
        job.state === 'running' &&
        job.elapsedSeconds
      ) {
        interrupted = true;
        throw new ApiError('network', '학습 진행 상태를 읽지 못했습니다.');
      }
      return job;
    },
    async cancelSearch(projectId, searchId) {
      return training.cancelSearch(projectId, searchId);
    },
    async compareModels(projectId, ids, onWait) {
      if (scene.has('slow-eval')) {
        onWait?.('waiting');
        await sleep(1500 / opts.speedUp);
        onWait?.('evaluating');
        await sleep(2500 / opts.speedUp);
      } else await sleep(600 / opts.speedUp);
      const compared = training.compare(projectId, ids);
      const binary =
        rec(projectId).project.task === 'goodbad' ? binaryEvaluation(openExample) : undefined;
      const photos = comparedPhotos(compared.total, binary?.defects);
      // 서버처럼 비교 판정에서 잰 시간을 장치·사진 크기와 함께 돌려준다 (맨 앞 한 장은 준비 판정)
      return {
        ...compared,
        photos,
        models: compared.models.map((row, i) => {
          const timing = trainingInsight.recordComparison(
            projectId,
            row.modelId,
            compared.total - 1,
          );
          return {
            ...row,
            msPerPhoto: timing?.medianMs ?? null,
            timing,
            photos: comparedCalls(photos, row, i),
          };
        }),
      };
    },
    async getInputChanges(projectId, latest) {
      return inputChangesOf(projectId, latest) ?? [];
    },
    evaluations: {
      async list(projectId, modelId) {
        void projectId;
        if (!reevaluations.has(modelId) && scene.has('partial'))
          reevaluations.set(modelId, [
            {
              id: `eval-seed-${modelId}`,
              modelId,
              evaluatedAt: Date.now() / 1000 - 5400,
              evaluatedBy: '민수',
              originalTotal: 7,
              evaluated: 5,
              excluded: 2,
              exclusions: { p1: 'removed', p2: 'replaced' },
              coverage: 5 / 7,
              partial: true,
              metrics: { total: 5, correct: 4, wrong: 1 },
            },
          ]);
        return [...(reevaluations.get(modelId) ?? [])];
      },
      async run(projectId, modelId, onWait, expectedRegionRevision) {
        if (scene.has('slow-eval')) {
          onWait?.('waiting');
          await sleep(1500 / opts.speedUp);
          onWait?.('evaluating');
          await sleep(2500 / opts.speedUp);
        } else await sleep(700 / opts.speedUp);
        if (
          expectedRegionRevision !== undefined &&
          (await site.getInspectionRegion(projectId)).region.revision !== expectedRegionRevision
        ) {
          throw new ApiError(
            'region_changed',
            '검사 영역이 바뀌어 평가 결과를 저장하지 않았습니다. 최신 판을 확인한 뒤 다시 평가하십시오.',
          );
        }
        const changed = editsOf(projectId).sinceModel.size;
        const removed = Math.min(changed, 1);
        const evaluated = 7 - removed;
        evaluationSeq += 1;
        const item: Reevaluation = {
          id: `eval-${evaluationSeq}`,
          modelId,
          evaluatedAt: Date.now() / 1000,
          evaluatedBy: access.role === 'admin' ? '관리자' : '나',
          originalTotal: 7,
          evaluated,
          excluded: removed,
          exclusions: removed ? { p1: 'replaced' } : {},
          coverage: evaluated / 7,
          partial: evaluated / 7 < 0.9,
          // 분류 모델의 채점: 맞힌 수와 틀린 수
          metrics: { total: evaluated, correct: evaluated - 1, wrong: 1 },
          recordedMisses: { total: 0, unreadable: 0, photos: [], unreadModels: 0 },
          labelChanges: {
            since: reevaluations.get(modelId)?.length ? 'evaluation' : 'training',
            compared: evaluated,
            changed: 0,
            toGood: 0,
            toDefect: 0,
            renamed: 0,
            people: [],
            openRequests: (await labelRequests.list(projectId, 'open', 1)).total,
          },
        };
        const list = [item, ...(await api.evaluations!.list(projectId, modelId))];
        reevaluations.set(modelId, list);
        return item;
      },
    },

    async exportMask(projectId, photoId, format, expectedRevision) {
      const r = rec(projectId);
      if (r.dataset.kind !== 'segmentation')
        throw new ApiError('wrong-task', F.taskNotFound.noMasks);
      const info = r.dataset.masks[photoId];
      const photo = r.dataset.photos.find((p) => p.id === photoId);
      const state = r.masks.get(photoId);
      if (!info || !photo || !state) throw new ApiError('not_found', F.taskNotFound.noMasks);
      if (expectedRevision !== undefined && info.revision !== expectedRevision)
        throw new ApiError('revision_conflict', friendlyMessage('revision_conflict', ''));
      await sleep(120 / opts.speedUp);
      if (!info.reviewed)
        throw new ApiError('mask_unreviewed', friendlyMessage('mask_unreviewed', ''));
      return exportFakeMask(state, photo.file, format);
    },

    async saveMask(projectId, photoId, edit) {
      const r = rec(projectId);
      if (r.dataset.kind !== 'segmentation')
        throw new ApiError('wrong-task', F.taskNotFound.noMasks);
      await sleep(120 / opts.speedUp + opts.saveDelayMs);
      if (edit.pngBase64 && edit.maskClasses) {
        const raster = await decodeMask('data:image/png;base64,' + edit.pngBase64);
        if (r.dataset.masks[photoId]?.revision !== edit.revision)
          throw new ApiError('revision_conflict', '사진을 다시 여십시오.');
        r.masks.set(photoId, { raster, palette: edit.maskClasses });
      }
      const saved = saveFakeMask(
        r.dataset,
        r.masks,
        photoId,
        edit.pngBase64 ? { ...edit, base: 'current' } : edit,
      );
      r.dataset = saved.dataset;
      touch(projectId, [photoId]);
      if (r.project.status === 'trained') r.stale = true;
      return { mask: saved.mask, readiness: saved.dataset.readiness };
    },

    async setAnomalyThreshold(projectId, threshold) {
      rec(projectId).threshold = threshold ?? 0.6;
    },

    async setAnomalyOverride(projectId, _modelId, input) {
      const r = rec(projectId);
      const now = evidenceOf(r.project);
      // 서버처럼 지금의 보류 이유와 같을 때만 받는다 (그 사이 근거가 바뀌었으면 거절).
      if (input.enabled && (!now || now.reason !== input.reason))
        throw new ApiError('limitation_changed', F.evidenceChanged);
      if (input.enabled)
        autoOk.set(projectId, {
          actor: F.me,
          at: Date.now() / 1000,
          writtenReason: input.writtenReason,
        });
      else autoOk.delete(projectId);
    },

    async setPassTargets(projectId, targets) {
      const r = rec(projectId);
      // 서버처럼 놓친 불량 비율 목표와 확인할 양품 비율은 담당자(또는 관리자)만 바꾼다.
      if (!access.actions.includes('manage'))
        throw new ApiError('forbidden', '이 작업에 필요한 권한이 없습니다.');
      if (targets.fieldSettings) saveFieldSettings(projectId, targets.fieldSettings);
      if (targets.missRateTarget !== undefined) {
        const previous = r.project.missRateTarget ?? 0.05;
        r.project.missRateTarget = targets.missRateTarget;
        autoOk.delete(projectId);
        // 서버처럼 목표를 강화하면 그 전에 사람 확인 없이 합격한 판정 번호를 담당자에게 남긴다
        if (targets.missRateTarget < previous)
          passesBefore.set(
            projectId,
            inspections
              .fieldRows(projectId)
              .filter((row) => row.automaticPass)
              .map((row) => `${row.runId}/${row.rowId}`),
          );
      }
      if (targets.targetReviewShare !== undefined)
        r.project.targetReviewShare = targets.targetReviewShare;
      return { ...snapshot(r.project), access };
    },

    async getFieldSettings(projectId) {
      rec(projectId);
      return fieldSettingsOf(projectId);
    },

    async setFieldSettings(projectId, settings) {
      return saveFieldSettings(projectId, settings);
    },

    async getAllowances() {
      // 가짜 계정은 하루 사진 2,000장·2 GiB, 동시 작업 2건. 장면에 따라 다 쓴 상태를 보인다.
      const uploadsUsed = scene.has('upload-quota') ? 2000 : 1240;
      return {
        uploads: {
          windowSeconds: 86400,
          files: { limit: 2000, used: uploadsUsed },
          bytes: {
            limit: 2 * 1024 ** 3,
            used: scene.has('upload-quota') ? 2 * 1024 ** 3 : 610 * 1024 ** 2,
          },
        },
        jobs: { limit: 2, used: scene.has('job-quota') ? 2 : 0 },
      };
    },

    async getInspectionFolders() {
      if (scene.has('pass-copy-missing'))
        return {
          input: [...FOLDERS.input],
          output: ['2라인 입고'],
          outputNames: { '2라인 입고': '출하 검사 결과' },
          outputMarks: { '2라인 입고': '2라인 입고' },
        };
      const { input, output } = FOLDERS;
      return {
        input: [...input],
        inputs: fakeInputs(input, output, access.role === 'admin'),
        outputMarks: Object.fromEntries(output.map((name) => [name, name])),
        output: [...output],
        ...(scene.has('copy-folder-held') && {
          outputHolds: Object.fromEntries(output.map((name) => [name, 'unconfirmed' as const])),
        }),
      };
    },
    async startInspection(projectId, source) {
      const r = rec(projectId);
      if (!hasTrainedModel(snapshot(r.project))) throw new ApiError('model_not_ready', F.noModel);
      await sleep(250 / opts.speedUp);
      // 운영 모델이 없으면 가장 최근 모델로 하는 비운영 검사다 (서버와 같다).
      const active = training.activeOf(projectId);
      return inspections.start(
        projectId,
        active ?? training.latest(projectId) ?? `fake-model-${projectId}`,
        source,
        !active,
      );
    },
    async listInspections(projectId, archive = 'available', unreadable) {
      if (scene.has('watch-check')) {
        await sleep(3000);
        return [
          { id: 'watch1', state: 'running', watch: { folder: '2라인 입고' } } as InspectionRun,
        ];
      }
      if (scene.has('unreadable-run') && (archive === 'available' || archive === 'active'))
        unreadable?.(['abcdef123456']);
      const rows = inspections.list(projectId).map((r) => {
        const a = archives.get(r.id);
        return { ...r, archivedAt: a?.at ?? null, deletedAt: a?.deletedAt ?? null };
      });
      return rows.filter((r) =>
        archive === 'all'
          ? true
          : archive === 'active'
            ? !r.archivedAt
            : archive === 'archived'
              ? r.archivedAt && !r.deletedAt
              : archive === 'deleted'
                ? r.deletedAt
                : !r.deletedAt,
      );
    },
    async getInspection(projectId, runId) {
      return withOwnOutput(await inspections.status(projectId, runId), FOLDERS.output);
    },
    async cancelInspection(projectId, runId) {
      return inspections.cancel(projectId, runId);
    },
    async listInspectionRows(projectId, runId, query) {
      const page = inspections.rows(projectId, runId, query ?? {});
      if (!scene.has('normal-unknown')) return page;
      const earlier = { modelId: 'earlier-model', appliedNormalLabel: null };
      return { ...page, items: page.items.map((row) => ({ ...row, ...earlier })) };
    },
    async decideInspection(projectId, runId, rowId, decision, guard) {
      await sleep(80 / opts.speedUp);
      if (opts.stalePolicy && !raced.has('policy')) {
        raced.add('policy');
        inspections.changePolicy(projectId, runId);
      }
      if (opts.decidedElsewhere && !raced.has('elsewhere')) {
        raced.add('elsewhere');
        inspections.decideElsewhere(projectId, runId, rowId, 'NG');
      }
      return inspections.decide(projectId, runId, rowId, decision, guard);
    },
    async closeInspectionRecord(projectId, runId, rowId, note) {
      await sleep(80 / opts.speedUp);
      return inspections.close(projectId, runId, rowId, note);
    },
    async settleInspection(projectId, runId, rowId, decision, reason, guard) {
      await sleep(80 / opts.speedUp);
      return inspections.settle(projectId, runId, rowId, decision, reason, guard);
    },
    async undoInspection(projectId, runId, rowId, guard) {
      await sleep(80 / opts.speedUp);
      const left = inspections.undo(projectId, runId, rowId, guard);
      // 서버처럼: 두 번째 의견을 되돌리면 그 확인이 다시 기다린다.
      reopenSecond(projectId, `second/inspection/${runId}-${rowId}/${left.decisionRevision}`);
      return left;
    },
    inspectionImageUrl(projectId, runId, rowId, overlay) {
      return inspections.imageUrl(projectId, runId, rowId, overlay);
    },
    async inspectionPhotoView(projectId, runId, rowId) {
      await sleep(20 / opts.speedUp);
      return inspections.photoView(projectId, runId, rowId);
    },
    inspectionViewUrl(projectId, runId, rowId, part, overlay) {
      return inspections.viewUrl(projectId, runId, rowId, part, overlay);
    },
    inspectionCsvUrl(projectId, runId) {
      return URL.createObjectURL(
        new Blob([inspections.csv(projectId, runId)], { type: 'text/csv;charset=utf-8' }),
      );
    },
    async downloadInspectionCsv(projectId, runId) {
      await sleep(40 / opts.speedUp);
      if (scene.has('csv-refused')) throw changedWhileWritten();
      return {
        blob: new Blob([inspections.csv(projectId, runId)], { type: 'text/csv;charset=utf-8' }),
        filename: '검사 결과.csv',
      };
    },
    async listUnjudgedPhotos(projectId, runId, after = 0) {
      await sleep(40 / opts.speedUp);
      return inspections.unjudged(projectId, runId, after);
    },
    async copyInspection(projectId, runId, folder) {
      const made = inspections.copy(projectId, runId, folder, rec(projectId).project.name);
      if (!scene.has('restored-passes')) return made;
      // 복원한 서버: 사람이 다시 판정하지 않은 합격은 재검 폴더로 간다
      // (이 검사는 합격이 없을 수 있어, 그때는 재검의 일부를 보류한 합격으로 센다)
      const { 합격: passes = 0, ...others } = made.copied ?? {};
      const review = (others['재검'] ?? 0) + passes;
      return {
        ...made,
        copied: { ...others, 재검: review },
        restoredHeld: passes || Math.min(review, 12),
      };
    },

    async buildModelPackage(projectId, signal, restorationId) {
      const r = rec(projectId);
      if (!hasTrainedModel(snapshot(r.project))) throw new ApiError('model_not_ready', F.noModel);
      await sleep(opts.packageFail ? 300 : 1500 / opts.speedUp);
      if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
      if (opts.packageFail)
        throw new ApiError(
          'graph_unavailable',
          friendlyMessage('graph_unavailable', F.packageFailed),
        );
      const packaged =
        restorationId ??
        training.activeOf(projectId) ??
        training.latest(projectId) ??
        `fake-model-${projectId}`;
      return readPackage(
        packaged,
        fakePackageBlob(packaged, r.project.task, training.nameOf(projectId, packaged)),
      );
    },
  };

  const prelabel = createFakePrelabel({
    speedUp: opts.speedUp,
    insufficient: opts.prelabelInsufficient,
    none: opts.prelabelNone ?? false,
    stale: opts.prelabelStale,
    onJob: (id, jobId) => prelabelLatest.set(id, jobId),
    modelOf: (id) => training.activeOf(id) ?? training.latest(id),
    photos: (id) => {
      const d = detection(id);
      return { photos: d.photos, annotations: d.annotations };
    },
    setAnnotation: (id, photo, annotation) => {
      const r = rec(id);
      const ds = detection(id);
      r.dataset = { ...ds, annotations: { ...ds.annotations, [photo.id]: annotation } };
    },
  });
  async function fakeTestFacts(projectId: string) {
    const project = rec(projectId).project;
    const results = await api.getResults(projectId);
    if (results.patch?.split === 'test') {
      const { photos, missed, total, falseRejects } = results.patch;
      return {
        split: 'test',
        total,
        missed,
        defects: photos.filter((p) => p.defective).length,
        overcalls: falseRejects,
      };
    }
    const counts =
      results.anomaly?.independent ??
      (results.segmentation ? independentCounts(results.segmentation.photos) : null);
    if (counts && counts.good + counts.defects > 0) {
      return {
        split: 'test',
        total: counts.good + counts.defects,
        defects: counts.defects,
        missed: counts.missedDefects,
        overcalls: counts.flaggedGood,
      };
    }
    if (project.task !== 'goodbad' || !results.confusion) return null;
    const { confusion } = results;
    const normal = confusion.labels.indexOf(project.normalLabel ?? F.labels.good);
    if (normal < 0) return null;
    const total = confusion.cells.flat().reduce((a, b) => a + b, 0);
    const defects = confusion.cells
      .filter((_, i) => i !== normal)
      .flat()
      .reduce((a, b) => a + b, 0);
    const missed = confusion.cells.reduce(
      (n, row, i) => n + (i === normal ? 0 : (row[normal] ?? 0)),
      0,
    );
    const overcalls = total - defects - (confusion.cells[normal]?.[normal] ?? 0);
    return { split: 'test', total, defects, missed, overcalls };
  }

  const reentry = { held: scene.has('receiver-reentry') ? 4 : 0 };
  const site = createFakeSite(
    opts.speedUp,
    reading,
    (id) => {
      const d = rec(id).dataset;
      return d.kind === 'classification'
        ? d.labels.map((l) => l.name)
        : d.kind === 'detection'
          ? d.classes
          : d.kind === 'segmentation'
            ? d.classes
            : [];
    },
    {
      speedUp: opts.speedUp,
      diskFull: opts.diskFull,
      projectName: (id) => rec(id).project.name,
      activeOf: (id) => training.activeOf(id),
      hasModel: (id, modelId) => training.has(id, modelId),
      removeModel: (id, modelId) => training.remove(id, modelId),
      runs: (id) => inspections.list(id),
      archives,
      endingHolds: scene.has('ending-holds'),
      holdsUnavailable: scene.has('holds-unavailable'),
      transferScene: scene.has('transfer-partial') ? 'partial' : 'running',
    },
    {
      speedUp: opts.speedUp,
      today: scene.has('today'),
      closedRelease: scene.has('closed-release'),
      exportRefused: scene.has('decisions-refused'),

      reentry,
      reservations,
      ...(api.trends ? { search: api.trends.search } : {}),
      startWatch: (id, watch) => {
        // 서버와 같다: 실시간 검사는 운영 모델로만 시작한다.
        const model = training.activeOf(id);
        if (!model)
          throw new ApiError('model_not_designated', friendlyMessage('model_not_designated', ''));
        return inspections.startWatch(id, model, watch);
      },
      controlWatch: (id, runId, action) => inspections.control(id, runId, action),
      reviewRegion: (id, runId, rowId, index, decision, hash, shown) =>
        inspections.reviewRegion(id, runId, rowId, index, decision, hash, shown),
    },
    createFakeGpu(
      opts.speedUp,
      opts.gpuUnavailable,
      opts.gpuHidden,
      opts.gpuOff,
      scene.has('copy-folder-held'),
    ),
    {
      speedUp: opts.speedUp,
      source: (id) => rec(id),
      synthesisOf: (id, modelId) => training.optionsOf(id, modelId)?.synthesis ?? null,
    },
    enhancement,
    scene.has('failed-mail'),
    createFakeSetup({
      speedUp: opts.speedUp,
      noPretrained: Boolean(opts.noPretrained),
      diskFull: opts.diskFull,
      team: scene.has('team-backups'),
      copyFolderHeld: scene.has('copy-folder-held'),
      copyNotices: () => openPassCopies().length,
      upgradeBlocked: scene.has('upgrade-blocked'),
      copiesQuestion: scene.has('copies-question'),
      unreadable: scene.has('storage-unreadable'),
      operating: () =>
        [...records.values()].flatMap(({ project }) => {
          const modelId = training.activeOf(project.id);
          return modelId ? [{ projectId: project.id, projectName: project.name, modelId }] : [];
        }),
    }),
    createFakeRegion({
      speedUp: opts.speedUp,
      taskOf: (id) => rec(id).project.task,
      activeOf: (id) => training.activeOf(id) ?? null,
      nameOf: (id, modelId) => training.nameOf(id, modelId),
      evaluationsOf: (modelId) => reevaluations.get(modelId)?.length ?? 0,
      conflictScene: scene.has('region-conflict'),
      canManage: () => access.actions.includes('manage'),
    }),
    scene,
  );
  site.removalSummary = async (id) => {
    const counts = removalCounts(id);
    return {
      ...counts,
      excluded: 0,
      holds: await site.removalHolds(id),
    };
  };
  if (scene.has('daily-rejections')) {
    const summary = site.decisionSummary;
    site.decisionSummary = async (projectId, range) => ({
      ...(await summary(projectId, range)),
      inspected: 20,
      passed: 2,
      failed: 18,
    });
  }
  if (ledgerLost || fieldScene || opts.gpuOff || passScene || scene.has('copy-folder-held')) {
    // 서버의 첫 화면 요약 흉내 (현장 근거·GPU 없음·복사 폴더 확인 전 장면만): 단계·다음 할 일·남은 재검·자동 합격 보류 여부·마지막 현장 알림
    site.getHome = async () => ({
      trainingDevice: opts.gpuOff ? FAKE_DEVICE_OFF : null,
      items: (await api.listProjects()).map((summary): HomeProject => {
        const r = rec(summary.id);
        const runs = inspections
          .list(summary.id)
          .sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? ''));
        const latest = runs[0] ?? null;
        const review =
          runs.find((run) => !run.trial && run.reviewCount > 0) ??
          runs.find((run) => run.reviewCount > 0) ??
          null;
        const blocked = runs.reduce((n, run) => n + (run.needsReviewCount ?? 0), 0);
        const awaiting = runs.reduce((n, run) => n + run.reviewCount, 0);
        const evidence = evidenceOf(r.project);
        const home = (run: (typeof runs)[number] | null) =>
          run && {
            id: run.id,
            displayName: run.createdAt ?? run.id,
            reviewCount: run.reviewCount,
            trial: !!run.trial,
            modelId: run.modelId,
            modelDisplayName: '',
            state: run.state,
            createdAt: run.createdAt,
          };
        const trained = r.project.status === 'trained';
        return {
          access,
          projectId: summary.id,
          name: summary.name,
          stage: latest ? 'inspection' : trained ? 'model' : 'photos',
          nextAction: latest
            ? review
              ? 'review_inspection'
              : 'open_inspection'
            : trained
              ? 'start_inspection'
              : 'add_photos',
          latestRun: home(latest),
          reviewRunId: review?.id ?? null,
          reviewRun: home(review),
          task: 'classification',
          coverUrl: null,
          reviewCount: awaiting - blocked,
          needsReviewCount: blocked,
          awaitingReviewCount: awaiting,
          trialReviewCount: runs.reduce((n, r) => n + (r.trial ? r.reviewCount : 0), 0),
          automaticPassUnknown: trained && passScene === 'unknown',
          automaticPassHeld:
            trained && passScene
              ? passScene === 'held' || null
              : evidence
                ? evidenceState(evidence) === 'held' || training.filesChangedAt(summary.id) !== null
                : null,
          ledgerLoss: access.actions.includes('manage') ? ledgerLoss(summary.id) : null,
          copyFolderHold:
            scene.has('copy-folder-held') &&
            summary.id === 'recent-screw' &&
            access.actions.includes('manage')
              ? 'unconfirmed'
              : null,
          latestFieldNotice: fieldTracked(r.project) ? fieldStateOf(summary.id).notice : null,
        };
      }),
    });
  }
  if (scene.has('pass-copy-leaving') && api.field) {
    const recheck = api.field.recheckPasses;
    api.field.recheckPasses = async (projectId, holdId) => ({
      ...(await recheck(projectId, holdId)),
      passCopyWarning: COPY_LEFT,
    });
  }
  const calibration = createFakeCalibration(
    (id) => (records.has(id) ? (training.designations(id).activeModelId ?? null) : null),
    scene.has('reject-stop'),
    !opened,
  );
  return { ...api, prelabel, site, organize, trainingInsight, calibration };
}

/** 서버의 문장 (backend/api/v2/live_copies.py WITHDRAW_WARNING) */
const COPY_LEFT =
  '합격 폴더에서 사본을 옮기지 못했습니다. 합격 폴더에 남은 사본을 출하에 사용하지 마십시오. 서버가 다시 시도합니다. 운영 현황에서 확인하십시오.';

/** team-people 장면의 맡길 수 있는 사람 (가상의 계정) */
const FAKE_PEOPLE = [
  { value: 'labeller-a', name: '라벨러 가', role: 'labeller' },
  { value: 'labeller-b', name: '라벨러 나', role: 'labeller' },
];

/**
 * 현장 근거 장면: 학습 때 검증한 불량 60개(근거에는 넣지 않고 보이기만 한다)와 목표 4.8%.
 * 서버처럼 자동 합격은 현장에서 확인한 불량 묶음으로만 열린다. 목표 4.8%에서 놓침 없이 101묶음이 필요하므로,
 * 이 장면은 앞선 검사에서 현장 확인한 불량 100묶음(모두 막음)을 지닌 채 시작해 1묶음을 더 확인하면 열린다.
 */
const FIELD_TARGET = 0.048;
const FIELD_PRIOR_CAUGHT = 100;

/** 이 장면의 현장 근거: 이 화면에서 확인한 사진 + 앞선 검사의 현장 확인 */
function fieldSummary(rows: Parameters<typeof summarize>[0]) {
  const t = summarize(rows);
  return { ...t, caught: t.caught + FIELD_PRIOR_CAUGHT };
}

/** 사진을 더 넣을 때 같은 부품으로 그리기 위한 추측 (가짜 어댑터 전용) */
function guessKind(r: ProjectRecord, labelId?: string): PhotoSpec['kind'] {
  if (r.project.task === 'kinds') {
    const name =
      r.dataset.kind === 'classification'
        ? r.dataset.labels.find((l) => l.id === labelId)?.name
        : '';
    if (name === F.labels.nut) return 'nut';
    if (name === F.labels.washer) return 'washer';
  }
  return 'bolt';
}
