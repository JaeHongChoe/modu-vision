import { expect, it } from 'vitest';
import { evalCharts } from '../../messages.evalcharts';
import { denseMissedFigure, missedFigure } from './DecisionStrip';

it('요약 카드의 놓친 비율은 내려 쓰지 않고, 아래 판정 기준 카드와 같다', () => {
  const card = missedFigure(1, 7, '장', null);
  expect(card?.line).toBe('평가한 불량 중 놓친 비율 14.3%');
  expect(evalCharts.tileMissed(1, 7)).toBe('검증 불량 7장 중 14.3%');
  expect(evalCharts.missedCost(1, 7)).toContain('7장 중 1장(14.3%)');
  expect(denseMissedFigure({ missed: 1, defects: 3 }, null)?.line).toContain('33.4%');
});
