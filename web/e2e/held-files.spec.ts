import { expect, test } from '@playwright/test';
import { openFaultApp, setRefused } from './fault-app';

const held = {
  code: 'record_file_in_use',
  message:
    '다른 프로그램이 이 프로젝트의 기록 파일을 사용하고 있어 지금 읽거나 저장할 수 없습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.',
};

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`검사 목록에서 기록 파일 사용 안내를 읽고 다시 불러온다 ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await openFaultApp(page, '/p/recent-screw/operate?fake=fast');
    const inspect = page.getByRole('link', { name: '검사', exact: true });
    await inspect.waitFor();
    await setRefused(page, { listInspections: held });
    await inspect.click();
    const message = page.getByText(held.message, { exact: true });
    const retry = page.getByRole('button', { name: '다시 시도', exact: true });
    await expect(message).toBeInViewport({ timeout: 15000 });
    await expect(retry).toBeInViewport();
    const dir = process.env.MV_REVIEW_CAPTURES;
    if (dir) await page.screenshot({ path: `${dir}/held-${viewport.width}.png` });
    await setRefused(page, {});
    await retry.click();
    await expect(message).toHaveCount(0);
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeVisible();
    await expect(page.getByText('보관 전이나 보관함에 표시할 검사가 없습니다.')).toBeVisible();
    if (dir) await page.screenshot({ path: `${dir}/free-${viewport.width}.png` });
    await setRefused(page, { listInspections: held });
    await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
    await expect(message).toBeInViewport({ timeout: 15000 });
    await expect(retry).toBeInViewport();
    if (dir) await page.screenshot({ path: `${dir}/watch-${viewport.width}.png` });
    await setRefused(page, {});
    await retry.click();
    await expect(message).toHaveCount(0);
  });
