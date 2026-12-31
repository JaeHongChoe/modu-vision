import type { binaryEvaluation } from './binaryEvaluation';
import { pretrainingBlocks } from '../../domain/denseReading';
import { inspectionNeedsPretrained } from '../../messages.weak';
import type {
  AdvancedOptions,
  CandidateEstimate,
  CandidateValidation,
  CatalogueModel,
  DefaultValue,
  ModelComparison,
  ModelDescription,
  ModelDescriptionPatch,
  ModelList,
  ModelListItem,
  SearchCandidate,
  SearchInput,
  SearchJob,
  SearchTimeEstimate,
  TrainingCatalogue,
  TrainingPreflight,
} from '../training';
import { friendlyMessage } from '../errors';
import { modelTitle } from '../../domain/modelNames';
import {
  designationWarning,
  reasonGiven,
  type DesignationEntry,
  type DesignationHistory,
  type DesignationInput,
  type DesignationPreview,
  type ValidationFacts,
} from '../designation';
import { ApiError, type TaskKind, type TrainingJob } from '../types';

const NAMES: Record<string, [string, string]> = {
  classification: ['efficientnet_b0', 'efficientnet_b3'],
  detection: ['yolox_tiny', 'yolox_s'],
  segmentation: ['segnext_t', 'segnext_s'],
  anomaly: ['resnet18.a1_in1k', 'resnet34.a1_in1k'],
};

const SIZES: Record<string, number[]> = {
  classification: [128, 224, 320],
  detection: [320, 416, 640],
  segmentation: [256, 512],
  anomaly: [256, 384],
};

const hash = (s: string): number => {
  let h = 2166136261;
  for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return h >>> 0;
};

export function taskOfKind(task: TaskKind): string {
  return task === 'location'
    ? 'detection'
    : task === 'segmentation' || task === 'anomaly'
      ? task
      : 'classification';
}

/** 서버 카탈로그가 주는 이름 (모르는 모델은 null이어서 화면이 식별자로 이름을 만든다) */
const DISPLAY: Record<string, string> = {
  efficientnet_b0: '분류 경량형',
  efficientnet_b3: '분류 정밀형',
  yolox_tiny: '위치 검출 경량형',
  yolox_s: '위치 검출 표준형',
  segnext_t: '영역 분할 경량형',
  segnext_s: '영역 분할 표준형',
  'resnet18.a1_in1k': '정상 참조 경량형',
  'resnet34.a1_in1k': '정상 참조 정밀형',
  patch_resnet18: '원본 패치 경량형',
  patch_resnet34: '원본 패치 표준형',
  patch_dinov2_s: '원본 패치 DINOv2 소형',
  patch_dinov2_b: '원본 패치 DINOv2 기본형',
  oriented_yolox_tiny: '회전 박스 검출 (실험용)',
  rfdetr_nano_obb: 'RF-DETR Nano 회전 박스 (실험용)',
};

const PATCH_MODELS = ['patch_resnet18', 'patch_resnet34', 'patch_dinov2_s', 'patch_dinov2_b'];

/**
 * 서버가 주는 기본값의 모양: 모든 설정 키가 있고, 사진의 모양이나 데이터로 정해지는 값(분할 타일,
 * 종류별 가중치)은 null이다. 분할 비율은 [학습, 검증, 시험] 배열이다.
 */
function defaultsOf(task: string, anomaly: boolean): Record<string, DefaultValue> {
  if (anomaly)
    return {
      inputSize: SIZES[task]?.[0] ?? 256,
      seed: 42,
      splitRatios: [0.7, 0.15, 0.15],
      pretrained: true,
      warmStart: null,
    };
  return {
    inputSize: SIZES[task]?.[1] ?? 224,
    epochs: 30,
    // 처음부터 학습하는 검출은 최대 회차까지 기다린다 (서버 training_options.py)
    patience: task === 'detection' ? 30 : 5,
    batchSize: 8,
    learningRate: 0.001,
    augmentation: 'standard',
    seed: 472,
    splitRatios: [0.7, 0.15, 0.15],
    tileSize: null,
    classWeights: null,
    pretrained: false,
    warmStart: null,
  };
}

function orientedEntry(base: CatalogueModel): CatalogueModel {
  // 회전 모델은 사진 전체로 학습한다 (서버가 타일 범위를 빼고 준다)
  const ranges = { ...base.ranges };
  delete ranges.tileSize;
  delete ranges.tileOverlap;
  return {
    ...base,
    ranges,
    model: 'oriented_yolox_tiny',
    displayName: DISPLAY.oriented_yolox_tiny ?? null,
    typicalUse: '길쭉한 부품의 축 정렬',
    warmStart: false,
    pretrainedAvailable: false,
    pretrainedChoices: [false],
    weightLicence: { status: 'unused', name: null, source: null },
  };
}

function rfdetrEntry(base: CatalogueModel, installed: boolean): CatalogueModel {
  return {
    ...base,
    model: 'rfdetr_nano_obb',
    patienceWithWeights: null,
    displayName: DISPLAY.rfdetr_nano_obb ?? null,
    typicalUse: '실제 사진의 회전 박스 후보 검토',
    engineAvailable: installed,
    trainable: installed,
    ranges: { inputSize: [384], epochs: [1, 200], batchSize: [2, 32], splitRatios: [0, 1] },
    defaults: {
      inputSize: 384,
      epochs: 8,
      batchSize: 4,
      splitRatios: [0.7, 0.15, 0.15],
      pretrained: true,
      warmStart: null,
    },
    pretrainedAvailable: installed,
    pretrainedChoices: [true],
    warmStart: false,
    augmentationLevels: null,
    measurement: null,
    codeLicence: {
      status: 'approved',
      name: 'MIT / Apache-2.0',
      source: 'https://pypi.org/project/libreyolo/1.8.0/',
    },
    weightLicence: {
      status: 'approved',
      name: 'CC BY 4.0',
      source: 'https://huggingface.co/LibreYOLO/LibreRFDETRn-obb',
    },
  };
}

/** 서버 Synthesis.model_json_schema()와 같은 모양의 설명 (기본값과 범위) */
const SYNTHESIS_SCHEMA = {
  title: 'Synthesis',
  type: 'object',
  properties: {
    mode: { default: 'syntheticOnly', enum: ['syntheticOnly', 'mixed'] },
    kinds: {
      type: 'array',
      items: {
        enum: ['scratch', 'crack', 'spot', 'stain', 'chip', 'dent', 'discolouration', 'particle'],
      },
      default: ['scratch', 'crack', 'spot', 'stain', 'chip', 'dent', 'discolouration', 'particle'],
    },
    size: { default: [8, 48] },
    contrast: { default: [0.15, 0.8] },
    blur: { default: [0, 2] },
    orientation: { default: [0, 180] },
    roiFraction: { default: [0, 0, 1, 1] },
    syntheticPerGood: { default: 1, exclusiveMinimum: 0, maximum: 4 },
    realFraction: { default: 1, minimum: 0, maximum: 1 },
    pasteFraction: { default: 0, minimum: 0, maximum: 1 },
    targetClass: { default: null },
  },
};

function patchEntry(model: string, base: CatalogueModel, task: string): CatalogueModel {
  const input =
    task === 'classification'
      ? '양품과 불량 이름표로 학습합니다. 사진에 불량 위치를 표시할 필요는 없습니다.'
      : task === 'detection'
        ? '확인한 박스로 불량 위치를 학습합니다.'
        : '사진에 칠하고 확인한 불량 영역으로 학습합니다.';
  return {
    ...base,
    model,
    patienceWithWeights: null,
    synthesis: SYNTHESIS_SCHEMA,
    displayName: DISPLAY[model] ?? null,
    typicalUse:
      '실험용. ' +
      input +
      ' 원본 해상도에서 불량 위치 후보를 표시합니다. 실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다.',
    ranges: {
      patchSize: [128, 256, 384],
      stride: [32, 384],
      unfreezeBlocks: [0, 2],
      patience: [1, 30],
      epochs: [1, 200],
      seed: [0, 2147483647],
      splitRatios: [0, 1],
    },
    defaults: {
      patchSize: 256,
      stride: 128,
      unfreezeBlocks: 0,
      patience: 6,
      epochs: 36,
      seed: 42,
      splitRatios: [0.7, 0.15, 0.15],
      pretrained: true,
      warmStart: null,
    },
    pretrainedChoices: [true],
    pretrainedAvailable: true,
    warmStart: false,
    augmentationLevels: null,
    measurement: null,
    codeLicence: {
      status: 'approved',
      name: 'Apache-2.0',
      source: 'https://github.com/huggingface/pytorch-image-models',
    },
    weightLicence: {
      status: 'approved',
      name: 'Apache-2.0',
      source: `https://huggingface.co/timm/${model}`,
    },
  };
}

/** 미세 조정하는 분류 모델: 합격 기준을 정할 수 없다 (backend/api/v2/pass_line.py) */
export const noPassLine = (opened: boolean) =>
  `‘분류 경량형’ 모델에는 합격 기준을 정할 수 없어 ${
    opened
      ? '자동 합격이 열리지 않으므로, 자동 합격을 사용하려면'
      : '합격 후보를 내지 않으므로, 합격 후보를 보려면'
  } 학습 설정에서 ‘빠른 분류’를 선택해 학습해야 합니다.`;
export const NO_PASS_LINE = noPassLine(false);

export function fakeCatalogue(kind: TaskKind, rfdetr = false): TrainingCatalogue {
  const task = taskOfKind(kind);
  const anomaly = task === 'anomaly';
  const [a, b] = NAMES[task] as [string, string];
  const ranges: CatalogueModel['ranges'] = anomaly
    ? {
        splitRatios: [0, 1],
        inputSize: SIZES[task] as number[],
        seed: [0, 2147483647],
        inputMode: ['auto', 'whole', 'tile', 'combined'],
      }
    : {
        splitRatios: [0, 1],
        inputSize: SIZES[task] as number[],
        seed: [0, 2147483647],
        epochs: [1, 200],
        patience: task === 'detection' ? [1, 200] : [1, 50],
        batchSize: [2, 32],
        learningRate: [0.000001, 0.1],
        augmentation: ['none', 'standard', 'strong'],
        // 서버 bounds()와 같다: 검출·분할에 겹치는 타일 (회전 모델은 없음)
        ...(task === 'segmentation' || task === 'detection'
          ? { tileSize: [0, 256, 512, 640, 768, 1024], tileOverlap: [0, 384] }
          : {}),
        classWeights: [0.01, 100],
      };
  const entry = (model: string, i: number): CatalogueModel => ({
    model,
    ...(task === 'segmentation' ? { synthesis: SYNTHESIS_SCHEMA } : {}),
    displayName: DISPLAY[model] ?? null,
    defaults: defaultsOf(task, anomaly),
    ...(task === 'detection' ? { patienceWithWeights: 10 } : {}),
    typicalUse: {
      classification: '사진 전체의 종류 분류',
      detection: '불량 박스 위치',
      segmentation: '불량 영역의 모양',
      anomaly: '양품 사진과 다른 부분',
    }[task] as string,
    engineAvailable: true,
    trainable: true,
    ranges,
    codeLicence: {
      status: 'approved',
      name: 'Apache-2.0',
      source: 'https://github.com/open-edge-platform/anomalib',
    },
    weightLicence: anomaly
      ? {
          status: 'approved',
          name: 'Apache-2.0',
          source: 'https://github.com/open-edge-platform/anomalib/releases',
        }
      : {
          status: 'unresolved',
          name: null,
          source: `https://download.pytorch.org/models/${model}.pth`,
        },
    pretrainedAvailable: !anomaly && i === 0,
    pretrainedChoices: anomaly ? [true] : i === 0 ? [false, true] : [false],
    warmStart: !anomaly,
    augmentationLevels: anomaly
      ? null
      : {
          none: '크기 맞춤·정규화',
          standard: '방향 보존, 밝기·대비 ±10% (확률 0.5)',
          strong: '방향 보존, 밝기·대비 ±25% (확률 0.5)',
        },
    measurement: {
      inputSize: 128,
      msPerPhoto: i === 0 ? 1.91 : 4.18,
      sizeBytes: i === 0 ? 16879908 : 44076237,
      device: 'CPU',
      photoSize: [96, 96],
      warmup: 1,
      repeats: 10,
    },
  });
  const base = entry(a, 0);
  const patch = anomaly ? [] : PATCH_MODELS.map((m) => patchEntry(m, base, task));
  // 검출은 회전 박스 모델 두 가지가 더 있다. 서버가 말하는 용도 그대로이고, RF-DETR은 보통 이 가짜 서버에 환경이 없다.
  const rotated =
    task === 'detection' ? [orientedEntry(entry(b, 1)), rfdetrEntry(base, rfdetr)] : [];
  return { task, default: a, models: [entry(a, 0), entry(b, 1), ...rotated, ...patch] };
}

/** 가짜 평가 숫자를 정하는 씨앗: 번호 형식을 바꿔도 시험이 기대하는 숫자는 그대로다. */
const metricSeeds = new Map<string, string>();

/**
 * 서버처럼 생긴 작업 번호(job_ + 16진수 32자리). 같은 씨앗이면 같은 번호라 시험이 다시 돌아도 같다.
 * legacy는 이전 형식의 번호로, 평가 숫자의 씨앗으로만 쓴다.
 */
export function fakeJobId(seed: string, legacy?: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < seed.length; i += 1) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  const id = `job_${h.toString(16).padStart(8, '0')}${'0'.repeat(24)}`;
  if (legacy) metricSeeds.set(id, legacy);
  return id;
}

interface Rec {
  items: (Omit<
    ModelListItem,
    'trainingOptions' | 'splitCounts' | 'metrics' | 'name' | 'note' | 'searchId' | 'validationOnly'
  > & {
    options: AdvancedOptions | null;
    counts: { train: number; val: number; test: number };
    name: string | null;
    note: string | null;
    searchId: string | null;
  })[];
  active: string | null;
  /** 운영 모델 지정 이력 (오래된 것부터) */
  history: DesignationEntry[];
  searches: Map<string, FakeSearch>;
  seq: number;
}

interface FakeSearch {
  job: SearchJob;
  step: number;
  stopping: boolean;
  /** 시각(ms): 접수, 후보별 시작·끝, 끝난 때. 남은 시간 어림에 쓴다 (서버의 progress_estimate와 같은 규칙). */
  createdAt: number;
  starts: number[];
  ends: number[];
  finishedAt?: number;
  /** 자동 학습: 진행을 넘길 때 마지막으로 읽은 지금 후보의 학습 작업 (읽기만 하는 남은 시간 어림이 다시 부르지 않게) */
  child?: TrainingJob | null;
}

/** 가짜 시간: 실제 1초를 학습 20초로 보인다 (가짜 학습 화면의 SIMULATED_FACTOR와 같은 값). */
const SEARCH_SECONDS_PER_MS = 20 / 1000;

export class FakeTraining {
  private readonly recs = new Map<string, Rec>();
  private readonly keys = new Map<string, string>();
  private timer?: ReturnType<typeof setInterval>;

  /** 시험 장면 (fake ?record=): legacy 기록 없는 이전 모델 · labels 정답이 다른 비교 · same-photos 같은 시험 사진 */
  legacy = false;
  scene = new Set<string>();
  /** files-changed 장면에서 다시 지정하여 지금 파일을 확인한 프로젝트 */
  private readonly confirmedFiles = new Set<string>();
  private readonly seeded = new Set<string>();
  private readonly binary = new Map<string, ReturnType<typeof binaryEvaluation>>();
  private readonly savedValidation = new Map<string, ValidationFacts>();

  constructor(
    private readonly speedUp: number,
    private readonly automaticProgress: (
      projectId: string,
      child: string,
      stopping: boolean,
    ) => TrainingJob,
    private readonly automaticFinished: (projectId: string, state: SearchJob['state']) => void,
    private readonly binaryFor?: (
      projectId: string,
    ) => ReturnType<typeof binaryEvaluation> | undefined,
  ) {}

  private rec(id: string): Rec {
    let r = this.recs.get(id);
    if (!r) {
      r = { items: [], active: null, history: [], searches: new Map(), seq: 0 };
      this.recs.set(id, r);
    }
    return r;
  }

  /** 이미 학습한 모델이 있는 프로젝트 (시작 화면의 예시) */
  seed(projectId: string, kind: TaskKind, saved?: ValidationFacts) {
    const r = this.rec(projectId);
    const [a, b] = NAMES[taskOfKind(kind)] as [string, string];
    this.seeded.add(
      this.add(projectId, a, 'fast', { epochs: 5 }, true, 'digest-a', Date.now() / 1000 - 86400),
    );
    const second = this.add(
      projectId,
      b,
      'fast',
      { epochs: 15, inputSize: 224, augmentation: 'strong' },
      true,
      'digest-a',
      Date.now() / 1000 - 3600,
    );
    this.seeded.add(second);
    if (saved) {
      this.savedValidation.set(second, saved);
      return;
    }
    // 시작 화면 예시는 명시적 지정 이전부터 있던 프로젝트다: 서버의 이전처럼 쓰던 모델을 이전으로 지정해 둔다.
    r.active = second;
    r.history = [
      {
        id: `${projectId}-migration`,
        at: new Date(Date.now() - 3_600_000).toISOString(),
        actor: 'server',
        origin: 'migration',
        modelId: second,
        modelDisplayName: null,
        previousModelId: null,
        reason: null,
        validation: null,
        warning: null,
      },
    ];
  }

  add(
    projectId: string,
    model: string,
    speed: string,
    options: AdvancedOptions | null,
    warm: boolean,
    digest = 'digest-a',
    createdAt = Date.now() / 1000,
    fixedId?: string,
    searchId: string | null = null,
  ): string {
    const r = this.rec(projectId);
    r.seq += 1;
    const id = fixedId ?? fakeJobId(`${projectId}:${r.seq}`, `job_${projectId}_${r.seq}`);
    const binary =
      !searchId && !model.startsWith('patch_') ? this.binaryFor?.(projectId) : undefined;
    if (binary) this.binary.set(id, binary);
    r.items.unshift({
      id,
      model,
      speed,
      createdAt,
      splitDigest: digest,
      warmStart:
        warm &&
        Object.entries(NAMES).some(([task, names]) => task !== 'anomaly' && names.includes(model)),
      options,
      counts: { train: 33, val: binary?.total ?? 7, test: binary?.total ?? 7 },
      name: null,
      note: null,
      searchId,
    });
    r.items.sort((x, y) => y.createdAt - x.createdAt);
    return id;
  }

  latest(projectId: string): string | null {
    const r = this.rec(projectId);
    return (
      r.items.find((item) => {
        if (!item.searchId) return true;
        const search = r.searches.get(item.searchId)?.job;
        return search?.automatic && search.selectedModelId === item.id;
      })?.id ?? null
    );
  }

  list(projectId: string): ModelList {
    const r = this.rec(projectId);
    return {
      items: r.items.map((i) => {
        const search = i.searchId ? r.searches.get(i.searchId)?.job : null;
        const v = this.metrics(i.id);
        const saved = this.savedValidation.get(i.id);
        const counts = saved
          ? { ...i.counts, val: saved.total ?? i.counts.val, test: 0 }
          : i.counts;
        return {
          id: i.id,
          displayName: this.nameOf(projectId, i.id),
          model: i.model,
          speed: !i.searchId
            ? i.speed
            : search?.automatic && !search.singleReason
              ? ({ 1: 'fast', 2: 'normal', 4: 'precise' }[search.maxRuns] ?? null)
              : null,
          createdAt: i.createdAt,
          splitDigest: i.splitDigest,
          warmStart: i.warmStart,
          name: i.name,
          note: i.note,
          trainingOptions: i.options && Object.keys(i.options).length > 0 ? { ...i.options } : null,
          splitCounts: counts,
          searchId: i.searchId,
          // 후보 시험이 만든 모델은 검증 사진으로만 평가한 기록이다.
          validationOnly: i.searchId !== null || !!saved,
          learningCheckFailed: this.scene.has('unchecked') && i.id === r.items[0]?.id,
          // 학습할 때 고정한 자료의 기록. 시작 화면 예시 모델은 legacy 장면에서 기록 없는 이전 모델이다.
          ...(this.legacy && this.seeded.has(i.id)
            ? { legacyModel: true, manifestDigest: null }
            : { legacyModel: false, manifestDigest: `manifest-${i.splitDigest}-${i.id}` }),
          metrics: {
            val: {
              total: counts.val,
              missed: saved ? saved.missed : v.missed,
              missedLocations: saved?.missedLocations,
              falseRejects: saved ? saved.overcalls : v.falseRejects,
              review: saved ? null : v.review,
              wrong: null,
            },
            test:
              i.searchId || saved
                ? null
                : { total: i.counts.test, correct: i.counts.test - 1, failed: 0 },
          },
        };
      }),
      activeModelId: r.active,
    };
  }

  describe(
    projectId: string,
    modelId: string,
    description: ModelDescriptionPatch,
  ): ModelDescription {
    const m = this.rec(projectId).items.find((i) => i.id === modelId);
    if (!m) throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    const clean = (v: string | null | undefined) => (v ?? '').trim() || null;
    if (
      ('expectedName' in description && description.expectedName !== m.name) ||
      ('expectedNote' in description && description.expectedNote !== m.note)
    )
      throw new ApiError(
        'model_description_conflict',
        friendlyMessage('model_description_conflict', ''),
      );
    if ('name' in description) m.name = clean(description.name);
    if ('note' in description) m.note = clean(description.note);
    return { id: modelId, name: m.name, note: m.note };
  }

  /** 시작 전 점검: 서버와 같은 모양의 답. GPU 메모리 거절 조건과 같은 조건에서 insufficient. */
  preflight(adv: AdvancedOptions | undefined): TrainingPreflight {
    const GIB = 1024 ** 3;
    if (adv?.model && adv.model.startsWith('patch_'))
      return { device: 'cuda:0', status: 'not_estimated', memory: null };
    const batch = adv?.batchSize ?? 8;
    const size = adv?.inputSize ?? 224;
    // Two example server replies. The measured model table belongs to the engine.
    const estimatedBytes = (batch >= 24 && size >= 320 ? 11 : 3) * GIB;
    const availableBytes = 8 * GIB;
    const limitBytes = Math.floor((availableBytes * 4) / 5);
    const fits = estimatedBytes <= limitBytes;
    return {
      device: 'cuda:0',
      status: fits ? 'fits' : 'insufficient',
      memory: {
        estimatedBytes,
        availableBytes,
        limitBytes,
        fits,
      },
    };
  }

  /** 후보 하나의 시간 어림: 같은 조건의 실측이 있을 때만 값이 있다 (정밀 모델은 실측 없음) */
  estimateCandidate(adv: AdvancedOptions): CandidateEstimate {
    if (adv.model === 'efficientnet_b3' || adv.model === 'yolox_s' || adv.model === 'segnext_s')
      return { estimatedSeconds: null, basis: null };
    return { estimatedSeconds: 60 * ((adv.epochs ?? 5) / 5) * 3, basis: { samples: [] } };
  }

  /** 모델이 학습 때 기록한 검증 사진의 판정 (가짜: 검증 7장 중 불량 3장) */
  private facts(id: string): ValidationFacts {
    const saved = this.savedValidation.get(id);
    if (saved) return saved;
    const binary = this.binary.get(id);
    if (binary)
      return {
        split: 'val',
        total: binary.total,
        defects: binary.defects,
        missed: binary.misses,
        overcalls: binary.overcalls,
      };
    const v = this.metrics(id);
    return { split: 'val', total: 7, defects: 3, missed: v.missed ?? 0, overcalls: v.falseRejects };
  }

  firstReader(projectId: string, modelId: string) {
    const r = this.rec(projectId);
    if (r.active) return;
    r.history.push({
      id: modelId,
      at: new Date().toISOString(),
      origin: 'reader',
      actor: '나',
      modelId,
      previousModelId: null,
    });
    r.active = modelId;
  }

  preview(projectId: string, modelId: string, reader = false): DesignationPreview {
    const r = this.rec(projectId);
    if (!reader && !r.items.some((i) => i.id === modelId))
      throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    const candidate = reader ? null : this.facts(modelId);
    const filesChanged = r.active === modelId && this.filesChangedAt(projectId) !== null;
    const warning = filesChanged ? 'model_files_changed' : designationWarning(candidate);
    const previous = r.history[r.history.length - 1]?.previousModelId ?? null;
    return {
      modelId,
      modelDisplayName: this.nameOf(projectId, modelId),
      currentModelId: r.active,
      currentModelDisplayName: this.nameOf(projectId, r.active),
      rollback: r.active !== null && previous === modelId,
      alreadyDesignated: r.active === modelId && !filesChanged,
      candidate,
      candidateMisses: {
        missed: candidate?.missed ?? 0,
        misclassifiedDefects: candidate?.misclassifiedDefects ?? 0,
        missedLocations: candidate?.missedLocations ?? 0,
      },
      current: !reader && r.active && r.active !== modelId ? this.facts(r.active) : null,
      warning,
      reasonRequired: warning !== null,
      ...(filesChanged ? { evaluationBeforeChange: true } : {}),
      fieldComparisonRequired: false,
      pretrainedRequired: pretrainingBlocks(r.items.find((i) => i.id === modelId)),
    };
  }

  /** files-changed 장면: 지정한 뒤에 운영 모델의 파일이 바뀐 때 */
  filesChangedAt(projectId: string): string | null {
    return this.scene.has('files-changed') &&
      this.rec(projectId).active &&
      !this.confirmedFiles.has(projectId)
      ? '2026-12-01T05:10:00Z'
      : null;
  }

  setActive(
    projectId: string,
    modelId: string,
    input: DesignationInput = {},
    reader = false,
  ): string {
    const r = this.rec(projectId);
    const p = this.preview(projectId, modelId, reader);
    if ('expectedActiveModelId' in input && (input.expectedActiveModelId ?? null) !== r.active)
      throw new ApiError(
        'designation_changed',
        '확인하는 동안 운영 모델이 바뀌었습니다. 내용을 다시 확인하십시오.',
      );
    if (p.alreadyDesignated) throw new ApiError('already_designated', '이미 운영 모델입니다.');
    if (p.pretrainedRequired) throw new ApiError('pretrained_required', inspectionNeedsPretrained);
    const reason = (input.reason ?? '').trim() || null;
    if (p.reasonRequired && !reasonGiven(reason ?? ''))
      throw new ApiError('reason_required', '지정 사유를 두 글자 이상 적으십시오.');
    r.history.push({
      id: `${projectId}-${r.history.length + 1}`,
      at: new Date().toISOString(),
      actor: '나',
      origin: p.rollback ? 'rollback' : 'designation',
      modelId,
      modelDisplayName: null,
      previousModelId: r.active,
      reason,
      validation: p.candidate,
      warning: p.warning,
    });
    r.active = modelId;
    this.confirmedFiles.add(projectId);
    return modelId;
  }

  /** 서버의 표시 이름(display_names.model_reference)과 같은 규칙: 붙인 이름, 없으면 레시피 이름 · 만든 시각 */
  nameOf(projectId: string, modelId: string | null | undefined): string | null {
    const item = this.rec(projectId).items.find((i) => i.id === modelId);
    return item ? modelTitle(item) : null;
  }

  designations(projectId: string): DesignationHistory {
    const r = this.rec(projectId);
    return {
      activeModelId: r.active,
      previousModelId: r.history[r.history.length - 1]?.previousModelId ?? null,
      items: [...r.history].reverse().map((e) => ({
        ...e,
        modelDisplayName: this.nameOf(projectId, e.modelId) ?? e.modelDisplayName ?? null,
        previousModelDisplayName:
          this.nameOf(projectId, e.previousModelId) ?? e.previousModelDisplayName ?? null,
      })),
    };
  }

  has(projectId: string, modelId: string): boolean {
    return this.rec(projectId).items.some((i) => i.id === modelId);
  }

  remove(projectId: string, modelId: string): void {
    const r = this.rec(projectId);
    r.items = r.items.filter((i) => i.id !== modelId);
  }

  /** 사용할 모델(지정한 모델, 없으면 가장 최근 학습)이 실험용 패치 모델인가 */
  isPatch(projectId: string, requested?: string): boolean {
    const r = this.rec(projectId);
    const id = requested ?? r.active ?? r.items.find((i) => i.searchId === null)?.id ?? null;
    return Boolean(r.items.find((i) => i.id === id)?.model?.startsWith('patch_'));
  }

  /** 모델을 학습할 때 보낸 고급 설정 (없으면 null) */
  optionsOf(projectId: string, modelId: string): AdvancedOptions | null {
    return this.rec(projectId).items.find((i) => i.id === modelId)?.options ?? null;
  }

  /** 사용할 모델이 회전 박스 모델인가 */
  isOriented(projectId: string, requested?: string): boolean {
    const r = this.rec(projectId);
    const id = requested ?? r.active ?? r.items.find((i) => i.searchId === null)?.id ?? null;
    const model = r.items.find((i) => i.id === id)?.model;
    return model === 'oriented_yolox_tiny' || model === 'rfdetr_nano_obb';
  }

  activeOf(projectId: string): string | null {
    return this.rec(projectId).active;
  }

  /** 서버가 학습을 시작하기 전에 거절하는 경우 */
  admit(projectId: string, kind: TaskKind, adv: AdvancedOptions | undefined) {
    if (!adv) return;
    const refuse = (message: string) => {
      throw new ApiError(
        'invalid_training_option',
        friendlyMessage('invalid_training_option', message),
      );
    };
    if (this.preflight(adv).status === 'insufficient')
      refuse('GPU 메모리 여유가 부족합니다. 배치 또는 입력 크기를 줄이세요.');
    if (adv.warmStart) {
      const prev = this.rec(projectId).items.find((i) => i.id === adv.warmStart);
      if (!prev || !prev.warmStart) refuse('이전 모델에 이어 학습할 가중치가 없습니다.');
      const wanted = adv.model ?? (NAMES[taskOfKind(kind)] as [string, string])[0];
      if (prev && prev.model !== wanted)
        refuse('이전 모델의 클래스 순서, 레시피 또는 입력 계약이 다릅니다.');
    }
  }

  /* ---------- 후보 시험 ---------- */
  startSearch(projectId: string, kind: TaskKind, input: SearchInput, key: string): SearchJob {
    const known = this.keys.get(`${projectId}:${key}`);
    const r = this.rec(projectId);
    if (known) return (r.searches.get(known) as FakeSearch).job;
    if ([...r.searches.values()].some((s) => this.active(s.job)))
      throw new ApiError('training_running', '학습이 진행 중이어서 지금은 변경할 수 없습니다.');
    const names = NAMES[taskOfKind(kind)] as [string, string];
    const sizes = SIZES[taskOfKind(kind)] as number[];
    const auto: AdvancedOptions[] = sizes.flatMap((s) =>
      names.map((m) => ({ model: m, inputSize: s })),
    );
    const plan = (
      input.automatic && kind === 'goodbad'
        ? [
            { model: 'frozen_resnet18' },
            { model: 'frozen_resnet18', augmentation: 'strong' as const },
            { model: 'frozen_resnet18', inputSize: 320 },
            { model: 'frozen_resnet18', augmentation: 'none' as const },
          ]
        : (input.candidates ?? auto)
    ).slice(0, input.maxRuns);
    const id = `search_${projectId}_${r.searches.size + 1}`;
    const job: SearchJob = {
      automatic: input.automatic,
      id,
      state: 'queued',
      runs: 0,
      maxRuns: input.maxRuns,
      selectedModelId: null,
      error: null,
      usedForSelection: true,
      candidates: plan.map((options) => ({ options, jobId: null, state: 'queued' })),
    };
    r.searches.set(id, {
      job,
      step: 0,
      stopping: false,
      createdAt: Date.now(),
      starts: [],
      ends: [],
    });
    this.keys.set(`${projectId}:${key}`, id);
    if (input.automatic) this.tick();
    this.ensureTimer();
    return structuredClone(job);
  }

  private active(job: SearchJob) {
    return job.state === 'queued' || job.state === 'running' || job.state === 'stopping';
  }

  private ensureTimer() {
    if (this.timer) return;
    this.timer = setInterval(() => this.tick(), 500 / this.speedUp);
  }

  private tick() {
    let any = false;
    for (const [pid, r] of this.recs) {
      for (const s of r.searches.values()) {
        if (!this.active(s.job)) continue;
        any = true;
        const job = s.job;
        const cand = job.candidates.find((c) => c.state === 'queued' || c.state === 'training');
        if (job.state === 'stopping') {
          if (
            job.automatic &&
            cand?.jobId &&
            this.automaticProgress(pid, cand.jobId, true).status === 'stopping'
          )
            continue;
          if (job.automatic) this.automaticFinished(pid, 'stopped');
          for (const c of job.candidates)
            if (c.state === 'queued' || c.state === 'training') c.state = 'cancelled';
          job.state = 'stopped';
          continue;
        }
        if (!cand) continue;
        if (cand.state === 'queued') {
          cand.state = 'training';
          cand.jobId = fakeJobId(
            `${pid}:s${job.runs + 1}:${job.id.slice(-1)}`,
            `job_${pid}_s${job.runs + 1}_${job.id.slice(-1)}`,
          );
          job.runs += 1;
          job.state = 'running';
          s.step = 0;
          s.starts[job.candidates.indexOf(cand)] = Date.now();
        }
        s.step += 1;
        const epochs = (cand.options.epochs ?? 5) || 5;
        cand.progress = {
          state: 'running',
          stage: s.step < 2 ? 'preparing' : 'training',
          epoch: Math.min(epochs, Math.max(0, s.step - 1)),
          epochs,
          step: null,
          steps: null,
          device: 'CPU',
        };
        const child = job.automatic
          ? this.automaticProgress(pid, cand.jobId as string, false)
          : null;
        s.child = child;
        if (child?.status === 'failed') {
          cand.state = 'failed';
          // 서버처럼 원문(error)과 정해진 까닭(failure)을 함께 둔다
          if (child.error) cand.error = child.error;
          cand.failure = child.failureCause ?? null;
          job.state = 'failed';
          job.error = child.error ?? null;
          job.failure = child.failureCause ?? null;
          this.automaticFinished(pid, 'failed');
          continue;
        }
        if (child ? child.status === 'done' : s.step >= epochs + 2) {
          cand.state = 'done';
          s.ends[job.candidates.indexOf(cand)] = Date.now();
          // The automatic demo uses a tied validation panel; the first recipe wins the tie.
          const reference = job.automatic ? job.candidates[0]?.validation : null;
          cand.validation = reference
            ? { ...reference, modelId: cand.jobId as string }
            : this.metrics(cand.jobId as string);
          this.add(
            pid,
            cand.options.model ?? (NAMES.classification as [string, string])[0],
            'fast',
            child && cand.options.model === 'frozen_resnet18'
              ? ({ ...cand.options, trainingSeconds: 12.4 } as AdvancedOptions)
              : cand.options,
            cand.options.model !== 'frozen_resnet18',
            'digest-a',
            Date.now() / 1000,
            cand.jobId as string,
            job.id,
          );
          if (job.candidates.every((c) => c.state === 'done')) {
            const best = [...job.candidates].sort(
              (a, b) =>
                (a.validation?.missed ?? 0) - (b.validation?.missed ?? 0) ||
                (a.validation?.review ?? 0) - (b.validation?.review ?? 0),
            )[0] as SearchCandidate;
            job.selectedModelId = best.jobId;
            job.state = 'done';
            if (job.automatic) this.automaticFinished(pid, 'done');
          }
        }
      }
    }
    if (!any && this.timer) {
      clearInterval(this.timer);
      this.timer = undefined;
    }
  }

  getSearch(projectId: string, searchId: string): SearchJob {
    const s = this.rec(projectId).searches.get(searchId);
    if (!s) throw new ApiError('not_found', '탐색 작업을 찾을 수 없습니다.');
    const job = structuredClone(s.job);
    const estimate = this.estimate(s, job);
    return { ...job, elapsedSeconds: estimate.elapsedSeconds ?? null, timeEstimate: estimate };
  }

  /** 서버(progress_estimate.search)와 같은 규칙: 지금 후보의 남은 시간 + 기다리는 후보 수 × 끝난 후보의 중앙값. */
  private estimate(s: FakeSearch, job: SearchJob): SearchTimeEstimate {
    const now = Date.now();
    if (!this.active(s.job) && s.finishedAt === undefined) s.finishedAt = now;
    const elapsedSeconds = Math.round(
      ((s.finishedAt ?? now) - s.createdAt) * SEARCH_SECONDS_PER_MS,
    );
    const rows = job.candidates;
    const finishedCandidates = rows.filter((c) =>
      ['done', 'failed', 'cancelled'].includes(c.state),
    ).length;
    const base = { elapsedSeconds, finishedCandidates, totalCandidates: rows.length };
    if (!this.active(s.job)) return { ...base, remainingSeconds: null, basis: 'done' };
    if (job.state === 'stopping') return { ...base, remainingSeconds: null, basis: 'stopping' };
    const walls = rows
      .map((_, i) =>
        s.ends[i] && s.starts[i] ? (s.ends[i] - s.starts[i]) * SEARCH_SECONDS_PER_MS : null,
      )
      .filter((w): w is number => w !== null)
      .sort((a, b) => a - b);
    const waiting = rows.filter((c) => c.state === 'queued').length;
    const i = rows.findIndex((c) => c.state === 'training');
    let left = 0;
    let projected: number | null = null;
    if (i >= 0) {
      const c = rows[i] as SearchCandidate;
      // 작업을 다시 읽지 않는다: 읽기가 보는 쪽에 알리고, 보는 쪽이 다시 이 탐색을 읽어 끝없이 돈다.
      const childJob = job.automatic ? (s.child ?? null) : null;
      const sinceStart = Math.round(
        childJob?.elapsedSeconds ?? (now - (s.starts[i] ?? now)) * SEARCH_SECONDS_PER_MS,
      );
      const own: SearchTimeEstimate | null = childJob
        ? childJob.timeLeft
          ? { remainingSeconds: childJob.timeLeft.seconds, basis: childJob.timeLeft.basis }
          : null
        : (() => {
            const p = c.progress;
            const f = p?.epochs ? (p.epoch ?? 0) / p.epochs : 0;
            return f >= 0.2 && sinceStart > 0
              ? { remainingSeconds: (sinceStart * (1 - f)) / f, basis: 'pace' as const }
              : { remainingSeconds: null, basis: 'estimating' as const };
          })();
      if (c.progress) c.progress = { ...c.progress, elapsedSeconds: sinceStart, timeEstimate: own };
      if (own?.remainingSeconds == null) {
        if (own?.basis === 'finishing' && !waiting)
          return { ...base, remainingSeconds: null, basis: 'finishing' };
        if (own?.basis !== 'finishing')
          return { ...base, remainingSeconds: null, basis: 'estimating' };
      } else {
        left = own.remainingSeconds;
        projected = sinceStart + left;
      }
    }
    const per = walls.length ? (walls[Math.floor(walls.length / 2)] as number) : projected;
    if (waiting && !per) return { ...base, remainingSeconds: null, basis: 'estimating' };
    return { ...base, remainingSeconds: Math.round(left + waiting * (per ?? 0)), basis: 'pace' };
  }

  latestSearch(projectId: string): string | null {
    const ids = [...this.rec(projectId).searches.keys()];
    return ids.at(-1) ?? null;
  }

  cancelSearch(projectId: string, searchId: string): SearchJob {
    const s = this.rec(projectId).searches.get(searchId);
    if (!s) throw new ApiError('not_found', '탐색 작업을 찾을 수 없습니다.');
    if (!this.active(s.job)) throw new ApiError('job_finished', '종료된 탐색입니다.');
    s.job.state = 'stopping';
    return structuredClone(s.job);
  }

  private metrics(id: string): CandidateValidation {
    const h = hash(metricSeeds.get(id) ?? id);
    const binary = this.binary.get(id);
    return {
      modelId: id,
      // 개수는 음수일 수 없다: 부호 없는 시프트(>>>)를 쓴다.
      missed: binary?.misses ?? h % 3,
      falseRejects: binary?.overcalls ?? (h >>> 3) % 4,
      review: binary?.reviewList.length ?? (h >>> 5) % 12,
      wrong: null,
      msPerPhoto: 2 + (h % 20),
      sizeBytes: 17_000_000 + (h % 30_000_000),
    };
  }

  /* ---------- 비교 ---------- */
  compare(projectId: string, ids: string[]): ModelComparison {
    const r = this.rec(projectId);
    const rows = ids.map((id) => r.items.find((i) => i.id === id));
    if (rows.some((x) => !x)) throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    const digests = new Set(rows.map((x) => x?.splitDigest));
    if (digests.size > 1)
      throw new ApiError(
        'different_split',
        '동일한 분할·이름표 기록으로 학습한 모델만 비교할 수 있습니다.',
      );
    const total = this.binaryFor?.(projectId)?.total ?? 66;
    const labels = this.scene.has('labels');
    const samePhotos = labels || this.scene.has('same-photos');
    return {
      comparability: samePhotos ? 'same_photos' : 'same_manifest',
      differentLabelPhotos: labels ? 3 : 0,
      rankingAllowed: !labels,
      split: 'test',
      splitDigest: [...digests][0] as string,
      usedForSelection: false,
      usedForPassPolicy: false,
      total,
      photoIdsHash: hash(
        [...ids]
          .map((id) => metricSeeds.get(id) ?? id)
          .sort()
          .join('|'),
      )
        .toString(16)
        .padStart(8, '0')
        .repeat(8),
      models: ids.map((id) => ({
        ...this.metrics(id),
        msPerPhoto: 3 + (hash(metricSeeds.get(id) ?? id) % 9),
        total,
      })),
    };
  }
}
