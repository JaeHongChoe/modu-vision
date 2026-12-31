import type {
  ConfusionPhotos,
  EvaluationCharts,
  PhotoRef,
  PreviewPhoto,
  ThresholdPreview,
} from '../evaluationCharts';
import type { TaskKind } from '../types';
import { countOutcomes } from '../../domain/thresholdPreview';
import { binaryEvaluation } from './binaryEvaluation';
import { fake as F } from './messages';
import { photoDataUrl, rng, type PhotoSpec } from './photoArt';

/**
 * 가짜 평가 그래프. 숫자는 domain/thresholdPreview의 규칙으로 계산해 서버 응답과 같은 모양을 만든다.
 * 양품/불량: 검증 40장(양품 33, 불량 7), 기준 0.60에서 불량 1장(확신도 66%)을 놓친다 (가짜 결과의 "불량 1장 놓침"과 같다).
 * 위치 검출: 검증 30장(불량 12), 기준 0.60에서 박스 확신도 33%인 불량 1장을 놓친다.
 * 종류 분류: 양품 이름표가 없어 기준 미리 보기는 없고 혼동 행렬 칸의 사진만 있다.
 */

const GRID = Array.from({ length: 101 }, (_, i) => i / 100);

interface Seed {
  defective: boolean;
  truth: string | null;
  predicted: string | null;
  score: number | null;
  spec: PhotoSpec;
}

function locationSeeds(): Seed[] {
  const r = rng(4202);
  const out: Seed[] = [];
  const s = (lo: number, hi: number) => Math.round((lo + r() * (hi - lo)) * 100) / 100;
  for (let i = 0; i < 10; i++)
    out.push({
      defective: true,
      truth: null,
      predicted: null,
      score: s(0.66, 0.96),
      spec: { kind: 'plate', seed: 5000 + i, defects: [{ t: '긁힘', x: 40, y: 50, w: 12, h: 7 }] },
    });
  out.push({
    defective: true,
    truth: null,
    predicted: null,
    score: 0.42,
    spec: { kind: 'plate', seed: 5020, defects: [{ t: '찍힘', x: 62, y: 38, w: 7, h: 6 }] },
  });
  out.push({
    defective: true,
    truth: null,
    predicted: null,
    score: 0.33,
    spec: { kind: 'plate', seed: 951, defects: [{ t: '긁힘', x: 60, y: 60, w: 10, h: 6 }] },
  });
  for (let i = 0; i < 18; i++) {
    const score = i < 9 ? null : i < 15 ? s(0.08, 0.34) : [0.45, 0.52, 0.71][i - 15]!;
    out.push({
      defective: false,
      truth: null,
      predicted: null,
      score,
      spec: { kind: 'plate', seed: 5100 + i, defects: [] },
    });
  }
  return out;
}

function confusionOf(
  labels: string[],
  cells: number[][],
  spec: (i: number, j: number, k: number) => PhotoSpec,
  refs: Record<string, PhotoRef>,
): ConfusionPhotos {
  return {
    split: 'test',
    labels,
    cells: cells.map((row, i) =>
      row.map((count, j) => {
        const photoIds = Array.from({ length: count }, (_, k) => {
          const id = `cm-${i}-${j}-${k}`;
          const url = photoDataUrl(spec(i, j, k));
          refs[id] = {
            name: F.wrongFile(i * 100 + j * 10 + k + 1),
            thumbnailUrl: url,
            previewUrl: url,
          };
          return id;
        });
        return { count, photoIds };
      }),
    ),
  };
}

const cache = new Map<string, { photos: PreviewPhoto[]; refs: Record<string, PhotoRef> }>();

function previewPhotos(task: 'goodbad' | 'location', binary?: ReturnType<typeof binaryEvaluation>) {
  const key = binary ? task + binary.total : task;
  const hit = cache.get(key);
  if (hit) return hit;
  const refs: Record<string, PhotoRef> = {};
  const seeds = binary?.rows ?? locationSeeds();
  const photos = seeds.map((seed, i) => {
    const id = `val-${task}-${i}`;
    const url = photoDataUrl(seed.spec);
    const name = `${task === 'goodbad' ? 'bolt' : 'plate'}-val-${String(i + 1).padStart(3, '0')}.jpg`;
    refs[id] = { name, thumbnailUrl: url, previewUrl: url };
    return {
      photoId: id,
      name,
      defective: seed.defective,
      truth: seed.truth,
      predicted: seed.predicted,
      score: seed.score,
      overflow: null,
    };
  });
  const out = { photos, refs };
  cache.set(key, out);
  return out;
}

function withSweep(base: Omit<ThresholdPreview, 'sweep' | 'zeroMissThreshold'>): ThresholdPreview {
  const p = { ...base, sweep: [], zeroMissThreshold: null } as ThresholdPreview;
  const ts = [...new Set([...GRID, base.currentThreshold, base.selectedThreshold])].sort(
    (a, b) => a - b,
  );
  p.sweep = ts.map((t) => {
    const opened = countOutcomes(p, t, false);
    return {
      threshold: t,
      opened,
      held: countOutcomes(p, t, true),
      passCandidateDefects: opened.missed,
    };
  });
  const safe = p.sweep.filter((s) => s.passCandidateDefects === 0).map((s) => s.threshold);
  p.zeroMissThreshold = safe.length
    ? p.stricter === 'higher'
      ? Math.min(...safe)
      : Math.max(...safe)
    : null;
  return p;
}

export function fakeEvaluationCharts(
  task: TaskKind,
  threshold: number,
  held: boolean,
  canAdjust = true,
  open = false,
): EvaluationCharts {
  const modelId = 'fake-model';
  if (task === 'goodbad') {
    const binary = binaryEvaluation(open, threshold, held);
    const { photos, refs } = previewPhotos('goodbad', binary);
    const all = { ...refs };
    const preview = withSweep({
      ...binary.preview,
      adjustable: canAdjust,
      fixedReason: canAdjust ? null : 'training_cutoff',
      photos,
    });
    const confusion = confusionOf(
      binary.labels,
      binary.counts,
      (i, j, k) => binary.cells[i]![j]![k]!.spec,
      all,
    );
    return { modelId, preview, previewUnavailable: null, confusion, photos: all };
  }
  if (task === 'kinds') {
    const refs: Record<string, PhotoRef> = {};
    const kinds = ['bolt', 'nut', 'washer'] as const;
    const confusion = confusionOf(
      [F.labels.bolt, F.labels.nut, F.labels.washer],
      [
        [22, 0, 0],
        [1, 18, 0],
        [0, 2, 2],
      ],
      (i, j, k) => ({ kind: kinds[i]!, seed: 7000 + i * 100 + j * 10 + k }),
      refs,
    );
    return {
      modelId,
      preview: null,
      previewUnavailable: 'no_normal_label',
      confusion,
      photos: refs,
    };
  }
  const { photos, refs } = previewPhotos('location');
  const preview = withSweep({
    task: 'detection',
    split: 'val',
    stricter: 'lower',
    currentThreshold: threshold,
    selectedThreshold: 0.6,
    defectThreshold: null,
    currentDefectThreshold: null,
    source: threshold === 0.6 ? 'server' : 'project',
    adjustable: true,
    fixedReason: null,
    automaticPassHeld: held,
    normalLabels: [],
    photos,
  });
  return { modelId, preview, previewUnavailable: null, confusion: null, photos: { ...refs } };
}
