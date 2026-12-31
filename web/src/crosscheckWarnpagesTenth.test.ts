import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withdrawalBook, withWithdrawals } from './api/withdrawalWarnings';
import { frameSentences } from './domain/withdrawal';
import { withdrawal as W } from './messages';

const retry = '서버가 다시 시도합니다.';
const remove = '서버에서 옮길 수 없습니다.';
const row = (run: string, photoId: number) => ({
  run,
  photoId,
  state: 'waiting',
  inPassFolder: true,
  warnsPhoto: true,
  target: '불합격',
});
const issues = {
  waiting: 2,
  missing: 0,
  inPassFolder: 2,
  warnsPhoto: 2,
  items: [row('a', 1), row('b', 2)],
  next: null,
};

function tab() {
  let body: object | Promise<object> = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(await body) }));
  const book = withdrawalBook(api);
  const list = (a: string, b: string) => ({
    items: [
      { id: 'a', passCopyWarning: a },
      { id: 'b', passCopyWarning: b },
    ],
  });
  return {
    async project(passCopyWarning: string) {
      body = { passCopyIssues: issues, passCopyWarning };
      await api.operationsStatus('p');
    },
    async runs(a: string, b: string) {
      body = list(a, b);
      await api.listInspections('p');
    },
    async run(passCopyWarning: string) {
      body = { id: 'a', passCopyWarning };
      await api.getInspection('p', 'a');
    },
    async write(passCopyWarning: string) {
      body = { passCopyWarning };
      await api.decideInspection('p', 'a', 1, 'NG', { revision: 0, policyRevision: 'x' });
    },
    laterRuns() {
      let done!: (reply: object) => void;
      body = new Promise<object>((resolve) => {
        done = resolve;
      });
      const sent = api.listInspections('p');
      return async (a: string, b: string) => {
        done(list(a, b));
        await sent;
      };
    },
    /** 프로젝트의 틀이 그리는 말 그대로 */
    frame: () =>
      frameSentences(book.snapshot(), 'p').map(({ text, earlier }) =>
        earlier ? `${W.earlier} ${text}` : text,
      ),
  };
}

it.fails(
  'WP22 먼저 물은 검사 목록이 늦게 와도 나중에 물은 검사의 직접 꺼내라는 문장을 지우지 않는다',
  async () => {
    const d = tab();
    const finish = d.laterRuns();
    await d.run(remove);
    expect(d.frame()).toEqual([remove]);
    await finish(retry, retry);
    expect(d.frame()).toContain(remove);
  },
);

it.fails('WP23 쓰기 뒤에 물은 답의 문장을 이전 조회의 안내라고 하지 않는다', async () => {
  const d = tab();
  await d.write(retry);
  // 운영 현황은 읽지 못하고, 쓰기 뒤에 물은 검사 목록만 더 급한 문장을 말한다.
  await d.runs(remove, retry);
  expect(d.frame()).toHaveLength(2);
  expect(d.frame()).toContain(remove);
});

it.fails('WP24 같은 검사 목록을 다시 받아도 틀의 문장이 늘었다 줄었다 하지 않는다', async () => {
  const d = tab();
  await d.runs(retry, remove);
  const seen = [];
  for (let i = 0; i < 2; i++) {
    await d.project(remove);
    seen.push(d.frame());
    await d.runs(retry, remove);
    seen.push(d.frame());
  }
  expect(seen).toEqual([[remove], [remove], [remove], [remove]]);
});
