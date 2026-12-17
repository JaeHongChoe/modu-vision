import { ApiError, type TaskKind } from '../types';
import { friendlyMessage } from '../errors';
import { MIN_SCENES, sceneCount } from '../../domain/enhancement';
import type {
  EnhancementApi,
  EnhancementAudit,
  EnhancementComparison,
  EnhancementPhoto,
  EnhancementRecipe,
  RestorationJob,
  RestorationResults,
  RestorationScores,
  RestorationSettings,
  ResolvedRecipe,
} from '../enhancement';
import type { CatalogueModel } from '../training';

interface Deps {
  speedUp: number;
  /** 사진 복원이 아닌 프로젝트의 사진 (미리보기용) */
  photosOf(projectId: string): { id: string; name: string; url: string }[];
  taskOf(projectId: string): TaskKind;
  /** RealESRNet ONNX를 설치하지 않은 서버 (기본) */
  graphInstalled: boolean;
  /** 사진 쌍 복원 학습 환경이 없는 서버 */
  engineMissing: boolean;
  /** 복원 모델이 생기면 프로젝트 기록에 알린다 */
  finished(projectId: string): void;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const fail = (code: string, message = '') => new ApiError(code, friendlyMessage(code, message));
const W = 320;
const H = 200;

/** 합성 사진(가짜): 시험이 만든 값. 줄무늬 판 위에 둥근 부품 하나. */
function sampleSvg(seed: number): string {
  const x = 90 + (seed % 5) * 28;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" fill="#9a9a96"/><g stroke="#8a8a86" stroke-width="2">${Array.from({ length: 10 }, (_, i) => `<path d="M0 ${i * 22 + (seed % 7)}H${W}"/>`).join('')}</g><circle cx="${x}" cy="100" r="46" fill="#cfcfcb" stroke="#555" stroke-width="3"/><circle cx="${x}" cy="100" r="16" fill="#6d6d69"/></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

/** 파생 미리보기(가짜): 원본에 필터를 입히고 서버처럼 검은 표시 줄을 얹는다. */
function derivedSvg(original: string, method: string): string {
  const filter =
    method === 'illumination'
      ? 'brightness(1.35)'
      : method === 'denoise'
        ? 'blur(.6px)'
        : method === 'clahe'
          ? 'contrast(1.5)'
          : 'contrast(1.12) saturate(1.05)';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H + 18}" viewBox="0 0 ${W} ${H + 18}"><image href="${original}" width="${W}" height="${H}" style="filter:${filter}"/><rect y="${H}" width="${W}" height="18" fill="black"/><text x="3" y="${H + 13}" font-family="monospace" font-size="11" fill="white">ENHANCED / DERIVED</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

const range = (lo: number, hi: number) => [lo, hi];
const licence = (name: string, source: string | null) => ({ status: 'approved', name, source });

export function fakeEnhancementCatalogue(graphInstalled: boolean, engineMissing: boolean) {
  const rows: [string, string, Record<string, number[]>, Record<string, number>][] = [
    [
      'restoration',
      '사진 쌍 복원',
      { epochs: range(1, 50), learningRate: range(0.00001, 0.01) },
      { epochs: 8, learningRate: 0.001 },
    ],
    ['denoise', '잡음 제거', { strength: range(0, 16) }, { strength: 4 }],
    [
      'deblur',
      '흐림 보정',
      { sigma: range(0.3, 5), regularization: range(0.001, 1) },
      { sigma: 1, regularization: 0.02 },
    ],
    ['clahe', '국소 대비 보정', { clipLimit: range(0.5, 4) }, { clipLimit: 2 }],
    ['flat_field', '평탄장 보정', { referenceGrid: range(1, 255) }, {}],
    ['illumination', '조명 보정', { gamma: range(0.3, 3) }, { gamma: 0.7 }],
    [
      'sharpen',
      '선명화',
      { sigma: range(0.3, 5), strength: range(0, 2) },
      { sigma: 1, strength: 0.5 },
    ],
    ['bicubic', '바이큐빅 확대', { scale: range(2, 4) }, { scale: 2 }],
    ['lanczos', 'Lanczos 확대', { scale: range(2, 4) }, { scale: 2 }],
    ['realesrnet', 'RealESRNet 4배 확대', { scale: range(4, 4) }, { scale: 4 }],
  ];
  const models = rows.map(([model, displayName, ranges, defaults]): CatalogueModel => {
    const learned = model === 'realesrnet';
    const trainable = model === 'restoration' && !engineMissing;
    return {
      model,
      displayName,
      typicalUse: displayName,
      trainable,
      engineAvailable: learned ? graphInstalled : model === 'restoration' ? trainable : true,
      ranges,
      defaults,
      codeLicence: licence(model === 'restoration' ? 'MIT' : 'Apache-2.0', null),
      weightLicence: learned
        ? licence('BSD-3-Clause', 'https://huggingface.co/kornia/real_esrgan')
        : { status: 'none', name: null, source: null },
      pretrainedAvailable: learned && graphInstalled,
      pretrainedChoices: [learned],
      warmStart: false,
      augmentationLevels: null,
      measurement: null,
    };
  });
  return { task: 'image_enhancement', default: 'restoration', models };
}

const scores = (psnrDb: number, ssim: number, laplacianVariance: number): RestorationScores => ({
  psnrDb,
  ssim,
  laplacianVariance,
});

const counts = (missed: number, falseRejects: number, review: number, total = 17) => ({
  total,
  defects: 5,
  missed,
  falseRejects,
  review,
  meanMs: 8.4,
});

/** 방법마다 정해 둔 감사 결과: 미검이 늘어나는 것, 줄어드는 것, 같은 것, 새 미검만 있는 것 */
function auditOf(recipe: EnhancementRecipe, modelId: string): EnhancementAudit {
  const resolved = { ...recipe, scale: recipe.scale ?? 1, version: 1 } as unknown as ResolvedRecipe;
  const pair = (
    b: [number, number, number],
    a: [number, number, number],
    newMisses: number,
    recovered: number,
    changed: number,
  ): EnhancementComparison => ({
    before: counts(...b),
    after: counts(...a),
    newMisses,
    recoveredMisses: recovered,
    changed,
  });
  let validation: EnhancementComparison;
  let test: EnhancementComparison;
  let reason: string;
  let recommended = false;
  switch (recipe.method) {
    case 'clahe':
      validation = pair([0, 12, 1], [2, 10, 3], 2, 0, 5);
      test = pair([0, 12, 0], [1, 11, 2], 1, 0, 4);
      reason = 'missed_defects_increased';
      break;
    case 'sharpen':
      validation = pair([0, 12, 1], [0, 12, 1], 1, 1, 2);
      test = pair([0, 12, 0], [0, 12, 0], 0, 0, 0);
      reason = 'new_missed_defects';
      break;
    case 'realesrnet':
    case 'restoration':
      validation = pair([0, 12, 1], [0, 12, 0], 0, 0, 1);
      test = pair([0, 12, 0], [0, 12, 0], 0, 0, 0);
      reason = 'learned_enhancement_requires_review';
      break;
    case 'illumination':
    case 'deblur':
      validation = pair([1, 12, 0], [0, 11, 0], 0, 1, 2);
      test = pair([1, 12, 0], [1, 11, 0], 0, 0, 1);
      reason = 'frozen_cohort_improved';
      recommended = true;
      break;
    default:
      validation = pair([0, 12, 1], [0, 12, 1], 0, 0, 0);
      test = pair([0, 12, 0], [0, 12, 0], 0, 0, 0);
      reason = 'no_consistent_benefit';
  }
  return {
    modelId,
    recipe: resolved,
    validation,
    test,
    recommended,
    reason,
    warmupPerMethod: 1,
    device: { kind: 'cpu', provider: 'CPUExecutionProvider' },
    photoSizesVary: true,
  };
}

interface Job {
  projectId: string;
  settings: RestorationSettings;
  started: number;
  cancelled: boolean;
}

export function createFakeEnhancement(deps: Deps): EnhancementApi & {
  addSamples(projectId: string): number;
} {
  const own = new Map<string, EnhancementPhoto[]>();
  const recipes = new Map<string, ResolvedRecipe | null>();
  const jobs = new Map<string, Job>();
  const models = new Map<
    string,
    { id: string; createdAt: number; settings: RestorationSettings }[]
  >();
  let seq = 0;
  const DURATION = 2400;

  const photoUrl = (projectId: string, photoId: string): string | null => {
    const mine = own.get(projectId)?.find((p) => p.id === photoId);
    if (mine) return mine.thumbnailUrl;
    return deps.photosOf(projectId).find((p) => p.id === photoId)?.url ?? null;
  };
  const stateOf = (j: Job): RestorationJob['state'] => {
    if (j.cancelled) return 'stopped';
    const t = (Date.now() - j.started) * deps.speedUp;
    return t < 400 ? 'queued' : t < DURATION ? 'running' : 'done';
  };

  function finish(projectId: string, id: string, j: Job) {
    const list = models.get(projectId) ?? [];
    if (list.some((m) => m.id === id)) return;
    list.unshift({ id, createdAt: Math.floor(Date.now() / 1000), settings: j.settings });
    models.set(projectId, list);
    deps.finished(projectId);
  }

  return {
    addSamples(projectId) {
      const list = own.get(projectId) ?? [];
      const start = list.length;
      for (let i = 0; i < 12; i++) {
        const n = start + i + 1;
        const url = sampleSvg(n);
        list.push({
          id: `${projectId}-e${n}`,
          name: `scene-${String(n).padStart(2, '0')}.png`,
          thumbnailUrl: url,
          originalUrl: url,
          width: W,
          height: H,
        });
      }
      own.set(projectId, list);
      return 12;
    },

    async getEnhancementCatalogue() {
      await sleep(60 / deps.speedUp);
      return fakeEnhancementCatalogue(deps.graphInstalled, deps.engineMissing);
    },

    async listEnhancementPhotos(projectId) {
      await sleep(60 / deps.speedUp);
      if (deps.taskOf(projectId) === 'enhancement') return own.get(projectId) ?? [];
      return deps.photosOf(projectId).map((p) => ({
        id: p.id,
        name: p.name,
        thumbnailUrl: p.url,
        originalUrl: p.url,
        width: W,
        height: H,
      }));
    },

    async getEnhancementRecipe(projectId) {
      return recipes.get(projectId) ?? null;
    },

    async setEnhancementRecipe(projectId, recipe) {
      await sleep(80 / deps.speedUp);
      if (deps.taskOf(projectId) === 'enhancement') throw fail('unsupported_task');
      if (!recipe) {
        recipes.set(projectId, null);
        return null;
      }
      if (recipe.method === 'realesrnet' && !deps.graphInstalled)
        throw fail('enhancement_graph_unavailable');
      const task = deps.taskOf(projectId);
      if (
        ['bicubic', 'lanczos', 'realesrnet'].includes(recipe.method) &&
        (task === 'location' || task === 'segmentation')
      )
        throw fail('enhancement_geometry');
      const resolved = {
        ...recipe,
        scale: recipe.scale ?? 1,
        version: 1,
      } as unknown as ResolvedRecipe;
      recipes.set(projectId, resolved);
      return resolved;
    },

    async previewEnhancement(projectId, photoId, recipe) {
      await sleep(250 / deps.speedUp);
      const url = photoUrl(projectId, photoId);
      if (!url) throw fail('not_found');
      if (recipe.method === 'realesrnet' && !deps.graphInstalled)
        throw fail('enhancement_graph_unavailable');
      return {
        sourcePhotoId: photoId,
        originalUrl: url,
        enhancedUrl: derivedSvg(url, recipe.method),
        label: '화질 개선 · 파생 사진',
        recipe: { ...recipe, scale: recipe.scale ?? 1, version: 1 } as unknown as ResolvedRecipe,
      };
    },

    async startRestoration(projectId, settings) {
      await sleep(120 / deps.speedUp);
      if (deps.engineMissing) throw fail('enhancement_engine_unavailable');
      if (
        sceneCount(settings.pairs.map((p) => ({ ...p, lowPhotoId: p.lowPhotoId ?? null }))) <
        MIN_SCENES
      )
        throw fail('too_few_scenes');
      seq += 1;
      const id = `job_enhance_${String(seq).padStart(32, '0')}`;
      jobs.set(id, { projectId, settings, started: Date.now(), cancelled: false });
      return { id, state: 'queued', error: null };
    },

    async getRestorationJob(_projectId, jobId) {
      await sleep(40 / deps.speedUp);
      const j = jobs.get(jobId);
      if (!j) throw fail('not_found');
      const state = stateOf(j);
      if (state === 'done') finish(j.projectId, jobId, j);
      return { id: jobId, state, error: null };
    },

    async cancelRestorationJob(_projectId, jobId) {
      const j = jobs.get(jobId);
      if (!j) throw fail('not_found');
      if (stateOf(j) === 'done') throw fail('job_finished');
      j.cancelled = true;
      return { id: jobId, state: 'stopped', error: null };
    },

    async listRestorationModels(projectId) {
      await sleep(40 / deps.speedUp);
      return (models.get(projectId) ?? []).map((m) => ({
        id: m.id,
        createdAt: m.createdAt,
        splitCounts: { train: 4, val: 1, test: 1 },
      }));
    },

    async getRestorationResults(projectId, modelId): Promise<RestorationResults> {
      await sleep(60 / deps.speedUp);
      const m = (models.get(projectId) ?? []).find((x) => x.id === modelId);
      if (!m) throw fail('not_found');
      const before = scores(15.73, 0.6147, 229.26);
      const after = scores(26.33, 0.6805, 233.77);
      const photos = (['val', 'test'] as const).map((split, i) => ({
        split,
        highPhotoId: m.settings.pairs[i]?.highPhotoId ?? `high-${i}`,
        lowPhotoId: m.settings.pairs[i]?.lowPhotoId ?? null,
        before,
        after,
      }));
      return {
        modelId,
        val: { total: 1, before, after },
        test: { total: 1, before, after },
        photos,
        degradation: m.settings.degradation ?? null,
        epochs: m.settings.epochs,
      };
    },

    async auditEnhancement(projectId, modelId, recipe) {
      await sleep(500 / deps.speedUp);
      if (deps.taskOf(projectId) === 'enhancement') throw fail('unsupported_task');
      if (recipe.method === 'realesrnet' && !deps.graphInstalled)
        throw fail('enhancement_graph_unavailable');
      return auditOf(recipe, modelId);
    },
  };
}
