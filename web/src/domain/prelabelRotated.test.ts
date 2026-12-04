import { describe, expect, it } from 'vitest';
import type { Proposal } from '../api/prelabel';
import { envelope } from './rotated';
import { pixelBox, proposalBox } from './prelabel';

const SIZE = { width: 1000, height: 500 };

/** 서버의 회전 제안은 원본 픽셀의 회전 박스와 그 외접 사각형을 함께 준다 */
function rotatedProposal(): Proposal {
  const rotated = { cx: 400, cy: 250, width: 200, height: 40, angle: 30, direction: true };
  const e = envelope(rotated);
  return {
    id: 'p1',
    cls: '긁힘',
    x: e.x,
    y: e.y,
    w: e.w,
    h: e.h,
    rotated,
    score: 0.9,
    certainty: 'certain',
    status: 'pending',
  };
}

describe('사전 박스: 회전 제안', () => {
  it('제안을 편집기 박스로 바꿔도 회전 정보를 잃지 않고 외접 사각형은 퍼센트가 된다', () => {
    const p = rotatedProposal();
    const box = proposalBox(p, SIZE);
    expect(box.rotated).toEqual(p.rotated);
    expect(box.x).toBeCloseTo((p.x / SIZE.width) * 100);
    expect(box.h).toBeCloseTo((p.h / SIZE.height) * 100);
  });

  it('채택·수정 후 채택으로 보내는 박스는 회전 좌표와 사진 안의 외접 사각형이다', () => {
    const box = proposalBox(rotatedProposal(), SIZE);
    const sent = pixelBox(box, SIZE);
    expect(sent.rotated).toEqual(box.rotated);
    const e = envelope(box.rotated!);
    expect(Math.abs(sent.x - e.x)).toBeLessThan(1e-3);
    expect(Math.abs(sent.w - e.w)).toBeLessThan(1e-3);
    expect(sent.x + sent.w).toBeLessThanOrEqual(SIZE.width);
  });

  it('축 정렬 제안은 이전처럼 회전 정보 없이 픽셀로 돌아온다', () => {
    const plain: Proposal = { ...rotatedProposal(), rotated: undefined };
    delete plain.rotated;
    const box = proposalBox(plain, SIZE);
    expect(box.rotated).toBeUndefined();
    expect(pixelBox(box, SIZE).rotated).toBeUndefined();
  });
});
