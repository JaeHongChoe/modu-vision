import { expect, it } from 'vitest';
import { startChecks } from './messages.startChecks';

const sample = { split: 'test' as const, good: 8, defects: 8, minimum: 5 };

it('names what the evaluation lacks, and nothing when both are enough', () => {
  const short = startChecks.evaluationShort;
  expect(short(sample)).toBe(false);
  expect(short({ ...sample, good: 0 })).toBe('평가에 쓸 양품 0장(판단하려면 5장 이상)');
  expect(short({ ...sample, good: 5, defects: 4 })).toBe('평가에 쓸 불량 4장(판단하려면 5장 이상)');
  expect(short({ ...sample, good: 0, defects: 4 })).toBe(
    '평가에 쓸 양품 0장, 불량 4장(판단하려면 5장 이상)',
  );
});

it('leaves the defects out when the line above has said them', () => {
  expect(startChecks.evaluationShort({ ...sample, defects: 0 }, true)).toBe(false);
  expect(startChecks.evaluationShort({ ...sample, good: 1, defects: 0 }, true)).toBe(
    '평가에 쓸 양품 1장(판단하려면 5장 이상)',
  );
});
