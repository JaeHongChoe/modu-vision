import type { Annotation, Dataset, Photo } from '../types';
import type { MaskEdit } from '../segmentation';
import type { LabelDraft } from '../labelDrafts';
import type { FakeDraftHost } from './labelDrafts';
import type { MaskState } from './segmentation';

interface Record {
  dataset: Dataset;
  masks: Map<string, MaskState>;
}

/** 가짜 자료(검출 박스는 백분율, 영역은 래스터)를 초안 어댑터가 쓰는 원본 픽셀 모양으로 옮긴다. */
export function fakeDraftHost(deps: {
  record: (p: string) => Record;
  saveAnnotation: (p: string, photo: Photo, a: Annotation) => Promise<unknown>;
  saveMask: (p: string, photoId: string, edit: MaskEdit) => Promise<unknown>;
}): FakeDraftHost {
  const sizeOf = (photo: Photo) => photo.original ?? { width: 640, height: 480 };
  return {
    task: (p) => {
      const kind = deps.record(p).dataset.kind;
      return kind === 'detection' || kind === 'segmentation' ? kind : 'other';
    },
    labels: (p) => {
      const ds = deps.record(p).dataset;
      return ds.kind === 'detection' || ds.kind === 'segmentation' ? [...ds.classes] : [];
    },
    photos: (p) => {
      const r = deps.record(p);
      const ds = r.dataset;
      if (ds.kind === 'detection')
        return ds.photos.map((photo) => {
          const { width, height } = sizeOf(photo);
          const a = ds.annotations[photo.id];
          return {
            id: photo.id,
            file: photo.file,
            width,
            height,
            revision: a?.revision ?? 0,
            reviewed: Boolean(a?.reviewed),
            regions: (a?.boxes ?? []).map((b) => ({
              id: b.id,
              cls: b.cls,
              box: [
                Math.round((b.x / 100) * width),
                Math.round((b.y / 100) * height),
                Math.max(1, Math.round((b.w / 100) * width)),
                Math.max(1, Math.round((b.h / 100) * height)),
              ] as [number, number, number, number],
            })),
          };
        });
      if (ds.kind === 'segmentation')
        return ds.photos.map((photo) => {
          const { width, height } = sizeOf(photo);
          const m = ds.masks[photo.id];
          const state = r.masks.get(photo.id);
          return {
            id: photo.id,
            file: photo.file,
            width,
            height,
            revision: m?.revision ?? 0,
            reviewed: Boolean(m?.reviewed),
            regions: state ? classBoxes(state) : [],
          };
        });
      return [];
    },
    accept: async (p, photoId, drafts: LabelDraft[]) => {
      const r = deps.record(p);
      const ds = r.dataset;
      if (ds.kind === 'detection') {
        const photo = ds.photos.find((x) => x.id === photoId)!;
        const { width, height } = sizeOf(photo);
        const a = ds.annotations[photoId];
        const revision = (a?.revision ?? 0) + 1;
        await deps.saveAnnotation(p, photo, {
          reviewed: false,
          revision,
          boxes: [
            ...(a?.boxes ?? []),
            ...drafts.map((d) => ({
              id: d.id,
              cls: d.cls,
              x: (100 * d.x) / width,
              y: (100 * d.y) / height,
              w: (100 * d.w) / width,
              h: (100 * d.h) / height,
            })),
          ],
        });
        return revision;
      }
      if (ds.kind === 'segmentation') {
        const revision = ds.masks[photoId]?.revision ?? 0;
        await deps.saveMask(p, photoId, {
          reviewed: false,
          revision,
          base: 'current',
          strokes: drafts.flatMap((d) =>
            (
              d.polygons ?? [
                [
                  [d.x, d.y],
                  [d.x + d.w, d.y],
                  [d.x + d.w, d.y + d.h],
                  [d.x, d.y + d.h],
                ],
              ]
            ).map((points) => ({ kind: 'polygon' as const, cls: d.cls, points })),
          ),
        });
        return revision + 1;
      }
      return 0;
    },
  };
}

/** 종류마다 칠한 픽셀의 외접 박스 하나 (가짜 자료는 결함이 사진마다 한두 개다) */
function classBoxes(state: MaskState) {
  const { width, height, data } = state.raster;
  const boxes = new Map<number, [number, number, number, number]>();
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const v = data[y * width + x]!;
      if (!v) continue;
      const b = boxes.get(v);
      if (!b) boxes.set(v, [x, y, x, y]);
      else {
        b[0] = Math.min(b[0], x);
        b[1] = Math.min(b[1], y);
        b[2] = Math.max(b[2], x);
        b[3] = Math.max(b[3], y);
      }
    }
  return [...boxes.entries()]
    .filter(([v]) => state.palette[v - 1])
    .map(([v, [l, t, r, b]]) => ({
      cls: state.palette[v - 1]!,
      box: [l, t, r - l + 1, b - t + 1] as [number, number, number, number],
    }));
}
