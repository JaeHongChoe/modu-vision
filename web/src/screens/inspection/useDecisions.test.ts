import { describe, expect, it } from 'vitest';
import type { InspectionRow } from '../../api';
import { undoTarget } from './useDecisions';

const row = (over: Partial<InspectionRow> = {}): InspectionRow => ({
  id: 7,
  name: 'a.png',
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});
const recorded = row({ decision: 'NG', decisionRevision: 1, reviewer: 'x' });

describe('확정 직후의 되돌리기', () => {
  it('확정한 기록이 없으면 되돌릴 행이 없다', () => {
    expect(undoTarget(null, [row()])).toBeUndefined();
  });

  it('목록이 확정 전 행을 들고 있어도 서버가 돌려준 기록 번호로 되돌린다', () => {
    const last = { rowId: 7, label: '불합격', row: recorded };
    expect(undoTarget(last, [row()])).toBe(recorded);
    expect(undoTarget(last, [])).toBe(recorded);
  });

  it('목록을 다시 읽어 같거나 더 새로운 기록 번호가 오면 그 행을 쓴다', () => {
    const last = { rowId: 7, label: '불합격', row: recorded };
    const live = row({ decision: 'NG', decisionRevision: 1 });
    expect(undoTarget(last, [live])).toBe(live);
    const other = row({ decision: 'OK', decisionRevision: 3 });
    expect(undoTarget(last, [other])).toBe(other);
  });
});
