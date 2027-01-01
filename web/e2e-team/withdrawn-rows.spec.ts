import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import type { PassCopyIssues } from '../src/api/generated';
import { servedCopies } from '../src/testCopies';
import { login, send } from './two-people';

test('팀 서버가 장부에서 읽은 종류별 사본 경고와 합격 폴더 수를 대조한다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const project = await send(page, '/projects', 'POST', {
    name: '사본 기록 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(project.status).toBe(201);
  const id = project.value.id;
  execFileSync(
    process.env.MV_TEAM_PYTHON!,
    ['-m', 'web.e2e-team.copy_rows_fixture', process.env.MV_TEAM_DATA!, id],
    { cwd: resolve('..') },
  );
  const answer = await send(page, '/projects/' + id + '/operations-status');
  expect(answer.status).toBe(200);
  const issues: PassCopyIssues = answer.value.passCopyIssues;
  expect(issues).toMatchObject({ inPassFolder: 5, warnsPhoto: 7, folderChanged: 1, next: null });
  expect(issues.items).toHaveLength(16);
  for (const [photoId, state, inPassFolder, warnsPhoto] of [
    [1, 'waiting', true, true],
    [2, 'waiting', true, true],
    [3, 'released', true, true],
    [4, 'unconfirmed', true, true],
    [5, 'missing', false, true],
    [6, 'missing', false, true],
    [7, 'unclear', false, false],
    [8, 'waiting', false, false],
    [9, 'found', true, true],
    [10, 'found', false, false],
    [11, 'elsewhere', false, false],
    [12, 'foreign', false, false],
    [13, 'replaced', false, false],
    [14, 'noted', false, false],
    [15, 'noted', false, false],
    [0, 'unlisted', false, false],
  ] as const) {
    await test.step(state + ' · ' + photoId, async () => {
      const item = issues.items.find((row) => row.photoId === photoId)!;
      expect(item).toMatchObject({ state, inPassFolder, warnsPhoto });
      if (photoId === 2) expect(item.folderChanged).toBe(true);
      if (photoId === 14 || photoId === 15)
        expect(item.reason).toBe(photoId === 14 ? 'stage_left' : 'copy_name_taken');
      const input = {
        state,
        target: item.target,
        place: item.place,
        folderChanged: item.folderChanged,
        // 2번은 장부에 합격 폴더에 들어간 기록이 있다.
        ...(photoId === 2 && { inPassFolder: true, warnsPhoto: true }),
      };
      expect(servedCopies({ items: [input] })).toMatchObject({
        warnsPhoto: Number(warnsPhoto),
        inPassFolder: Number(inPassFolder),
        items: [{ warnsPhoto, inPassFolder }],
      });
    });
  }
});

// 한 번에 한 요청만 보낸다. 첫 쪽과 다른 경로인 다음 쪽의 응답 본문까지 잰다.
for (const count of [61, 300]) {
  test(
    '대기 사본 ' + count + '개에서 두 번째 목록의 행과 합계를 스무 번 확인한다',
    async ({ page }) => {
      await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
      await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
      const project = await send(page, '/projects', 'POST', {
        name: '사본 대기 ' + randomBytes(4).toString('hex'),
        task: 'classification',
      });
      expect(project.status).toBe(201);
      const id = project.value.id;
      execFileSync(
        process.env.MV_TEAM_PYTHON!,
        ['-m', 'web.e2e-team.copy_rows_fixture', process.env.MV_TEAM_DATA!, id, String(count)],
        { cwd: resolve('..') },
      );
      // 운영 화면처럼 현황을 먼저 읽은 뒤 뒷장을 요청한다.
      const first = await send(page, '/projects/' + id + '/operations-status');
      expect(first.value.passCopyIssues).toMatchObject({ waiting: count, next: 20 });
      const times = await page.evaluate(
        async ({ id, count }) => {
          const elapsed = [];
          for (let i = 0; i < 20; i++) {
            const start = performance.now();
            const response = await fetch(
              '/api/v2/projects/' + id + '/operations-status/pass-copies?offset=20',
              { cache: 'no-store' },
            );
            const data = await response.json();
            elapsed.push(performance.now() - start);
            if (
              !response.ok ||
              data.waiting !== count ||
              data.items?.length !== 20 ||
              data.next !== 40
            )
              throw new Error('뒤 목록의 합계나 행 수가 다릅니다.');
          }
          return elapsed.sort((a, b) => a - b);
        },
        { id, count },
      );
      expect(times).toHaveLength(20);
      console.log(
        execFileSync(
          process.env.MV_TEAM_PYTHON!,
          ['-m', 'web.e2e-team.copy_rows_fixture', process.env.MV_TEAM_DATA!, id, 'measure'],
          { cwd: resolve('..'), encoding: 'utf8' },
        ).trim(),
      );
      console.log(
        '대기 사본 응답(ms)',
        count,
        '중앙값',
        (times[9]! + times[10]!) / 2,
        '최장',
        times[19],
      );
    },
  );
}
