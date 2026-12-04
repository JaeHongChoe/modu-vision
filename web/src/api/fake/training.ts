import type {
  AdvancedOptions,
  CandidateEstimate,
  CandidateValidation,
  CatalogueModel,
  DefaultValue,
  ModelComparison,
  ModelDescription,
  ModelList,
  ModelListItem,
  SearchCandidate,
  SearchInput,
  SearchJob,
  TrainingCatalogue,
  TrainingPreflight,
} from '../training';
import { friendlyMessage } from '../errors';
import { ApiError, type TaskKind } from '../types';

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
  oriented_yolox_tiny: '회전 박스 탐지 (실험용)',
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
    patience: 5,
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
    typicalUse: '길쭉한 부품의 축 정렬 (실험용)',
    warmStart: false,
    pretrainedAvailable: false,
    pretrainedChoices: [false],
    weightLicence: { status: 'unused', name: null, source: null },
  };
}

function rfdetrEntry(base: CatalogueModel): CatalogueModel {
  return {
    ...base,
    model: 'rfdetr_nano_obb',
    displayName: DISPLAY.rfdetr_nano_obb ?? null,
    typicalUse: '실제 사진의 회전 박스 후보 검토',
    engineAvailable: false,
    trainable: false,
    ranges: { inputSize: [384], epochs: [1, 200], batchSize: [2, 32], splitRatios: [0, 1] },
    defaults: {
      inputSize: 384,
      epochs: 8,
      batchSize: 4,
      splitRatios: [0.7, 0.15, 0.15],
      pretrained: true,
      warmStart: null,
    },
    pretrainedAvailable: false,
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

function patchEntry(model: string, base: CatalogueModel): CatalogueModel {
  return {
    ...base,
    model,
    synthesis: SYNTHESIS_SCHEMA,
    displayName: DISPLAY[model] ?? null,
    typicalUse:
      '실험용. 결함 위치를 칠한 사진이 충분할 때 원본 해상도에서 결함 위치 후보를 표시합니다. 실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다.',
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

export function fakeCatalogue(kind: TaskKind): TrainingCatalogue {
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
        patience: [1, 50],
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
    typicalUse: {
      classification: '사진 전체의 종류 분류',
      detection: '결함 상자 위치',
      segmentation: '결함 경계 마스크',
      anomaly: '양품 타일과의 차이',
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
  const patch = anomaly ? [] : PATCH_MODELS.map((m) => patchEntry(m, base));
  // 검출은 회전 박스 모델 두 가지가 더 있다. 서버가 말하는 용도 그대로이고, RF-DETR은 이 가짜 서버에 환경이 없다.
  const rotated = task === 'detection' ? [orientedEntry(entry(b, 1)), rfdetrEntry(base)] : [];
  return { task, default: a, models: [entry(a, 0), entry(b, 1), ...rotated, ...patch] };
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
  searches: Map<string, FakeSearch>;
  seq: number;
}

interface FakeSearch {
  job: SearchJob;
  step: number;
  stopping: boolean;
}

export class FakeTraining {
  private readonly recs = new Map<string, Rec>();
  private readonly keys = new Map<string, string>();
  private timer?: ReturnType<typeof setInterval>;

  /** 시험 장면 (fake ?record=): legacy 기록 없는 이전 모델 · labels 정답이 다른 비교 · same-photos 같은 시험 사진 */
  legacy = false;
  scene = new Set<string>();
  private readonly seeded = new Set<string>();

  constructor(private readonly speedUp: number) {}

  private rec(id: string): Rec {
    let r = this.recs.get(id);
    if (!r) {
      r = { items: [], active: null, searches: new Map(), seq: 0 };
      this.recs.set(id, r);
    }
    return r;
  }

  /** 이미 학습한 모델이 있는 프로젝트 (시작 화면의 예시) */
  seed(projectId: string, kind: TaskKind) {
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
    r.active = null;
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
    const id = fixedId ?? `job_${projectId}_${r.seq}`;
    r.items.unshift({
      id,
      model,
      speed,
      createdAt,
      splitDigest: digest,
      warmStart: warm,
      options,
      counts: { train: 33, val: 7, test: searchId ? 7 : 7 },
      name: null,
      note: null,
      searchId,
    });
    r.items.sort((x, y) => y.createdAt - x.createdAt);
    return id;
  }

  latest(projectId: string): string | null {
    return this.rec(projectId).items[0]?.id ?? null;
  }

  list(projectId: string): ModelList {
    const r = this.rec(projectId);
    return {
      items: r.items.map((i) => {
        const v = this.metrics(i.id);
        return {
          id: i.id,
          model: i.model,
          speed: i.speed,
          createdAt: i.createdAt,
          splitDigest: i.splitDigest,
          warmStart: i.warmStart,
          name: i.name,
          note: i.note,
          trainingOptions: i.options && Object.keys(i.options).length > 0 ? { ...i.options } : null,
          splitCounts: i.counts,
          searchId: i.searchId,
          // 후보 시험이 만든 모델은 검증 사진으로만 평가한 기록이다.
          validationOnly: i.searchId !== null,
          // 학습할 때 고정한 자료의 기록. 시작 화면 예시 모델은 legacy 장면에서 기록 없는 이전 모델이다.
          ...(this.legacy && this.seeded.has(i.id)
            ? { legacyModel: true, manifestDigest: null }
            : { legacyModel: false, manifestDigest: `manifest-${i.splitDigest}-${i.id}` }),
          metrics: {
            val: {
              total: i.counts.val,
              missed: v.missed,
              falseRejects: v.falseRejects,
              review: v.review,
              wrong: null,
            },
            test: i.searchId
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
    description: { name?: string | null; note?: string | null },
  ): ModelDescription {
    const m = this.rec(projectId).items.find((i) => i.id === modelId);
    if (!m) throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    const clean = (v: string | null | undefined) => (v ?? '').trim() || null;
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
    const estimatedBytes = 2 * GIB + batch * size * size * 7000;
    const availableBytes = 24 * GIB;
    const limitBytes = Math.floor((availableBytes * 4) / 5);
    const fits = !(batch >= 24 && size >= 320) && estimatedBytes <= limitBytes;
    return {
      device: 'cuda:0',
      status: fits ? 'fits' : 'insufficient',
      memory: {
        estimatedBytes: fits ? estimatedBytes : Math.max(estimatedBytes, limitBytes + GIB),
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

  setActive(projectId: string, modelId: string): string {
    const r = this.rec(projectId);
    if (!r.items.some((i) => i.id === modelId))
      throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    r.active = modelId;
    return modelId;
  }

  has(projectId: string, modelId: string): boolean {
    return this.rec(projectId).items.some((i) => i.id === modelId);
  }

  remove(projectId: string, modelId: string): void {
    const r = this.rec(projectId);
    r.items = r.items.filter((i) => i.id !== modelId);
  }

  /** 사용할 모델(지정한 모델, 없으면 가장 최근 학습)이 실험용 패치 모델인가 */
  isPatch(projectId: string): boolean {
    const r = this.rec(projectId);
    const id = r.active ?? r.items.find((i) => i.searchId === null)?.id ?? null;
    return Boolean(r.items.find((i) => i.id === id)?.model?.startsWith('patch_'));
  }

  /** 모델을 학습할 때 보낸 고급 설정 (없으면 null) */
  optionsOf(projectId: string, modelId: string): AdvancedOptions | null {
    return this.rec(projectId).items.find((i) => i.id === modelId)?.options ?? null;
  }

  /** 사용할 모델이 회전 박스 모델인가 */
  isOriented(projectId: string): boolean {
    const r = this.rec(projectId);
    const id = r.active ?? r.items.find((i) => i.searchId === null)?.id ?? null;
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
    if ((adv.batchSize ?? 0) >= 24 && (adv.inputSize ?? 224) >= 320)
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
    const plan = (input.candidates ?? auto).slice(0, input.maxRuns);
    const id = `search_${projectId}_${r.searches.size + 1}`;
    const job: SearchJob = {
      id,
      state: 'queued',
      runs: 0,
      maxRuns: input.maxRuns,
      selectedModelId: null,
      error: null,
      usedForSelection: true,
      candidates: plan.map((options) => ({ options, jobId: null, state: 'queued' })),
    };
    r.searches.set(id, { job, step: 0, stopping: false });
    this.keys.set(`${projectId}:${key}`, id);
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
          for (const c of job.candidates)
            if (c.state === 'queued' || c.state === 'training') c.state = 'cancelled';
          job.state = 'stopped';
          continue;
        }
        if (!cand) continue;
        if (cand.state === 'queued') {
          cand.state = 'training';
          cand.jobId = `job_${pid}_s${job.runs + 1}_${job.id.slice(-1)}`;
          job.runs += 1;
          job.state = 'running';
          s.step = 0;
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
        if (s.step >= epochs + 2) {
          cand.state = 'done';
          const v = this.metrics(cand.jobId as string);
          cand.validation = v;
          this.add(
            pid,
            cand.options.model ?? (NAMES.classification as [string, string])[0],
            'fast',
            cand.options,
            true,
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
    return structuredClone(s.job);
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
    const h = hash(id);
    return {
      modelId: id,
      // 개수는 음수일 수 없다: 부호 없는 시프트(>>>)를 쓴다.
      missed: h % 3,
      falseRejects: (h >>> 3) % 4,
      review: (h >>> 5) % 12,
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
      total: 66,
      photoIdsHash: hash([...ids].sort().join('|'))
        .toString(16)
        .padStart(8, '0')
        .repeat(8),
      models: ids.map((id) => ({
        ...this.metrics(id),
        msPerPhoto: 3 + (hash(id) % 9),
        total: 66,
      })),
    };
  }
}
