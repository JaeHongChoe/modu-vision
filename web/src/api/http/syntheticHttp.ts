import type { SyntheticApi, SyntheticPreview } from '../synthetic';
import { countsOf } from '../../domain/synthesis';
import type { SynthesisSettings } from '../../domain/synthesis';
import type { SyntheticPreviewResponse } from '../generated';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;

export function createHttpSynthetic(http: Http): SyntheticApi {
  return {
    async createSyntheticPreview(projectId, request) {
      const r = await http.post<SyntheticPreviewResponse>(`${base(projectId)}/synthetic`, request);
      const out: SyntheticPreview = {
        id: r.id,
        synthetic: true,
        sourcePhotoId: r.sourcePhotoId,
        pasted: r.pasted,
        previewUrl: r.previewUrl,
        maskUrl: r.maskUrl,
        imageUrl: r.imageUrl,
        seed: r.settings.seed ?? request.seed,
      };
      return out;
    },
    async getSynthesisRecord(projectId, modelId) {
      // 결함 생성을 쓴 모델(패치·분할)의 결과 응답에 설정과 수가 있다. 다른 모델은 없다.
      const raw = await http.get<{
        synthesis?: SynthesisSettings | null;
        synthesisCounts?: unknown;
      }>(`${base(projectId)}/models/${encodeURIComponent(modelId)}/results`);
      return { synthesis: raw.synthesis ?? null, counts: countsOf(raw.synthesisCounts) };
    },
  };
}
