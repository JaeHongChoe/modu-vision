import { expect, it } from 'vitest';
import { readUsage, usageTable, UsagePageError } from './usage';

const first = Array.from({ length: 100 }, (_, i) => ({
  user: '가',
  project: '작업' + i,
  runs: 1,
  tokens: i,
}));
it('실행 내역의 모든 쪽을 사용자별·프로젝트별로 각각 한 번만 센다', async () => {
  const offsets: number[] = [];
  const items = [
    ...first,
    { user: '가', project: null, runs: 3, tokens: 0 },
    { user: '나', project: '작업1', runs: 5, tokens: 38 },
  ];
  const result = await readUsage(async (offset) => {
    offsets.push(offset);
    return { items: items.slice(offset, offset + 100) };
  });
  expect(offsets).toEqual([0, 100]);
  expect(result.items).toEqual(items);
  expect(result.byUser).toEqual([
    { user: '가', runs: 103, tokens: 4950 },
    { user: '나', runs: 5, tokens: 38 },
  ]);
  expect(result.byProject).toHaveLength(101);
  expect(result.byProject).toContainEqual({ project: '작업1', runs: 6, tokens: 39 });
  expect(result.byProject).toContainEqual({ project: null, runs: 3, tokens: 0 });
});
it('행이 정확히 100개일 때 다음 쪽이 비어 있는지 확인한다', async () => {
  const offsets: number[] = [];
  const result = await readUsage(async (offset) => {
    offsets.push(offset);
    return { items: first.slice(offset) };
  });
  expect(offsets).toEqual([0, 100]);
  expect(result.byUser).toEqual([{ user: '가', runs: 100, tokens: 4950 }]);
});
it('첫 쪽을 다시 받거나 다음 쪽이 한 줄이라도 겹치면 총계를 표시하지 않는다', async () => {
  for (const next of [first, [{ ...first[99]!, tokens: 103 }]]) {
    await expect(
      readUsage(async (offset) => ({ items: offset ? next : first })),
    ).rejects.toBeInstanceOf(UsagePageError);
  }
});
it('집계가 안 된 토큰과 음수나 잘못된 실행 수를 0으로 표시하지 않는다', async () => {
  for (const data of [
    { tokens: Number.NaN },
    { tokens: -1 },
    { tokens: 0.1 },
    { runs: 0 },
    { runs: -3 },
    { runs: 1.1 },
    { runs: Number.MAX_SAFE_INTEGER },
  ]) {
    await expect(
      readUsage(async () => ({ items: [first[0]!, { ...first[1]!, ...data }] })),
    ).rejects.toBeInstanceOf(UsagePageError);
  }
});
it('토큰을 확인하지 못한 실행과 추정치가 든 실행은 표마다 한 번씩만 센다', async () => {
  const items = [
    ...first,
    { user: '가', project: null, runs: 2, tokens: 0, missingRuns: 1 },
    { user: '나', project: null, runs: 2, tokens: 44, estimatedRuns: 1, legacyRuns: 1 },
    { user: '나', project: '작업1', runs: 1, tokens: 0, missingRuns: 1 },
  ];
  const data = await readUsage(async (offset) => ({ items: items.slice(offset, offset + 100) }));
  const table = usageTable(data, { user: (id) => id, project: (id) => id ?? '미지정' });
  expect(table).toMatchObject({
    runs: 105,
    tokens: 4994,
    missingRuns: 2,
    estimatedRuns: 1,
    legacyRuns: 1,
  });
  expect(table.users[0]).toMatchObject({ key: '가', runs: 102, tokens: 4950, missingRuns: 1 });
  expect(table.users[1]).toMatchObject({
    key: '나',
    runs: 3,
    tokens: 44,
    missingRuns: 1,
    estimatedRuns: 1,
    legacyRuns: 1,
  });
  expect(table.projects.find((row) => !row.key)).toMatchObject({
    runs: 4,
    tokens: 44,
    missingRuns: 1,
    estimatedRuns: 1,
    legacyRuns: 1,
  });
  expect(table.projects.find((row) => row.name === '작업1')).toMatchObject({
    runs: 2,
    tokens: 1,
    missingRuns: 1,
  });
});
it('표시할 실행 수가 맞지 않으면 미확인 수를 지우고 합계만 보여 주지 않는다', async () => {
  for (const counts of [
    { missingRuns: -1 },
    { missingRuns: null },
    { missingRuns: 0.5 },
    { missingRuns: 1, tokens: 20 },
    { estimatedRuns: true },
    { estimatedRuns: 2 },
    { legacyRuns: 1, estimatedRuns: 1 },
    { estimatedRuns: 1, missingRuns: 1 },
    { estimatedRuns: 1, tokens: 0 },
    { legacyRuns: 1, tokens: 0 },
  ]) {
    const item: (typeof first)[number] = { ...first[1]!, ...counts };
    await expect(readUsage(async () => ({ items: [item] }))).rejects.toBeInstanceOf(UsagePageError);
  }
});
it('사용 기록이 없을 때와 다음 쪽의 통신 실패를 구분한다', async () => {
  await expect(readUsage(async () => ({ items: [] }))).resolves.toEqual({
    items: [],
    byUser: [],
    byProject: [],
  });
  await expect(
    readUsage(async (offset) => {
      if (offset) throw new Error('조회 실패');
      return { items: first };
    }),
  ).rejects.toThrow('조회 실패');
});
