import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withWithdrawals, withdrawalBook } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';
import { servedCopies } from './testCopies';

const copy = '사본을 확인하십시오.';
const notice = '통보를 확인하십시오.';
const row = (photoId: number) => ({
  run: 'r',
  photoId,
  state: 'waiting',
  place: '합격',
  target: '불합격',
  folderChanged: false,
  inPassFolder: true,
});
const twenty = Array.from({ length: 20 }, (_, i) => row(i + 1));
const whole = { missing: 0, waiting: 20, inPassFolder: 20, items: twenty, next: null };
const partial = { ...whole, waiting: 21, inPassFolder: 21, next: 20 };

function desk() {
  let answer: object = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(answer) }));
  const book = withdrawalBook(api);
  return {
    async write() {
      answer = { passCopyWarning: copy, correctionWarning: notice };
      await api.decideInspection('p', 'r', 21, 'NG', { revision: 1, policyRevision: 'x' });
    },
    async read(issues: object | null, warning = true) {
      answer = {
        passCopyIssues: issues && servedCopies(issues),
        passCopyWarning: warning ? copy : null,
      };
      await api.operationsStatus('p');
    },
    at: (id = 21) => shownAt(book.snapshot(), place.photo('p', 'r', id)).sentences,
    count: () => book.copies('p'),
    unsure: () => book.unsettled('p'),
  };
}
it('20행 전체와 21건의 첫 20행을 구별하고 빈 전체 답으로 표시를 거둔다', async () => {
  const t = desk();
  await t.write();
  await t.read(partial);
  expect(t.count()).toBe(21);
  expect(t.at()).toContain(copy);
  await t.read(whole);
  expect(t.count()).toBe(20);
  expect(t.at()).toEqual([]);
  await t.read(null, false);
  expect([t.at(1), t.count()]).toEqual([[], 0]);
});
it.each([
  ['전체 대기 한 건 초과', { ...whole, waiting: 21 }],
  ['전체 합격 한 건 부족', { ...whole, inPassFolder: 19 }],
  ['첫 쪽 대기 한 건 부족', { ...partial, waiting: 19 }],
  ['첫 쪽 합격 한 건 부족', { ...partial, inPassFolder: 19 }],
  ['빈 합계에 한 행', { ...whole, items: [row(1)], waiting: 0, inPassFolder: 0 }],
  ['전체 답의 대기 수가 null', { ...whole, waiting: null }],
  ['전체 답의 합격 수가 null', { ...whole, inPassFolder: null }],
] as const)('%s이면 두 번째부터 안내하고 다음 전체 답이 바로잡는다', async (_, bad) => {
  const t = desk();
  await t.write();
  await t.read(bad);
  expect([t.count(), t.unsure(), t.at()]).toEqual([null, false, [copy, notice]]);
  await t.read(bad);
  expect([t.count(), t.unsure(), t.at()]).toEqual([null, true, [copy, notice]]);
  await t.read(whole);
  expect([t.count(), t.unsure(), t.at()]).toEqual([20, false, []]);
});

it.fails('W33 다음 쪽이 있는 첫 20행으로 쓰기의 통보 표시를 거두지 않는다', async () => {
  const t = desk();
  await t.write();
  await t.read(partial);
  expect(t.at()).toEqual([copy, notice]);
});

it('W34 다음 쪽을 주지 않은 답의 합계가 행보다 한 건 많으면 수를 확정하지 않는다', async () => {
  const t = desk();
  await t.read({ ...partial, next: undefined });
  expect(t.count()).toBeNull();
});

it('W35 첫 쪽에서 한 건만 합격 폴더에 남았다고 하면서 앞서 읽은 두 사진을 모두 표시하지 않는다', async () => {
  const t = desk();
  await t.read({ ...whole, waiting: 2, inPassFolder: 2, items: [row(1), row(2)] });
  const plans = twenty
    .slice(1)
    .map((item) => ({ ...item, photoId: item.photoId + 1, target: null, inPassFolder: false }));
  await t.read({
    ...partial,
    released: 0,
    unconfirmed: 0,
    found: 0,
    folderChanged: 0,
    inPassFolder: 1,
    items: [row(1), ...plans],
  });
  const marks = [1, 2].filter((id) => t.at(id).includes(copy));
  expect([t.count(), marks]).toEqual([1, [1]]);
});

it('W36 필수 대기 수가 없는 목록으로 쓰기 표시를 거두지 않는다', async () => {
  const t = desk();
  await t.write();
  await t.read({ ...whole, waiting: undefined });
  expect(t.at()).toEqual([copy, notice]);
});
