import type {
  EnhancementAudit,
  EnhancementComparison,
  EnhancementMethod,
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
    if (p.integer && !Number.isInteger(v)) return `${label}은(는) 정수로 입력하십시오.`;
    const r = rangeOf(model, p.key);
    if (r && (v < r[0] || v > r[1] || (p.exclusiveMin && v <= r[0])))
      return `${label}은(는) ${p.exclusiveMin ? `${r[0]} 초과` : `${r[0]} 이상`} ${r[1]} 이하로 입력하십시오.`;
  }
  if (draft.method === 'flat_field') {
    const g = draft.grid.map((x) => (x.trim() === '' ? NaN : Number(x)));
    if (g.some((x) => !Number.isFinite(x) || x < 1 || x > 255))
      return '교정 밝기 9칸을 모두 1~255 사이의 숫자로 입력하십시오.';
  }
  if (draft.method === 'restoration' && !draft.modelId) return '사용할 복원 모델을 고르십시오.';
  return null;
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

export const sceneKey = (scene: string): string => scene.trim().toLowerCase();

export function sceneCount(pairs: readonly PairDraft[]): number {
  return new Set(pairs.map((p) => sceneKey(p.scene)).filter(Boolean)).size;
}

/** 서버 규칙(split_pairs, RestorationTraining)에 걸릴 것을 학습 전에 알린다. */
export function pairProblems(mode: PairMode, pairs: readonly PairDraft[]): string[] {
  const out: string[] = [];
  if (pairs.length > MAX_PAIRS) out.push(`쌍은 ${MAX_PAIRS}개까지 쓸 수 있습니다.`);
  if (pairs.some((p) => !p.scene.trim())) out.push('장면 이름이 비어 있는 쌍이 있습니다.');
  if (mode === 'real') {
    if (pairs.some((p) => !p.lowPhotoId)) out.push('모든 쌍에 입력(나쁜) 사진이 필요합니다.');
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

export function impactRows(c: EnhancementComparison): ImpactRow[] {
  const get = (k: 'missed' | 'falseRejects' | 'review') => ({
    before: c.before[k] ?? 0,
    after: c.after[k] ?? 0,
  });
  return (['missed', 'falseRejects', 'review'] as const).map((id) => {
    const v = get(id);
    return { id, ...v, direction: dir(v.before, v.after) };
  });
}

export type NotRecommendedWhy =
  'missed_increased' | 'new_misses' | 'learned' | 'no_benefit' | 'server_declined';

export interface ImpactReading {
  recommended: boolean;
  /** 추천하지 않는 이유. 서버가 추천이라고 해도 미검이 늘었으면 화면이 막고 그 사실을 알린다. */
  why: NotRecommendedWhy | null;
  /** 서버 값과 화면의 판단이 다르다 (서버가 추천인데 미검이 늘어 있다) */
  contradiction: boolean;
}

/** 미검이 한 건이라도 늘거나 새로 놓친 불량이 있으면 어떤 경우에도 추천으로 보이지 않는다. */
export function readImpact(a: EnhancementAudit): ImpactReading {
  const splits = [a.validation, a.test];
  const missedUp = splits.some((s) => (s.after.missed ?? 0) > (s.before.missed ?? 0));
  const newMisses = splits.some((s) => s.newMisses > 0);
  const byServer: NotRecommendedWhy | null =
    a.reason === 'missed_defects_increased'
      ? 'missed_increased'
      : a.reason === 'new_missed_defects'
        ? 'new_misses'
        : a.reason === 'learned_enhancement_requires_review'
          ? 'learned'
          : a.reason === 'no_consistent_benefit'
            ? 'no_benefit'
            : a.recommended
              ? null
              : 'server_declined';
  const own: NotRecommendedWhy | null = missedUp
    ? 'missed_increased'
    : newMisses
      ? 'new_misses'
      : null;
  const why = own ?? byServer;
  const recommended = a.recommended && why === null;
  return { recommended, why, contradiction: a.recommended && own !== null };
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
