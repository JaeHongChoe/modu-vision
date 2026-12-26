import type {
  Annotation,
  Box,
  ClassificationDataset,
  DetectionDataset,
  Photo,
  TaskKind,
} from '../types';
import { fake as F } from './messages';
import { photoDataUrl, rng, type PhotoSpec, type PlateDefect } from './photoArt';

/** 사진 번호를 세는 작은 공장. 프로젝트마다 하나. */
export class PhotoFactory {
  private n = 0;
  constructor(private readonly prefix: string) {}

  make(spec: PhotoSpec, extra: { duplicateOf?: string } = {}): Photo {
    this.n += 1;
    const photo: Photo = {
      id: `${this.prefix}-p${this.n}`,
      file: `IMG_${String(1000 + this.n).slice(1)}.jpg`,
      url: photoDataUrl(spec),
    };
    if (extra.duplicateOf) photo.duplicateOf = extra.duplicateOf;
    return photo;
  }

  get count(): number {
    return this.n;
  }
}

export const emptyDataset = (task: TaskKind): ClassificationDataset | DetectionDataset =>
  task === 'location'
    ? { kind: 'detection', photos: [], classes: ['긁힘', '찍힘'], annotations: {} }
    : { kind: 'classification', photos: {}, labels: [], unlabeled: [], settingsRevision: null };

function classification(
  photos: Photo[],
  labels: ClassificationDataset['labels'],
  unlabeled: Photo[],
): ClassificationDataset {
  const map: Record<string, Photo> = {};
  for (const p of photos) map[p.id] = p;
  for (const p of unlabeled) map[p.id] = p;
  return {
    kind: 'classification',
    photos: map,
    labels,
    unlabeled: unlabeled.map((p) => p.id),
    settingsRevision: null,
  };
}

/**
 * 서버가 만드는 샘플 프로젝트와 같은 모양 (backend/api/v2/sample_project.py: 양품 12장 · 불량 12장, 모두 이름표가 있다).
 * 연습용 자료가 경고로 시작하지 않도록 중복·미분류·큰 차이가 없다.
 */
export function buildServerSample(f: PhotoFactory): ClassificationDataset {
  const good: Photo[] = [];
  for (let i = 0; i < 12; i++) good.push(f.make({ kind: 'bolt', seed: 900 + i }));
  const kinds = ['scratch', 'rust', 'crack', 'thread', 'chip', 'rust'];
  const bad = Array.from({ length: 12 }, (_, i) =>
    f.make({ kind: 'bolt', defect: kinds[i % kinds.length], seed: 950 + i }),
  );
  return classification(
    [...good, ...bad],
    [
      { id: 'L1', name: F.labels.good, photoIds: good.map((p) => p.id) },
      { id: 'L2', name: F.labels.bad, photoIds: bad.map((p) => p.id) },
    ],
    [],
  );
}

/** 작업 종류별 샘플 데이터 (옛 목업의 fillSample과 같은 사진·같은 숫자). */
export function buildSampleDataset(
  task: TaskKind,
  f: PhotoFactory,
): ClassificationDataset | DetectionDataset {
  if (task === 'goodbad') {
    const good: Photo[] = [];
    for (let i = 0; i < 38; i++) good.push(f.make({ kind: 'bolt', seed: 100 + i }));
    const d1 = f.make({ kind: 'bolt', seed: 104 }, { duplicateOf: good[4]?.id as string });
    const d2 = f.make({ kind: 'bolt', seed: 117 }, { duplicateOf: good[17]?.id as string });
    good.splice(9, 0, d1);
    good.splice(22, 0, d2);
    const bad = ['scratch', 'rust', 'crack', 'thread', 'chip', 'rust', 'scratch'].map((d, i) =>
      f.make({ kind: 'bolt', defect: d, seed: 300 + i }),
    );
    const unlabeled = [
      f.make({ kind: 'bolt', seed: 400 }),
      f.make({ kind: 'bolt', defect: 'rust', seed: 401 }),
      f.make({ kind: 'bolt', seed: 402 }),
      f.make({ kind: 'bolt', defect: 'scratch', seed: 403 }),
    ];
    return classification(
      [...good, ...bad],
      [
        { id: 'L1', name: F.labels.good, photoIds: good.map((p) => p.id) },
        { id: 'L2', name: F.labels.bad, photoIds: bad.map((p) => p.id) },
      ],
      unlabeled,
    );
  }
  if (task === 'kinds') {
    const a: Photo[] = [];
    for (let i = 0; i < 22; i++) a.push(f.make({ kind: 'bolt', seed: 500 + i }));
    const b: Photo[] = [];
    for (let i = 0; i < 19; i++) b.push(f.make({ kind: 'nut', seed: 600 + i }));
    const c: Photo[] = [];
    for (let i = 0; i < 4; i++) c.push(f.make({ kind: 'washer', seed: 700 + i }));
    b.splice(8, 0, f.make({ kind: 'nut', seed: 603 }, { duplicateOf: b[3]?.id as string }));
    // 학습 시작과 허용량을 시험하는 예시입니다. 모든 종류에 학습 가능한 사진을 5장 이상 둡니다.
    c.push(f.make({ kind: 'washer', seed: 800 }));
    const unlabeled = [f.make({ kind: 'bolt', seed: 801 }), f.make({ kind: 'nut', seed: 802 })];
    return classification(
      [...a, ...b, ...c],
      [
        { id: 'L1', name: F.labels.bolt, photoIds: a.map((p) => p.id) },
        { id: 'L2', name: F.labels.nut, photoIds: b.map((p) => p.id) },
        { id: 'L3', name: F.labels.washer, photoIds: c.map((p) => p.id) },
      ],
      unlabeled,
    );
  }
  // 위치 찾기: 브래킷 24장, 앞의 14장은 이미 박스를 그려 둔 상태
  const r = rng(77);
  const photos: Photo[] = [];
  const annotations: Record<string, Annotation> = {};
  const spots = [
    [28, 28],
    [60, 58],
    [30, 58],
    [62, 30],
    [44, 60],
  ] as const;
  for (let i = 0; i < 24; i++) {
    const defects: PlateDefect[] = [];
    const n = i % 4 === 3 ? 0 : 1 + (r() < 0.35 ? 1 : 0);
    for (let k = 0; k < n; k++) {
      const t = r() < 0.55 ? '긁힘' : '찍힘';
      const w = t === '긁힘' ? 12 + Math.round(r() * 8) : 7 + Math.round(r() * 5);
      const h = t === '긁힘' ? 7 + Math.round(r() * 6) : w - 1;
      const sp = spots[(i + k * 2) % spots.length] as readonly [number, number];
      defects.push({ t, x: sp[0] + Math.round(r() * 4), y: sp[1] + Math.round(r() * 3), w, h });
    }
    const made = f.make({ kind: 'plate', seed: 900 + i, defects });
    // 서버는 원본 크기를 준다. 회전 박스는 픽셀 좌표라서 크기가 있어야 그린다.
    const photo = { ...made, original: { url: made.url, width: 1000, height: 750 } };
    photos.push(photo);
    if (i < 14) {
      const boxes: Box[] = defects.map((d, j) => ({
        id: `${photo.id}b${j}`,
        cls: d.t,
        x: d.x - 2,
        y: d.y - 2,
        w: d.w + 4,
        h: d.h + 4,
      }));
      annotations[photo.id] = { reviewed: true, boxes };
    }
  }
  return { kind: 'detection', photos, classes: ['긁힘', '찍힘'], annotations };
}

/** 사진을 더 넣을 때 쓰는 새 사진 (같은 부품, 불량 없음 또는 지정한 불량). */
export function extraPhotos(
  f: PhotoFactory,
  kind: PhotoSpec['kind'],
  count: number,
  defects?: readonly string[],
): Photo[] {
  const out: Photo[] = [];
  for (let i = 0; i < count; i++)
    out.push(
      f.make({
        kind,
        defect: defects ? defects[i % defects.length] : '',
        seed: 5000 + f.count * 7 + i,
      }),
    );
  return out;
}
