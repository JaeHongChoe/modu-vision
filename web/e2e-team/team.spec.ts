import { expect, test } from '@playwright/test';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';
import { answerNormal } from '../e2e-http/site-helpers';

test('팀 계정으로 사진 가져오기부터 새 사진 판정과 로그아웃까지', async ({ page }) => {
  const work = mkdtempSync(join(tmpdir(), 'team-test-'));
  try {
    await page.goto('/');
    await page.getByLabel('로그인 아이디').fill('admin');
    await page.getByLabel('비밀번호').fill(process.env.MV_TEAM_TEST_PASSWORD!);
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
    await page.getByLabel('프로젝트 이름').fill('팀 검사');
    await page
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await expect(page).toHaveURL(/\/data$/);
    const project = /\/p\/([^/]+)/.exec(page.url())![1];
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 8));
    await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60000 });
    await answerNormal(page, '정상');
    await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('정상');
    const imageUrl = await page.locator('.thumb img').first().getAttribute('src');
    expect((await page.request.get(imageUrl!)).ok()).toBeTruthy();
    await page.getByRole('button', { name: /다음: 학습/ }).click();
    const imported = await page.request.get('/api/v2/projects/' + project);
    expect(imported.ok()).toBe(true);
    expect(await imported.json()).toMatchObject({ normalLabel: '정상' });
    await page.getByRole('button', { name: '학습 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/result$/, { timeout: 220000 });
    // 맞힌 장수는 접힌 `기준 적용 전 판정과 상세 수치`에 있다
    await page.locator('.result-figures > summary').click();
    await expect(page.locator('.score')).toBeVisible();
    const { latestModelId } = await (await page.request.get('/api/v2/projects/' + project)).json();
    const evaluated = await (
      await page.request.get(`/api/v2/projects/${project}/models/${latestModelId}/results`)
    ).json();
    await expect(page.locator('.score')).toContainText(`${evaluated.correct} / ${evaluated.total}`);
    await page.locator('#testdrop').evaluate((el, data) => {
      const dt = new DataTransfer();
      dt.items.add(
        new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], 'new.png', {
          type: 'image/png',
        }),
      );
      el.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true }));
    }, partImage(901, true).toString('base64'));
    await expect(page.locator('.vbadge')).toHaveText(/합격|불합격|재검/, { timeout: 30000 });
    await expect(page.locator('#testres')).toContainText(
      /이 판정은 검사 기록(과 확인 대기 목록)?에 남지 않습니다\./,
    );
    await expect(page.locator('#testres').getByRole('link')).toHaveCount(0);
    await page.getByLabel(/계정 메뉴/).click();
    await page.getByRole('button', { name: '로그아웃', exact: true }).click();
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    for (const url of [imageUrl!, '/api/v2/projects', '/api/v2/projects/' + project]) {
      expect((await page.request.get(url)).status()).toBe(401);
    }
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
