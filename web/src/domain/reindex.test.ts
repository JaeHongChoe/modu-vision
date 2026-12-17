import { expect, it } from 'vitest';
import { reviewedReindex } from './reindex';

it('재색인할 프로젝트, 사진 수와 대조 값이 모두 있어야 합니다', () => {
  const projectName = '첫 검사';
  const plan = {
    projectName,
    revision: '1'.repeat(64),
    registered: 9,
    unchanged: 6,
    added: 1,
    missing: 2,
    changed: 1,
    indexed: 8,
  };
  expect(reviewedReindex(plan, projectName)).toBe(true);
  expect(reviewedReindex(undefined, projectName)).toBe(false);
  for (const change of [
    { projectName: '다른 검사' },
    { revision: '1'.repeat(63) },
    { revision: 'x'.repeat(64) },
    { registered: 10 },
    { indexed: 9 },
    { unchanged: Number.NaN },
    { missing: -1, registered: 6 },
    { added: 1.5, indexed: 8.5 },
  ])
    expect(reviewedReindex({ ...plan, ...change }, projectName)).toBe(false);
});
