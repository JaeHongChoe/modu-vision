import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { openMoreTasks } from '../e2e/home';
import { api, call } from './site-helpers';

test('문자 읽기가 설치되지 않으면 화면과 서버에서 프로젝트 만들기를 막는다', async ({ page }) => {
  const caps = await api<{ unavailableTasks: Record<string, string> }>('/capabilities');
  const reason = caps.unavailableTasks.text_reading;
  test.skip(!reason, '문자 읽기 모델이 설치된 서버');
  await page.goto('/');
  await openMoreTasks(page);
  await expect(page.getByRole('radio', { name: /^문자 읽기/ })).toBeDisabled();
  await expect(page.getByText(reason!, { exact: true })).toBeVisible();
  if (process.env.MV_READINESS_CAPTURES)
    await page.locator('.more-tasks').screenshot({
      animations: 'disabled',
      path: join(process.env.MV_READINESS_CAPTURES, 'disabled-type.png'),
    });
  const refused = await call<{ message: string }>('/projects', {
    method: 'POST',
    json: { name: '설치 확인', task: 'text_reading' },
  });
  expect(refused.status).toBe(409);
  expect(refused.body.message).toBe(reason);
});
