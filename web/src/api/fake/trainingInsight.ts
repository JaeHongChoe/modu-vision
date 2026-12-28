import { ApiError, type TaskKind } from '../types';
import type { SearchJob } from '../training';
import type {
  CurvePoint,
  CurveSeries,
  ModelTiming,
  ModelTimingStatus,
  TrainingCurves,
  TrainingInsightApi,
} from '../trainingInsight';

/** 가짜 어댑터가 지닌 학습 작업의 현재 모습 */
export interface FakeRunView {
  state: NonNullable<CurveSeries['state']>;
  /** 끝난 회차 수 */
  done: number;
  total: number;
  /** 회차 없이 한 번에 맞추는 학습(동결 특징 분류·정상 기준 학습) */
  singleFit: boolean;
}

export interface FakeInsightDeps {
  speedUp: number;
  task: (projectId: string) => TaskKind;
  job: (projectId: string, jobId: string) => FakeRunView | null;
  search: (projectId: string, searchId: string) => SearchJob | null;
  /** 이 모델이 프로젝트에 있는지, 한 번에 맞춘 모델인지, 몇 회차를 학습했는지 */
  model: (projectId: string, modelId: string) => { singleFit: boolean; epochs: number } | null;
  /** 시작 화면 예시처럼 처음부터 있던 모델: 잰 기록을 미리 지닌다 */
  seeded: (projectId: string, modelId: string) => boolean;
}

const hash = (s: string): number => {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
};
/** 0~1의 결정적 잡음 */
const noise = (seed: number, i: number) =>
  ((Math.imul(seed ^ (i + 1), 2654435761) >>> 0) % 1000) / 1000;
const round = (v: number, digits = 4) => Number(v.toFixed(digits));

/** 검증 사진: 불량 4장, 정상 3장 (가짜 프로젝트의 검증 분할 7장) */
const VAL_DEFECTS = 4;
const VAL_GOODS = 3;

function point(task: TaskKind, seed: number, epoch: number, total: number): CurvePoint {
  const t = epoch / Math.max(1, total);
  const wobble = (noise(seed, epoch) - 0.5) * 0.06;
  const trainLoss = round(0.85 * Math.exp(-4.2 * t) + 0.06 + wobble * 0.5);
  const score = (ceiling: number, speed: number) =>
    round(Math.min(1, Math.max(0, ceiling * (1 - Math.exp(-speed * t)) + wobble)));
  if (task === 'goodbad') {
    const missed = Math.max(
      0,
      Math.round(VAL_DEFECTS * Math.exp(-5 * t) - 0.2 + noise(seed, epoch + 50) * 0.6),
    );
    const rejected = Math.max(
      0,
      Math.round(VAL_GOODS * Math.exp(-3.5 * t) - 0.3 + noise(seed, epoch + 90) * 0.7),
    );
    const correct = VAL_DEFECTS + VAL_GOODS - missed - rejected;
    const recall = (VAL_DEFECTS - missed) / VAL_DEFECTS;
    const precision =
      VAL_DEFECTS - missed + rejected
        ? (VAL_DEFECTS - missed) / (VAL_DEFECTS - missed + rejected)
        : 0;
    return {
      epoch,
      trainLoss,
      accuracy: round(correct / (VAL_DEFECTS + VAL_GOODS)),
      recall: round(recall),
      precision: round(precision),
      f1: round(precision + recall ? (2 * precision * recall) / (precision + recall) : 0),
      missed,
      rejected,
      defects: VAL_DEFECTS,
      goods: VAL_GOODS,
    };
  }
  if (task === 'kinds') return { epoch, trainLoss, accuracy: score(0.95, 5), f1: score(0.93, 4.5) };
  if (task === 'location')
    return { epoch, trainLoss, map50: score(0.88, 4), map: score(0.61, 3.5) };
  if (task === 'segmentation')
    return {
      epoch,
      trainLoss,
      valLoss: round(trainLoss * 1.15 + 0.02 + Math.max(0, t - 0.7) * 0.08),
      dice: score(0.86, 4),
      miou: score(0.76, 3.6),
    };
  return { epoch, trainLoss };
}

/** 검증으로 고른 회차: 놓친 불량이 가장 적고, 그다음 과검출이 적고, 그다음 점수가 높은 회차 */
function kept(points: CurvePoint[]): number | null {
  if (!points.length) return null;
  const key = (p: CurvePoint) => [
    p.missed ?? 0,
    p.rejected ?? 0,
    -(p.accuracy ?? p.map50 ?? p.dice ?? 0),
    p.trainLoss ?? 0,
  ];
  const best = [...points].sort((a, b) => {
    const ka = key(a);
    const kb = key(b);
    for (let i = 0; i < ka.length; i++)
      if ((ka[i] as number) !== (kb[i] as number)) return (ka[i] as number) - (kb[i] as number);
    return a.epoch - b.epoch;
  })[0] as CurvePoint;
  return best.epoch;
}

function series(
  task: TaskKind,
  jobId: string,
  view: FakeRunView,
  extra: Partial<CurveSeries> = {},
): CurveSeries {
  const method: CurveSeries['method'] =
    task === 'anomaly' || view.singleFit
      ? 'single_fit'
      : task === 'reading' || task === 'enhancement'
        ? 'not_recorded'
        : 'epochs';
  const seed = hash(jobId);
  const points =
    method === 'epochs'
      ? Array.from({ length: Math.min(view.done, view.total) }, (_, i) =>
          point(task, seed, i + 1, view.total),
        )
      : [];
  return {
    jobId,
    candidate: null,
    selected: false,
    state: view.state,
    method,
    totalEpochs: method === 'epochs' ? view.total : null,
    keptEpoch: method === 'epochs' && view.state === 'done' ? kept(points) : null,
    points,
    updatedAt: new Date().toISOString(),
    ...extra,
  };
}

const TIMING_MS: Record<TaskKind, number> = {
  goodbad: 38,
  kinds: 52,
  location: 141,
  anomaly: 61,
  segmentation: 96,
  reading: 0,
  enhancement: 0,
};

/** 가짜 어댑터의 측정 기록. 실제 장치가 아니므로 장치 이름에 연습용임을 밝힌다. */
function timing(
  task: TaskKind,
  modelId: string,
  source: ModelTiming['source'],
  medianMs: number,
  photos: number,
  at = new Date(),
): ModelTiming {
  const spread = 1 + (hash(modelId) % 7) / 100;
  return {
    modelId,
    measuredAt: at.toISOString(),
    source,
    photos,
    warmup: source === 'measurement' ? 2 : 1,
    medianMs: round(medianMs, 1),
    p95Ms: round(medianMs * 1.18 * spread, 1),
    minMs: round(medianMs * 0.91, 1),
    maxMs: round(medianMs * 1.31 * spread, 1),
    meanMs: round(medianMs * 1.03, 1),
    device: { kind: 'cpu', name: '연습용 가상 장치', provider: 'CPUExecutionProvider', threads: 8 },
    photoSize: { width: 1280, height: 960 },
    photoSizesVary: false,
    smallestPhoto: { width: 1280, height: 960 },
    largestPhoto: { width: 1280, height: 960 },
    inputSize: task === 'location' ? [640, 640] : [224, 224],
    scope: 'server_verdict',
    runtime: 'onnxruntime 1.20',
    serverLoad: 0.4,
    measuredBy: null,
  };
}

/** 모델마다 조금씩 다른 중앙값 */
const base = (task: TaskKind, modelId: string) => TIMING_MS[task] * (1 + (hash(modelId) % 9) / 100);

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export interface FakeTrainingInsight extends TrainingInsightApi {
  /** 모델 목록에 붙일 기록 (없으면 null) */
  timingOf(projectId: string, modelId: string): ModelTiming | null;
  /** 비교 판정에서 잰 시간: 서버처럼 기록이 없을 때만 모델에 남긴다 */
  recordComparison(projectId: string, modelId: string, photos: number): ModelTiming | null;
}

export function createFakeTrainingInsight(deps: FakeInsightDeps): FakeTrainingInsight {
  const records = new Map<string, ModelTiming>();
  /** 학습이 끝난 뒤 자동 측정이 끝나는 시각 (performance.now) */
  const measuring = new Map<string, number>();
  const key = (p: string, m: string) => `${p}\u0000${m}`;
  const measurable = (task: TaskKind) => TIMING_MS[task] > 0;

  const settle = (projectId: string, modelId: string) => {
    const k = key(projectId, modelId);
    const until = measuring.get(k);
    if (until !== undefined && performance.now() >= until) {
      measuring.delete(k);
      if (!records.has(k)) {
        const task = deps.task(projectId);
        records.set(k, timing(task, modelId, 'measurement', base(task, modelId), 30));
      }
    }
  };

  const status = (projectId: string, modelId: string): ModelTimingStatus => {
    const model = deps.model(projectId, modelId);
    if (!model) throw new ApiError('not_found', '모델을 찾을 수 없습니다.');
    const task = deps.task(projectId);
    const k = key(projectId, modelId);
    if (measurable(task) && !records.has(k) && !measuring.has(k)) {
      if (deps.seeded(projectId, modelId))
        records.set(
          k,
          timing(
            task,
            modelId,
            'measurement',
            base(task, modelId),
            30,
            new Date(Date.now() - 3_600_000),
          ),
        );
      // 학습이 끝나면 서버가 곧바로 잰다: 가짜는 잠시 측정 중으로 보인다
      else measuring.set(k, performance.now() + 2500 / deps.speedUp);
    }
    settle(projectId, modelId);
    return {
      modelId,
      timing: records.get(k) ?? null,
      measuring: measuring.has(k),
      measurable: measurable(task),
      reason: measurable(task) ? null : 'not_supported',
    };
  };

  return {
    async getTrainingCurves(projectId, runId): Promise<TrainingCurves> {
      const task = deps.task(projectId);
      const job = deps.job(projectId, runId);
      if (job) return { runId, kind: 'training', series: [series(task, runId, job)] };
      const search = deps.search(projectId, runId);
      if (!search) {
        // 모델 번호로 물으면 그 모델을 만든 학습의 기록이다
        const model = deps.model(projectId, runId);
        if (!model) throw new ApiError('not_found', '학습 기록을 찾을 수 없습니다.');
        const view: FakeRunView = {
          state: 'done',
          done: model.epochs,
          total: model.epochs,
          singleFit: model.singleFit,
        };
        return { runId, kind: 'training', series: [series(task, runId, view)] };
      }
      const out: CurveSeries[] = [];
      search.candidates.forEach((c, i) => {
        if (!c.jobId) return;
        const child = deps.job(projectId, c.jobId);
        const singleFit = c.options.model === 'frozen_resnet18';
        const total = c.progress?.epochs ?? c.options.epochs ?? 5;
        const state: FakeRunView['state'] =
          c.state === 'done'
            ? 'done'
            : c.state === 'failed'
              ? 'failed'
              : c.state === 'cancelled'
                ? 'stopped'
                : c.state === 'queued'
                  ? 'queued'
                  : 'running';
        const view: FakeRunView = child
          ? { ...child, singleFit: child.singleFit || singleFit }
          : { state, done: state === 'done' ? total : (c.progress?.epoch ?? 0), total, singleFit };
        out.push(
          series(task, c.jobId, view, {
            candidate: i + 1,
            selected: search.selectedModelId === c.jobId,
          }),
        );
      });
      return { runId, kind: 'search', series: out };
    },
    async getModelTiming(projectId, modelId) {
      return status(projectId, modelId);
    },
    async measureModelTiming(projectId, modelId) {
      const before = status(projectId, modelId);
      if (!before.measurable)
        throw new ApiError(
          'timing_not_supported',
          '이 모델은 이 화면에서 처리 시간을 잴 수 없습니다.',
        );
      if (before.measuring)
        throw new ApiError('timing_busy', '이 모델의 처리 시간을 이미 재고 있습니다.');
      await sleep(900 / deps.speedUp);
      const task = deps.task(projectId);
      const k = key(projectId, modelId);
      const drift = 1 + ((hash(modelId + Date.now()) % 5) - 2) / 100;
      records.set(k, timing(task, modelId, 'measurement', base(task, modelId) * drift, 30));
      return status(projectId, modelId);
    },
    async getMeasuredTimes(projectId) {
      // 분류 기본형만 잰 기록이 있다. 나머지 모델은 기록이 없을 때의 카탈로그 값을 보인다.
      const task = deps.task(projectId);
      if (task !== 'goodbad' && task !== 'kinds') return {};
      return {
        efficientnet_b3: timing(task, 'measured-before', 'measurement', TIMING_MS[task], 30),
      };
    },
    timingOf(projectId, modelId) {
      // 목록을 읽어도 서버처럼 잰 적 없는 모델의 측정이 시작된다
      return deps.model(projectId, modelId) ? status(projectId, modelId).timing : null;
    },
    recordComparison(projectId, modelId, photos) {
      const task = deps.task(projectId);
      if (!measurable(task)) return null;
      const made = timing(task, modelId, 'comparison', base(task, modelId) * 1.02, photos);
      const k = key(projectId, modelId);
      if (!records.has(k)) records.set(k, made);
      return made;
    },
  };
}
