import { expect, it } from 'vitest';
import { lifecycle } from './messages.lifecycle';
import { deleteRun } from './messages.sfRun';

it('검사 삭제 확인은 남은 재검이 있을 때만 그 장수를 먼저 말한다', () => {
  const usual = lifecycle.deleteRunBody;
  expect(deleteRun.body(0, usual)).toBe(usual);
  expect(deleteRun.body(1204, usual)).toBe(
    `이 검사에는 남은 재검 1,204장이 있습니다. 검사를 삭제하면 이 사진의 판정을 확정할 수 없습니다. ${usual}`,
  );
});
