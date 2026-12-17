import type { PatchPrediction, PatchResultPhoto, PatchResults } from '../types';
import type { PatchCandidate } from '../inspection';
import { countsOf } from '../../domain/synthesis';

/** 실험용 패치 모델의 결과 응답 (docs/rebuild/patch-classification.md, backend/api/v2/patch_family.py) */
export interface ServerPatchResults {
  family: 'patch';
  evaluationFacts?: PatchResults['evaluationFacts'];
  modelId: string;
  manifestDigest?: string | null;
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
    width?: number | null;
    height?: number | null;
    heatmapUrl?: string | null;
    candidates?: PatchCandidate[] | null;
  }[];
}

/** 결과 응답이 실험용 패치 모델의 것인가 (같은 경로에서 기존 결과와 모양이 다르게 온다) */
export const isPatchResults = (raw: unknown): raw is ServerPatchResults =>
  typeof raw === 'object' && raw !== null && (raw as { family?: unknown }).family === 'patch';

export function patchResults(
  raw: ServerPatchResults,
  photoUrl: (photoId: string, kind: 'thumbnail' | 'original' | 'preview') => string,
  canExport = false,
  heatmap?: (key: string) => string,
): PatchResults {
  const photos: PatchResultPhoto[] = raw.photos.map((p) => {
    const item: PatchResultPhoto = {
      name: p.name,
      split: p.split,
      defective: p.defective,
      score: p.score,
      verdict: p.verdict,
      ...(p.truth != null ? { truth: p.truth } : {}),
      ...(p.prediction != null ? { prediction: p.prediction } : {}),
    };
    if (!p.photoId || (!raw.manifestDigest && raw.stale)) return item;
    item.photoId = p.photoId;
    item.thumbnailUrl = photoUrl(p.photoId, 'thumbnail');
    // 위치는 당시 사진과 크기를 모두 확인할 수 있을 때만 표시한다.
    if (!raw.manifestDigest || !p.width || !p.height || p.width < 1 || p.height < 1) return item;
    item.evidence = {
      id: p.photoId,
      file: p.name,
      url: item.thumbnailUrl,
      preview: photoUrl(p.photoId, 'preview'),
      original: {
        url: photoUrl(p.photoId, canExport ? 'original' : 'preview'),
        width: p.width,
        height: p.height,
      },
    };
    if (p.candidates) item.candidates = p.candidates;
    const key = p.heatmapUrl?.match(/\/heatmaps\/([a-f0-9]{64})$/)?.[1];
    // 서버 문자열을 그대로 열지 않고 조회한 프로젝트·모델의 경로만 쓴다.
    if (key && heatmap) item.heatmapUrl = heatmap(key);
    return item;
  });
  return {
    modelId: raw.modelId,
    task: raw.task,
    split: raw.split,
    usedForSelection: raw.usedForSelection,
    stale: raw.stale,
    threshold: raw.threshold,
    total: raw.total,
    evaluationFacts: raw.evaluationFacts,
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
