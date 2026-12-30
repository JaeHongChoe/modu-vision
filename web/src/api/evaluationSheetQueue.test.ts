import { describe, expect, it } from 'vitest';
import { askAgain, gaveWay } from './evaluationSheets';
import type { EvaluationPending } from './generated';
import { ApiError } from './types';

const pending: EvaluationPending = {
  id: 'eval_1',
  projectId: 'p',
  kind: 'sheet',
  state: 'running',
  stage: 'waiting',
};
const replaced = new ApiError('evaluation_sheet_replaced', '');

describe('더 새로운 요청에 순서를 내준 평가표', () => {
  it('실패로 보이지 않고 화면이 다시 요청한다', () => {
    expect(gaveWay(replaced)).toBe(true);
    expect(askAgain({ status: 'success', data: pending }, () => replaced)).toBe(3000);
  });

  it('다른 상태에서는 스스로 다시 요청하지 않는다', () => {
    expect(askAgain({ status: 'success', data: pending }, () => null)).toBe(false);
    expect(
      askAgain({ status: 'success', data: pending }, () => new ApiError('evaluation_failed', '')),
    ).toBe(false);
    expect(askAgain({ status: 'error', data: pending }, () => replaced)).toBe(false);
    expect(askAgain({ status: 'pending' }, () => replaced)).toBe(false);
  });
});
