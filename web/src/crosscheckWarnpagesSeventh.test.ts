import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withWithdrawals, withdrawalBook } from './api/withdrawalWarnings';
import { place } from './domain/withdrawal';
import { servedCopies } from './testCopies';

const warning = { passCopyWarning: '사본을 확인하십시오.' };
const photo = place.photo('p', 'r', 1);
const run = place.run('p', 'r');
const line = place.line('p', 'd');
const watch = place.drift('p');
const waiting = (photoId: number) => ({
  run: 'r',
  photoId,
  state: 'waiting',
  inPassFolder: true,
  place: '합격',
  target: '불합격',
});
const empty = {
  missing: 0,
  released: 0,
  unconfirmed: 0,
  found: 0,
  folderChanged: 0,
  inPassFolder: 0,
  waiting: 0,
  next: null,
  items: [],
};
const one = { ...empty, waiting: 1, inPassFolder: 1, items: [waiting(1)] };
const byHand = (state: string, place: string | null = null) => ({
  ...empty,
  [state]: 1,
  inPassFolder: Number(state === 'released' || state === 'unconfirmed' || place === '합격'),
  items: [{ run: 'r', photoId: 1, state, place }],
});
const plan = (photoId: number) => ({ ...waiting(photoId), target: null, inPassFolder: false });

function tab() {
  let answer: object = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(answer) }));
  const book = withdrawalBook(api);
  return {
    async status<T extends { inPassFolder: number }>(issues: T) {
      const passCopyIssues = servedCopies(issues);
      answer = { passCopyIssues, ...(passCopyIssues.warnsPhoto ? warning : {}) };
      await api.operationsStatus('p');
    },
    async write(onlyPhoto = false) {
      answer = warning;
      await api.decideInspection('p', 'r', 1, 'NG', { revision: 0, policyRevision: 'x' });
      if (onlyPhoto) return;
      await api.cancelInspection('p', 'r');
      await api.projectAccess!.confirmLine!('p', 'd', { revision: 1, verdict: null });
      await api.field!.recheckPasses('p', 'h');
    },
    async read(id = 1, warned = true) {
      answer = { items: [{ id, ...(warned && warning) }] };
      await api.listInspectionRows('p', 'r');
    },
    marks: () =>
      book
        .snapshot()
        .filter((x) => x.place !== place.project('p'))
        .map((x) => [x.place, x.from]),
    count: () => book.copies('p'),
    notice: () => book.inPassFolder('p'),
    unsettled: () => book.unsettled('p'),
    firstList: () => book.firstListOnly('p'),
  };
}
const writes = [photo, run, line, watch].map((p) => [p, 'act']);
const read = [[photo, 'read']];

it.each([
  ['등록 해제', byHand('released')],
  ['폴더 미확인', byHand('unconfirmed')],
  ['합격 폴더에서 발견', byHand('found', '합격')],
  ['미발견', byHand('missing')],
  [
    '폴더 변경',
    { ...one, folderChanged: 1, items: [{ ...waiting(1), place: null, folderChanged: true }] },
  ],
] as const)('%s인 같은 사진은 네 쓰기 표시를 모두 유지하고 해결 후에 거둔다', async (_, issues) => {
  const d = tab();
  await d.write();
  await d.status(issues);
  expect(d.marks().filter(([, origin]) => origin === 'act')).toEqual(writes);
  expect(d.count()).toBe(issues.inPassFolder);
  await d.status(empty);
  expect(d.marks()).toEqual([]);
});

it('이전 서버의 대기 행은 확인되지 않은 합계로 처리한다', async () => {
  const d = tab();
  await d.write();
  await d.read();
  const old = { ...one, items: [{ ...waiting(1), inPassFolder: undefined }] };
  await d.status(old);
  await d.status(old);
  expect([d.marks(), d.count(), d.notice(), d.unsettled()]).toEqual([
    [...writes, ...read],
    null,
    null,
    true,
  ]);
  await d.status(one);
  expect([d.count(), d.unsettled()]).toEqual([1, false]);
});

it('미발견 종류가 정해지면 다른 사진의 쓰기 표시는 거두고 라인과 양품 감시는 남긴다', async () => {
  const d = tab();
  await d.write();
  const items = Array.from({ length: 20 }, (_, i) => ({
    state: 'missing',
    run: 'r',
    photoId: i + 2,
    inPassFolder: false,
  }));
  await d.status({ ...empty, missing: 21, items, next: 20 });
  expect(d.marks().filter(([, from]) => from === 'act')).toEqual(writes);
  await d.status({ ...empty, missing: 20, items });
  // 같은 검사의 다른 사진이므로 검사 표시도 남는다.
  expect(d.marks().filter(([, from]) => from === 'act')).toEqual(writes.slice(1));
  expect(d.marks().filter(([, from]) => from === 'read')).toHaveLength(20);
  await d.status(empty);
  expect(d.marks()).toEqual([]);
});

it('첫 쪽의 행 순서에 무관하게 합격 폴더 두 행을 모두 대조한다', async () => {
  const other = { ...waiting(3), place: '재검' };
  const rows = [other, ...Array.from({ length: 18 }, (_, i) => plan(i + 4)), waiting(2)];
  for (const items of [rows, [...rows].reverse()]) {
    const d = tab();
    await d.write();
    await d.read();
    await d.status({ ...empty, waiting: 21, inPassFolder: 2, next: 20, items });
    expect(d.count()).toBe(2);
    expect(d.marks().some(([at]) => at === photo)).toBe(false);
    expect(d.marks().filter(([, from]) => from === 'read')).toHaveLength(2);
  }
});

it('첫 쪽에 안 들어오는 사본보다 이전 쓰기 표시가 많으면 같은 답으로는 수가 확정되지 않는다', async () => {
  const d = tab();
  await d.write();
  const items = Array.from({ length: 20 }, (_, i) => waiting(i + 3));
  const first = { ...empty, waiting: 21, inPassFolder: 21, items, next: 20 };
  await d.status(first);
  expect(d.count()).toBe(21);
  // 이전에 읽은 2번과 쓴 1번 중 적어도 하나는 끝났지만 어느 것인지는 첫 쪽으로 알 수 없다.
  await d.read(2);
  for (let i = 0; i < 20; i++) await d.status(first);
  expect([d.count(), d.notice(), d.unsettled()]).toEqual([null, null, false]);
  await d.status({ ...first, waiting: 20, inPassFolder: 20, next: null });
  expect(d.count()).toBe(20);
});

// 같은 사진이 첫 쪽에 실렸을 때와, 사람의 확인이 필요한 다른 20건 뒤에 있을 때.
async function readThenStatus(state: string, place: string | null = null) {
  const first = tab(),
    later = tab();
  const item = byHand(state, place);
  const items = Array.from({ length: 20 }, (_, i) => ({ ...item.items[0], photoId: i + 2 }));
  await first.read();
  await first.status(item);
  await later.read();
  await later.status({
    ...item,
    [state]: 21,
    inPassFolder: item.inPassFolder * 21,
    items,
    next: 20,
  });
  expect(later.marks().filter(([at]) => at !== photo)).toHaveLength(20);
  return [first.marks(), later.marks().filter(([at]) => at === photo)];
}

it('WP1 등록 해제 뒤 사람이 꺼내야 하는 같은 사진의 읽기 표시를 지킨다', async () => {
  expect(await readThenStatus('released')).toEqual([read, read]);
});
it('WP2 원래 폴더를 확인할 수 없는 같은 사진의 읽기 표시를 지킨다', async () => {
  expect(await readThenStatus('unconfirmed')).toEqual([read, read]);
});
it('WP3 합격 폴더에서 발견한 파일이 그대로인 동안 같은 사진의 읽기 표시를 지킨다', async () => {
  expect(await readThenStatus('found', '합격')).toEqual([read, read]);
});
it('WP4 합격 폴더가 사라져 사본을 찾지 못한 경우에도 확인 전까지 읽기 표시를 지킨다', async () => {
  expect(await readThenStatus('missing')).toEqual([read, read]);
});

it('WP7 이전 서버의 대기가 둘째 쪽에만 있어도 첫 쪽으로 취소한 사진의 쓰기 표시를 거두지 않는다', async () => {
  const d = tab();
  await d.write(true);
  const items = Array.from({ length: 20 }, (_, i) => ({
    state: 'missing',
    run: 'r',
    photoId: i + 2,
  }));
  await d.status({
    ...empty,
    warnsPhoto: undefined,
    missing: 20,
    waiting: 1,
    items,
    next: 20,
  });
  expect(d.marks()).toContainEqual([photo, 'act']);
});

it('WP8 합격 폴더를 떠난 발견 행만 남으면 라인과 양품 감시의 사본 표시를 거둔다', async () => {
  const d = tab();
  await d.write();
  await d.status(byHand('found', '재검'));
  const moved = d.marks();
  await d.status(empty);
  await d.write();
  await d.status({
    ...empty,
    waiting: 1,
    folderChanged: 1,
    items: [
      { ...waiting(1), inPassFolder: false, place: null, folderChanged: true, target: '합격' },
    ],
  });
  expect([moved, d.marks()]).toEqual([[], []]);
});

it('첫 쪽이 게시 미확인뿐이면 대기 행의 버전을 판별하지 못하고 받은 합계를 쓴다', async () => {
  for (const flag of [false, undefined]) {
    const d = tab();
    const items = Array.from({ length: 20 }, (_, i) => ({
      run: 'r',
      photoId: i + 2,
      state: 'unclear',
      inPassFolder: flag,
    }));
    await d.status({ ...empty, unclear: 20, waiting: 1, inPassFolder: 1, items, next: 20 });
    expect([d.count(), d.notice(), d.unsettled()]).toEqual([1, 1, false]);
  }
});

it('첫 쪽 한계는 같은 목록을 더 읽어도 남고, 사진 자체의 답으로는 끝날 수 있다', async () => {
  const d = tab();
  const items = Array.from({ length: 20 }, (_, i) => waiting(i + 3));
  const first = { ...empty, waiting: 21, inPassFolder: 21, items, next: 20 };
  await d.read(1);
  await d.read(2);
  await d.status(first);
  expect([d.count(), d.firstList()]).toEqual([null, false]);
  await d.status(first);
  expect([d.count(), d.firstList()]).toEqual([null, true]);
  await d.status(first);
  expect([d.count(), d.firstList()]).toEqual([null, true]);
  await d.read(1, false);
  expect([d.count(), d.firstList()]).toEqual([21, false]);
});

it('다른 종류가 있어도 첫 쪽에 다 실리지 않은 합격 폴더 수와 제목의 생략을 구분한다', async () => {
  const d = tab();
  const items = [
    { ...waiting(100), state: 'missing', inPassFolder: false },
    ...Array.from({ length: 19 }, (_, i) => waiting(i + 3)),
  ];
  const first = { ...empty, missing: 1, waiting: 20, inPassFolder: 20, items, next: 20 };
  await d.read(1);
  await d.read(2);
  await d.status(first);
  await d.status(first);
  expect([d.count(), d.notice(), d.firstList()]).toEqual([0, null, true]);
  await d.status({ ...first, waiting: 21, inPassFolder: 21 });
  expect([d.count(), d.notice(), d.firstList()]).toEqual([0, 21, false]);
});
