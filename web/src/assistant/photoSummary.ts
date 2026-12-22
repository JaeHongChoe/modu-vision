import { anomaly as A, assistant as M } from '../messages';
import { num } from '../domain/num';
import { labelName, type Timeline } from './timeline';

type Counts = Record<string, unknown>;
function entries(value: unknown) {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (Object.entries(value) as [string, unknown][])
    : [];
}
const count = (value: unknown) =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;

/** 양품 이름표 설정은 해당 이름표나 사진이 등록되기 전에도 저장할 수 있다. */
export function projectLines(
  r: Counts,
  labels: Pick<Timeline, 'aliases' | 'aliasOrder'>,
): { lines: string[]; warningLines: number[] } {
  const photos = count(r.photoCount);
  const models = count(r.modelCount);
  const registered =
    Array.isArray(r.labels) && r.labels.every((x) => typeof x === 'string' && x.trim())
      ? r.labels
      : null;
  const lines: string[] = [];
  const warningLines: number[] = [];
  if (photos !== null && models !== null && registered) {
    lines.push(M.results.project(photos, models, registered.length));
  } else {
    warningLines.push(0);
    lines.push(
      [
        photos === null ? '사진 수 미확인' : `사진 ${num(photos)}장`,
        models === null ? '모델 수 미확인' : `모델 ${num(models)}개`,
        registered ? `이름표 ${num(registered.length)}개` : '이름표 수 미확인',
      ].join(' · '),
    );
  }
  if (typeof r.normalLabel === 'string' && r.normalLabel.trim()) {
    const name = labelName(labels, r.normalLabel);
    if (registered?.includes(r.normalLabel)) lines.push(M.results.normalLabel(name));
    else {
      warningLines.push(lines.length);
      const status = registered
        ? '등록된 이름표 목록에 없습니다.'
        : '등록 여부를 확인할 수 없습니다.';
      lines.push(`양품 이름표 설정: ${name} · ${status}`);
    }
  }
  return { lines, warningLines };
}

/** 영역 분할과 양품 기반 검사는 둘 다 ready를 보낸다. 확인된 사진 수와 양품 수를 혼동하지 않는다. */
export function countLines(
  counts: Counts,
  labels: Pick<Timeline, 'aliases' | 'aliasOrder'>,
): string[] {
  const lines: string[] = [];
  const total = count(counts.total);
  if (total === null) return ['전체 사진 수를 확인할 수 없습니다.'];
  if ('boxesPerClass' in counts || 'photosPerClass' in counts || 'reviewed' in counts) {
    const reviewed = count(counts.reviewed);
    if (reviewed !== null && reviewed <= total) {
      lines.push(M.results.boxes(reviewed, total));
      if (total > reviewed) lines.push(`아직 확인하지 않은 사진 ${num(total - reviewed)}장`);
    } else lines.push(`사진 ${num(total)}장 · 확인한 사진 수 미측정`);
    for (const [label, n] of entries(counts.boxesPerClass)) {
      const c = count(n);
      if (c !== null) lines.push(M.results.boxCount(labelName(labels, label), c));
    }
    for (const [label, n] of entries(counts.photosPerClass)) {
      const c = count(n);
      if (c !== null && reviewed !== null && c <= reviewed)
        lines.push(`확인한 사진 중 '${labelName(labels, label)}' 표시 ${num(c)}장`);
    }
    return lines;
  }
  const train = count(counts.train);
  if ('calibrationGood' in counts || ('ready' in counts && 'defects' in counts))
    return [
      A.assistantReadiness(total, train, count(counts.calibrationGood), count(counts.defects)),
    ];
  const unlabeled = count(counts.unlabeled);
  lines.push(
    unlabeled !== null && unlabeled <= total
      ? M.results.photos(total, unlabeled)
      : `사진 ${num(total)}장`,
  );
  const val = count(counts.val),
    test = count(counts.test);
  if (
    train !== null &&
    val !== null &&
    test !== null &&
    train + val + test > 0 &&
    train + val + test <= total
  )
    lines.push(M.results.split(train, val, test));
  for (const [label, n] of entries(counts.labels)) {
    const c = count(n);
    if (c !== null && c <= total) lines.push(M.results.labelCount(labelName(labels, label), c));
  }
  return lines;
}
