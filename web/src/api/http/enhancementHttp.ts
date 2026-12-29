import { ApiError } from '../types';
import { enhancement as M } from '../../messages.enhancement';
import type {
  EnhancementApi,
  EnhancementRecipe,
  EnhancementAudit,
  EnhancementComparison,
  EnhancementPhoto,
  EnhancementPreview,
  ResolvedRecipe,
  RestorationJob,
  RestorationModel,
  RestorationPhotoRow,
  RestorationResults,
  RestorationSplit,
} from '../enhancement';
import type {
  EnhancementAuditResponse,
  EnhancementPreviewResponse,
  EnhancementSettingResponse,
  EnhancementComparison as ServerComparison,
  JobResponse,
} from '../generated';
import type { TrainingCatalogue } from '../training';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;
const apiPath = (url: string) => url.replace(/^\/api\/v2/, '');

interface ServerPhoto {
  id: string;
  name: string;
  thumbnailUrl?: string;
  originalUrl?: string;
  width?: number;
  height?: number;
  split?: string | null;
  restorationSource?: EnhancementPhoto['restorationSource'];
}

const jobOf = (j: JobResponse): RestorationJob => ({
  id: j.id,
  state: j.state as RestorationJob['state'],
  error: j.error ?? null,
});

/** 서버는 생략한 매개변수에 기본값을 채운다. 직접 보낸 값은 모두 같아야 한다. */
function matchesRequest(recipe: EnhancementRecipe, response: EnhancementRecipe) {
  return (
    response != null &&
    (Object.keys(recipe) as (keyof EnhancementRecipe)[]).every(
      (key) => recipe[key] == null || JSON.stringify(recipe[key]) === JSON.stringify(response[key]),
    )
  );
}

const comparison = (c: ServerComparison): EnhancementComparison => ({
  before: c.before,
  after: c.after,
  changed: c.changed,
  newMisses: c.newMisses,
  recoveredMisses: c.recoveredMisses,
  changes: c.changes,
});

type Split = {
  total: number;
  before: RestorationSplit['before'];
  after: RestorationSplit['after'];
};

export function createHttpEnhancement(http: Http): EnhancementApi {
  return {
    getEnhancementCatalogue: (p) => http.get<TrainingCatalogue>(`${base(p)}/enhancement/catalogue`),

    async listEnhancementPhotos(projectId) {
      const out: EnhancementPhoto[] = [];
      let cursor: string | null = null;
      do {
        const q: string = cursor ? `&cursor=${enc(cursor)}` : '';
        const page: { items: ServerPhoto[]; nextCursor?: string | null } = await http.get(
          `${base(projectId)}/photos?limit=500${q}`,
        );
        for (const p of page.items)
          out.push({
            id: p.id,
            name: p.name,
            thumbnailUrl: http.url(apiPath(p.thumbnailUrl ?? '')),
            originalUrl: http.url(
              apiPath(p.originalUrl ?? `/api/v2${base(projectId)}/photos/${p.id}/original`),
            ),
            width: p.width ?? 0,
            height: p.height ?? 0,
            ...(p.split ? { split: p.split } : {}),
            ...(p.restorationSource ? { restorationSource: p.restorationSource } : {}),
          });
        cursor = page.nextCursor ?? null;
      } while (cursor);
      return out;
    },

    async getEnhancementRecipe(p) {
      const r = await http.get<EnhancementSettingResponse>(`${base(p)}/enhancement/recipe`);
      if (
        r.recipe !== null &&
        (!r.recipe ||
          !Object.hasOwn(M.methods, r.recipe.method) ||
          typeof r.recipe.name !== 'string')
      )
        throw new ApiError('enhancement_setting_invalid', M.recipeReadFailed);
      return r.recipe as ResolvedRecipe | null;
    },

    async setEnhancementRecipe(p, recipe, expectedRecipe) {
      const r = await http.json<EnhancementSettingResponse>(`${base(p)}/enhancement/recipe`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ recipe, expectedRecipe }),
      });
      if (recipe === null ? r.recipe !== null : !r.recipe || !matchesRequest(recipe, r.recipe))
        throw new ApiError('enhancement_setting_mismatch', M.recipeMismatch);
      return r.recipe as ResolvedRecipe | null;
    },

    async previewEnhancement(p, photoId, recipe) {
      const r = await http.post<EnhancementPreviewResponse>(`${base(p)}/enhancement/preview`, {
        photoId,
        recipe,
      });
      if (r.sourcePhotoId !== photoId || !matchesRequest(recipe, r.recipe))
        throw new ApiError('enhancement_preview_mismatch', M.previewMismatch);
      const out: EnhancementPreview = {
        sourcePhotoId: r.sourcePhotoId,
        originalUrl: http.url(apiPath(r.originalUrl)),
        enhancedUrl: r.enhancedUrl,
        label: r.label ?? '화질 개선 · 파생 사진',
        recipe: r.recipe as unknown as ResolvedRecipe,
      };
      return out;
    },

    async startRestoration(p, settings) {
      return jobOf(
        await http.create<JobResponse>('복원 학습이', `${base(p)}/enhancement/training`, settings),
      );
    },
    async getRestorationJob(p, jobId) {
      return jobOf(await http.get<JobResponse>(`${base(p)}/jobs/${enc(jobId)}`));
    },
    async cancelRestorationJob(p, jobId) {
      return jobOf(await http.post<JobResponse>(`${base(p)}/jobs/${enc(jobId)}/cancel`));
    },

    async listRestorationModels(p) {
      // 검사 프로젝트에서 kind를 생략하면 서버가 검사 모델만 돌려준다.
      const models = new Map<string, RestorationModel>();
      const limit = 100;
      for (let offset = 0; ; offset += limit) {
        const r = await http.get<{
          items: {
            id: string;
            family?: string | null;
            createdAt: number;
            splitCounts?: RestorationModel['splitCounts'];
          }[];
        }>(`${base(p)}/models?kind=restoration&limit=${limit}&offset=${offset}`);
        for (const m of r.items) {
          if (m.family === 'image_enhancement')
            models.set(m.id, {
              id: m.id,
              createdAt: m.createdAt,
              splitCounts: m.splitCounts ?? null,
            });
        }
        if (r.items.length < limit) return [...models.values()];
      }
    },

    async getRestorationResults(p, modelId) {
      const r = await http.get<{
        modelId: string;
        trainingOptions?: {
          degradation?: RestorationResults['degradation'];
          epochs?: number;
        } | null;
        restorationMetrics?: { val?: Split; test?: Split } | null;
        restorationPhotos?: RestorationPhotoRow[] | null;
      }>(`${base(p)}/models/${enc(modelId)}/results`);
      return {
        modelId: r.modelId,
        val: r.restorationMetrics?.val ?? null,
        test: r.restorationMetrics?.test ?? null,
        photos: r.restorationPhotos ?? [],
        degradation: r.trainingOptions?.degradation ?? null,
        epochs: r.trainingOptions?.epochs ?? null,
      };
    },

    async auditEnhancement(p, modelId, recipe) {
      const r = await http.post<EnhancementAuditResponse>(
        `${base(p)}/models/${enc(modelId)}/enhancement/audit`,
        recipe,
      );
      if (r.modelId !== modelId || !matchesRequest(recipe, r.recipe))
        throw new ApiError('enhancement_audit_mismatch', M.impactMismatch);
      const out: EnhancementAudit = {
        modelId: r.modelId,
        recipe: r.recipe as unknown as ResolvedRecipe,
        validation: comparison(r.validation),
        test: comparison(r.test),
        warmupPerMethod: r.warmupPerMethod,
        device: r.device,
        photoSize: r.photoSize,
        photoSizesVary: r.photoSizesVary,
        recommended: r.recommended,
        reason: r.reason,
      };
      return out;
    },
  };
}
