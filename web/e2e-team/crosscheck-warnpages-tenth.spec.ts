import { randomBytes } from 'node:crypto';
import { expect, test } from '@playwright/test';
import { overview } from '../src/messages.operation';
import { login, send } from './two-people';
import { COPY } from './withdrawn';

const M = overview.passCopy;
const row = (photoId: number) => ({
  run: 'b'.repeat(32),
  photoId,
  name: `sample-${photoId}.png`,
  folder: 'input',
  at: '2026-12-20T12:00:00Z',
  state: 'waiting',
  place: '합격',
  target: '불합격',
  inPassFolder: true,
  warnsPhoto: true,
});

test('WP25 뒷장을 다시 읽는 동안 사람이 고른 뒷줄이 없어지지 않고 초점도 남는다', async ({
  page,
}) => {
  test.fail(true, 'WP25 정기 조회마다 뒷줄을 먼저 비워, 고르고 있던 행과 초점이 없어집니다.');
  await page.clock.install();
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const made = await send(page, '/projects', 'POST', {
    name: '뒷장 확인 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(made.status).toBe(201);
  const at = `**/api/v2/projects/${made.value.id}/operations-status`;
  const sums = { waiting: 61, missing: 0, inPassFolder: 61, warnsPhoto: 61 };
  const part = (offset: number) => ({
    ...sums,
    items: Array.from({ length: Math.min(20, 61 - offset) }, (_, i) => row(offset + i + 1)),
    next: offset + 20 < 61 ? offset + 20 : null,
  });
  await page.route(at, (route) =>
    route.fulfill({
      json: {
        activeModelId: null,
        watches: [],
        lineKeys: [],
        failedAlerts: [],
        passCopyWarning: COPY,
        passCopyIssues: part(0),
      },
    }),
  );
  const asked: number[] = [];
  await page.route(at + '/pass-copies?*', (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'));
    asked.push(offset);
    return route.fulfill({ json: part(offset) });
  });
  await page.goto(`/p/${made.value.id}/operate`);
  const rows = page.locator('.pass-copies li');
  for (const count of [40, 60, 61]) {
    await page.getByRole('button', { name: M.next }).click();
    await expect(rows).toHaveCount(count);
  }
  const link = rows.filter({ hasText: 'sample-45.png' }).getByRole('link', { name: M.link });
  await link.focus();
  await expect(link).toBeFocused();
  await page.clock.runFor(31_000);
  // 한 번 다시 읽을 때 뒷장 셋을 차례로 묻는다.
  await expect.poll(() => asked.slice(0, 6)).toEqual([20, 40, 60, 20, 40, 60]);
  await expect(rows).toHaveCount(61);
  await expect(link).toBeFocused({ timeout: 2_000 });
});
