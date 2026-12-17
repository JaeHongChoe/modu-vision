import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';

/**
 * 자동 합격 근거와 새 계약을 쓰는 화면을 1280×900 밝게 찍는다 (가짜 어댑터의 합성 값만).
 * 찍을 때만 돈다: `MV_SHOTS=1 MV_SHOT_DIR=<폴더> npx playwright test evidence-capture`
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(300_000);
test.use({
  viewport: { width: 1280, height: 900 },
  colorScheme: process.env.MV_SHOT_THEME === 'dark' ? 'dark' : 'light',
});

const dir = process.env.MV_SHOT_DIR ?? 'test-results/evidence-shots';

async function shot(page: Page, name: string, full = true) {
  mkdirSync(dir, { recursive: true });
  await page.evaluate(() => document.fonts?.ready);
  await page.screenshot({ path: `${dir}/${name}-1280-light.png`, fullPage: full });
}

const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });

async function sampleTrain(page: Page) {
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: '이름표 없는 사진 모두 선택' }).click();
  await page.getByRole('button', { name: '→ 양품' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
}

test('결과: 보류·허용·조기 허용 확인·담당자 허용·보기 전용', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await expect(evidence(page)).toBeVisible();
  await shot(page, 'result-held');
  await evidence(page).scrollIntoViewIfNeeded();
  await shot(page, 'result-held-evidence', false);
  await evidence(page).getByRole('button', { name: '먼저 허용…' }).click();
  await page
    .getByRole('alertdialog')
    .getByLabel('자동 합격 예외 허용 사유')
    .fill('평가 기록을 검토했습니다.');
  await page
    .getByRole('alertdialog')
    .getByLabel(/그대로 입력하십시오/)
    .fill('자동 합격 허용');
  await shot(page, 'result-release-dialog', false);
  await page.getByRole('alertdialog').getByRole('button', { name: '허용', exact: true }).click();
  await expect(evidence(page).getByText('담당자 허용', { exact: true })).toBeVisible();
  await evidence(page).scrollIntoViewIfNeeded();
  await shot(page, 'result-released', false);

  await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
  await expect(evidence(page).getByText('허용', { exact: true })).toBeVisible();
  await shot(page, 'result-open');

  await page.goto('/p/recent-screw/result?fake=fast&role=team');
  await expect(evidence(page)).toBeVisible();
  await evidence(page).scrollIntoViewIfNeeded();
  await shot(page, 'result-held-team', false);
});

test('프로젝트 설정: 자동 합격 기준', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast');
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card).toBeVisible();
  await shot(page, 'settings-pass-targets');
  await card.getByLabel('목표 미검률 (%)').fill('2');
  await card.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card.getByText(/저장했습니다/)).toBeVisible();
  await card.scrollIntoViewIfNeeded();
  await shot(page, 'settings-pass-targets-saved', false);
});

test('검사: 확인 목록의 순서와 한 장씩 확인, 오늘의 확인 목록', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  await expect(page.locator('.order-note').first()).toBeVisible();
  await shot(page, 'inspection-ranked');
  await page
    .getByRole('button', { name: /확인 시작/ })
    .first()
    .click();
  await expect(page.locator('.review .order-note')).toBeVisible();
  await shot(page, 'inspection-review-ranked', false);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await expect(page.locator('#home-review')).toBeVisible();
  await shot(page, 'today-queue-ranked');
});

test('만들기: 허용량, 중지하는 중, 중지됨, 샘플 표지, 빠른 분류 기록', async ({ page }) => {
  await page.goto('/');
  await sampleTrain(page);
  await expect(page.locator('.allowance-line')).toBeVisible();
  await shot(page, 'train-allowance');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await page.getByRole('button', { name: '학습 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지하는 중');
  await shot(page, 'train-stopping', false);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다', {
    timeout: 10_000,
  });
  await shot(page, 'train-stopped', false);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await shot(page, 'today-sample-tag');

  await page.goto('/?fake=fast');
  await sampleTrain(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
  await page.getByRole('button', { name: '고급', exact: true }).click();
  await page.getByRole('link', { name: '모델 목록과 비교' }).click();
  await page
    .getByRole('button', { name: /설정 보기|기록 보기|자세히/ })
    .first()
    .click();
  await shot(page, 'advanced-models-fast');
});

test('사진 올리기 허용량: 남음과 다 씀', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await expect(page.locator('.allowance-line')).toBeVisible();
  await shot(page, 'data-allowance', false);
  await page.goto('/p/recent-screw/data?fake=fast&record=upload-quota');
  await expect(page.locator('.allowance-line.out')).toBeVisible();
  await shot(page, 'data-allowance-out', false);
  await page.goto('/p/recent-screw/train?fake=fast&record=job-quota');
  await expect(page.locator('.allowance-line.out')).toBeVisible();
  await shot(page, 'train-allowance-out');
});
