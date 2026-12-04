import type { PatchCandidate } from '../inspection';
import type { PatchPrediction, PatchResultPhoto, PatchResults, TaskKind } from '../types';
import { photoDataUrl } from './photoArt';

/** 가짜 패치 모델의 원본 사진 크기 (후보 좌표의 기준) */
export const PATCH_W = 480;
export const PATCH_H = 320;

const hash = (n: number) => (Math.imul(n ^ 0x9e3779b9, 2654435761) >>> 0) % 1000;

/** 사진 번호로 정하는 위치 후보 (불합격 사진에만 있다) */
export function fakeCandidates(seed: number): PatchCandidate[] {
  const x = 40 + (hash(seed) % 260);
  const y = 40 + (hash(seed + 1) % 160);
  return [
    { x, y, width: 90, height: 56, area: 3800, peakScore: 0.91 },
    { x: (x + 150) % 360, y: (y + 90) % 240, width: 48, height: 40, area: 1400, peakScore: 0.74 },
  ];
}

/** 점수 분포를 사진 위에 색칠한 합성 사진 (서버의 heatmapOverlay처럼 data 주소) */
export function fakeHeatmap(seed: number, candidates: readonly PatchCandidate[]): string {
  const photo = photoDataUrl({ kind: 'plate', seed });
  const tint = candidates
    .map(
      (c) =>
        `<rect x="${c.x}" y="${c.y}" width="${c.width}" height="${c.height}" fill="#ff3b30" opacity=".35"/>`,
    )
    .join('');
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${PATCH_W} ${PATCH_H}"><image href="${photo}" width="${PATCH_W}" height="${PATCH_H}" preserveAspectRatio="none"/>${tint}</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

/** 새 사진 한 장: 파일 크기로 점수를 정한다. 자동 합격을 보류하므로 불합격이 아니면 재검이다. */
export function fakePatchPrediction(size: number): { prediction: PatchPrediction; seed: number } {
  const seed = 3000 + (size % 999);
  const score = 0.3 + (hash(size) % 65) / 100;
  const threshold = 0.5;
  const flagged = score >= threshold;
  const candidates = flagged ? fakeCandidates(seed) : [];
  return {
    seed,
    prediction: {
      score,
      threshold,
      verdict: flagged ? 'NG' : 'REVIEW',
      verdictAtThreshold: flagged ? 'NG' : 'OK',
      reason: flagged ? null : 'automatic_pass_suspended',
      width: PATCH_W,
      height: PATCH_H,
      candidates,
      heatmapOverlay: fakeHeatmap(seed, candidates),
    },
  };
}

/** 결과 화면의 판정한 사진: 서버처럼 결과 목록에는 후보와 점수 분포가 없다 */
export function fakePatchResults(task: TaskKind, names: readonly string[]): PatchResults {
  const kind =
    task === 'location' ? 'detection' : task === 'segmentation' ? 'segmentation' : 'classification';
  const photos: PatchResultPhoto[] = names.slice(0, 14).map((name, i) => {
    const defective = i % 3 === 0;
    const score = defective ? (i % 2 === 0 ? 0.82 : 0.41) : i % 5 === 1 ? 0.57 : 0.12;
    const verdict = score >= 0.5 ? 'NG' : 'REVIEW';
    return {
      name,
      split: i < 4 ? 'val' : 'test',
      defective,
      score,
      verdict,
      ...(kind === 'classification'
        ? { truth: defective ? '불량' : '양품', prediction: verdict === 'NG' ? '불량' : '양품' }
        : {}),
    };
  });
  const test = photos.filter((p) => p.split === 'test');
  const use = test.length > 0 ? test : photos;
  return {
    modelId: 'fake-patch-model',
    task: kind,
    split: test.length > 0 ? 'test' : 'val',
    usedForSelection: test.length === 0,
    stale: false,
    threshold: 0.5,
    total: use.length,
    missed: use.filter((p) => p.defective && p.verdict === 'OK').length,
    falseRejects: use.filter((p) => !p.defective && p.verdict === 'NG').length,
    review: use.filter((p) => p.verdict === 'REVIEW').length,
    photos: photos.filter((p) => use.includes(p)),
  };
}
