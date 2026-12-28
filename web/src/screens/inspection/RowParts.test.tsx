import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { InspectionRow } from '../../api';
import { RowReason, RowThumb } from './RowParts';

const row = (over: Partial<InspectionRow>): InspectionRow => ({
  id: 5,
  name: '5.png',
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  reason: 'low_confidence',
  ...over,
});
const reason = (over: Partial<InspectionRow>) =>
  renderToStaticMarkup(<RowReason row={row(over)} />);

describe('검사한 사진 목록의 이유', () => {
  it('확정을 기다리는 사진은 재검으로 온 이유를 말한다', () => {
    expect(reason({})).toBe(' · 모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.');
    expect(reason({ needsReview: true })).toContain('note-line');
  });

  it('표본 확인 사진에는 어떤 상태에서도 이유를 보이지 않는다', () => {
    const audit = { fieldAssignment: { stream: 'audit' } } as Partial<InspectionRow>;
    expect(reason(audit)).toBe('');
    expect(reason({ ...audit, needsReview: true })).toBe('');
    expect(reason({ ...audit, reason: 'audit_sample' })).toBe('');
  });

  it('확정한 사진과 이유가 없는 사진에는 아무 말도 하지 않는다', () => {
    expect(reason({ decision: 'OK' })).toBe('');
    expect(reason({ verdict: 'OK' })).toBe('');
    expect(reason({ reason: null })).toBe('');
  });
});

it('작은 사진이 없거나 처리하지 못한 사진은 깨진 그림 대신 이유를 말한다', () => {
  const thumb = (over: Partial<InspectionRow>) =>
    renderToStaticMarkup(<RowThumb row={row(over)} />);
  expect(thumb({ thumbnailUrl: '/t/5' })).toContain('src="/t/5"');
  expect(thumb({})).toContain('role="img"');
  const failed = { thumbnailUrl: '/t/5', processingError: '손상된 파일' };
  expect(thumb(failed)).toContain('role="img"');
});
