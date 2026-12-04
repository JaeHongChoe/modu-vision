import { describe, expect, it } from 'vitest';
import type { PhotoPrelabel, Proposal } from '../api/prelabel';
import {
  ActiveTimer,
  budgetRowText,
  calibrationStatement,
  durationText,
  nextProposalId,
  pendingProposals,
  pixelBox,
  proposalBox,
  proposalOrder,
  warningText,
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
  it('표본이 부족하면 장수를 말하고 만들 수 없다고 한다', () => {
    const text = calibrationStatement({
      modelId: 'm',
      status: 'insufficient_validation',
      budgets: [],
      validationPhotos: 12,
      minimumPhotos: 20,
      defectivePhotos: 3,
      minimumDefectivePhotos: 5,
    });
    expect(text).toContain('검증 사진 12장(최소 20장)');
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
    expect(budgetRowText(row)).toBe('이 예산에서는 표시할 제안이 없습니다.');
    expect(
      budgetRowText({
        ...row,
        threshold: 0.4,
        pointingRecall: 0.581,
        medianProposals: 3,
        p90Proposals: 35,
      }),
    ).toBe('결함 위치 적중 58% · 사진당 제안 중앙값 3개, 상위 10% 사진 35개');
  });
  it('서버 경고 code를 문장으로 바꾸고 모르는 code도 문장을 낸다', () => {
    expect(warningText({ code: 'large_box', ratio: 0.74 })).toContain('74%');
    expect(warningText({ code: 'duplicate_across_splits' })).toContain('학습과 검증');
    expect(warningText({ code: 'something_new' })).toContain('확인');
    expect(durationText(72_000)).toBe('1분 12초');
    expect(durationText(8_000)).toBe('8초');
  });
});
