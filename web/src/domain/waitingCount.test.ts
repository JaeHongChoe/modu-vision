import { expect, it } from 'vitest';
import type { QueueItem } from '../api/projectAccess';
import { countWaiting } from './waitingCount';

const first: QueueItem = {
  kind: 'inspection',
  id: 'inspection/r-1',
  run: 'r',
  claimedBy: 'me',
  group: { total: 5, mine: 1, rejected: 1, runCount: 2 },
};

it('대표 사진은 묶음에 포함하고 상세 사진은 한 장씩 센다', () => {
  const held = {
    ...first,
    id: 'inspection/r-2',
    group: { total: 4, mine: 2, rejected: 2, runCount: 4 },
  };
  const one = { ...first, id: 'inspection/s-1', group: null, trial: true, run: 's' };
  expect(countWaiting([first, held, one], 'r')).toMatchObject({
    total: 10,
    mine: 4,
    rejected: 3,
    trialCount: 1,
    runCount: 6,
  });
  expect(countWaiting([first, held, one], 's').runCount).toBeNull();
  expect(
    countWaiting([{ ...first, group: { total: 5, mine: 0, rejected: 0 } }], 'r').runCount,
  ).toBeNull();
});

it('홈 카드와 검사별 집계에서 여는 검사와 비운영 검사 수를 전체에 다시 더하지 않는다', () => {
  const entry = { total: 5, runId: 'r', runCount: 4, trialCount: 1 };
  expect(countWaiting([entry], 'r')).toMatchObject({ total: 5, runCount: 4, trialCount: 1 });
  expect(
    countWaiting([entry, { total: 3, runId: 's', runCount: 3, trialCount: 2 }], 'r'),
  ).toMatchObject({ total: 8, runCount: 4, trialCount: 3 });
});
