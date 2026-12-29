import { ruleLimit } from './thresholdText';
import { particle } from './josa';
import type {
  EnhancementAudit,
  EnhancementComparison,
  EnhancementMethod,
  EnhancementPhoto,
  EnhancementRecipe,
  ResolvedRecipe,
} from '../api/enhancement';
import type { CatalogueModel } from '../api/training';

/** 화질 개선의 순수 규칙. 서버 계약: docs/rebuild/image-enhancement.md, backend/api/v2/enhancement*.py */

/** 서버가 학습형으로 보는 방법(LEARNED). 검사에서는 자동 합격·불합격 대신 재검으로 보낸다. */
export const LEARNED_METHODS: readonly EnhancementMethod[] = ['realesrnet', 'restoration'];
export const isLearned = (method: EnhancementMethod): boolean => LEARNED_METHODS.includes(method);

/** 확대(배율이 1이 아닌)하는 방법. 검출·분할은 좌표와 마스크 크기가 바뀌므로 쓸 수 없다(422 enhancement_geometry). */
export const SCALING_METHODS: readonly EnhancementMethod[] = ['bicubic', 'lanczos', 'realesrnet'];
export const changesSize = (method: EnhancementMethod): boolean => SCALING_METHODS.includes(method);

export interface ParamSpec {
  key: 'strength' | 'sigma' | 'regularization' | 'clipLimit' | 'gamma' | 'scale';
  integer?: boolean;
  /** 서버 규칙: 범위의 아래쪽 끝을 포함하지 않는다 */
  exclusiveMin?: boolean;
}

/** 방법별 매개변수. 범위와 기본값은 서버 카탈로그의 ranges·defaults에서 읽는다. */
export const PARAMS: Record<EnhancementMethod, ParamSpec[]> = {
  denoise: [{ key: 'strength', exclusiveMin: true }],
  deblur: [{ key: 'sigma' }, { key: 'regularization' }],
  clahe: [{ key: 'clipLimit' }],
  flat_field: [],
  illumination: [{ key: 'gamma' }],
  sharpen: [{ key: 'sigma' }, { key: 'strength', exclusiveMin: true }],
  bicubic: [{ key: 'scale', integer: true }],
  lanczos: [{ key: 'scale', integer: true }],
  realesrnet: [],
  restoration: [],
};

export type ParamValues = Partial<Record<ParamSpec['key'], number>>;

export interface RecipeDraft {
  method: EnhancementMethod;
  name: string;
  values: ParamValues;
  /** 평탄장: 3×3 교정 밝기 (1~255). 칸마다 문자열로 들고 있다가 보낼 때 숫자로 바꾼다. */
  grid: string[];
  /** 사진 쌍 복원: 같은 프로젝트에서 학습한 복원 모델 */
  modelId: string;
}

export const emptyGrid = (): string[] => Array.from({ length: 9 }, () => '');

export function rangeOf(model: CatalogueModel | undefined, key: string): [number, number] | null {
  const r = model?.ranges[key];
  if (!r || r.length !== 2) return null;
  const [lo, hi] = r;
  return typeof lo === 'number' && typeof hi === 'number' ? [lo, hi] : null;
}

/** 카탈로그의 기본값으로 시작하는 새 설정 */
export function draftFor(
  method: EnhancementMethod,
  model: CatalogueModel | undefined,
): RecipeDraft {
  const values: ParamValues = {};
  for (const p of PARAMS[method]) {
    const d = model?.defaults?.[p.key];
    if (typeof d === 'number') values[p.key] = d;
  }
  return { method, name: '', values, grid: emptyGrid(), modelId: '' };
}

export function inParameterRange(value: number, [lo, hi]: [number, number], exclusiveMin = false) {
  return (exclusiveMin ? value > lo : value >= lo) && value <= hi;
}

/** 값이 틀린 칸이 있으면 이유를 돌려준다 (서버 검증과 같은 범위를 먼저 본다). */
export function recipeProblem(
  draft: RecipeDraft,
  model: CatalogueModel | undefined,
  labels: Record<string, string>,
): string | null {
  const name = draft.name.trim();
  if (name.length > 80) return '이름은 80자 이하로 입력하십시오.';
  for (const p of PARAMS[draft.method]) {
    const v = draft.values[p.key];
    const label = labels[p.key] ?? p.key;
    if (v === undefined || !Number.isFinite(v)) return `${label} 값을 입력하십시오.`;
    if (p.integer && !Number.isInteger(v))
      return `${label}${particle(label, '은/는')} 정수로 입력하십시오.`;
    const r = rangeOf(model, p.key);
    if (r && !inParameterRange(v, r, p.exclusiveMin))
      return `${label}${particle(label, '은/는')} ${p.exclusiveMin ? `${ruleLimit(r[0], '초과')} 초과` : `${ruleLimit(r[0], '이상')} 이상`} ${ruleLimit(r[1], '이하')} 이하로 입력하십시오.`;
  }
  if (draft.method === 'flat_field') {
    const g = draft.grid.map((x) => (x.trim() === '' ? NaN : Number(x)));
    if (g.some((x) => !Number.isFinite(x) || x < 1 || x > 255))
      return '교정 밝기 9칸을 모두 1~255 사이의 숫자로 입력하십시오.';
  }
  if (draft.method === 'restoration' && !draft.modelId) return '사용할 복원 모델을 고르십시오.';
  return null;
}

/** 같은 recipeBody에서 만든 요청끼리만 비교한다. 무효한 입력이나 비어 있는 요청은 제외한다. */
export function matchesRecipe(
  requested: EnhancementRecipe | null | undefined,
  current: EnhancementRecipe | null,
) {
  return !!requested && !!current && JSON.stringify(requested) === JSON.stringify(current);
}

/** 서버가 받는 레시피. 그 방법에 쓰는 매개변수만 보낸다. */
export function recipeBody(draft: RecipeDraft, fallbackName: string) {
  const out: {
    name: string;
    method: EnhancementMethod;
    scale?: 2 | 3 | 4;
    strength?: number;
    sigma?: number;
    regularization?: number;
    clipLimit?: number;
    gamma?: number;
    referenceGrid?: number[];
    modelId?: string;
  } = { name: draft.name.trim() || fallbackName, method: draft.method };
  for (const p of PARAMS[draft.method]) {
    const v = draft.values[p.key];
    if (v === undefined) continue;
    if (p.key === 'scale') out.scale = v as 2 | 3 | 4;
    else out[p.key] = v;
  }
  if (draft.method === 'flat_field') out.referenceGrid = draft.grid.map(Number);
  if (draft.method === 'restoration') out.modelId = draft.modelId;
  return out;
}

/**
 * 서버가 확정해 돌려준 설정에서 요청 본문을 되돌린다. 확정 설정에는 version·graphSha256 같은 서버 필드와
 * 그 방법에 쓰지 않는 scale(=1)이 들어 있어 그대로 보내면 서버가 거절한다(extra=forbid).
 */
export function bodyFromResolved(r: ResolvedRecipe): ReturnType<typeof recipeBody> {
  const draft: RecipeDraft = {
    method: r.method,
    name: r.name,
    values: {},
    grid: r.referenceGrid ? r.referenceGrid.map(String) : emptyGrid(),
    modelId: r.modelId ?? '',
  };
  for (const p of PARAMS[r.method]) {
    const v = r[p.key];
    if (typeof v === 'number') draft.values[p.key] = v;
  }
  return recipeBody(draft, r.name);
}

/* ---------- 사진 쌍 ---------- */

export type PairMode = 'real' | 'synthetic';

export interface PairDraft {
  highPhotoId: string;
  lowPhotoId: string | null;
  scene: string;
}

export const MIN_SCENES = 6;
export const MAX_PAIRS = 500;

export interface Degradation {
  blurSigma: number;
  noiseSigma: number;
  light: number;
  downscale: number;
}

export const DEFAULT_DEGRADATION: Degradation = {
  blurSigma: 1.2,
  noiseSigma: 5,
  light: 0.65,
  downscale: 2,
};

// Python str.strip()은 U+001C~001F도 공백으로 본다. 전송과 장면 집계에 같은 이름을 쓴다.
export const sceneName = (scene: string) =>
  // eslint-disable-next-line no-control-regex -- 서버가 양 끝에서 지우는 구분 문자까지 포함한다.
  scene.replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu, '');

// 단어 끝 시그마가 달라지지 않도록 글자 단위로 접는다. 점 없는 ı는 I와 다르다.
export const sceneKey = (scene: string): string =>
  Array.from(sceneName(scene), (c) => {
    if (c === 'ı') return c;
    if (c === 'ẞ') return 'ss';
    if (/\p{Script=Cherokee}/u.test(c)) return c.toUpperCase();
    return c.toUpperCase().toLowerCase();
  }).join('');

export function sceneCount(pairs: readonly PairDraft[]): number {
  return new Set(pairs.map((p) => sceneKey(p.scene)).filter(Boolean)).size;
}

/** 서버 규칙(split_pairs, RestorationTraining)에 걸릴 것을 학습 전에 알린다. */
export function pairProblems(mode: PairMode, pairs: readonly PairDraft[]): string[] {
  const out: string[] = [];
  if (pairs.length > MAX_PAIRS) out.push(`쌍은 ${MAX_PAIRS}개까지 쓸 수 있습니다.`);
  const long = pairs.findIndex((p) => Array.from(sceneName(p.scene)).length > 128);
  if (long >= 0)
    out.push(`${long + 1}번째 장면 이름이 너무 깁니다. 표에서 128자 이하로 고치십시오.`);
  if (pairs.some((p) => !sceneName(p.scene))) out.push('장면 이름이 비어 있는 쌍이 있습니다.');
  if (mode === 'real') {
    if (pairs.some((p) => !p.lowPhotoId)) out.push('모든 쌍에 복원할 사진이 필요합니다.');
    if (pairs.some((p) => p.lowPhotoId === p.highPhotoId))
      out.push('입력 사진과 목표 사진은 서로 다른 사진이어야 합니다.');
  }
  // 같은 사진이 서로 다른 장면에 있으면 서버가 거절한다(scene_conflict).
  const owner = new Map<string, string>();
  for (const p of pairs)
    for (const id of [p.highPhotoId, p.lowPhotoId]) {
      if (!id) continue;
      const prev = owner.get(id);
      if (prev !== undefined && prev !== sceneKey(p.scene)) {
        out.push('같은 사진이 서로 다른 장면에 들어 있습니다. 한 사진은 한 장면에만 넣으십시오.');
        break;
      }
      owner.set(id, sceneKey(p.scene));
    }
  if (sceneCount(pairs) < MIN_SCENES)
    out.push(
      `학습·검증·시험으로 나누려면 서로 다른 장면이 ${MIN_SCENES}개 이상 필요합니다. 지금 ${sceneCount(pairs)}개입니다.`,
    );
  return [...new Set(out)];
}

/** 파일 이름에서 확장자를 뺀 장면 이름 */
export const sceneFromName = (name: string): string => name.replace(/\.[^./\\]+$/, '');

export function matchPhotoPairs(
  photos: readonly EnhancementPhoto[],
  referenceFolder: string,
  inputFolder: string,
  existing: readonly PairDraft[],
) {
  const byName = new Map<string, { reference: EnhancementPhoto[]; input: EnhancementPhoto[] }>();
  const used = new Set(existing.flatMap((pair) => [pair.highPhotoId, pair.lowPhotoId]));
  const paired = new Map(existing.map((pair) => [pair.highPhotoId, pair.lowPhotoId]));
  const added: PairDraft[] = [];
  const unmatched: EnhancementPhoto[] = [];
  for (const photo of photos) {
    const source = photo.restorationSource;
    if (!source || (source.folder !== referenceFolder && source.folder !== inputFolder)) continue;
    const group = byName.get(source.name) ?? { reference: [], input: [] };
    (source.folder === referenceFolder ? group.reference : group.input).push(photo);
    byName.set(source.name, group);
  }
  for (const [name, { reference, input }] of byName) {
    const [high] = reference;
    const [low] = input;
    if (high && low && reference.length === 1 && input.length === 1) {
      if (paired.get(high.id) === low.id) continue;
      if (!used.has(high.id) && !used.has(low.id)) {
        added.push({
          highPhotoId: high.id,
          lowPhotoId: low.id,
          scene: sceneFromName(name),
        });
        continue;
      }
    }
    unmatched.push(...reference, ...input);
  }
  return { added, unmatched };
}

/* ---------- 검사 영향 확인 ---------- */

export type Direction = 'worse' | 'better' | 'same';

export interface ImpactRow {
  id: 'missed' | 'falseRejects' | 'review';
  before: number;
  after: number;
  /** 늘면 나쁨, 줄면 좋음 (세 가지 모두 적을수록 좋다) */
  direction: Direction;
}

const dir = (before: number, after: number): Direction =>
  after > before ? 'worse' : after < before ? 'better' : 'same';

type ImpactCounts = Required<
  Pick<EnhancementComparison['before'], 'total' | 'defects' | ImpactRow['id']>
>;
const isCount = (v: number | undefined, max = Number.MAX_SAFE_INTEGER): v is number =>
  v != null && Number.isSafeInteger(v) && v >= 0 && v <= max;

function validCounts(c: EnhancementComparison['before']): c is ImpactCounts {
  if (!c || !isCount(c.total) || !isCount(c.defects, c.total - 1) || c.defects < 1) return false;
  return (
    isCount(c.missed, c.defects) &&
    isCount(c.falseRejects, c.total - c.defects) &&
    isCount(c.review, c.total)
  );
}

/** 두 방법 모두 같은 검증·시험 사진 전부를 판정한 경우에만 장수를 대조한다. */
export function impactRows(c: EnhancementComparison): ImpactRow[] {
  const { before, after } = c;
  if (
    !validCounts(before) ||
    !validCounts(after) ||
    before.total !== after.total ||
    before.defects !== after.defects ||
    !isCount(c.changed, before.total) ||
    !isCount(c.newMisses, before.defects) ||
    !isCount(c.recoveredMisses, before.defects)
  )
    return [];
  return (['missed', 'falseRejects', 'review'] as const).map((id) => ({
    id,
    before: before[id],
    after: after[id],
    direction: dir(before[id], after[id]),
  }));
}

export type NotRecommendedWhy =
  'missed_increased' | 'new_misses' | 'learned' | 'no_benefit' | 'server_declined' | 'incomplete';

export interface ImpactReading {
  recommended: boolean;
  /** 추천하지 않는 이유. 서버가 추천이라고 해도 미검이 늘었으면 화면이 막고 그 사실을 알린다. */
  why: NotRecommendedWhy | null;
  /** 서버가 추천했지만 화면에서 확인한 장수나 보정 방법이 추천 기준에 맞지 않는다. */
  contradiction: boolean;
}

const newlyMissed = (r: NonNullable<EnhancementComparison['changes']>[number]) =>
  r.defective &&
  ((r.after === 'OK' && r.before !== 'OK') ||
    (r.missedAfter === true && !(r.missedBefore ?? r.before === 'OK')));

/** 사진별로 확인한 새 미검이 집계보다 많으면 0장이나 더 적은 장수를 내보내지 않는다. */
export const inconsistentNewMisses = (c: EnhancementComparison) =>
  (c.changes?.filter(newlyMissed).length ?? 0) > c.newMisses;

/** 새로 놓친 불량은 검증·시험 구분보다 먼저 확인한다. */
export function impactPhotos(a: EnhancementAudit) {
  const rows = (['validation', 'test'] as const).flatMap((split) =>
    (a[split].changes ?? []).map((r) => ({
      ...r,
      split,
      missed: newlyMissed(r),
    })),
  );
  return rows.sort((left, right) => Number(right.missed) - Number(left.missed));
}

/** 서버의 추천 조건과 같이, 두 묶음에서 악화가 없고 한 가지 이상 나아져야 한다. */
export function readImpact(a: EnhancementAudit): ImpactReading {
  const splits = [a.validation, a.test];
  const tables = splits.map(impactRows);
  if (
    tables.some((rows) => rows.length === 0) ||
    splits.some(
      (s) =>
        s.changes != null &&
        (!Array.isArray(s.changes) ||
          s.changes.some(
            (item) =>
              !item?.photoId ||
              typeof item.defective !== 'boolean' ||
              !['OK', 'NG', 'REVIEW'].includes(item.before) ||
              !['OK', 'NG', 'REVIEW'].includes(item.after),
          )),
    )
  )
    return { recommended: false, why: 'incomplete', contradiction: a.recommended === true };
  const rows = tables.flat();
  const missedUp = rows.some((r) => r.id === 'missed' && r.direction === 'worse');
  const improved =
    rows.every((r) => r.direction !== 'worse') && rows.some((r) => r.direction === 'better');
  const newMisses = splits.some((s) => s.newMisses > 0 || s.changes?.some(newlyMissed));
  const byServer: NotRecommendedWhy | null =
    a.reason === 'missed_defects_increased'
      ? 'missed_increased'
      : a.reason === 'new_missed_defects'
        ? 'new_misses'
        : a.reason === 'learned_enhancement_requires_review'
          ? 'learned'
          : a.reason === 'no_consistent_benefit'
            ? 'no_benefit'
            : a.recommended === true && a.reason === 'frozen_cohort_improved'
              ? null
              : 'server_declined';
  const own: NotRecommendedWhy | null = missedUp
    ? 'missed_increased'
    : newMisses
      ? 'new_misses'
      : isLearned(a.recipe.method)
        ? 'learned'
        : improved
          ? null
          : 'no_benefit';
  const why = own ?? byServer;
  const recommended = a.recommended === true && why === null;
  return { recommended, why, contradiction: a.recommended === true && !recommended };
}

/* ---------- 복원 지표 ---------- */

export interface ScoreDelta {
  key: 'psnrDb' | 'ssim' | 'laplacianVariance';
  before: number;
  after: number;
}

export function scoreDeltas(
  before: { psnrDb: number; ssim: number; laplacianVariance: number },
  after: { psnrDb: number; ssim: number; laplacianVariance: number },
): ScoreDelta[] {
  return (['psnrDb', 'ssim', 'laplacianVariance'] as const).map((key) => ({
    key,
    before: before[key],
    after: after[key],
  }));
}
