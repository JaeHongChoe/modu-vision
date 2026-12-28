import { expect, it } from 'vitest';
import { summaryProjectCount } from './homeHooks';

it('counts a stopped project once, even if only one inspection was stopped', () => {
  const item = { projectId: 'open' };
  expect(
    summaryProjectCount({
      items: [item],
      uncounted: [{ projectId: 'waiting' }],
      stoppedProjects: [item, { projectId: 'stopped' }, { projectId: null }],
    }),
  ).toBe(3);
});
