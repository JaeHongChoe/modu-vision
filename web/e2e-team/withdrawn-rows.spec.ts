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
      };
      expect(servedCopies({ items: [input] })).toMatchObject({
        warnsPhoto: Number(warnsPhoto),
        inPassFolder: Number(inPassFolder),
        items: [{ warnsPhoto, inPassFolder }],
      });
    });
  }
});
