import { randomBytes } from 'node:crypto';
import { expect, test } from '@playwright/test';
import type { OperationsStatus } from '../src/api/generated';
import { watchProgress as M } from '../src/messages.watchProgress';
import { login, secondPerson, send } from './two-people';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

test('감시 지연 기준은 담당자만 바꾼다: 다른 사람은 값과 까닭을 보고, 직접 보낸 요청도 서버가 거절한다', async ({
  page,
  browser,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  const created = await send(page, '/projects', 'POST', {
    name: '감시 기준 ' + randomBytes(3).toString('hex'),
    task: 'classification',
    teamDefaultRole: 'team',
  });
  expect(created.status).toBe(201);
  const id = created.value.id as string;
  const path = `/projects/${id}/operations-status`;
  expect((await send(page, path + '/watch-limit', 'PUT', { seconds: 900 })).status).toBe(200);
  const { context, second } = await secondPerson(page, browser);
  try {
    // 폴더를 지켜보는 검사는 학습한 모델이 있어야 시작한다. 여기서는 권한만 보므로 감시 하나를 답에 더한다.
    for (const each of [page, second]) {
      await each.route(`**/api/v2${path}`, async (route) => {
        const response = await route.fetch();
        const body = (await response.json()) as OperationsStatus;
        const watch = {
          id: 'a'.repeat(32),
          state: 'running',
          displayName: '1라인 입고',
          watchProgress: {
            unsecured: 0,
            unjudged: 0,
            lost: 0,
            behindLimitSeconds: body.watchBehindLimitSeconds,
            behind: false,
          },
        } as unknown as OperationsStatus['watches'][number];
        await route.fulfill({ response, json: { ...body, watches: [watch] } });
      });
      await each.goto(`/p/${id}/operate`);
      await each.getByText(M.summary(0, 0)).click();
      await expect(each.getByRole('region', { name: M.figures })).toContainText(M.limitValue(900));
    }
    const mine = second.getByRole('region', { name: M.figures });
    await expect(mine).toContainText(M.limitOther);
    await expect(mine.getByRole('textbox')).toHaveCount(0);
    await expect(mine.getByRole('button', { name: M.limitSave })).toHaveCount(0);
    const refused = await send(second, path + '/watch-limit', 'PUT', { seconds: 60 });
    expect(refused.status).toBe(403);
    expect((await send(page, path)).value.watchBehindLimitSeconds).toBe(900);
    await expect(page.getByRole('textbox', { name: M.limitInput })).toHaveValue('15');
  } finally {
    await context.close();
  }
});
