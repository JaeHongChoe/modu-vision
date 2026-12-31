import { own } from './own';
/**
 * 고급 학습 설정의 순수 계산. 화면은 서버의 카탈로그(`GET /training/catalogue`)가 준 범위로 입력 칸을 그리고,
 * 값을 서버와 같은 범위로 검사한 뒤 보낸다. 서버가 다시 검사하므로 여기서는 알아듣기 쉬운 문장을 먼저 줄 뿐이다.
 */
import type { Dataset, TrainingFromNothing, TrainingPlan } from '../api/types';
import type {
  AdvancedOptions,
  CandidateValidation,
  CatalogueModel,
  DefaultValue,
  MetricSummary,
  ModelListItem,
  OptionRange,
  SearchJob,
} from '../api/training';
import { isPatchModel, isExperimentalModel } from '../api/training';
import { missCounts as MC, training as M } from '../messages';
import { classReview } from '../messages.routing';
import { modelName, optionValueLabel } from './modelNames';
import { ownReviews, reviewText } from './reviewCount';
import { byUnsure } from './comparisonOrder';

/**
 * 사전 학습 없이 시작하면서 직접 넣은 회차가 서버가 요구하는 최소 단계보다 짧은가. 한 단계는 배치 하나이고, 한 회차는
 * 이름표마다 같은 수의 사진이라 나누고 남는 사진은 들어가지 않는다 (서버 scratch_recipe.steps_per_round와 같은 셈).
 * 회차를 비우면 서버가 충분한 길이를 정한다.
 */
export function shortScratch(
  options: AdvancedOptions,
  scratch: NonNullable<CatalogueModel['fromNothing']>,
  dataset?: Dataset,
  checked?: Pick<TrainingFromNothing, 'rounds' | 'steps' | 'minimumSteps'> | null,
): { epochs: number; needed: number } | null {
  const { epochs, splitRatios } = options;
  if (epochs == null) return null;
  // 설정을 바꾸면 점검 결과가 지워진다. 점검한 뒤에는 부품과 중복 사진을 묶어 센 서버 값을 쓴다.
  if (checked && checked.rounds === epochs && checked.steps > 0) {
    const needed = Math.ceil(checked.minimumSteps / (checked.steps / epochs));
    return epochs < needed ? { epochs, needed } : null;
  }
  let photos = scratch.photos;
  if (splitRatios && dataset?.kind === 'classification') {
    // 점검 전에는 이름표별 사진 수만 안다. apply_split처럼 첫 장은 학습에 넣고,
    // 이어서 목표에 가장 모자란 곳부터 채운다. 같으면 학습, 검증, 시험 순이다.
    const [train, val, test] = splitRatios;
    const total = train + val + test;
    photos = 0;
    for (const label of dataset.labels) {
      const size = label.count ?? label.photoIds.length;
      if (!size) continue;
      let training = 1;
      let validation = 0;
      for (let n = 2; n <= size; n++) {
        const a = (n * train) / total - training;
        const b = val ? (n * val) / total - validation : -Infinity;
        const c = test ? (n * test) / total - (n - 1 - training - validation) : -Infinity;
        if (a >= b && a >= c) training++;
        else if (b >= c) validation++;
      }
      photos += training;
    }
  }
  if (photos < 1) return null;
  const labels = Math.max(scratch.labels, 1);
  const drawn = Math.max(Math.floor(photos / labels), 1) * labels;
  const perRound = Math.ceil(drawn / Math.min(photos, options.batchSize ?? scratch.batchSize));
  const needed = Math.ceil(scratch.minimumSteps / perRound);
  return epochs < needed ? { epochs, needed } : null;
}

type SearchModel = Pick<CatalogueModel, 'model' | 'trainable' | 'ranges' | 'defaults'>;
export interface SearchChoice {
  model: string;
  inputSize: string;
}

export function searchSizes(model?: SearchModel): number[] {
  return (model?.ranges.inputSize ?? []).filter((n): n is number => typeof n === 'number' && n > 0);
}

export function defaultSize(model?: SearchModel): number | undefined {
  const size = model?.defaults?.inputSize;
  return typeof size === 'number' && size > 0 ? size : undefined;
}

export function sameSearchChoice(a: SearchChoice, b: SearchChoice, model?: SearchModel): boolean {
  return (
    a.model === b.model &&
    (Number(a.inputSize) || defaultSize(model)) === (Number(b.inputSize) || defaultSize(model))
  );
}

/** 기본 크기가 선택 목록에도 있을 수 있다. 쓸 수 있는 일반 모델의 서로 다른 조합을 먼저 제안한다. */
export function nextSearchChoice(
  catalogue: readonly SearchModel[],
  rows: readonly SearchChoice[],
): SearchChoice {
  const available = catalogue.filter((m) => m.trainable);
  const regular = available.filter((m) => !isExperimentalModel(m.model));
  const models = regular.length ? regular : available;
  for (const m of models) {
    for (const inputSize of ['', ...searchSizes(m).map(String)]) {
      const choice = { model: m.model, inputSize };
      if (!rows.some((row) => sameSearchChoice(row, choice, m))) return choice;
    }
  }
  return { model: (models[0] ?? catalogue[0])?.model ?? '', inputSize: '' };
}

/** ‘직접 지정’을 열 때의 두 후보. 첫 후보는 이 프로젝트의 기본 모델이다. */
export function firstSearchChoices(
  catalogue: readonly SearchModel[],
  preferred: string | undefined,
): SearchChoice[] {
  const start = catalogue.find((m) => m.model === preferred && m.trainable);
  const first = start ? { model: start.model, inputSize: '' } : nextSearchChoice(catalogue, []);
  return [first, nextSearchChoice(catalogue, [first])];
}

/** 예전 검출 학습처럼 검증 성적만 저장했을 때도 모델 비교와 보정 확인은 시험 사진을 쓴다. */
export function comparisonTestCount(item: Pick<ModelListItem, 'metrics' | 'splitCounts'>): number {
  const test = item.splitCounts?.test;
  return !item.metrics.test && test != null && test > 0 ? test : 0;
}

/** 지정 검토에서 별도 시험을 시작할 수 있는 대상은 검증 전용 후보이다. */
export function unreportedTestCount(
  item: Pick<ModelListItem, 'validationOnly' | 'metrics' | 'splitCounts'>,
): number {
  return item.validationOnly ? comparisonTestCount(item) : 0;
}

/** 비교는 고정 후 학습한 모델만 가능하며, 검증만 끝난 후보의 시험 사진을 자동으로 열지 않는다. */
export function fieldCandidateStatus(
  item: Pick<
    ModelListItem,
    | 'id'
    | 'createdAt'
    | 'legacyModel'
    | 'manifestDigest'
    | 'validationOnly'
    | 'metrics'
    | 'splitCounts'
  >,
  active: string | null,
  frozenAt: number | null | undefined,
) {
  if (
    !active ||
    item.id === active ||
    item.legacyModel ||
    item.manifestDigest === null ||
    frozenAt === null ||
    (frozenAt !== undefined && item.createdAt <= frozenAt)
  )
    return 'excluded';
  if (item.validationOnly && !(Number(item.metrics.test?.total) > 0))
    return unreportedTestCount(item) ? 'needsTest' : 'excluded';
  return 'ready';
}

/** 중지 중 대기 후보가 취소되더라도 학습을 마친 수에는 넣지 않는다. */
export function searchProgress(job: Pick<SearchJob, 'state' | 'candidates'>) {
  const completed = job.candidates.filter((c) => c.state === 'done').length;
  const show =
    job.state === 'queued' ||
    job.state === 'running' ||
    (job.state === 'done' && completed === job.candidates.length);
  return {
    completed,
    ratio: show && job.candidates.length ? completed / job.candidates.length : null,
  };
}

/** 검증에 쓴 사진은 그대로 구분하되, 비교 대상이 없으면 우열을 가렸다고 하지 않습니다. */
export function onlySelectedCandidate(job: Pick<SearchJob, 'selectedModelId' | 'candidates'>) {
  return Boolean(
    job.selectedModelId &&
    job.candidates.length > 1 &&
    job.candidates.some((c) => c.jobId === job.selectedModelId && c.state === 'done') &&
    !job.candidates.some(
      (c) => c.jobId !== job.selectedModelId && c.state === 'done' && !c.validation?.failed,
    ),
  );
}

/** 현재의 양품 이름표와 독립적으로 당시 실제로 기록한 지표를 따른다. */
export function searchScores(
  rows: readonly Pick<CandidateValidation, 'failed' | 'missed' | 'wrong' | 'total'>[],
) {
  const scored = rows.filter((v) => !v.failed && (v.missed != null || v.wrong != null));
  const total =
    scored.length && scored.every((v) => v.total === scored[0]?.total) ? scored[0]?.total : null;
  const kind = !scored.length
    ? 'none'
    : scored.every((v) => v.missed != null)
      ? 'inspection'
      : scored.every((v) => v.missed == null && v.wrong != null)
        ? 'sorting'
        : 'mixed';
  return { kind, total };
}

/** 자동 학습의 단일 기본 모델도 결과로 지정되지만 검증으로 고른 후보는 아니다. */
export const chosenByValidation = (
  job: Pick<SearchJob, 'usedForSelection' | 'selectedModelId'>,
  candidateId: string | null,
): boolean => Boolean(job.usedForSelection && candidateId && candidateId === job.selectedModelId);

/** 걸린 시간: 1분 미만은 초(소수 첫째 자리까지), 그 이상은 분과 초 */
export function secondsText(seconds: number): string {
  if (seconds < 60) return `${Math.max(0.1, Math.round(seconds * 10) / 10)}초`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return s ? `${m}분 ${s}초` : `${m}분`;
}

/** 모델 기록이 동결 특징 분류기(이어 학습 없음)인가 */
export const isFastClassifier = (model: string | null | undefined): boolean =>
  typeof model === 'string' && model.startsWith('frozen_');

/** 목록에서 고르는 설정 (나머지 숫자 범위는 [최소, 최대]) */
const CHOICE_KEYS = new Set([
  'inputSize',
  'inputMode',
  'tileSize',
  'patchSize',
  'augmentation',
  'featureBudget',
]);

export type RangeKind =
  { kind: 'choice'; values: (string | number)[] } | { kind: 'range'; min: number; max: number };

export function rangeKind(key: string, range: OptionRange): RangeKind {
  const numbers = range.every((v) => typeof v === 'number');
  if (!CHOICE_KEYS.has(key) && numbers && range.length === 2)
    return { kind: 'range', min: range[0] as number, max: range[1] as number };
  return { kind: 'choice', values: [...range] };
}

/** 별도 접힘에서 조정하는 항목도 허용값과 연속 범위를 구분한다. */
export function extraSetting(key: string, range: OptionRange): string {
  const spec = rangeKind(key, range);
  if (key === 'tileSize' && spec.kind === 'choice') {
    const choices = spec.values
      .filter((v) => v !== 0)
      .map((v) => v.toLocaleString('ko-KR'))
      .join(', ');
    return `${M.tiles.size} · ${spec.values.includes(0) ? M.tiles.sizeOptions(choices) : choices}`;
  }
  if (key === 'tileOverlap' && spec.kind === 'range')
    return `${M.tiles.overlap} · ${M.tiles.overlapHelp(spec.max, spec.min)}`;
  return `${settingLabel(key)} · ${
    spec.kind === 'range' ? M.rangeNote(spec.min, spec.max) : M.choiceNote(spec.values.join(', '))
  }`;
}

/** 화면이 값을 입력받아 서버 옵션으로 만드는 키 (서버 순서) */
export const FORM_KEYS = [
  'inputMode',
  'featureBudget',
  'inputSize',
  'patchSize',
  'stride',
  'unfreezeBlocks',
  'epochs',
  'patience',
  'batchSize',
  'learningRate',
  'augmentation',
  'seed',
] as const;

export type FormValues = Partial<Record<(typeof FORM_KEYS)[number], string>> & {
  /** 학습·검증·시험 비율(%) */
  split?: [string, string, string];
  /** 종류 이름 → 가중치 */
  weights?: Record<string, string>;
};

/** 학습 입력의 종류만 사용한다. 확인한 박스와 영역은 전체 쪽의 집계에 맞춘다. */
export function weightNames(ds: Dataset | undefined, synthetic?: string | null): string[] {
  if (!ds) return [];
  if (ds.kind === 'classification')
    return ds.labels.filter((l) => (l.count ?? l.photoIds.length) > 0).map((l) => l.name);
  if (ds.kind === 'segmentation') {
    const active = ds.classes.filter(
      (name) =>
        name !== 'background' &&
        (name === synthetic || (own(ds.readiness.photosPerClass, name) ?? 0) > 0),
    );
    return ['background', ...active];
  }
  const totals = ds.readiness?.reviewedBoxesPerClass;
  if (totals) return ds.classes.filter((name) => (own(totals, name) ?? 0) > 0);
  if (!ds.more) {
    const active = new Set(
      Object.values(ds.annotations).flatMap((a) => (a.reviewed ? a.boxes.map((b) => b.cls) : [])),
    );
    return ds.classes.filter((name) => active.has(name));
  }
  // 이전 서버에서 뒤쪽 사진을 받는 동안에도 첫 쪽만 보고 종류를 빼지 않는다.
  const empty = new Set(ds.readiness?.warnings.filter((w) => !w.count).map((w) => w.cls));
  return ds.classes.filter((name) => !empty.has(name));
}

/** 입력한 값은 이름별로 보존한다. 새로 학습에 포함된 종류는 비워 둔다. */
export function weightFields(names: string[], weights?: Record<string, string>) {
  const fields = Object.fromEntries(
    names.map((name) => [name, weights && Object.hasOwn(weights, name) ? weights[name]! : '']),
  );
  const inactive = Object.entries(weights ?? {})
    .filter(([name, v]) => v.trim() && !Object.hasOwn(fields, name))
    .map(([name]) => name);
  return { fields, inactive, manual: Object.values(fields).some((v) => v.trim()) };
}

export interface BuildResult {
  options: AdvancedOptions;
  errors: Record<string, string>;
}

/**
 * 입력한 문자열을 서버 옵션으로. 비운 칸은 보내지 않는다(서버 기본값).
 * 범위를 벗어나면 errors에 그 칸의 문장을 담는다.
 */
export function buildAdvanced(
  values: FormValues,
  ranges: Record<string, OptionRange>,
  base: AdvancedOptions = {},
): BuildResult {
  const options: AdvancedOptions = { ...base };
  const errors: Record<string, string> = {};
  for (const key of FORM_KEYS) {
    const raw = values[key]?.trim();
    const range = ranges[key];
    if (!raw || !range) continue;
    const spec = rangeKind(key, range);
    if (key === 'augmentation') {
      if (spec.kind === 'choice' && spec.values.includes(raw)) options.augmentation = raw;
      else errors[key] = M.errors.choice;
      continue;
    }
    if (key === 'inputMode') {
      if (spec.kind === 'choice' && spec.values.includes(raw))
        options.inputMode = raw as NonNullable<AdvancedOptions['inputMode']>;
      else errors[key] = M.errors.choice;
      continue;
    }
    const n = Number(raw);
    if (!Number.isFinite(n)) {
      errors[key] = M.errors.number;
      continue;
    }
    if (spec.kind === 'choice' ? !spec.values.includes(n) : n < spec.min || n > spec.max) {
      errors[key] = spec.kind === 'choice' ? M.errors.choice : M.errors.range(spec.min, spec.max);
      continue;
    }
    if (
      [
        'inputSize',
        'tileSize',
        'patchSize',
        'stride',
        'unfreezeBlocks',
        'epochs',
        'patience',
        'batchSize',
        'seed',
      ].includes(key)
    ) {
      if (!Number.isInteger(n)) {
        errors[key] = M.errors.integer;
        continue;
      }
      (options as Record<string, unknown>)[key] = n;
    } else (options as Record<string, unknown>)[key] = n;
  }
  if (values.split && values.split.some((v) => v.trim() !== '')) {
    const parts = values.split.map((v) => Number(v));
    const [a, b, c] = parts as [number, number, number];
    if (
      values.split.some((v) => !/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(v.trim())) ||
      parts.some((p) => !Number.isFinite(p) || p < 0)
    )
      errors.split = M.errors.split;
    else if (a <= 0 || b <= 0 || Math.abs(a / 100 + b / 100 + c / 100 - 1) > 1e-9)
      errors.split = M.errors.splitSum;
    else options.splitRatios = [a / 100, b / 100, c / 100];
  }
  if (values.weights) {
    const lo = (ranges.classWeights?.[0] as number | undefined) ?? 0.01;
    const hi = (ranges.classWeights?.[1] as number | undefined) ?? 100;
    const entries = Object.entries(values.weights).filter(([, v]) => v.trim() !== '');
    if (entries.length > 0) {
      const all = Object.keys(values.weights);
      const weights: Record<string, number> = Object.create(null);
      for (const [name, v] of entries) {
        const n = Number(v);
        if (!Number.isFinite(n) || n < lo || n > hi) errors.classWeights = M.errors.range(lo, hi);
        weights[name] = n;
      }
      // 서버는 모든 클래스 이름의 가중치를 요구한다. 비운 종류는 1로 보낸다.
      for (const name of all) weights[name] ??= 1;
      if (!errors.classWeights) options.classWeights = weights;
    }
  }
  return { options, errors };
}

/** 비교 표의 줄 순서: 미검 → 과검 → 재검이 적은 모델 먼저 (서버의 후보 순위와 같다). 종류 분류는 오분류가 첫 기준이다. */
export function sortComparison<T extends CandidateValidation>(models: readonly T[]): T[] {
  return [...models].sort((a, b) => {
    const first = (m: CandidateValidation) => (m.missed === null ? (m.wrong ?? 0) : m.missed);
    return first(a) - first(b) || byUnsure(a, b) || (a.falseRejects ?? 0) - (b.falseRejects ?? 0);
  });
}

/** 비교표 첫 칸(놓친 불량, 없으면 오판정)의 최소를 누가 가졌는가 */
export type BestMark = 'best' | 'tied' | 'tiedFirst';

/**
 * 정렬한 비교 행(sortComparison의 결과)에서 첫 칸이 가장 적은 모델 표시.
 * 혼자 가장 적으면 best. 여럿이 같으면 모두 tied이고, 그중 첫 행이 재검 수로 앞섰을 때만 tiedFirst다
 * (재검까지 같으면 순서는 과검출·표의 순서일 뿐이므로 덧붙이지 않는다).
 */
export function bestMarks<T extends CandidateValidation>(
  sorted: readonly T[],
): Map<string, BestMark> {
  const marks = new Map<string, BestMark>();
  const first = (m: CandidateValidation) => (m.missed === null ? (m.wrong ?? 0) : m.missed);
  const top = sorted[0];
  if (!top) return marks;
  const tied = sorted.filter((m) => first(m) === first(top));
  if (tied.length === 1) {
    marks.set(top.modelId, 'best');
    return marks;
  }
  for (const m of tied) marks.set(m.modelId, 'tied');
  const second = tied[1];
  const counted = (m: CandidateValidation) => (ownReviews(m) ?? m.review) != null;
  if (second && tied.every(counted) && byUnsure(top, second) < 0)
    marks.set(top.modelId, 'tiedFirst');
  return marks;
}

/**
 * 운영 모델과의 개수 차이 (보조 수치). 개수는 모델마다 0 이상이고, 차이만 부호를 가진다.
 * 화면은 부호 대신 "n 적음/많음"으로 말한다. 기준이 없거나 비교할 수 없으면 null.
 */
export function differenceFrom(
  value: number | null | undefined,
  base: number | null | undefined,
): number | null {
  return value == null || base == null ? null : value - base;
}

type ComparisonInput = Pick<
  ModelListItem,
  'splitDigest' | 'inputFormatBlocked' | 'filesUnreadable'
>;

export function usableModel(item: Pick<ModelListItem, 'inputFormatBlocked' | 'filesUnreadable'>) {
  return !item.inputFormatBlocked && !item.filesUnreadable;
}

/** 목록의 첫 기록 순서로 A … Z, AA … AZ, BA … 를 붙인다. 후보를 숨겨도 기호를 유지한다. */
export function comparisonGroups(items: readonly Pick<ComparisonInput, 'splitDigest'>[]) {
  const groups = new Map<string, string>();
  for (const { splitDigest } of items) {
    if (!splitDigest?.trim() || groups.has(splitDigest)) continue;
    let label = '';
    for (let n = groups.size + 1; n > 0; n = Math.floor((n - 1) / 26)) {
      label = String.fromCharCode(65 + ((n - 1) % 26)) + label;
    }
    groups.set(splitDigest, label);
  }
  return groups;
}

/** 현재 목록에서 실제로 두 개 이상 선택할 수 있는 묶음이 있는가 */
export function hasComparisonGroup(items: readonly ComparisonInput[]): boolean {
  const seen = new Set<string>();
  for (const item of items) {
    const { splitDigest } = item;
    if (!usableModel(item) || !splitDigest?.trim()) continue;
    if (seen.has(splitDigest)) return true;
    seen.add(splitDigest);
  }
  return false;
}

/** 보고 있는 모델과 같은 사진 분할로 학습한 다른 모델이 있는지 확인한다. */
export function hasComparison(
  items: readonly (ComparisonInput & { id: string })[],
  shown: string | null,
): boolean {
  const eligible = items.filter(usableModel);
  const digest = eligible.find((item) => item.id === shown)?.splitDigest;
  return (
    !!digest?.trim() && eligible.some((item) => item.id !== shown && item.splitDigest === digest)
  );
}

/** 같은 분할로 학습한 모델끼리만 비교할 수 있다. 고른 것들이 비교할 수 있는가 */
export function comparable(
  items: readonly (ComparisonInput & { id: string })[],
  ids: readonly string[],
): boolean {
  if (ids.length < 2 || ids.length > 5 || new Set(ids).size !== ids.length) return false;
  const digests = ids.map(
    (id) => items.find((i) => i.id === id && usableModel(i))?.splitDigest ?? null,
  );
  return !!digests[0]?.trim() && digests.every((d) => d === digests[0]);
}

/** 배열은 모델이 저장한 순서와 이름이 확인될 때만 대응시킨다. 현재 이름표는 바뀌었을 수 있다. */
export function recordedWeights(value: unknown, names: unknown, segmentation: boolean) {
  if (!value || typeof value !== 'object') return null;
  const ordered = Array.isArray(value);
  const known =
    !ordered ||
    (Array.isArray(names) &&
      names.length === value.length &&
      names.every((name) => typeof name === 'string' && name.trim()) &&
      new Set(names).size === names.length);
  const entries = Object.entries(value);
  if (!entries.length || entries.some(([, v]) => !Number.isFinite(v))) return null;
  const format = (brief: boolean) => {
    const parts = entries.map(([key, v]) => {
      const n = Number(v);
      const rounded = Number(n.toPrecision(4));
      const number = brief && rounded !== n ? M.recordedApprox(rounded) : String(n);
      if (!known) return number;
      const name = ordered && Array.isArray(names) ? names[Number(key)] : key;
      const title =
        segmentation && name === 'background' ? M.backgroundPixels : M.recordedClass(name);
      return `${title} ${number}`;
    });
    return known ? parts.join(' · ') : M.weightNamesMissing(parts.join(', '));
  };
  const summary = format(true);
  const full = format(false);
  return { summary, exact: full === summary ? null : full };
}

/** 기록된 설정 값을 화면 문장으로 (모르는 키는 이름 그대로) */
export function settingLabel(key: string): string {
  return M.settings[key]?.label ?? key;
}
export function settingValue(key: string, value: unknown): string {
  if (key === 'splitRatios' && Array.isArray(value))
    return value.map((v) => `${Number((Number(v) * 100).toPrecision(12))}%`).join(' / ');
  if (key === 'tileSize' && value === 0) return M.tilesDisabled;
  if (
    typeof value === 'number' &&
    ['inputSize', 'tileSize', 'tileOverlap', 'patchSize', 'stride'].includes(key)
  )
    return `${value}px`;
  if (key === 'classWeights' && Array.isArray(value))
    return recordedWeights(value, undefined, false)?.summary ?? M.recordedNone;
  if (key === 'classWeights' && value && typeof value === 'object')
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k} ${String(v)}`)
      .join(', ');
  if (typeof value === 'boolean') return value ? M.yes : M.no;
  if (value === null || value === undefined) return M.recordedNone;
  if (value === 'recipe') return M.recordedRecipe;
  if (typeof value === 'object') return M.recordedNone;
  if (key === 'augmentation' || key === 'inputMode' || key === 'featureBudget')
    return optionValueLabel(key, String(value));
  if (key === 'trainingSeconds' && typeof value === 'number') return secondsText(value);
  if (key === 'model' && typeof value === 'string') return modelName(value).primary;
  return String(value);
}

/** 기록된 설정 가운데 사용자가 아는 항목만 (서버 내부 값은 보이지 않는다) */
export const isKnownSetting = (key: string): boolean => key in M.settings;

/** 후보 이름 뒤에 기본값과 달라지는 설정을 표시합니다. */
export function candidateSettings(options: AdvancedOptions): string {
  const changes: string[] = [];
  for (const [key, value] of Object.entries(options)) {
    // 파일이 있는 모델은 원래 그 파일로 시작하므로, 끈 경우에만 표시한다.
    if (value == null || key === 'model' || (key === 'pretrained' && value === true)) continue;
    if (key === 'synthesis') {
      changes.push(
        M.candidateSynthesis(isPatchModel(options.model) ? null : options.synthesis?.targetClass),
      );
    } else if (isKnownSetting(key)) {
      changes.push(`${settingLabel(key)} ${settingValue(key, value)}`);
    }
  }
  return changes.join(' · ');
}

export function candidateModel(model: string, catalogue: readonly CatalogueModel[]): string {
  const base = modelName(model, catalogue).primary;
  return isExperimentalModel(model) && !base.includes(M.experimentalTag)
    ? `${base} · ${M.experimentalTag}`
    : base;
}

export function candidateTitle(
  options: AdvancedOptions,
  catalogue: readonly CatalogueModel[] = [],
): string {
  return (
    [options.model && candidateModel(options.model, catalogue), candidateSettings(options)]
      .filter(Boolean)
      .join(' · ') || M.candidateBaseline
  );
}

/** 이전 서버나 서로 맞지 않는 기록에서 양품·불량 판정을 임의로 지우지 않습니다. */
export function recordedSorting(
  item: Pick<ModelListItem, 'recordedClassificationMode' | 'metrics'>,
) {
  return (
    item.recordedClassificationMode === 'sorting' &&
    [item.metrics.val, item.metrics.test].every(
      (m) => m?.missed == null && m?.missedLocations == null && m?.falseRejects == null,
    )
  );
}

/** 종류 분류에서는 같은 분할의 전체 장수와 정답 수가 함께 있을 때만 오분류를 역산한다. */
export function sortingCounts(m: MetricSummary | null | undefined) {
  if (!m || m.total == null || !Number.isSafeInteger(m.total) || m.total <= 0) return null;
  const total = m.total;
  const valid = (n: number) => Number.isSafeInteger(n) && n >= 0 && n <= total;
  if (m.failed != null && m.failed !== 0)
    return valid(m.failed) ? { total, failed: m.failed, wrong: null } : null;
  const wrong = m.wrong ?? (m.correct == null ? null : total - m.correct);
  if (wrong == null || !valid(wrong) || (m.correct != null && m.correct + wrong !== total))
    return { total, wrong: null };
  return { total, wrong };
}

/** 판정 기준을 적용하기 전의 오분류. 놓친 불량과 같은 수이면 한 번만 말하도록 null이다. */
export const separateErrors = (errors: number | null | undefined, missed?: number | null) =>
  errors == null || errors === missed ? null : errors;

/** 서버가 기록한 평가 요약을 한 줄로. 없는 값은 말하지 않는다. 기록이 없으면 null. */
export function metricLine(split: 'val' | 'test', m: MetricSummary | null): string | null {
  if (!m || m.total === null) return null;
  const head = split === 'val' ? M.metricVal(m.total) : M.metricTest(m.total);
  const parts: string[] = [];
  if (m.earlierMissed || m.earlierMissedLocations) {
    if (m.earlierMissed) parts.push(M.metricMissed(m.earlierMissed));
    if (m.earlierMissedLocations) parts.push(MC.locationsShort(m.earlierMissedLocations));
    if (m.missed != null || m.missedLocations != null) parts.push(M.earlierFiles);
    return `${M.earlierMetric} · ${head} · ${parts.join(' · ')}`;
  }
  if (m.missed != null) parts.push(M.metricMissed(m.missed));
  if (m.missedLocations) parts.push(MC.locationsShort(m.missedLocations));
  if (m.falseRejects != null) parts.push(M.metricFalse(m.falseRejects));
  // 학습이 남긴 평가의 review는 보류를 넣지 않은 모델의 재검이다.
  if (m.review != null) parts.push(reviewText({ modelReview: m.review }));
  if (m.wrong != null) parts.push(M.metricWrong(m.wrong));
  if (m.correct != null && m.missed == null && m.wrong == null)
    parts.push(M.metricCorrect(m.correct));
  if (m.failed) parts.push(M.metricFailed(m.failed));
  if (m.notRecomputed != null) parts.push(M.metricNotRecomputed(m.notRecomputed));
  const before = separateErrors(m.misclassifiedDefects, m.missed);
  const errors = before === null ? '' : `${classReview.count(before)} · `;
  return errors + (parts.length > 0 ? `${head}: ${parts.join(' · ')}` : head);
}

/**
 * 모델 목록 한 줄의 숫자. 서버가 준 한 묶음의 평가만 쓰고 섞거나 더하지 않는다. 시험과 검증이 다 있으면 놓친 불량이
 * 많은 쪽을 보인다. 서버의 판단이 검증에서 더 놓쳤다고 하면(목록에 검증 숫자가 없어도) 그 검증의 수를 보인다: 상태는
 * `불량 놓침`인데 칸은 0장이면 안 된다. 놓친 장수가 같으면 시험에 다른 문제가 없을 때 검증을 보인다. 분모는 서버의 판단(modelUse)이
 * 바로 그 평가에서 나왔을 때의 불량·양품 장수다. 같은 평가인지는 split으로 가린다: 총수와 놓친 장수는 다른 평가끼리도 같을
 * 수 있다. 모르면 비운다.
 */
export function listedFigures(item: ModelListItem) {
  if (item.filesUnreadable || item.inspectionRefusal?.reason === 'evaluation_unreadable')
    return null;
  const { val, test } = item.metrics;
  const again = item.currentEvaluation;
  const split = again || (test?.missed ?? -1) >= (val?.missed ?? -1) ? 'test' : 'val';
  const m = again?.metrics ?? (split === 'test' ? (test ?? val) : val);
  if (!m || m.total == null) return null;
  const use = item.modelUse;
  const wrong = m.wrong ?? sortingCounts({ ...m, total: m.total })?.wrong ?? null;
  // 놓친 장수가 같아도 시험에만 있는 문제(위치 못 찾음, 앞선 평가의 놓침, 오분류)는 검증으로 바꾸며 숨기지 않는다.
  const onlyInTest = !!(m.missedLocations || m.earlierMissed || separateErrors(wrong, m.missed));
  if (
    use?.split === 'val' &&
    split === 'test' &&
    use.total != null &&
    use.missed != null &&
    // 시험에서 재지 않은 수를 검증의 0장으로 채우지 않는다.
    (use.missed > (m.missed ?? 0) || (use.missed === m.missed && !onlyInTest))
  )
    return {
      split: 'val' as const,
      total: use.total,
      missed: use.missed,
      missedOf: use.defects,
      falseRejects: use.cells?.goodRejected ?? null,
      falseOf: use.good,
      review: use.review,
      people: null,
      wrong: null,
      missedLocations: null,
      earlierMissed: null,
    };
  const shown = again || m === test ? ('test' as const) : ('val' as const);
  const same =
    !!use &&
    // 평가를 밝히지 않은 답은 평가가 하나뿐일 때만 그 평가의 것이다.
    (use.split == null ? !!again || !(test && val) : use.split === shown) &&
    use.missed === (m.missed ?? null) &&
    use.good != null &&
    use.defects != null &&
    use.good + use.defects === m.total;
  const own = (same ? use.review : null) ?? ownReviews(m) ?? (again ? null : (m.review ?? null));
  return {
    split: again ? ('again' as const) : shown,
    total: m.total,
    missed: m.missed ?? null,
    missedOf: same ? use.defects : null,
    falseRejects: m.falseRejects ?? (same ? use.cells?.goodRejected : null) ?? null,
    falseOf: same ? use.good : null,
    // 재검은 모델이 확신하지 못한 사진이다. 다시 평가한 기록의 review는 보류한 합격 후보까지 넣은 전체이므로 재검으로
    // 대신하지 않고, 나눈 수가 없으면 전체를 그 이름으로 보인다 (V40).
    review: own,
    people: own === null ? (m.review ?? null) : null,
    wrong,
    missedLocations: m.missedLocations ?? null,
    earlierMissed: m.earlierMissed ?? null,
  };
}

/** 카탈로그의 기본값을 칸에 보일 문장으로. 서버가 정하는 값(null)이나 없는 값은 null이다. */
/**
 * 처음부터 학습하는 검출 모델은 찾은 것이 없는 동안 멈추지 않도록 최대 회차까지 기다린다
 * (backend/engine/getitune_fit.py의 default_patience). 최대 회차를 직접 넣으면 그 값을 따른다.
 */
export function defaultPatience(
  model: Pick<CatalogueModel, 'defaults' | 'patienceWithWeights'>,
  fromNothing: boolean,
  epochs: string | undefined,
): DefaultValue | undefined {
  if (model.patienceWithWeights == null) return model.defaults?.patience;
  if (!fromNothing) return model.patienceWithWeights;
  const typed = Number(epochs?.trim() || NaN);
  return Number.isInteger(typed) && typed > 0 ? typed : model.defaults?.epochs;
}

export function defaultText(key: string, value: DefaultValue | undefined): string | null {
  if (value === undefined || value === null) return null;
  if (Array.isArray(value)) return settingValue(key, value);
  if (typeof value === 'boolean') return value ? M.yes : M.no;
  return optionValueLabel(key, value);
}

/** 서버에서 초를 받은 경우 분으로 반올림한 값을 곱하지 않습니다. */
export function trainingEstimateSeconds(
  plan?: Pick<TrainingPlan, 'estimatedSeconds' | 'estimatedMinutes'>,
) {
  const seconds =
    plan?.estimatedSeconds ?? (plan?.estimatedMinutes != null ? plan.estimatedMinutes * 60 : null);
  return seconds != null && Number.isFinite(seconds) && seconds > 0 ? seconds : null;
}

/** 후보 시험의 총 시간 어림: 모든 후보에 어림이 있을 때만 합계(초)를, 하나라도 없으면 null */
export function totalSeconds(estimates: readonly (number | null | undefined)[]): number | null {
  if (estimates.length === 0 || estimates.some((e) => e == null || !Number.isFinite(e) || e <= 0))
    return null;
  return estimates.reduce<number>((sum, e) => sum + (e ?? 0), 0);
}

/** 작은 결함용 타일 학습의 입력 (검출·분할). 켜지 않으면 null이고 사진 전체로 학습한다(기본). */
export interface TileDraft {
  size: string;
  overlap: string;
  /** 직접 입력한 값은 크기를 바꿔도 덮어쓰지 않는다. */
  overlapEdited?: boolean;
}

export function tileOverlapRange(size: number, ranges: Record<string, OptionRange>) {
  if (!ranges.tileOverlap) return null;
  const [min, max] = ranges.tileOverlap;
  return { min: Number(min), max: Math.min(Number(max), size - 1) };
}

/** 직접 지정하기 전에는 타일 한 변의 1/4을 겹치되 서버의 범위를 지킨다. */
export function resizeTiles(
  size: string,
  ranges: Record<string, OptionRange>,
  draft?: TileDraft,
): TileDraft {
  if (draft?.overlapEdited) return { ...draft, size };
  const range = tileOverlapRange(Number(size), ranges);
  const overlap = range
    ? String(Math.max(range.min, Math.min(range.max, Math.floor(Number(size) / 4))))
    : '';
  return { size, overlap };
}

/** 켤 때의 처음 값: 문서(tiled-training.md)에서 가장 실용적이었던 검출 1024/256, 분할 512/128 (범위 안일 때만) */
export function defaultTiles(
  task: 'location' | 'segmentation' | string,
  ranges: Record<string, OptionRange>,
): TileDraft {
  const sizes = (ranges.tileSize ?? []).filter((v): v is number => typeof v === 'number' && v > 0);
  const want = task === 'segmentation' ? 512 : 1024;
  const size = sizes.includes(want) ? want : (sizes[sizes.length - 1] ?? want);
  return resizeTiles(String(size), ranges);
}

/** 타일 입력 → 서버 옵션. 겹침은 0 이상, 타일보다 작고 서버 범위 안이어야 한다. */
export function buildTiles(
  draft: TileDraft,
  ranges: Record<string, OptionRange>,
): { options: { tileSize?: number; tileOverlap?: number }; error: string | null } {
  const size = Number(draft.size);
  const sizes = (ranges.tileSize ?? []).filter((v) => typeof v === 'number' && v > 0);
  if (!sizes.includes(size)) return { options: {}, error: M.errors.choice };
  const range = tileOverlapRange(size, ranges);
  if (!range) return { options: { tileSize: size }, error: null };
  const raw = draft.overlap.trim();
  const overlap = raw === '' ? 0 : Number(raw);
  if (!Number.isInteger(overlap) || overlap < range.min || overlap > range.max)
    return { options: {}, error: M.errors.range(range.min, range.max) };
  return { options: { tileSize: size, tileOverlap: overlap }, error: null };
}
