import { describe, expect, it } from 'vitest';
import type { PhotoPrelabel, Proposal } from '../api/prelabel';
import {
  ActiveTimer,
  prelabelEvidence,
  prelabelWorkload,
  prelabelTargetCount,
  budgetRowText,
  calibrationStatement,
  durationText,
  nextProposalId,
  pendingProposals,
  pixelBox,
  proposalBox,
  overlappingBox,
  proposalOrder,
  warningText,
  warningGroups,
} from './prelabel';

const proposal = (id: string, over: Partial<Proposal> = {}): Proposal => ({
  id,
  cls: '긁힘',
  x: 100,
  y: 75,
  w: 200,
  h: 150,
  score: 0.5,
  certainty: 'ambiguous',
  status: 'pending',
  ...over,
});

describe('같은 위치의 사전 박스', () => {
  it('같은 종류이고 겹침 비율이 절반 이상이면 편집기의 실제 박스 번호를 알린다', () => {
    const size = { width: 800, height: 600 };
    const candidate = proposalBox(proposal('suggestion'), size);
    const other = { ...candidate, id: 'other', cls: '얼룩' };
    const accepted = { ...candidate, id: 'label', w: candidate.w / 2 };
    expect(overlappingBox([other, accepted], candidate)).toBe(2);
    expect(overlappingBox([other], candidate)).toBeNull();
    expect(overlappingBox([accepted], { ...candidate, x: candidate.x + 12 })).toBeNull();
    expect(overlappingBox([accepted], null)).toBeNull();
  });
});

describe('활성 검수 시간', () => {
  it('동작 사이의 시간을 더하고 오래 쉰 시간은 30초까지만 센다', () => {
    let t = 0;
    const timer = new ActiveTimer(() => t, 30_000);
    t = 4_000;
    expect(timer.take()).toBe(4_000);
    t = 4_000 + 10 * 60_000;
    expect(timer.take()).toBe(30_000);
    timer.reset();
    t += 2_500;
    expect(timer.take()).toBe(2_500);
  });
});

describe('제안 순서와 이동', () => {
  const list = [
    proposal('a', { score: 0.4 }),
    proposal('b', { score: 0.9, certainty: 'certain' }),
    proposal('c', { score: 0.7 }),
  ];
  it('확실한 제안을 먼저, 같은 확신에서는 점수 순으로 둔다', () => {
    expect(proposalOrder(list).map((p) => p.id)).toEqual(['b', 'c', 'a']);
  });
  it('다음·이전 제안은 끝에서 처음으로 돌아간다', () => {
    const ordered = proposalOrder(list);
    expect(nextProposalId(ordered, 'b')).toBe('c');
    expect(nextProposalId(ordered, 'a')).toBe('b');
    expect(nextProposalId(ordered, 'b', -1)).toBe('a');
    expect(nextProposalId(ordered, null)).toBe('b');
    expect(nextProposalId([], null)).toBeNull();
  });
  it('결정한 제안은 확인 대기에서 빠진다', () => {
    const view = {
      batch: { proposals: [proposal('x'), proposal('y', { status: 'rejected' })] },
    } as PhotoPrelabel;
    expect(pendingProposals(view).map((p) => p.id)).toEqual(['x']);
    expect(pendingProposals(null)).toEqual([]);
  });
});

describe('좌표 변환', () => {
  const size = { width: 1000, height: 750 };
  it('원본 픽셀과 퍼센트를 오간다', () => {
    const box = proposalBox(proposal('a'), size);
    expect(box).toMatchObject({ id: 'a', x: 10, y: 10, w: 20, h: 20 });
    expect(pixelBox(box, size)).toEqual({ id: 'a', cls: '긁힘', x: 100, y: 75, w: 200, h: 150 });
  });
  it('사진 밖으로 나온 상자는 사진 안으로 자른다', () => {
    const out = pixelBox({ id: 'a', cls: 'c', x: 90, y: 90, w: 30, h: 30 }, size);
    expect(out.x + out.w).toBeLessThanOrEqual(1000);
    expect(out.y + out.h).toBeLessThanOrEqual(750);
  });
});

describe('문장', () => {
  it('전체 사진 중 확인하지 않았고 박스가 없는 사진만 대상으로 센다', () => {
    const photos = ['a', 'b', 'c'].map((id) => ({ id, url: '', file: id }));
    const annotations = {
      a: { reviewed: true, boxes: [] },
      b: { reviewed: false, boxes: [{ id: 'box', cls: '점', x: 0, y: 0, w: 20, h: 20 }] },
      c: { reviewed: false, boxes: [] },
    };
    expect(prelabelTargetCount({ photos, annotations })).toBe(1);
    expect(prelabelTargetCount({ photos: photos.slice(0, 2), annotations })).toBe(0);
    expect(
      prelabelTargetCount({ photos, annotations, more: { cursor: 'next', fresh: 3, total: 7 } }),
    ).toBeNull();
  });
  it('표본이 부족하면 장수를 말하고 만들 수 없다고 한다', () => {
    const text = calibrationStatement({
      modelId: 'm',
      status: 'insufficient_validation',
      budgets: [],
      validationPhotos: 12,
      minimumPhotos: 20,
      defectivePhotos: 3,
      minimumDefectivePhotos: 5,
      photosNeeded: 134,
    });
    expect(text).toContain('검증 사진 12장(최소 20장)');
    expect(text).toContain('확인을 마친 사진이 모두 약 134장 있어야 검증 사진이 20장이 됩니다');
    expect(text).toContain('만들 수 없습니다');
    expect(calibrationStatement({ modelId: 'm', status: 'ready', budgets: [] })).toBeNull();
  });
  it('threshold가 없는 예산은 제안이 없다고 말한다', () => {
    const row = {
      budget: 1 as const,
      threshold: null,
      falsePerPhoto: 1,
      pointingRecall: 0,
      iou50Recall: 0,
      medianProposals: 0,
      p90Proposals: 0,
      truncatedPhotos: 0,
    };
    expect(prelabelEvidence(row, 15)).toBe('이 기준에서는 표시할 제안이 없습니다.');
    const chosen = { ...row, threshold: 0.3, pointingRecall: 13 / 15 };
    expect(prelabelEvidence(chosen, 15)).toBe('불량 15개 중 13개 위치를 찾았습니다.');
    expect(prelabelEvidence(chosen)).toBe('불량 위치를 찾은 비율 86.6%');
    expect(prelabelEvidence({ ...chosen, pointingRecall: 0.581 }, 15)).toBe(
      '불량 위치를 찾은 비율 58.1%',
    );
    expect(prelabelEvidence({ ...chosen, pointingRecall: 0.99996 })).toBe(
      '불량 위치를 찾은 비율 99.9%',
    );
    expect(prelabelWorkload({ ...chosen, falsePerPhoto: 0.0002 })).toContain('평균 0.01개 미만');
    expect(
      prelabelWorkload({ ...chosen, falsePerPhoto: 0.5, medianProposals: 0.5, p90Proposals: 5 }),
    ).toBe('잘못된 박스는 사진당 평균 0.5개입니다. 제안 수 중앙값 0.5개 · 90% 지점 5개');
    expect(budgetRowText(row)).toBe('이 기준에서는 표시할 제안이 없습니다.');
    expect(
      budgetRowText({
        ...row,
        threshold: 0.4,
        pointingRecall: 0.581,
        medianProposals: 3,
        p90Proposals: 35,
      }),
    ).toBe('불량 위치를 찾은 비율 58.1% · 사진당 제안 중앙값 3개, 상위 10% 사진 35개');
  });
  it('같은 안내는 한 번만 표시하고 면적이 다른 큰 박스의 경고는 유지한다', () => {
    const repeated = { code: 'possible_missing_label' };
    const items = warningGroups([
      repeated,
      { code: 'large_box', areaFraction: 0.71 },
      repeated,
      repeated,
      { code: 'large_box', areaFraction: 0.99999 },
    ]);
    expect(items).toHaveLength(3);
    expect(items[0]).toEqual({ body: warningText(repeated), count: 3 });
    expect(items[0]!.body).toContain('서로 다른 두 모델');
    expect(items[1]).toMatchObject({ body: expect.stringContaining('71%'), count: 1 });
    expect(items[2]).toMatchObject({ body: expect.stringContaining('99.99% 초과'), count: 1 });
  });
  it('서버 경고 code를 문장으로 바꾸고 모르는 code도 문장을 낸다', () => {
    expect(warningText({ code: 'large_box', ratio: 0.74 })).toContain('74%');
    expect(warningText({ code: 'duplicate_across_splits' })).toContain('학습과 검증');
    expect(warningText({ code: 'something_new' })).toContain('확인');
    expect(durationText(72_000)).toBe('1분 12초');
    expect(durationText(8_000)).toBe('8초');
  });
});
