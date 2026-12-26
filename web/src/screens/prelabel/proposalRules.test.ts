import { describe, expect, it } from 'vitest';
import type { PrelabelBudgetRow } from '../../api';
import { proposalMaking, proposals } from '../../messages.proposals';
import { mostlyWrong } from './proposalRules';

const row = (over: Partial<PrelabelBudgetRow> = {}): PrelabelBudgetRow => ({
  budget: 3,
  threshold: 0.01,
  falsePerPhoto: 1.65,
  pointingRecall: 0.5,
  iou50Recall: 0.4,
  medianProposals: 2,
  p90Proposals: 4,
  truncatedPhotos: 0,
  ...over,
});

describe('잘못된 박스가 더 많은 기준', () => {
  it('검증 사진에서 센 두 수를 비교하고 그대로 말한다', () => {
    expect(mostlyWrong(row(), 20, 20)).toEqual({ wrong: 33, found: 10 });
    expect(proposalMaking.mostlyWrong(33, 10)).toContain(
      '검증 사진에서 잘못된 박스가 33개, 위치를 찾은 불량이 10개였습니다.',
    );
    expect(mostlyWrong(row({ falsePerPhoto: 0.2 }), 20, 20)).toBeNull();
  });
  it('기준이 없거나 정답 수를 모르면 말하지 않는다', () => {
    expect(mostlyWrong(row({ threshold: null }), 20, 20)).toBeNull();
    expect(mostlyWrong(row(), undefined, 20)).toBeNull();
    expect(mostlyWrong(row(), 20, undefined)).toBeNull();
  });
});

describe('사진 확인의 문구', () => {
  it('박스가 없으면 불량 없음, 있으면 박스 수를 말한다', () => {
    expect(proposals.confirmedNone('검사자')).toBe('검사자님이 불량 없음으로 확인했습니다.');
    expect(proposals.confirmedNone(null)).toBe('불량 없음으로 확인했습니다.');
    expect(proposals.confirmedBoxes('검사자', 2)).toBe(
      '검사자님이 확인을 완료했습니다. 저장된 박스는 2개입니다.',
    );
  });
});
