import type {
  MaskEdit,
  MaskInfo,
  SegmentationPhoto,
  SegmentationPrediction,
  SegmentationReadiness,
  SegmentationRegion,
  SegmentationResults,
  SegmentationVerdict,
} from '../segmentation';
import { ApiError, type Photo, type SegmentationDataset } from '../types';
import { applyStroke, emptyRaster, pixelsPerClass, replay, type Raster } from '../../domain/mask';
import { segResult as R } from '../../messages';
import { encodePng, pngDataUrl } from './png';
import { photoDataUrl, rng, type PlateDefect } from './photoArt';
import type { PhotoFactory } from './sampleData';

/** 가짜 사진의 크기 (원본 픽셀) */
export const FAKE_W = 320;
export const FAKE_H = 240;
export const FAKE_CLASSES = ['균열', '휨'];

export interface MaskState {
  raster: Raster;
  palette: string[];
}

const urlOf = (m: MaskState) =>
  pngDataUrl(encodePng(m.raster.width, m.raster.height, 1, m.raster.data));

export function infoOf(m: MaskState, revision: number, reviewed: boolean): MaskInfo {
  return {
    revision,
    reviewed,
    classes: m.palette,
    defectPixels: pixelsPerClass(m.raster, m.palette),
    width: m.raster.width,
    height: m.raster.height,
    maskUrl: urlOf(m),
  };
}

export function readinessOf(
  ds: SegmentationDataset,
  masks: Map<string, MaskState>,
): SegmentationReadiness {
  const checked = ds.photos.filter((p) => ds.masks[p.id]?.reviewed);
  const per: Record<string, number> = Object.fromEntries(ds.classes.map((c) => [c, 0]));
  for (const p of checked) {
    const m = masks.get(p.id);
    if (!m) continue;
    for (const c of Object.keys(pixelsPerClass(m.raster, m.palette))) per[c] = (per[c] ?? 0) + 1;
  }
  const any = Object.values(per).some((n) => n > 0);
  const ready = checked.length >= 10 && any;
  const val = Math.max(1, Math.round(checked.length * 0.15));
  return {
    ready,
    code: ready ? null : 'not_enough_masks',
    reason: ready ? null : '사진 10장 이상을 확인하고 불량 영역을 표시하세요.',
    warnings: Object.entries(per)
      .filter(([, n]) => n < 15)
      .map(([cls, count]) => ({ cls, count })),
    reviewed: checked.length,
    total: ds.photos.length,
    photosPerClass: per,
    train: Math.max(0, checked.length - 2 * val),
    val,
    test: val,
  };
}

/** 샘플: 브래킷 사진 14장 중 앞의 10장을 확인한 상태 (8장에 결함 마스크, 2장은 결함 없음) */
export function buildSegmentationSample(
  f: PhotoFactory,
  masks: Map<string, MaskState>,
): SegmentationDataset {
  const r = rng(321);
  const photos: Photo[] = [];
  const maskInfos: Record<string, MaskInfo> = {};
  for (let i = 0; i < 14; i++) {
    const defects: PlateDefect[] = [];
    if (i % 5 !== 4) {
      const t = i % 2 === 0 ? '긁힘' : '찍힘';
      defects.push({
        t,
        x: 22 + Math.round(r() * 40),
        y: 24 + Math.round(r() * 36),
        w: 14 + Math.round(r() * 10),
        h: 8 + Math.round(r() * 8),
      });
    }
    const base = f.make({ kind: 'plate', seed: 1900 + i, defects });
    const photo: Photo = {
      ...base,
      original: {
        url: photoDataUrl({ kind: 'plate', seed: 1900 + i, defects }),
        width: FAKE_W,
        height: FAKE_H,
      },
    };
    photos.push(photo);
    const raster = emptyRaster(FAKE_W, FAKE_H);
    const palette: string[] = [];
    if (i < 10) {
      for (const d of defects) {
        const cls = i % 2 === 0 ? '균열' : '휨';
        if (!palette.includes(cls)) palette.push(cls);
        const x0 = Math.round((d.x / 100) * FAKE_W);
        const y0 = Math.round((d.y / 100) * FAKE_H);
        const x1 = Math.round(((d.x + d.w) / 100) * FAKE_W);
        const y1 = Math.round(((d.y + d.h) / 100) * FAKE_H);
        applyStroke(raster, palette, {
          kind: 'polygon',
          cls,
          points: [
            [x0, y0],
            [x1, y0 + 4],
            [x1 - 6, y1],
            [x0 + 2, y1 - 3],
          ],
        });
      }
    }
    const m: MaskState = { raster, palette };
    masks.set(photo.id, m);
    maskInfos[photo.id] = infoOf(m, 0, i < 10);
  }
  const ds: SegmentationDataset = {
    kind: 'segmentation',
    photos,
    classes: [...FAKE_CLASSES],
    masks: maskInfos,
    readiness: undefined as unknown as SegmentationReadiness,
  };
  ds.readiness = readinessOf(ds, masks);
  return ds;
}

export const emptySegmentation = (): SegmentationDataset => ({
  kind: 'segmentation',
  photos: [],
  classes: [...FAKE_CLASSES],
  masks: {},
  readiness: {
    ready: false,
    code: 'not_enough_masks',
    reason: '사진 10장 이상을 확인하고 불량 영역을 표시하세요.',
    warnings: [],
    reviewed: 0,
    total: 0,
    photosPerClass: Object.fromEntries(FAKE_CLASSES.map((c) => [c, 0])),
    train: 0,
    val: 0,
    test: 0,
  },
});

/** 마스크를 저장한다 (서버처럼 revision이 다르면 충돌). 바뀐 데이터셋과 마스크 정보를 돌려준다. */
export function saveFakeMask(
  ds: SegmentationDataset,
  masks: Map<string, MaskState>,
  photoId: string,
  edit: MaskEdit,
): { dataset: SegmentationDataset; mask: MaskInfo } {
  const info = ds.masks[photoId];
  const current = masks.get(photoId);
  if (!info || !current) throw new ApiError('not_found', '사진을 찾을 수 없습니다.');
  if (info.revision !== edit.revision) throw new ApiError('revision_conflict', R.groupBody.missed);
  const unknown = edit.strokes.find((s) => s.cls !== null && !ds.classes.includes(s.cls));
  if (unknown) throw new ApiError('invalid_mask_class', 'invalid');
  const base =
    edit.base === 'current' ? current : { raster: emptyRaster(FAKE_W, FAKE_H), palette: [] };
  const next = replay(base.raster, base.palette, edit.strokes);
  masks.set(photoId, { raster: next.raster, palette: next.palette });
  const mask = infoOf(masks.get(photoId) as MaskState, edit.revision + 1, edit.reviewed);
  if (edit.strokes.length && !Object.keys(mask.defectPixels ?? {}).length) mask.reviewed = false;
  const dataset: SegmentationDataset = { ...ds, masks: { ...ds.masks, [photoId]: mask } };
  dataset.readiness = readinessOf(dataset, masks);
  return { dataset, mask };
}

/* ---------- 결과 ---------- */
const FLOOR = (t: number) => Math.min(t, Math.max(0.3, t - 0.2));

function verdictOf(score: number, t: number): SegmentationVerdict {
  if (score === 0) return 'OK';
  if (score >= t) return 'NG';
  if (score >= FLOOR(t)) return 'REVIEW';
  return 'OK';
}

const region = (
  cls: string,
  x: number,
  y: number,
  w: number,
  h: number,
  confidence?: number,
): SegmentationRegion => ({
  cls,
  x,
  y,
  w,
  h,
  area: Math.round(w * h * 0.7),
  ...(confidence === undefined ? {} : { confidence }),
});

/** 서버에 예측 마스크 기록이 없는 사진 (이전에 학습한 모델의 결과) */
const LEGACY_ROW = 1;

/** 시험·검증 사진 여덟 장의 고정 결과. 독립 시험의 불량 하나를 놓친 상태라 자동 합격이 보류된다. */
export function buildFakeSegmentationResults(
  ds: SegmentationDataset,
  masks: Map<string, MaskState>,
  threshold: number,
  stale: boolean,
): SegmentationResults {
  const checked = ds.photos.filter((p) => ds.masks[p.id]?.reviewed);
  const script: { split: 'val' | 'test'; defective: boolean; score: number }[] = [
    { split: 'val', defective: true, score: 0.88 },
    { split: 'val', defective: false, score: 0.04 },
    { split: 'test', defective: true, score: 0.93 },
    { split: 'test', defective: true, score: 0.52 },
    { split: 'test', defective: true, score: 0.18 },
    { split: 'test', defective: false, score: 0.07 },
    { split: 'test', defective: false, score: 0.71 },
    { split: 'test', defective: false, score: 0.45 },
  ];
  const rows = script.slice(0, Math.min(script.length, Math.max(0, checked.length))).map((s, i) => {
    const photo = checked[i] as Photo;
    const m = masks.get(photo.id);
    const cls = (m?.palette[0] ?? '균열') as string;
    const miss = s.defective && s.score < threshold;
    const row = {
      photoId: photo.id,
      name: photo.file,
      split: s.split,
      defective: s.defective,
      score: s.score,
      verdictAtThreshold: verdictOf(s.score, threshold),
      verdict: verdictOf(s.score, threshold),
      perClass: {
        [cls]: {
          found: s.defective && !miss ? 1 : 0,
          missed: s.defective && (miss || s.score < 0.6) ? 1 : 0,
          false:
            !s.defective && s.score >= FLOOR(threshold) ? 1 : s.defective && s.score > 0.8 ? 1 : 0,
          intersection: s.defective && !miss ? 900 : 0,
          union: s.defective ? 1800 : s.score >= FLOOR(threshold) ? 600 : 0,
        },
      },
      missedRegions: s.defective && s.score < 0.6 ? [region(cls, 60 + i * 6, 70, 46, 28)] : [],
      falseRegions:
        !s.defective && s.score >= FLOOR(threshold)
          ? [region(cls, 150, 90 + i * 3, 38, 26, s.score)]
          : s.defective && s.score > 0.8
            ? [region(cls, 210, 150, 30, 20, 0.64)]
            : [],
    } satisfies SegmentationPhoto;
    return row;
  });
  const val = rows.filter((r) => r.split === 'val' && r.defective).map((r) => r.score);
  const floor = FLOOR(threshold);
  const falsePasses = val.filter((v) => v === 0 || v < floor).length;
  let allow = val.length > 0 && falsePasses === 0;
  const independent = rows.filter((r) => r.split === 'test');
  if (independent.some((r) => r.defective && verdictOf(r.score, threshold) === 'OK')) allow = false;
  for (const r of rows) {
    r.verdict = r.verdictAtThreshold === 'OK' && !allow ? 'REVIEW' : r.verdictAtThreshold;
  }
  const perClass: SegmentationResults['perClass'] = Object.create(null);
  for (const r of independent)
    for (const [c, v] of Object.entries(r.perClass)) {
      const t = (perClass[c] ??= {
        found: 0,
        missed: 0,
        false: 0,
        intersection: 0,
        union: 0,
        pixelIoU: null,
      });
      t.found += v.found;
      t.missed += v.missed;
      t.false += v.false;
      t.intersection += v.intersection;
      t.union += v.union;
    }
  for (const v of Object.values(perClass)) v.pixelIoU = v.union ? v.intersection / v.union : null;
  return {
    modelId: 'fake-model',
    stale,
    threshold,
    passEvidence: {
      defectiveValidationPhotos: val.length,
      falsePasses,
      zeroMissUpper95AtFixedThreshold: allow && val.length ? 1 - 0.05 ** (1 / val.length) : null,
      allowAutomaticPass: allow,
    },
    perClass,
    photos: rows.map((r, i) => ({
      ...r,
      // 서버처럼 사진별 예측 마스크와 정답에 맞은 영역을 준다 (이전 학습처럼 둘째 사진은 기록 없음).
      width: FAKE_W,
      height: FAKE_H,
      maskClasses: ds.masks[r.photoId]?.classes ?? [],
      predictionUrl: i === LEGACY_ROW ? null : predictionPng(r),
      foundRegions:
        i === LEGACY_ROW
          ? null
          : r.defective && r.verdictAtThreshold !== 'OK'
            ? [region(Object.keys(r.perClass)[0] ?? '균열', 70 + i * 5, 72, 50, 30, r.score)]
            : [],
      thumbnailUrl: checked.find((p) => p.id === r.photoId)?.url as string,
      previewUrl: checked.find((p) => p.id === r.photoId)?.original?.url as string,
      maskUrl: ds.masks[r.photoId]?.maskUrl as string,
    })),
  };
}

/** 새 사진 판정: 파일 크기로 고른 영역 하나를 칠해서 보여 준다. */
export function fakeSegmentationPrediction(
  size: number,
  threshold: number,
): SegmentationPrediction {
  const x = 40 + (size % 120);
  const y = 50 + (size % 90);
  const w = 60;
  const h = 34;
  const confidence = 0.5 + (size % 45) / 100;
  const pixels = new Uint8ClampedArray(FAKE_W * FAKE_H * 4);
  for (let yy = y; yy < y + h; yy++)
    for (let xx = x; xx < x + w; xx++) pixels.set([229, 72, 77, 155], (yy * FAKE_W + xx) * 4);
  const verdict = verdictOf(confidence, threshold);
  return {
    width: FAKE_W,
    height: FAKE_H,
    regions: [region('균열', x, y, w, h, confidence)],
    threshold,
    verdictAtThreshold: verdict,
    verdict,
    overlayUrl: pngDataUrl(encodePng(FAKE_W, FAKE_H, 4, pixels)),
  };
}

/** 내려받기: 서버처럼 원본 좌표의 인덱스 PNG, 또는 같은 값 영역을 사각형으로 적은 LabelMe JSON */
export function exportFakeMask(
  state: MaskState,
  name: string,
  format: 'png' | 'labelme',
): { blob: Blob; filename: string } {
  const { width, height, data } = state.raster;
  const stem = name.replace(/\.[^./]+$/, '');
  if (format === 'png')
    return {
      blob: new Blob([encodePng(width, height, 1, data) as BlobPart], { type: 'image/png' }),
      filename: `${stem}.mask.png`,
    };
  const boxes = new Map<number, [number, number, number, number]>();
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const v = data[y * width + x] as number;
      if (v === 0) continue;
      const b = boxes.get(v) ?? [x, y, x, y];
      b[0] = Math.min(b[0], x);
      b[1] = Math.min(b[1], y);
      b[2] = Math.max(b[2], x + 1);
      b[3] = Math.max(b[3], y + 1);
      boxes.set(v, b);
    }
  const shapes = [...boxes].map(([v, [x0, y0, x1, y1]]) => ({
    label: state.palette[v - 1] ?? String(v),
    points: [
      [x0, y0],
      [x1, y1],
    ],
    shape_type: 'rectangle',
    flags: {},
  }));
  const json = {
    version: '5.5.0',
    flags: {},
    shapes,
    imagePath: name,
    imageData: null,
    imageWidth: width,
    imageHeight: height,
  };
  return {
    blob: new Blob([JSON.stringify(json)], { type: 'application/json' }),
    filename: `${stem}.json`,
  };
}

/** 결과 사진의 예측 마스크: 점수가 기준에 닿으면 영역 하나를 칠한 투명 PNG */
function predictionPng(row: { score: number; defective: boolean }): string | null {
  if (row.score < 0.3)
    return pngDataUrl(encodePng(FAKE_W, FAKE_H, 4, new Uint8ClampedArray(FAKE_W * FAKE_H * 4)));
  const pixels = new Uint8ClampedArray(FAKE_W * FAKE_H * 4);
  const x = 70;
  const y = 72;
  for (let yy = y; yy < y + 30; yy++)
    for (let xx = x; xx < x + 50; xx++) pixels.set([47, 129, 247, 150], (yy * FAKE_W + xx) * 4);
  return pngDataUrl(encodePng(FAKE_W, FAKE_H, 4, pixels));
}
