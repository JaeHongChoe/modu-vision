import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { OperationTrends } from '../../api/generated';
import { PartialTrends } from './PartialTrends';

const totals = {
  total: 3,
  passed: 3,
  failed: 0,
  pending: 0,
  routed: 3,
  yieldRate: 1,
  reviewRate: 1,
};
const data = (confirmedFail: number) =>
  ({
    uncertainRecords: 1,
    totals,
    hold: { confirmedFail: 0, earlier: { models: 1, held: 3, confirmedFail } },
  }) as unknown as OperationTrends;
const alert = (confirmedFail: number) =>
  renderToStaticMarkup(<PartialTrends data={data(confirmedFail)}>{null}</PartialTrends>).split(
    '<details',
  )[0]!;

it('읽지 못한 기록이 있어도 이전 운영 모델이 놓쳤을 불량은 펼치기 전에 보인다', () => {
  expect(alert(2)).toContain('합격으로 판단한 사진 3장 중 2장을 사람이 불합격으로 확정했습니다.');
  expect(alert(0)).not.toContain('이전 운영 모델');
});
