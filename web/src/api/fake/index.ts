import { decodeMask } from '../../components/maskImage';
import { fakeSmart } from './smart';
import { simulatedAccess, fakeProjectAccess } from './access';
import { createFakeField } from './field';
import { addLabel, movePhotos, removeDuplicates, removePhotos } from '../../domain/dataset';
import {
  ApiError,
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
  type TrainingJob,
  type Unsubscribe,
  type WrongAction,
} from '../types';
import { common, patch as patchMessages, server as serverMessages } from '../../messages';
import { friendlyMessage } from '../errors';
import { createFakePrelabel } from './prelabel';
import { createFakeSite } from './site';
import { createFakeEnhancement } from './enhancement';
import { createFakeReading } from './reading';
import { createFakeGpu } from './gpu';
import { fakePatchPrediction, fakePatchResults } from './patch';
import { fake as F } from './messages';
import { photoDataUrl, type PhotoSpec } from './photoArt';
import { fakeCrop, fakeOrientedJudgment, fakeOrientedResults } from './oriented';
import { buildResults, judgeSpec, resolutionText, testSampleSpecs } from './results';
import { HELD_GATE, OPEN_GATE, fakeEvidence, rankedCapture } from './evidence';
import {
  DENSE_DETECTION_ID,
  DENSE_SEGMENTATION_ID,
  denseDetectionEvaluation,
  denseEvidence,
  denseSceneOf,
  withDenseSegmentation,
} from './denseScenes';
import { detectionResults } from '../http/detectionMapping';
import { noticeFor, permission, summarize, type FieldRow } from './fieldEvidence';
import type { PassEvidence } from '../passEvidence';
import type { FieldSettings } from '../types';
import type { HomeProject } from '../gpu';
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
import type { AdvancedOptions } from '../training';
import { FakeTraining, fakeCatalogue } from './training';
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
 */
export interface FakeOptions {
  reviewScene?: string;
  /** 현장 학습·변화 감지 장면 (fake/field.ts) */
  fieldScene?: string;
  role?: string;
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
  /** 사전 박스: 첫 검수가 오래된 사진으로 거절된다 (409 prelabel_stale) */
  prelabelStale: boolean;
  /** 서버 저장 공간이 거의 찼다 (507 disk_nearly_full) */
  diskFull: boolean;
  /** 문자 읽기 엔진이 설치되지 않은 서버 (409 engine_unavailable) */
  ocrMissing: boolean;
  /** GPU 상태를 읽을 수 없다 (503 gpu_inventory_unavailable) */
  gpuUnavailable: boolean;
  /** 서버 프로세스에 GPU가 하나도 보이지 않는다 (물리 장치는 조회되지만 logicalIndex가 모두 null) */
  gpuHidden: boolean;
  /** 학습이 처음 몇 초 동안 GPU를 기다린다 (대기 이유 no_free_gpu) */
  gpuWait: boolean;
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
   *   changed 사용 중인 모델 뒤에 고친 사진 3장 · legacy 기록 없는 이전 모델 · partial 일부 사진으로 다시 평가한 기록
   *   labels 정답 이름표가 다른 비교 · same-photos 같은 시험 사진의 비교 · slow-eval 비교·다시 평가가 작업으로 넘어감
   *   integrity 학습이 원본 확인에서 실패 · transfer 학습 준비가 기존 원본 보관부터
   *   transfer-partial 관리자 화면의 원본 옮기기가 일부 실패 · upload-quota 사진 올리기 허용량 · job-quota 작업 허용량
   *   auto-pass-open 양품/불량 결과가 독립 불량 60개를 모두 막아 자동 합격이 열린 예시 (기본은 7개 중 1개 놓침, 보류)
   *   field-evidence 현장 근거: 검증 불량 60개(놓침 0)·목표 4.8%로 보류에서 시작해 현장 확인 불량 1개로 열리고,
   *                  연 뒤 표본 확인(20장마다 1장)에서 놓친 불량이 나오면 다시 닫힌다. 첫 화면 요약(보류 여부·현장 알림)도 준다.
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
    role: new URLSearchParams(search).get('role') ?? 'admin',
    importError: flags.has('import-error'),
    slow: flags.has('slow'),
    speedUp: flags.has('fast') ? 10 : 1,
    packageFail: flags.has('package-fail'),
    stalePolicy: flags.has('stale-policy'),
    decidedElsewhere: flags.has('decided-elsewhere'),
    prelabelInsufficient: flags.has('prelabel-insufficient'),
    prelabelStale: flags.has('prelabel-stale'),
    diskFull: flags.has('disk-full'),
    ocrMissing: flags.has('ocr-missing'),
    gpuUnavailable: flags.has('gpu-unavailable'),
    gpuHidden: flags.has('gpu-hidden'),
    gpuWait: flags.has('gpu-wait'),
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

interface JobRecord {
  id: string;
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
    gpuUnavailable: false,
    gpuHidden: false,
    gpuWait: false,
    enhancementEngineMissing: false,
    realesrnetInstalled: false,
    ...options,
  };
  const records = new Map<string, ProjectRecord>();
  const jobs = new Map<string, JobRecord>();
  const scene = new Set(opts.record ?? []);
  /** 현장 근거 장면 (record=field-evidence) */
  const fieldScene = scene.has('field-evidence');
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
  /** 프로젝트별 현장 근거 설정 (서버 기본: 표본 5%, 양품만 시작은 미검증 합격 허용) */
  const fieldSettings = new Map<string, FieldSettings>();
  const fieldSettingsOf = (id: string): FieldSettings =>
    fieldSettings.get(id) ?? {
      fieldAuditPercent: 5,
      goodOnlyStartingMode: 'pass_while_unverified',
    };
  const training = new FakeTraining(opts.speedUp);
  training.legacy = scene.has('legacy');
  training.scene = scene;
  /**
   * 학습 자료와 지금의 차이: 사용 중인 모델 뒤에 바뀐 사진, 학습 중인 작업 뒤에 바뀐 사진.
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
  /** 다시 평가한 기록 (모델 id → 최신 순) */
  const reevaluations = new Map<string, Reevaluation[]>();
  let evaluationSeq = 0;
  const archives = new Map<string, { at: string; deletedAt: string | null }>();
  const inspections = new FakeInspections(
    opts.speedUp,
    (id) => rec(id).project.task,
    (id) => training.isPatch(id),
    // 서버처럼: 자동 합격이 보류면(담당자가 먼저 허용하지 않았으면) 합격 판정을 재검으로 보낸다.
    (id) => {
      // 현장 근거 장면의 보류는 아래 field 갈고리가 정한다 (모든 사진을 현장 확인으로 보낸다).
      if (fieldTracked(rec(id).project)) return null;
      const e = evidenceOf(rec(id).project);
      return e && evidenceState(e) === 'held' ? (e.reason ?? 'miss_bound_exceeded') : null;
    },
    {
      mode: (id) => {
        const p = rec(id).project;
        if (!fieldTracked(p)) return null;
        const e = fieldEvidenceOf(p);
        return {
          suspended: evidenceState(e) === 'held',
          everOpen: fieldStateOf(id).everOpen,
          stride: Math.max(1, Math.round(100 / fieldSettingsOf(id).fieldAuditPercent)),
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
        const now = permission(FIELD_VALIDATION, summarize(rows), target);
        const prior = permission(FIELD_VALIDATION, summarize(before), target);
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
  /** 프로젝트 id → 가장 최근 사전 박스 작업 */
  const prelabelLatest = new Map<string, string>();
  /** 문자 읽기 프로젝트의 사용 중인 리더 */
  const readingActive = new Map<string, string>();
  const reading = createFakeReading({
    speedUp: opts.speedUp,
    engineMissing: opts.ocrMissing,
    activate: (id, modelId) => {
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
    newRecord(
      r.id,
      r.name,
      r.task,
      true,
      done ? 'trained' : 'draft',
      done ? ['start', 'data', 'train', 'result'] : ['start', 'data'],
    );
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
  if (denseScene) {
    const done: Step[] = ['start', 'data', 'train', 'result'];
    newRecord(DENSE_DETECTION_ID, F.denseNames.detection, 'location', true, 'trained', done);
    training.seed(DENSE_DETECTION_ID, 'location');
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
  const inputChangesOf = (id: string): Project['inputChanges'] => {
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
    const used = training.activeOf(id) ?? training.latest(id);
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
  const autoOk = new Map<string, { actor: string; at: number }>();
  /** 양품/불량 분류의 학습한 모델에만 근거가 있다 (실험용 패치 모델은 따로 보류한다). */
  const evidenceOf = (p: Project) =>
    denseScene && (p.id === DENSE_DETECTION_ID || p.id === DENSE_SEGMENTATION_ID)
      ? denseEvidence(
          p.task === 'location' ? 'location' : 'segmentation',
          denseScene,
          p.missRateTarget ?? 0.05,
          training.latest(p.id) ?? null,
        )
      : fieldTracked(p)
        ? fieldEvidenceOf(p)
        : p.id === ANOMALY_ID
          ? fakeAnomalyEvidence(anomalyGoodOnly, p.missRateTarget ?? 0.05)
          : p.task === 'goodbad' && p.status === 'trained' && !training.isPatch(p.id)
            ? fakeEvidence(
                scene.has('auto-pass-open') ? OPEN_GATE : HELD_GATE,
                p.missRateTarget ?? 0.05,
                autoOk.get(p.id) ?? null,
                training.latest(p.id) ?? null,
              )
            : null;
  /** 현장 근거 장면에서 근거를 따르는 프로젝트: 학습한 양품/불량 분류 (패치 모델 제외) */
  function fieldTracked(p: Project): boolean {
    return fieldScene && p.task === 'goodbad' && p.status === 'trained' && !training.isPatch(p.id);
  }
  /** 검증 근거(가짜 결과의 60개와 같다) + 현장 확인 → 지금의 근거 (서버 operatingEvidence와 같은 모양) */
  function fieldEvidenceOf(p: Project): PassEvidence {
    const target = p.missRateTarget ?? FIELD_TARGET;
    const field = summarize(inspections.fieldRows(p.id));
    const gate = permission(FIELD_VALIDATION, field, target);
    const st = fieldStateOf(p.id);
    const override = gate.reason ? (autoOk.get(p.id) ?? null) : null;
    if (!gate.reviewAllNormal || override) st.everOpen = true;
    const noticeType = typeof st.notice?.type === 'string' ? st.notice.type : null;
    return {
      modelId: training.latest(p.id) ?? null,
      threshold: 0.9,
      reason: gate.reason,
      override,
      missRateTarget: target,
      defects: gate.independentDefects,
      misses: gate.independentMisses,
      upper95: gate.missRateUpper95,
      needed: gate.additionalZeroMissDefectsNeeded,
      onlyGood: false,
      targetReviewShare: 0.1,
      reviewRanking: rankedCapture(OPEN_GATE.reviewList),
      validation: FIELD_VALIDATION,
      field,
      verified: gate.verified,
      closedAgainReason: gate.reviewAllNormal
        ? (noticeType ?? (field.observedPassMiss ? 'confirmed_pass_miss' : null))
        : null,
    };
  }
  const snapshot = (p: Project): Project => ({
    ...p,
    passEvidence: evidenceOf(p),
    missRateTarget: p.missRateTarget ?? 0.05,
    targetReviewShare: p.targetReviewShare ?? 0.1,
    inputChanges: inputChangesOf(p.id),
    reached: [...p.reached],
    activeModelId: training.activeOf(p.id) ?? readingActive.get(p.id) ?? null,
    latestModelId: training.latest(p.id) ?? readingActive.get(p.id) ?? null,
    latestSearchId: training.latestSearch(p.id),
    latestPrelabelJobId: prelabelLatest.get(p.id) ?? null,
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
    const raw = (((j.stopAt ?? performance.now()) - j.startedAt) / 1000) * opts.speedUp;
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
        : integrity
          ? 'failed'
          : stage >= 4
            ? 'done'
            : 'running';
    const photoIds =
      r.dataset.kind === 'classification'
        ? Object.keys(r.dataset.photos)
        : r.dataset.photos.map((p) => p.id);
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
        minutesLeft: null,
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
    const waiting = opts.gpuWait && elapsed < 2 && status === 'running';
    return {
      ...(waiting ? { waitReason: 'no_free_gpu' } : {}),
      ...(preparation ? { preparation } : {}),
      id: j.id,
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
      minutesLeft:
        stage < 4
          ? Math.max(1, Math.ceil(((TOTAL_SECONDS - elapsed) * SIMULATED_FACTOR) / 60))
          : null,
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
      if (snap.status === 'failed') p.status = 'draft';
      if (snap.status === 'cancelled') p.status = 'cancelled';
      if (snap.status === 'done') {
        // 학습 중에 고친 사진은 새 모델의 자료에 없다: 다음 학습부터 반영된다.
        e.sinceModel = new Set(e.sinceRun ?? []);
        p.status = 'trained';
        const adv = pendingModel.get(j.id) ?? null;
        // 서버처럼 두 이름표 분류의 기본은 빠른 분류(동결 특징): 이어 학습 가중치가 없고 걸린 시간을 기록한다.
        if (p.task === 'goodbad' && !adv)
          training.add(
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
          training.add(
            j.projectId,
            adv?.model ?? fakeCatalogue(p.task).default,
            'fast',
            adv,
            !adv?.pretrained,
          );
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

  const access = simulatedAccess(opts.role ?? 'admin');
  const api: Api = {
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
    field: createFakeField({
      scene: opts.fieldScene ?? '',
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
    projectAccess: fakeProjectAccess(
      access,
      (id) => rec(id).dataset,
      (id) =>
        // 서버처럼 불량 가능성이 큰 재검부터 놓는다 (모델이 양품으로 봤으면 1 − 확신도).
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
                  typeof r.confidence === 'number' && r.prediction
                    ? r.prediction === (rec(id).project.normalLabel ?? '')
                      ? 1 - r.confidence
                      : r.confidence
                    : (r.score ?? null),
                claimedBy: null,
              })),
          )
          .sort((a, b) => (b.defectScore ?? -1) - (a.defectScore ?? -1)),
      opts.reviewScene,
    ),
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
      // 샘플로 시작한 프로젝트는 서버처럼 표지와 함께 목록 맨 위에 둔다.
      const samples: ProjectSummary[] = [...records.values()]
        .filter((r) => r.project.sample)
        .reverse()
        .map((r) => ({
          access,
          id: r.project.id,
          name: r.project.name,
          task: r.project.task,
          statusText: F.sampleStatus(
            r.dataset.kind === 'classification' ? Object.keys(r.dataset.photos).length : 0,
          ),
          badge: { tone: 'plain', text: F.sampleBadge },
          resumeAt: r.project.status === 'trained' ? 'result' : 'data',
          cover: null,
          sample: true,
        }));
      return [
        ...samples,
        ...recent.map((x) => ({
          access,
          id: x.id,
          name: x.name,
          task: x.task,
          statusText: x.statusText,
          badge: x.badge,
          resumeAt: x.resumeAt,
          cover: { id: `${x.id}-cover`, file: 'cover.jpg', url: photoDataUrl(x.cover) },
        })),
      ];
    },

    async getSampleInfo() {
      const f = new PhotoFactory('sample');
      const ds = buildServerSample(f);
      const defects = ['', 'rust', '', 'scratch'];
      return {
        available: true,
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
      const photos =
        r.dataset.kind === 'classification'
          ? Object.keys(r.dataset.photos).length
          : r.dataset.photos.length;
      const models = r.project.status === 'trained' ? 1 : 0;
      records.delete(id);
      const i = recent.findIndex((x) => x.id === id);
      if (i >= 0) recent.splice(i, 1);
      return { name: r.project.name, photos, models };
    },

    async setNormalLabel(id, label) {
      const r = rec(id);
      if (label !== null) {
        const known =
          r.dataset.kind === 'classification' && r.dataset.labels.some((l) => l.name === label);
        if (!known) throw new ApiError('not-found', common.labelNotFound);
      }
      r.project.normalLabel = label;
      return { ...snapshot(r.project), access };
    },

    async setDirectionEnabled(id, enabled) {
      const r = rec(id);
      if (r.project.task !== 'location') throw new ApiError('not_available', common.labelNotFound);
      r.project.directionEnabled = enabled;
      return { ...snapshot(r.project), access };
    },

    async createProject({ task, name }) {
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
      // 서버처럼: 양품 12 · 불량 12, 모두 이름표가 있고 정상 이름표가 정해져 있다.
      r.dataset = buildServerSample(r.factory);
      r.project.normalLabel = F.labels.good;
      r.project.sample = true;
      return { ...snapshot(r.project), access };
    },

    async getProject(id) {
      if (opts.slow) await sleep(600);
      const r = rec(id);
      return { ...snapshot(r.project), access };
    },

    async markStep(id, step) {
      const r = rec(id);
      reach(r.project, step);
      return { ...snapshot(r.project), access };
    },

    async getDataset(projectId, targetPhoto) {
      if (opts.slow) await sleep(600);
      const d = rec(projectId).dataset;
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

    async movePhotos(projectId, photoIds, target, onProgress) {
      const r = rec(projectId);
      onProgress?.(photoIds.length, photoIds.length);
      r.dataset = movePhotos(classification(projectId), photoIds, target);
      touch(projectId, photoIds);
      return r.dataset;
    },

    async removePhotos(projectId, photoIds) {
      const r = rec(projectId);
      r.dataset = removePhotos(classification(projectId), photoIds);
      touch(projectId, photoIds);
      return r.dataset;
    },

    async removeDuplicates(projectId) {
      const r = rec(projectId);
      const out = removeDuplicates(classification(projectId));
      r.dataset = out.dataset;
      return { removed: out.removed, dataset: out.dataset };
    },

    async addLabel(projectId, name) {
      const r = rec(projectId);
      if (r.dataset.kind === 'segmentation') {
        const next = name.trim();
        if (r.dataset.classes.includes(next))
          throw new ApiError('duplicate-label', F.duplicateLabel(next));
        r.dataset = { ...r.dataset, classes: [...r.dataset.classes, next] };
        r.dataset.readiness = readinessOf(r.dataset, r.masks);
        return r.dataset;
      }
      const ds = classification(projectId);
      if (ds.labels.some((l) => l.name === name.trim()))
        throw new ApiError('duplicate-label', F.duplicateLabel(name.trim()));
      labelSeq += 1;
      r.dataset = addLabel(ds, name, `L-new-${labelSeq}`);
      return r.dataset;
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
        return r.dataset;
      }
      const ds = classification(projectId);
      const next = name.trim();
      if (ds.labels.some((l) => l.name === next && l.id !== labelId))
        throw new ApiError('duplicate-label', F.duplicateLabel(next));
      r.dataset = {
        ...ds,
        labels: ds.labels.map((l) => (l.id === labelId ? { ...l, name: next } : l)),
      };
      return r.dataset;
    },

    async deleteLabel(projectId, labelId) {
      const r = rec(projectId);
      if (r.dataset.kind === 'segmentation') {
        const name = labelId.replace(/^l:/, '');
        const used = [...r.masks.values()].some((m) => name in pixelsPerClass(m.raster, m.palette));
        if (used) throw new ApiError('label-not-empty', F.labelNotEmpty);
        r.dataset = { ...r.dataset, classes: r.dataset.classes.filter((c) => c !== name) };
        r.dataset.readiness = readinessOf(r.dataset, r.masks);
        return r.dataset;
      }
      const ds = classification(projectId);
      const l = ds.labels.find((x) => x.id === labelId);
      if (l && l.photoIds.length > 0) throw new ApiError('label-not-empty', F.labelNotEmpty);
      r.dataset = { ...ds, labels: ds.labels.filter((x) => x.id !== labelId) };
      return r.dataset;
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

    async getTrainingPlan(projectId, speed) {
      const r = rec(projectId);
      const d = r.dataset;
      if (d.kind === 'segmentation')
        return {
          photoCount: d.readiness.reviewed,
          classCount: d.classes.length,
          estimatedMinutes: ESTIMATE[speed],
          ...(d.readiness.reason ? { blockedReason: d.readiness.reason } : {}),
        };
      return {
        photoCount:
          d.kind === 'classification'
            ? d.labels.reduce((n, l) => n + l.photoIds.length, 0)
            : d.photos.length,
        classCount: d.kind === 'classification' ? d.labels.length : d.classes.length,
        estimatedMinutes: ESTIMATE[speed],
      };
    },

    async startTraining(projectId, options) {
      const r = rec(projectId);
      await sleep(150 / opts.speedUp);
      // 서버는 시작하기 전에 설정을 검사한다 (GPU 메모리, 이어 학습의 계약). 거절하면 학습은 시작되지 않는다.
      training.admit(projectId, r.project.task, options.advanced);
      if (scene.has('job-quota')) throw new ApiError('job_quota', friendlyMessage('job_quota', ''));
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

    async getResults(projectId) {
      if (opts.slow) await sleep(600);
      const r = rec(projectId);
      if (training.isPatch(projectId))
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
          anomaly: fakeAnomalyResults(anomalyGoodOnly, r.project.missRateTarget ?? 0.05),
          score: null,
          headline: { before: '', highlight: '', after: '' },
          facts: [],
          advice: '',
          wrong: [],
          metrics: [],
        };
      const results = buildResults(
        r.project.task,
        r.resolved,
        scene.has('auto-pass-open') || fieldScene,
      );
      const evidence = evidenceOf(r.project);
      if (evidence) results.passEvidence = evidence;
      return training.isOriented(projectId) ? fakeOrientedResults(results) : results;
    },

    async resolveWrongPhoto(projectId, wrongId, action: WrongAction) {
      const r = rec(projectId);
      r.resolved[wrongId] = resolutionText(action);
      const results = buildResults(
        r.project.task,
        r.resolved,
        scene.has('auto-pass-open') || fieldScene,
      );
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
      return fakeCatalogue(rec(projectId).project.task);
    },
    async listModels(projectId) {
      return training.list(projectId);
    },
    async preflightTraining(projectId, _speed, advanced) {
      void projectId;
      await sleep(250 / opts.speedUp);
      return training.preflight(advanced);
    },
    async estimateCandidate(projectId, advanced) {
      void projectId;
      await sleep(120 / opts.speedUp);
      return training.estimateCandidate(advanced);
    },
    async describeModel(projectId, modelId, description) {
      await sleep(100 / opts.speedUp);
      return training.describe(projectId, modelId, description);
    },
    async setActiveModel(projectId, modelId) {
      return training.setActive(projectId, modelId);
    },
    async startSearch(projectId, input, key) {
      await sleep(150 / opts.speedUp);
      return training.startSearch(projectId, rec(projectId).project.task, input, key);
    },
    async getSearch(projectId, searchId) {
      return training.getSearch(projectId, searchId);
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
      return training.compare(projectId, ids);
    },
    async getInputChanges(projectId) {
      return inputChangesOf(projectId) ?? [];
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
      async run(projectId, modelId, onWait) {
        if (scene.has('slow-eval')) {
          onWait?.('waiting');
          await sleep(1500 / opts.speedUp);
          onWait?.('evaluating');
          await sleep(2500 / opts.speedUp);
        } else await sleep(700 / opts.speedUp);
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
        };
        const list = [item, ...(await api.evaluations!.list(projectId, modelId))];
        reevaluations.set(modelId, list);
        return item;
      },
    },

    async exportMask(projectId, photoId, format) {
      const r = rec(projectId);
      if (r.dataset.kind !== 'segmentation')
        throw new ApiError('wrong-task', F.taskNotFound.noMasks);
      const info = r.dataset.masks[photoId];
      const photo = r.dataset.photos.find((p) => p.id === photoId);
      const state = r.masks.get(photoId);
      if (!info || !photo || !state) throw new ApiError('not_found', F.taskNotFound.noMasks);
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
      if (input.enabled) autoOk.set(projectId, { actor: F.me, at: Date.now() / 1000 });
      else autoOk.delete(projectId);
    },

    async setPassTargets(projectId, targets) {
      const r = rec(projectId);
      // 서버처럼 목표 미검률과 확인할 양품 비율은 담당자(또는 관리자)만 바꾼다.
      if (!access.actions.includes('manage'))
        throw new ApiError('forbidden', '이 작업에 필요한 권한이 없습니다.');
      if (targets.missRateTarget !== undefined) {
        r.project.missRateTarget = targets.missRateTarget;
        autoOk.delete(projectId);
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
      rec(projectId);
      // 서버처럼 담당자(또는 관리자)만 바꾸고, 비율은 1~100의 정수다.
      if (!access.actions.includes('manage'))
        throw new ApiError('forbidden', '관리 담당자만 자동 합격 기준을 변경할 수 있습니다.');
      const p = settings.fieldAuditPercent;
      if (!Number.isInteger(p) || p < 1 || p > 100)
        throw new ApiError('invalid_request', '표본 비율은 1~100 사이의 정수여야 합니다.');
      fieldSettings.set(projectId, { ...settings });
      return { ...settings };
    },

    async getAllowances() {
      // 가짜 계정은 하루 사진 2,000장·2 GB, 동시 작업 2건. 장면에 따라 다 쓴 상태를 보인다.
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
      return { input: [...FOLDERS.input], output: [...FOLDERS.output] };
    },
    async startInspection(projectId, source) {
      const r = rec(projectId);
      if (r.project.status !== 'trained') throw new ApiError('model_not_ready', F.noModel);
      await sleep(250 / opts.speedUp);
      return inspections.start(
        projectId,
        training.activeOf(projectId) ?? training.latest(projectId) ?? `fake-model-${projectId}`,
        source,
      );
    },
    async listInspections(projectId, archive = 'available') {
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
      return inspections.status(projectId, runId);
    },
    async cancelInspection(projectId, runId) {
      return inspections.cancel(projectId, runId);
    },
    async listInspectionRows(projectId, runId, query) {
      return inspections.rows(projectId, runId, query ?? {});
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
    async undoInspection(projectId, runId, rowId, guard) {
      await sleep(80 / opts.speedUp);
      return inspections.undo(projectId, runId, rowId, guard);
    },
    inspectionImageUrl(projectId, runId, rowId, overlay) {
      return inspections.imageUrl(projectId, runId, rowId, overlay);
    },
    inspectionCsvUrl(projectId, runId) {
      return URL.createObjectURL(
        new Blob([inspections.csv(projectId, runId)], { type: 'text/csv;charset=utf-8' }),
      );
    },
    async copyInspection(projectId, runId, folder) {
      return inspections.copy(projectId, runId, folder);
    },

    async buildModelPackage(projectId, signal) {
      const r = rec(projectId);
      if (r.project.status !== 'trained') throw new ApiError('model_not_ready', F.noModel);
      await sleep(opts.packageFail ? 300 : 1500 / opts.speedUp);
      if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
      if (opts.packageFail)
        throw new ApiError(
          'graph_unavailable',
          friendlyMessage('graph_unavailable', F.packageFailed),
        );
      return readPackage(
        training.activeOf(projectId) ?? training.latest(projectId) ?? `fake-model-${projectId}`,
        fakePackageBlob(
          training.activeOf(projectId) ?? training.latest(projectId) ?? `fake-model-${projectId}`,
          r.project.task,
        ),
      );
    },
  };

  const prelabel = createFakePrelabel({
    speedUp: opts.speedUp,
    insufficient: opts.prelabelInsufficient,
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
      activeOf: (id) => training.activeOf(id),
      hasModel: (id, modelId) => training.has(id, modelId),
      removeModel: (id, modelId) => training.remove(id, modelId),
      runs: (id) => inspections.list(id),
      archives,
      transferScene: scene.has('transfer-partial') ? 'partial' : 'running',
    },
    {
      speedUp: opts.speedUp,
      startWatch: (id, watch) =>
        inspections.startWatch(
          id,
          training.activeOf(id) ?? training.latest(id) ?? `fake-model-${id}`,
          watch,
        ),
      controlWatch: (id, runId, action) => inspections.control(id, runId, action),
      reviewRegion: (id, runId, rowId, index, decision, hash) =>
        inspections.reviewRegion(id, runId, rowId, index, decision, hash),
    },
    createFakeGpu(opts.speedUp, opts.gpuUnavailable, opts.gpuHidden),
    {
      speedUp: opts.speedUp,
      synthesisOf: (id, modelId) => training.optionsOf(id, modelId)?.synthesis ?? null,
    },
    enhancement,
  );
  if (fieldScene) {
    // 서버의 첫 화면 요약 흉내 (현장 근거 장면만): 단계·다음 할 일·남은 재검·자동 합격 보류 여부·마지막 현장 알림
    site.getHome = async () =>
      (await api.listProjects()).map((summary): HomeProject => {
        const r = rec(summary.id);
        const runs = inspections
          .list(summary.id)
          .sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? ''));
        const latest = runs[0] ?? null;
        const review = runs.find((run) => run.reviewCount > 0) ?? null;
        const blocked = runs.reduce((n, run) => n + (run.needsReviewCount ?? 0), 0);
        const awaiting = runs.reduce((n, run) => n + run.reviewCount, 0);
        const evidence = evidenceOf(r.project);
        const home = (run: (typeof runs)[number] | null) =>
          run && {
            id: run.id,
            displayName: run.createdAt ?? run.id,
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
          automaticPassHeld: evidence ? evidenceState(evidence) === 'held' : null,
          latestFieldNotice: fieldTracked(r.project) ? fieldStateOf(summary.id).notice : null,
        };
      });
  }
  return { ...api, prelabel, site };
}

/** 현장 근거 장면의 검증 근거와 목표: 검증 불량 60개를 모두 막았지만 목표 4.8%에는 1개가 모자란다 */
const FIELD_VALIDATION = { defects: 60, misses: 0 };
const FIELD_TARGET = 0.048;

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
