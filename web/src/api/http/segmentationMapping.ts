import { readinessReason } from '../errors';
import type { MaskInfo, SegmentationReadiness, SegmentationResults } from '../segmentation';
import type { Photo, SegmentationDataset } from '../types';
import type { SegmentationCounts, SegmentationServerPhoto } from './serverTypes';

export function maskInfo(p: SegmentationServerPhoto): MaskInfo {
  return {
    revision: p.revision,
    reviewed: p.reviewed,
    classes: p.maskClasses,
    width: p.width,
    height: p.height,
    maskUrl: p.maskUrl,
    ...(p.labelMeUrl ? { labelMeUrl: p.labelMeUrl } : {}),
  };
}

export function segmentationReadiness(c: SegmentationCounts): SegmentationReadiness {
  return {
    ready: c.ready,
    code: c.code,
    reason: readinessReason(c.code, c.reason),
    warnings: c.warnings,
    reviewed: c.reviewed,
    total: c.total,
    photosPerClass: c.photosPerClass,
    train: c.train,
    val: c.val,
    test: c.test,
  };
}

export function segmentationPhoto(p: SegmentationServerPhoto): Photo {
  return {
    id: p.id,
    file: p.name,
    url: p.thumbnailUrl,
    original: { url: p.originalUrl, width: p.width, height: p.height },
  };
}

export function segmentationDataset(
  items: SegmentationServerPhoto[],
  counts: SegmentationCounts,
): SegmentationDataset {
  return {
    kind: 'segmentation',
    classes: Object.keys(counts.photosPerClass),
    photos: items.map(segmentationPhoto),
    masks: Object.fromEntries(items.map((p) => [p.id, maskInfo(p)])),
    readiness: segmentationReadiness(counts),
  };
}

/**
 * 결과 사진에는 섬네일·크게 보기·정답 마스크 주소가 없다. 사진 id로 같은 프로젝트의 경로를 만든다.
 * (정답 마스크는 지금의 마스크이므로 학습 뒤에 고쳤다면 stale일 때 화면이 알린다.)
 */
export function segmentationResults(
  raw: SegmentationResults,
  url: (photoId: string, kind: 'thumbnail' | 'preview' | 'mask') => string,
): SegmentationResults {
  return {
    ...raw,
    photos: raw.photos.map((p) => ({
      ...p,
      // 서버가 준 예측 마스크 주소는 그대로 쓴다 (원본 좌표의 비율을 유지한 투명 PNG).
      thumbnailUrl: url(p.photoId, 'thumbnail'),
      previewUrl: url(p.photoId, 'preview'),
      maskUrl: url(p.photoId, 'mask'),
    })),
  };
}
