import type { ThresholdPreview } from '../evaluationCharts';
import { photoOutcome } from '../../domain/thresholdPreview';
import { fake as F } from './messages';
import { rng, type PhotoSpec } from './photoArt';

// 시험 결과와 검증 미리 보기에 같은 분포를 사용한다. 현장 확인 이력은 이 평가와 별개다.
const G = F.labels.good;
const B = F.labels.bad;
function examples(open: boolean) {
  const random = rng(4101);
  const confidence = () => Math.round((0.7 + random() * 0.27) * 100) / 100;
  const rows = [];
  const example = (
    truth: string,
    predicted: string,
    score: number,
    seed: number,
    defect?: string,
  ) => ({
    truth,
    predicted,
    score,
    defective: truth === B,
    spec: { kind: 'bolt', seed, ...(defect ? { defect } : {}) } satisfies PhotoSpec,
  });
  for (let i = 0; i < (open ? 95 : 30); i++) rows.push(example(G, G, confidence(), 3000 + i));
  for (const [i, score] of (open ? [0.51, 0.53, 0.55, 0.58] : [0.55, 0.58]).entries())
    rows.push(example(G, G, score, 3200 + i));
  rows.push(example(G, B, 0.72, 336, 'shadow'));
  for (let i = 0; i < (open ? 60 : 5); i++)
    rows.push(example(B, B, confidence(), 3100 + i, i % 2 ? 'scratch' : 'crack'));
  if (!open) {
    rows.push(example(B, B, 0.52, 3110, 'scratch'));
    rows.push(example(B, G, 0.66, 331, 'fine'));
  }
  return rows.map((row, i) => ({
    ...row,
    photoId: `val-goodbad-${i}`,
    name: `bolt-val-${String(i + 1).padStart(3, '0')}.jpg`,
    overflow: null,
  }));
}

const heldRows = examples(false);
const openRows = examples(true);

export function binaryEvaluation(open: boolean, threshold = 0.6, held = !open) {
  const rows = open ? openRows : heldRows;
  const preview: ThresholdPreview = {
    task: 'classification',
    split: 'val',
    stricter: 'higher',
    currentThreshold: threshold,
    selectedThreshold: 0.6,
    defectThreshold: null,
    currentDefectThreshold: threshold,
    source: threshold === 0.6 ? 'server' : 'project',
    adjustable: true,
    fixedReason: null,
    automaticPassHeld: held,
    normalLabels: [G],
    photos: rows,
    sweep: [],
    zeroMissThreshold: null,
  };
  const labels = [G, B];
  const cells = labels.map((truth) =>
    labels.map((predicted) => rows.filter((r) => r.truth === truth && r.predicted === predicted)),
  );
  const counts = cells.map((row) => row.map((cell) => cell.length));
  const wrong = rows
    .filter((r) => r.truth !== r.predicted)
    .sort((a, b) => Number(b.defective) - Number(a.defective));
  const total = rows.length;
  const correct = total - wrong.length;
  const defects = rows.filter((r) => r.defective).length;
  const misses = wrong.filter((r) => r.defective).length;
  const overcalls = wrong.length - misses;
  const reviewList: [number, boolean][] = [];
  let rejected = 0;
  let own = 0;
  for (const row of rows) {
    const outcome = photoOutcome(preview, row, threshold, held);
    if (outcome === 'fail') rejected++;
    if (photoOutcome(preview, row, threshold, false) === 'review') own++;
    if (outcome === 'review')
      reviewList.push([row.predicted === B ? row.score : 1 - row.score, row.defective]);
  }
  return {
    rows,
    preview,
    labels,
    cells,
    counts,
    wrong,
    total,
    correct,
    defects,
    misses,
    overcalls,
    reviewList,
    /** reviewList 가운데 모델이 확신하지 못한 사진. 나머지는 보류한 합격 후보다 */
    own,
    rejected,
  };
}
