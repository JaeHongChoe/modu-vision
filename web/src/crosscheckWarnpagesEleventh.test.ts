import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withdrawalBook, withWithdrawals } from './api/withdrawalWarnings';
import { frameSentences } from './domain/withdrawal';

const retry = '서버가 다시 시도합니다.';
const remove = '서버에서 옮길 수 없습니다.';
const issues = {
  waiting: 1,
  missing: 0,
  inPassFolder: 1,
  warnsPhoto: 1,
  items: [
    {
      run: 'a',
      photoId: 1,
      state: 'waiting',
      inPassFolder: true,
      warnsPhoto: true,
      target: '불합격',
    },
  ],
  next: null,
};

function tab() {
  let body: object = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(body) }));
  const book = withdrawalBook(api);
  return {
    async project(passCopyWarning: string) {
      body = { passCopyIssues: issues, passCopyWarning };
      await api.operationsStatus('p');
    },
    async runs(passCopyWarning: string) {
      body = { items: [{ id: 'a', passCopyWarning }] };
      await api.listInspections('p');
    },
    frame: () => frameSentences(book.snapshot(), 'p').map(({ text }) => text),
  };
}

it('현황 뒤의 검사 목록이 처음으로 직접 꺼내라고 하면 틀에 그 문장이 있다', async () => {
  const d = tab();
  await d.runs(retry);
  await d.project(retry);
  await d.runs(remove);
  expect(d.frame()).toContain(remove);
});

// 현황이 ‘다시 시도’로 바뀐 뒤 물은 목록의 말이다. 앞의 목록도 같은 말을 했다는 까닭으로 감추면 안 된다.
it.fails(
  'WP26 현황이 다른 말을 한 뒤 검사 목록이 다시 직접 꺼내라고 하면 틀에 그 문장이 있다',
  async () => {
    const d = tab();
    await d.runs(remove);
    await d.project(retry);
    expect(d.frame()).toEqual([retry]);
    await d.runs(remove);
    expect(d.frame()).toContain(remove);
  },
);
