import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

// 학습 화면의 대기와 처리 시간 표시 (화면 고침 T2). MV_CAPTURE_DIR을 주면 화면을 저장소 밖 폴더에 남긴다.
const CAPTURE = process.env.MV_CAPTURE_DIR;
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

async function capture(page: Page, name: string) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await page.screenshot({ path: join(CAPTURE, `${name}-${size.width}.png`) });
  }
}

test('샘플 학습이 장치를 기다리는 동안에는 몇 분 안에 끝난다고 말하지 않는다', async ({ page }) => {
  await page.goto('/?fake=gpu-wait');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const main = page.locator('#main');
  const soon = main.getByText('30초에서 몇 분 안에 끝납니다');
  await expect(main.locator('.wait-note')).toBeVisible();
  await expect(
    main.getByText('이 학습은 대기 중입니다. 장치가 배정되면 시작합니다.'),
  ).toBeVisible();
  await expect(soon).toHaveCount(0);
  await capture(page, 'waiting-fake');
  // 장치를 받으면 원래 안내로 돌아온다
  await expect(soon).toBeVisible({ timeout: 20_000 });
});

test('모델 목록은 이 서버에서 잰 시간이 있으면 그 값을, 없으면 카탈로그의 참고 값을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train/advanced/settings?fake=fast');
  const cards = page.locator('.adv-screen .model-card');
  const catalogue = cards.filter({ hasText: '분류 경량형' }).first();
  const measured = cards.filter({ hasText: '이 서버에서 측정한 판정 시간' });
  await expect(measured).toHaveCount(1);
  await expect(measured).toContainText('CPU 8스레드 · 사진 1,280×960');
  await expect(measured).toContainText('30장의 중앙값');
  await expect(measured).not.toContainText('참고 속도');
  await expect(catalogue).toContainText('참고 속도 1.91ms/장');
  await expect(catalogue).toContainText('생성 사진 96×96');
  await expect(
    page.getByText('이 서버에서 측정한 판정 시간에는 사진 접수, 사본 저장, 기록 저장 시간이'),
  ).toHaveCount(1);
  await measured.scrollIntoViewIfNeeded();
  await capture(page, 'settings-fake');
});

test('모델의 처리 시간은 숫자 옆에서 포함하지 않은 일을 말한다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  await page.getByRole('button', { name: '기록된 설정 보기' }).first().click();
  const median = page.getByTestId('model-timing').locator('dd').first();
  await expect(median).toContainText(' ms');
  await expect(median).toContainText('사진 접수, 사본 저장, 기록 저장 시간은 포함하지 않습니다.');
  await median.scrollIntoViewIfNeeded();
  await capture(page, 'timing-fake');
  // 같은 표를 쓰는 패키지 화면
  await page.goto('/p/recent-screw/operate/model/package?fake=fast');
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  await expect(median).toContainText('실제 검사에서는 이보다 오래 걸립니다.');
  await median.scrollIntoViewIfNeeded();
  await capture(page, 'package-fake');
});
