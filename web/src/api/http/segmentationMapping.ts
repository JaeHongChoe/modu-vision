import { annotatedPhoto } from './mapping';
import { readinessReason } from '../errors';
import type { MaskInfo, SegmentationReadiness, SegmentationResults } from '../segmentation';
import type { Photo, SegmentationDataset } from '../types';
import type { SegmentationCounts, SegmentationServerPhoto } from './serverTypes';

export function maskInfo(p: SegmentationServerPhoto): MaskInfo {
  return {
    revision: p.revision,
    reviewed: p.reviewed,
    classes: p.maskClasses,
    ...(p.defectPixels ? { defectPixels: p.defectPixels } : {}),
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
  return annotatedPhoto(p);
}

export function segmentationDataset(
  items: SegmentationServerPhoto[],
  counts: SegmentationCounts,
  duplicateCount?: number,
): SegmentationDataset {
  return {
    kind: 'segmentation',
    ...(duplicateCount === undefined ? {} : { duplicateCount }),
    classes: Object.keys(counts.photosPerClass),
    photos: items.map(segmentationPhoto),
    masks: Object.fromEntries(items.map((p) => [p.id, maskInfo(p)])),
    readiness: segmentationReadiness(counts),
  };
}

/**
 * 모델의 학습 입력 기록이 있으면 사진과 마스크를 모두 그 기록에서 읽는다.
 * 예전 기록만 지금 편집하는 마스크를 구분해 보여 준다.
 */
export function segmentationResults(
  raw: SegmentationResults,
  url: (photoId: string, kind: 'thumbnail' | 'preview' | 'mask' | 'original') => string,
  canExport = false,
): SegmentationResults {
  return {
    ...raw,
    photos: raw.photos.map((p) => ({
      ...p,
      // 서버가 준 예측 마스크 주소는 그대로 쓴다 (원본 좌표의 비율을 유지한 투명 PNG).
      thumbnailUrl: url(p.photoId, 'thumbnail'),
      previewUrl: url(p.photoId, 'preview'),
      maskUrl: url(p.photoId, 'mask'),
      ...(raw.manifestDigest && canExport ? { originalUrl: url(p.photoId, 'original') } : {}),
    })),
  };
}
