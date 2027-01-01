import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withWithdrawals, withdrawalBook } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';
import { servedCopies } from './testCopies';

const warning = { passCopyWarning: '사본을 확인하십시오.' };
const notice = { correctionWarning: '통보를 확인하십시오.' };
const one = {
  run: 'r',
  photoId: 1,
  state: 'waiting',
  place: '합격',
  target: '불합격',
  folderChanged: false,
  inPassFolder: true,
};
const two = { ...one, photoId: 2 };
const plan = { ...two, target: null, inPassFolder: false };
const unclear = { run: 'r', photoId: 2, state: 'unclear', publication: 'b' };
function tab() {
  let answer: object = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(answer) }));
  const book = withdrawalBook(api);
  return {
    async send(id: number, body: object = warning) {
      answer = body;
      await api.decideInspection('p', 'r', id, 'NG', { revision: 1, policyRevision: 'x' });
    },
    async status(data: object, more: object = warning) {
      answer = { ...more, passCopyIssues: servedCopies({ missing: 0, next: null, ...data }) };
      await api.operationsStatus('p');
    },
    at: (id: number) => shownAt(book.snapshot(), place.photo('p', 'r', id)).sentences,
    count: () => book.copies('p'),
  };
}

it('같은 검사에서 게시 계획과 게시 미확인은 새 취소 표시를 만들지 않고 실제 철회 표시는 남긴다', async () => {
  const t = tab();
  await t.status({ waiting: 2, inPassFolder: 1, items: [one, plan] });
  expect([t.at(1), t.at(2), t.count()]).toEqual([[warning.passCopyWarning], [], 1]);
  await t.status({ waiting: 1, unclear: 1, inPassFolder: 1, items: [unclear, one] });
  expect([t.at(1), t.at(2), t.count()]).toEqual([[warning.passCopyWarning], [], 1]);
  await t.status({ waiting: 2, inPassFolder: 1, items: [plan, two] });
  expect([t.at(1), t.at(2), t.count()]).toEqual([[], [warning.passCopyWarning], 1]);
});

it('W28 이전 취소가 끝나고 새 합격의 게시 여부만 모르는 사진은 다른 사진 때문에 취소 표시를 유지하지 않는다', async () => {
  const t = tab();
  await t.status({ waiting: 2, inPassFolder: 2, items: [one, two] });
  await t.status({ waiting: 1, unclear: 1, inPassFolder: 1, items: [unclear, one] });
  expect([t.at(1), t.at(2)]).toEqual([[warning.passCopyWarning], []]);
});

it('W29 대기 건수보다 행이 많은 전체 답으로 다른 사진의 쓰기 표시를 지우지 않는다', async () => {
  const t = tab();
  await t.send(2);
  await t.status({ waiting: 0, inPassFolder: 1, items: [one] });
  expect(t.at(2)).toEqual([warning.passCopyWarning]);
});

it('W30 대기 수와 목록이 맞지 않는 답으로 쓰기의 통보 표시를 지우지 않는다', async () => {
  const t = tab();
  await t.send(2, notice);
  await t.status({ waiting: 1, inPassFolder: 0, items: [] }, {});
  expect(t.at(2)).toEqual([notice.correctionWarning]);
});
