import type { PatchPrediction, PatchResultPhoto, PatchResults } from '../types';
import type { PatchCandidate } from '../inspection';
import { countsOf } from '../../domain/synthesis';

/** 실험용 패치 모델의 결과 응답 (docs/rebuild/patch-classification.md, backend/api/v2/patch_family.py) */
export interface ServerPatchResults {
  family: 'patch';
  modelId: string;
  task: PatchResults['task'];
  split: 'val' | 'test';
  usedForSelection: boolean;
  stale: boolean;
  threshold: number;
  total: number;
  missed: number;
  falseRejects: number;
  review: number;
  synthesis?: PatchResults['synthesis'];
  synthesisCounts?: unknown;
  photos: {
    name: string;
    split: 'val' | 'test';
    defective: boolean;
    score: number | null;
    verdict: 'OK' | 'NG' | 'REVIEW';
    truth?: string;
    prediction?: string;
    photoId?: string | null;
  }[];
}

/** 결과 응답이 실험용 패치 모델의 것인가 (같은 경로에서 기존 결과와 모양이 다르게 온다) */
export const isPatchResults = (raw: unknown): raw is ServerPatchResults =>
  typeof raw === 'object' && raw !== null && (raw as { family?: unknown }).family === 'patch';

export function patchResults(
  raw: ServerPatchResults,
  thumbnail: (photoId: string) => string,
): PatchResults {
  const photos: PatchResultPhoto[] = raw.photos.map((p) => ({
    name: p.name,
    split: p.split,
    defective: p.defective,
    score: p.score,
    verdict: p.verdict,
    ...(p.truth !== undefined ? { truth: p.truth } : {}),
    ...(p.prediction !== undefined ? { prediction: p.prediction } : {}),
    ...(p.photoId ? { photoId: p.photoId, thumbnailUrl: thumbnail(p.photoId) } : {}),
  }));
  return {
    modelId: raw.modelId,
    task: raw.task,
    split: raw.split,
    usedForSelection: raw.usedForSelection,
    stale: raw.stale,
    threshold: raw.threshold,
    total: raw.total,
    missed: raw.missed,
    falseRejects: raw.falseRejects,
    review: raw.review,
    photos,
    ...(raw.synthesis !== undefined ? { synthesis: raw.synthesis } : {}),
    ...(countsOf(raw.synthesisCounts) ? { synthesisCounts: countsOf(raw.synthesisCounts) } : {}),
  };
}

/** 새 사진 판정 응답이 패치 모델의 것인가: 위치 후보(candidates)가 있다 */
export const isPatchPrediction = (j: unknown): j is ServerPatchPrediction =>
  typeof j === 'object' && j !== null && Array.isArray((j as { candidates?: unknown }).candidates);

export interface ServerPatchPrediction {
  score: number | null;
  threshold?: number;
  verdict: 'OK' | 'NG' | 'REVIEW';
  verdictAtThreshold?: 'OK' | 'NG' | 'REVIEW';
  reason?: string | null;
  width?: number;
  height?: number;
  candidates: PatchCandidate[];
  heatmapOverlay?: string;
  processingMs?: number;
}

export function patchPrediction(j: ServerPatchPrediction): PatchPrediction {
  return {
    score: j.score,
    threshold: j.threshold ?? null,
    verdict: j.verdict,
    ...(j.verdictAtThreshold ? { verdictAtThreshold: j.verdictAtThreshold } : {}),
    reason: j.reason ?? null,
    width: j.width ?? null,
    height: j.height ?? null,
    candidates: j.candidates,
    heatmapOverlay: j.heatmapOverlay ?? null,
  };
}
