import { expect, it } from 'vitest';
import type { QueueItem } from '../../api/projectAccess';
import { askedQuestion, exactly } from './askedQuestion';

it('이동과 함께 받은 질문만 읽고, 다른 값이면 오늘을 그대로 보인다', () => {
  const question = { project: 'p', item: 'expert/p_1/2' };
  expect(askedQuestion({ question })).toEqual(question);
  for (const state of [
    null,
    undefined,
    {},
    { question: null },
    { question: { project: 'p' } },
    { question: { ...question, item: 'inspection/r-1' } },
    { createTask: 'anomaly' },
  ])
    expect(askedQuestion(state)).toBeNull();
});

it('목록이 다른 질문으로 답하면 가리킨 질문으로 여기지 않는다', () => {
  const row = (id: string, kind: QueueItem['kind'] = 'expert'): QueueItem => ({
    id,
    kind,
    claimedBy: null,
  });
  expect(exactly([row('expert/a/1')], 'expert/a/1')?.id).toBe('expert/a/1');
  expect(exactly([row('expert/a/2')], 'expert/a/1')).toBeNull();
  expect(exactly([], 'expert/a/1')).toBeNull();
});
