import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withWithdrawals, withdrawalBook } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';
import { servedStatus } from './testCopies';

const copy = '사본을 확인하십시오.';
const notice = '수신 여부를 확인하십시오.';
const both = { passCopyWarning: copy, correctionWarning: notice };
const row = {
  run: 'r',
  photoId: 21,
  state: 'waiting',
  place: '합격',
  target: '재검',
  folderChanged: false,
  inPassFolder: true,
};
const others = Array.from({ length: 20 }, (_, i) => ({ ...row, photoId: i + 1 }));

function tab() {
  let answer: object = {};
  const api = withWithdrawals(
    createHttpApi({ fetch: async () => Response.json(servedStatus(await answer)) }),
  );
  const book = withdrawalBook(api);
  return {
    write(id = 'p') {
      answer = both;
      return api.decideInspection(id, 'r', 21, 'NG', { revision: 1, policyRevision: 'x' });
    },
    read(data: object, id = 'p') {
      answer = data;
      return api.operationsStatus(id);
    },
    at: (id = 'p') => shownAt(book.snapshot(), place.photo(id, 'r', 21)).sentences,
  };
}

it('두 탭에서 같은 검사 번호로 취소해도 먼저 물은 답과 다른 프로젝트의 답은 표시를 거두지 않는다', async () => {
  const a = tab(),
    b = tab();
  let finish = () => {};
  const before = a.read(
    new Promise<object>((resolve) => {
      finish = () => resolve({});
    }),
  );
  await Promise.all([a.write(), a.write('q'), b.write('q')]);
  finish();
  await before;
  await a.read({}, 'q');
  expect(a.at('q')).toEqual([]);
  expect(b.at('q')).toEqual([copy, notice]);
  expect(a.at()).toEqual([copy, notice]);
  await a.read({ ledgerLoss: { hadAddress: true } });
  await a.read({ stopped: { reason: 'unreadable' } });
  expect(a.at()).toEqual([copy, notice]);
  await a.read({ correctionWarning: notice });
  expect(a.at()).toEqual([notice]);
  await a.read({});
  expect(a.at()).toEqual([]);
});

it.each(['released', 'unconfirmed', 'missing', 'unclear'])(
  '쓰기 뒤 사진이 %s로 남으면 통보만 거둔다',
  async (state) => {
    const t = tab();
    await t.write();
    await t.read({
      passCopyIssues: {
        items: [{ run: 'r', photoId: 21, state }],
        next: null,
        inPassFolder: Number(state === 'released' || state === 'unconfirmed'),
        missing: 0,
        waiting: 0,
        [state]: 1,
      },
    });
    // unclear만 [copy]에서 바꿈: 게시 여부를 모르는 합격은 취소가 아니므로 표시를 붙들지 않습니다 (조정자, 2026-12-31).
    expect(t.at()).toEqual(state === 'unclear' ? [] : [copy]);
    await t.read({});
    expect(t.at()).toEqual([]);
  },
);

it('열린 21건 중 20건만 싣고 끝이라고 한 모순된 답은 표시를 남기고 온전한 답이 거둔다', async () => {
  const t = tab();
  await t.write();
  const page = { missing: 0, waiting: 21, inPassFolder: 21, items: others, next: 20 };
  await t.read({ ...both, passCopyIssues: page });
  expect(t.at()).toEqual([copy, notice]);
  await t.read({ passCopyWarning: copy, passCopyIssues: { ...page, next: null } });
  // [copy]에서 바꿈: 수와 목록이 맞지 않는 답은 통보의 표시도 거두지 않습니다. P6은 모든 표시에 적용됩니다 (조정자, 2026-12-31).
  expect(t.at()).toEqual([copy, notice]);
  await t.read({
    passCopyWarning: copy,
    passCopyIssues: { ...page, next: null, waiting: 20, inPassFolder: 20 },
  });
  expect(t.at()).toEqual([]);
});

it('W24 합격 폴더 수만 맞고 대기 수와 목록이 맞지 않는 답은 쓰기 표시를 거두지 않는다', async () => {
  const t = tab();
  await t.write();
  await t.read({
    passCopyIssues: { missing: 0, waiting: 1, inPassFolder: 0, items: [], next: null },
  });
  // [copy]에서 바꿈: P6은 모든 표시에 적용됩니다 (조정자, 2026-12-31).
  expect(t.at()).toEqual([copy, notice]);
});
