import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withdrawalBook, withWithdrawals } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';

const both = { passCopyWarning: '사본이 남았습니다.', correctionWarning: '통보를 확인하십시오.' };
const photo = place.photo('p', 'a', 7);

// 요청이 출발한 차례와 서버가 내용을 읽은 차례, 답이 도착한 차례는 서로 다를 수 있다.
function desk() {
  const replies: ((data: object, status?: number) => void)[] = [];
  const api = withWithdrawals(
    createHttpApi({
      fetch: () =>
        new Promise<Response>((resolve) => {
          replies.push((data, status = 200) => resolve(Response.json(data, { status })));
        }),
    }),
  );
  const book = withdrawalBook(api);
  return {
    book,
    project: () => api.operationsStatus('p'),
    run: () => api.getInspection('p', 'a'),
    rows: (id = 'a') => api.listInspectionRows('p', id),
    reject: () => api.decideInspection('p', 'a', 7, 'NG', { revision: 1, policyRevision: 'x' }),
    write: () => api.undoInspection('p', 'a', 7, { revision: 1, policyRevision: 'x' }),
    answer: async (index: number, request: Promise<unknown>, data: object, status?: number) => {
      await expect.poll(() => replies.length).toBeGreaterThan(index);
      replies[index]!(data, status);
      await request;
    },
    said: (scope = photo) => shownAt(book.snapshot(), scope).sentences,
  };
}

it('늦은 조회, 다른 쓰기, 검사 둘의 조회, 중지, 유실, 통신 오류 뒤에도 쓰기의 두 경고를 따로 거둔다', async () => {
  const d = desk();
  const old = d.project();
  await d.answer(1, d.write(), both);
  await d.answer(0, old, {});
  await d.answer(2, d.write(), { passCopyWarning: null });
  await d.answer(3, d.run(), {});
  await d.answer(4, d.rows(), { items: [{ id: 7 }] });
  await d.answer(5, d.rows('b'), { items: [{ id: 7, passCopyWarning: both.passCopyWarning }] });
  expect(d.said(place.photo('p', 'b', 7))).toEqual([both.passCopyWarning]);
  await d.answer(6, d.project(), { stopped: { reason: 'unreadable', inspections: [] } });
  await d.answer(7, d.project(), { ledgerLoss: { hadAddress: true } });
  await expect(d.answer(8, d.project(), { code: 'busy' }, 503)).rejects.toThrow();
  expect(d.said()).toEqual(Object.values(both));
  expect(d.book.unknown('p')).toBe(true);
  await d.answer(9, d.project(), { correctionWarning: both.correctionWarning });
  expect(d.said()).toEqual([both.correctionWarning]);
  expect(d.said(place.run('p', 'b'))).toEqual([]);
  await d.answer(10, d.project(), {});
  expect(d.said('p')).toEqual([]);
  expect(d.book.unknown('p')).toBe(false);
});

async function overlap() {
  const d = desk();
  const photos = d.rows();
  const run = d.run();
  await d.answer(0, photos, { items: [{ id: 7, ...both }] });
  const before = d.said();
  await d.answer(1, run, {});
  return { d, before };
}

it('사진에서 두 경고를 읽었고 이후에 시작한 전체 조회는 둘 다 거둘 수 있다', async () => {
  const { d, before } = await overlap();
  expect(before).toEqual(Object.values(both));
  await d.answer(2, d.project(), {});
  expect(d.said('p')).toEqual([]);
});

it('W1 사진의 경고가 도착하기 전에 보낸 검사 조회는 두 경고를 거두지 않는다', async () => {
  const { d } = await overlap();
  expect(d.said()).toEqual(Object.values(both));
});

it('W2 유실을 알린 전체 조회보다 먼저 보낸 답으로 확인 불가 안내를 거두지 않는다', async () => {
  const d = desk();
  const old = d.project();
  await d.answer(1, d.project(), { ledgerLoss: { hadAddress: true } });
  await d.answer(0, old, {});
  expect(d.book.unknown('p')).toBe(true);
});

it('늦게 다시 온 과거 경고도 다음 전체 조회 뒤에는 남지 않는다', async () => {
  const d = desk();
  await d.answer(0, d.write(), both);
  const slow = d.rows();
  await d.answer(2, d.project(), {});
  expect(d.said('p')).toEqual([]);
  await d.answer(1, slow, { items: [{ id: 7, ...both }] });
  expect(d.said()).toEqual(Object.values(both));
  await d.answer(3, d.project(), {});
  expect(d.said('p')).toEqual([]);
});

const permutations = [
  [0, 1, 2],
  [0, 2, 1],
  [1, 0, 2],
  [1, 2, 0],
  [2, 0, 1],
  [2, 1, 0],
];
const lost = { ledgerLoss: { hadAddress: true } };
for (const kind of ['경고', '확인 불가']) {
  const answer = kind === '경고' ? both : lost;
  const visible = (d: ReturnType<typeof desk>) =>
    kind === '경고' ? d.said('p').length === 2 : d.book.unknown('p');
  for (const order of permutations)
    it(kind + ' 답과 빈 답 둘의 도착 순서 ' + order.join('-'), async () => {
      const d = desk();
      const reads = [d.project(), d.project(), d.project()];
      // WP22 같은 프로젝트는 지금까지 도착한 답 중 마지막에 물은 답을 따른다.
      let latest = -1;
      for (const index of order) {
        latest = Math.max(latest, index);
        await d.answer(index, reads[index]!, index === 1 ? answer : {});
        expect(visible(d)).toBe(latest === 1);
      }
      await d.answer(3, d.project(), {});
      expect(visible(d)).toBe(false);
    });

  it(kind + ' 재확인 전에 출발한 정상 답과 중간의 503은 거두지 않는다', async () => {
    const d = desk();
    const first = d.project();
    const old = d.project();
    await d.answer(0, first, answer);
    const between = d.project();
    await expect(d.answer(3, d.project(), { code: 'busy' }, 503)).rejects.toThrow();
    expect(visible(d)).toBe(true);
    await d.answer(4, d.project(), answer);
    await d.answer(1, old, {});
    await d.answer(2, between, {});
    expect(visible(d)).toBe(true);
    await d.answer(5, d.project(), {});
    expect(visible(d)).toBe(false);
  });
}

it('불합격 확정은 유실 안내를 거두지 않고, 진행 중인 전체 조회는 쓰기 경고와 유실을 모두 둔다', async () => {
  const d = desk();
  const old = d.project();
  await d.answer(1, d.project(), lost);
  await d.answer(2, d.reject(), both);
  await d.answer(0, old, {});
  expect(d.said()).toEqual(Object.values(both));
  expect(d.book.unknown('p')).toBe(true);
  await d.answer(3, d.project(), {});
  expect(d.said('p')).toEqual([]);
  expect(d.book.unknown('p')).toBe(false);
});
