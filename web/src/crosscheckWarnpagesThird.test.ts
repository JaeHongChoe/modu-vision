import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withdrawalBook, withWithdrawals } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';
import { servedStatus } from './testCopies';

const copy = '사본이 남았습니다.';
const notice = '통보를 확인하십시오.';
const both = { passCopyWarning: copy, correctionWarning: notice };
const items = Array.from({ length: 20 }, (_, i) => ({
  run: 'r',
  photoId: i + 1,
  state: 'waiting',
  place: '합격',
  target: '재검',
  folderChanged: false,
  inPassFolder: true,
}));
function tab() {
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(answer) }));
  let answer: object = {};
  const book = withdrawalBook(api);
  return {
    project: (data: object, id = 'p') => {
      answer = servedStatus(data);
      return api.operationsStatus(id);
    },
    rows: (id = 'p') => {
      answer = { items: [{ id: 21, ...both }] };
      return api.listInspectionRows(id, 'r');
    },
    at: (id = 'p') => shownAt(book.snapshot(), place.photo(id, 'r', 21)).sentences,
    book,
  };
}

it('다음 쪽이 있는 답, 없는 답, 통보 경고와 다른 프로젝트를 구분한다', async () => {
  const a = tab();
  const b = tab();
  await a.rows();
  await a.rows('q');
  await b.rows('q');
  await a.project({
    ...both,
    passCopyIssues: { missing: 0, waiting: 21, inPassFolder: 21, items, next: 20 },
  });
  expect(a.at()).toEqual([copy, notice]);
  await a.project({
    ...both,
    passCopyIssues: { missing: 0, waiting: 20, inPassFolder: 20, items, next: null },
  });
  expect(a.at()).toEqual([notice]);
  expect(a.at('q')).toEqual([copy, notice]);
  expect(b.at('q')).toEqual([copy, notice]);
  await a.project({});
  expect(a.at()).toEqual([]);
});

it('진행 중인 빈 답과 이름이 없는 전체 답은 쓰기 경고를 먼저 지우지 않는다', async () => {
  const a = tab();
  const old = a.project({});
  a.book.acted(place.photo('p', 'r', 21), both);
  await old;
  expect(a.at()).toEqual([copy, notice]);
  await a.project({
    ...both,
    passCopyIssues: { missing: 0, waiting: 20, inPassFolder: 20, items, next: null },
  });
  // 4차 결정 2: 쓰기 뒤에 보낸 빠짐없는 답에 이 사진이 없으면 사본의 표시만 거두고 통보의 표시는 남긴다.
  expect(a.at()).toEqual([notice]);
  await a.project({});
  expect(a.at()).toEqual([]);
});

// left_by_receipts는 첫 20건만 싣고 다음 쪽 번호를 주지 않는다.
it('W13 중지된 프로젝트의 영수증 21건 중 처음 20건만 실은 답은 21번의 사본 표시를 지우지 않는다', async () => {
  const a = tab();
  const photo = place.photo('p', 'r', 21);
  a.book.read(a.book.begin(), [[photo, { passCopyWarning: copy }]]);
  await a.project({
    stopped: { reason: 'unreadable', inspections: [] },
    passCopyWarning: copy,
    passCopyIssues: { missing: 0, waiting: 21, inPassFolder: 21, items, next: null },
  });
  expect(a.at()).toEqual([copy]);
});
