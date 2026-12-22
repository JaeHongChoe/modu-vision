import type { Box, DetectionDataset } from '../api/types';
import type {
  PhotoPrelabel,
  PrelabelWarning,
  PrelabelBudgetRow,
  PixelBox,
  PrelabelCalibration,
  Proposal,
} from '../api/prelabel';
import { toPercent } from './detectionGeometry';
import { boxIou } from './labelAgreement';
import { serverEnvelope } from './rotated';
import { prelabel as M } from '../messages.site';
import { prelabelPanel as P } from '../messages.editor';
import { scorePercentText } from './thresholdText';

/** 사진 찾기의 필터와 관계없이 서버에서 전체 프로젝트에 적용하는 조건과 맞춘다. */
export function prelabelTargetCount(
  ds: Pick<DetectionDataset, 'more' | 'photos' | 'annotations'>,
): number | null {
  if (ds.more) return null;
  return ds.photos.filter(({ id }) => {
    const a = ds.annotations[id];
    return !a?.reviewed && !a?.boxes.length;
  }).length;
}

/** 서버가 검증 정답 박스 수를 함께 준 경우에만 실제로 찾은 개수를 복원한다. */
export function prelabelEvidence(row: PrelabelBudgetRow, truthBoxes?: number): string {
  if (row.threshold === null) return M.budgetNoProposals();
  const total = truthBoxes ?? 0;
  const found = row.pointingRecall * total;
  if (total > 0 && Number.isInteger(total) && Math.abs(found - Math.round(found)) < 1e-7)
    return P.found(total, Math.round(found));
  return P.fraction(scorePercentText(row.pointingRecall));
}

export function prelabelWorkload(row: PrelabelBudgetRow): string {
  const avg = row.falsePerPhoto;
  const shown =
    avg > 0 && avg < 0.01
      ? '0.01개 미만'
      : `${avg.toLocaleString('ko-KR', { maximumFractionDigits: 2 })}개`;
  return P.measured(shown, row.medianProposals, row.p90Proposals);
}

/** 사진을 보고 있는 시간만 모은다. 마지막 동작에서 일정 시간(기본 30초)이 지나면 그 뒤는 쉬는 시간으로 본다. */
export class ActiveTimer {
  private last: number;
  constructor(
    private readonly now: () => number = () => Date.now(),
    private readonly idleMs = 30_000,
  ) {
    this.last = now();
  }
  /** 지난 동작 이후의 활성 시간(ms)을 돌려주고 다시 시작한다. */
  take(): number {
    const t = this.now();
    const elapsed = Math.max(0, t - this.last);
    this.last = t;
    return Math.round(Math.min(elapsed, this.idleMs));
  }
  /** 사진을 열었을 때: 쉬던 시간은 세지 않는다 */
  reset(): void {
    this.last = this.now();
  }
}

export const pendingProposals = (p: PhotoPrelabel | null | undefined): Proposal[] =>
  p?.batch?.proposals.filter((x) => x.status === 'pending') ?? [];

/** 우선 검수할 제안을 먼저, 같은 그룹에서는 점수가 높은 순 */
export function proposalOrder(list: Proposal[]): Proposal[] {
  return [...list].sort(
    (a, b) =>
      Number(b.certainty === 'certain') - Number(a.certainty === 'certain') ||
      b.score - a.score ||
      a.id.localeCompare(b.id),
  );
}

export function nextProposalId(
  ordered: Proposal[],
  currentId: string | null,
  step: 1 | -1 = 1,
): string | null {
  if (!ordered.length) return null;
  const i = ordered.findIndex((p) => p.id === currentId);
  if (i < 0) return ordered[step === 1 ? 0 : ordered.length - 1]?.id ?? null;
  return ordered[(i + step + ordered.length) % ordered.length]?.id ?? null;
}

/** 면적의 절반 이상이 겹치는 같은 종류의 박스 번호. 회전 박스는 외접 영역으로만 비교하므로 중복 여부는 사람이 정한다. */
export function overlappingBox(boxes: readonly Box[], candidate: Box | null): number | null {
  if (!candidate) return null;
  const i = boxes.findIndex((box) => box.cls === candidate.cls && boxIou(box, candidate) >= 0.5);
  return i < 0 ? null : i + 1;
}

/** 원본 픽셀 상자 → 편집기의 0~100 퍼센트 */
export function proposalBox(p: Proposal, size: { width: number; height: number }): Box {
  return {
    id: p.id,
    cls: p.cls,
    ...toPercent(p, size),
    ...(p.rotated ? { rotated: p.rotated } : {}),
  };
}

/** 편집기의 퍼센트 상자 → 서버의 원본 픽셀 */
export function pixelBox(b: Box, size: { width: number; height: number }): PixelBox {
  // 회전 박스는 회전 좌표(원본 픽셀)와 그 외접 사각형을 보낸다.
  if (b.rotated)
    return { id: b.id, cls: b.cls, rotated: b.rotated, ...serverEnvelope(b.rotated, size) };
  return {
    id: b.id,
    cls: b.cls,
    x: (b.x / 100) * size.width,
    y: (b.y / 100) * size.height,
    w: Math.min((b.w / 100) * size.width, size.width - (b.x / 100) * size.width),
    h: Math.min((b.h / 100) * size.height, size.height - (b.y / 100) * size.height),
  };
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

export function budgetRowText(row: PrelabelBudgetRow): string {
  return row.threshold === null
    ? M.budgetNoProposals()
    : M.budgetRow(pct(row.pointingRecall), row.medianProposals, row.p90Proposals);
}

export function calibrationStatement(c: PrelabelCalibration): string | null {
  if (c.status === 'insufficient_validation')
    return M.insufficient(
      c.validationPhotos ?? 0,
      c.minimumPhotos ?? 20,
      c.defectivePhotos ?? 0,
      c.minimumDefectivePhotos ?? 5,
      c.photosNeeded,
    );
  if (c.status === 'not_calibrated') return M.notCalibrated;
  return null;
}

export function warningText(w: PrelabelWarning): string {
  const known = M.warnings[w.code];
  const ratio = typeof w.areaFraction === 'number' ? w.areaFraction : w.ratio;
  const text = typeof known === 'function' ? known(ratio) : known;
  return text ?? (M.warnings.unknown as string);
}

/** 같은 위치가 여러 후보와 겹쳐도 경고 수를 불량 개수처럼 보이지 않게 한다. */
export function warningGroups(warnings: PrelabelWarning[]) {
  const counts = new Map<string, number>();
  for (const warning of warnings) {
    const body = warningText(warning);
    counts.set(body, (counts.get(body) ?? 0) + 1);
  }
  return [...counts].map(([body, count]) => ({ body, count }));
}

/** 오래된 활성 시간(ms) → "3분 12초" */
export function durationText(ms: number): string {
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}초`;
  return `${Math.floor(s / 60)}분 ${s % 60}초`;
}
