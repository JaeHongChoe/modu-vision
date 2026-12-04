/**
 * 고급 학습 설정의 순수 계산. 화면은 서버의 카탈로그(`GET /training/catalogue`)가 준 범위로 입력 칸을 그리고,
 * 값을 서버와 같은 범위로 검사한 뒤 보낸다. 서버가 다시 검사하므로 여기서는 알아듣기 쉬운 문장을 먼저 줄 뿐이다.
 */
import type {
  AdvancedOptions,
  CandidateValidation,
  DefaultValue,
  MetricSummary,
  OptionRange,
} from '../api/training';
import { training as M } from '../messages';
import { modelName, optionValueLabel } from './modelNames';

/** 걸린 시간: 1분 미만은 초(소수 첫째 자리까지), 그 이상은 분과 초 */
export function secondsText(seconds: number): string {
  if (seconds < 60) return `${Math.max(0.1, Math.round(seconds * 10) / 10)}초`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return s ? `${m}분 ${s}초` : `${m}분`;
}

/** 모델 기록이 동결 특징 분류기(이어 학습·위치 설명 없음)인가 */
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
    if (parts.some((p) => !Number.isFinite(p) || p < 0)) errors.split = M.errors.split;
    else if (a <= 0 || b <= 0 || Math.abs(a + b + c - 100) > 0.0001)
      errors.split = M.errors.splitSum;
    else options.splitRatios = [a / 100, b / 100, c / 100];
  }
  if (values.weights) {
    const lo = (ranges.classWeights?.[0] as number | undefined) ?? 0.01;
    const hi = (ranges.classWeights?.[1] as number | undefined) ?? 100;
    const entries = Object.entries(values.weights).filter(([, v]) => v.trim() !== '');
    if (entries.length > 0) {
      const all = Object.keys(values.weights);
      const weights: Record<string, number> = {};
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

/** 서버가 GPU 메모리 부족으로 시작하지 않았는가 (422 invalid_training_option의 문장) */
export const isMemoryRefusal = (message: string): boolean => message.includes('GPU 메모리');

/** 모델 크기 (바이트 → MB, 소수 첫째 자리) */
export const megabytes = (bytes: number): string => `${(bytes / 1024 / 1024).toFixed(1)}MB`;

/** 비교 표의 줄 순서: 미검 → 과검 → 재검이 적은 모델 먼저 (서버의 후보 순위와 같다). 종류 분류는 오분류가 첫 기준이다. */
export function sortComparison<T extends CandidateValidation>(models: readonly T[]): T[] {
  return [...models].sort((a, b) => {
    const first = (m: CandidateValidation) => (m.missed === null ? (m.wrong ?? 0) : m.missed);
    return (
      first(a) - first(b) || a.review - b.review || (a.falseRejects ?? 0) - (b.falseRejects ?? 0)
    );
  });
}

/**
 * 사용 중인 모델과의 개수 차이 (보조 수치). 개수는 모델마다 0 이상이고, 차이만 부호를 가진다.
 * 화면은 부호 대신 "n 적음/많음"으로 말한다. 기준이 없거나 비교할 수 없으면 null.
 */
export function differenceFrom(value: number | null, base: number | null): number | null {
  return value === null || base === null ? null : value - base;
}

/** 재검이 비교한 사진의 몇 %인가 (미검이 적어도 전부 재검일 수 있다) */
export const reviewShare = (review: number, total: number): number =>
  total > 0 ? Math.min(100, Math.max(0, Math.round((review / total) * 100))) : 0;

/** 같은 분할로 학습한 모델끼리만 비교할 수 있다. 고른 것들이 비교할 수 있는가 */
export function comparable(
  items: readonly { id: string; splitDigest: string | null }[],
  ids: readonly string[],
): boolean {
  if (ids.length < 2 || ids.length > 5) return false;
  const digests = ids.map((id) => items.find((i) => i.id === id)?.splitDigest ?? null);
  return digests.every((d) => d !== null && d === digests[0]);
}

/** 기록된 설정 값을 화면 문장으로 (모르는 키는 이름 그대로) */
export function settingLabel(key: string): string {
  return M.settings[key]?.label ?? key;
}
export function settingValue(key: string, value: unknown): string {
  if (key === 'splitRatios' && Array.isArray(value))
    return value.map((v) => `${Math.round(Number(v) * 100)}%`).join(' / ');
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

/** 서버가 기록한 평가 요약을 한 줄로. 없는 값은 말하지 않는다. 기록이 없으면 null. */
export function metricLine(split: 'val' | 'test', m: MetricSummary | null): string | null {
  if (!m || m.total === null) return null;
  const head = split === 'val' ? M.metricVal(m.total) : M.metricTest(m.total);
  const parts: string[] = [];
  if (m.missed != null) parts.push(M.metricMissed(m.missed));
  if (m.falseRejects != null) parts.push(M.metricFalse(m.falseRejects));
  if (m.review != null) parts.push(M.metricReview(m.review));
  if (m.wrong != null) parts.push(M.metricWrong(m.wrong));
  if (m.correct != null && m.missed == null && m.wrong == null)
    parts.push(M.metricCorrect(m.correct));
  if (m.failed) parts.push(M.metricFailed(m.failed));
  return parts.length > 0 ? `${head}: ${parts.join(' · ')}` : head;
}

/** 카탈로그의 기본값을 칸에 보일 문장으로. 서버가 정하는 값(null)이나 없는 값은 null이다. */
export function defaultText(key: string, value: DefaultValue | undefined): string | null {
  if (value === undefined || value === null) return null;
  if (Array.isArray(value)) return settingValue(key, value);
  if (typeof value === 'boolean') return value ? M.yes : M.no;
  return optionValueLabel(key, value);
}

/** 후보 시험의 총 시간 어림: 모든 후보에 어림이 있을 때만 합계(초)를, 하나라도 없으면 null */
export function totalSeconds(estimates: readonly (number | null | undefined)[]): number | null {
  if (estimates.length === 0 || estimates.some((e) => e == null)) return null;
  return estimates.reduce<number>((sum, e) => sum + (e ?? 0), 0);
}

/** 작은 결함용 타일 학습의 입력 (검출·분할). 켜지 않으면 null이고 사진 전체로 학습한다(기본). */
export interface TileDraft {
  size: string;
  overlap: string;
}

/** 켤 때의 처음 값: 문서(tiled-training.md)에서 가장 실용적이었던 검출 1024/256, 분할 512/128 (범위 안일 때만) */
export function defaultTiles(
  task: 'location' | 'segmentation' | string,
  ranges: Record<string, OptionRange>,
): TileDraft {
  const sizes = (ranges.tileSize ?? []).filter((v): v is number => typeof v === 'number' && v > 0);
  const want = task === 'segmentation' ? 512 : 1024;
  const size = sizes.includes(want) ? want : (sizes[sizes.length - 1] ?? want);
  const max = typeof ranges.tileOverlap?.[1] === 'number' ? ranges.tileOverlap[1] : null;
  const overlap = Math.min(size / 4, max ?? size / 4);
  return { size: String(size), overlap: ranges.tileOverlap ? String(overlap) : '' };
}

/** 타일 입력 → 서버 옵션. 겹침은 0 이상, 타일보다 작고 서버 범위 안이어야 한다. */
export function buildTiles(
  draft: TileDraft,
  ranges: Record<string, OptionRange>,
): { options: { tileSize?: number; tileOverlap?: number }; error: string | null } {
  const size = Number(draft.size);
  const sizes = (ranges.tileSize ?? []).filter((v) => typeof v === 'number' && v > 0);
  if (!sizes.includes(size)) return { options: {}, error: M.errors.choice };
  if (!ranges.tileOverlap) return { options: { tileSize: size }, error: null };
  const raw = draft.overlap.trim();
  const overlap = raw === '' ? 0 : Number(raw);
  const max = Math.min(Number(ranges.tileOverlap[1]), size - 1);
  if (!Number.isInteger(overlap) || overlap < 0 || overlap > max)
    return { options: {}, error: M.errors.range(0, max) };
  return { options: { tileSize: size, tileOverlap: overlap }, error: null };
}
