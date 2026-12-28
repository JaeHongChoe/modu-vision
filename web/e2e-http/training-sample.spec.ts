import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, upload } from './site-helpers';

test('사진 다섯 장에 연달아 이름표를 붙이는 동안 평가 안내와 사진 자리가 유지된다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '평가용 사진 안내',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => ({
      name: i + '.png',
      path: (i < 15 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 55, i >= 15),
    })),
  );
  await upload(
    id,
    Array.from({ length: 8 }, (_, i) => ({
      name: '추가' + i + '.png',
      buffer: partImage(i + 170, false),
    })),
  );
  const calls: number[] = [];
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/training/estimate?*', async (route) => {
    calls.push(Date.now());
    if (calls.length > 1) await waiting;
    await route.continue();
  });
  await page.goto(`/p/${id}/data`);
  const hint = page.getByText(/평가에 쓸 불량 사진/);
  await expect(hint).toBeVisible();
  const before = await hint.innerText();
  const photo = page.getByRole('button', { name: '15.png 크게 보기', exact: true });
  await expect(photo).toBeAttached();
  const position = () => photo.evaluate((el) => el.getBoundingClientRect().top + window.scrollY);
  const top = await position();
  const original = await hint.elementHandle();
  try {
    await page.getByRole('button', { name: '추가0.png 크게 보기' }).click();
    for (let n = 0; n < 5; n++) {
      await expect(page.locator('.lightbox .lb-acts button').first()).toBeEnabled();
      const saved = page.waitForResponse('**/photos/move', { timeout: 5000 });
      await page.keyboard.press('1');
      expect((await saved).ok()).toBe(true);
      await expect(page.locator('.lb-title')).toHaveText(`추가${n + 1}.png`);
      expect(await original.evaluate((el) => el.isConnected)).toBe(true);
    }
    await page.keyboard.press('Escape');
    await expect.poll(() => calls.length, { timeout: 13000 }).toBe(2);
    expect(calls[1]! - calls[0]!).toBeGreaterThanOrEqual(9800);
    await expect(hint).toHaveText(before);
    expect(await position()).toBe(top);
  } finally {
    release();
    await page.unrouteAll({ behavior: 'wait' });
  }
  await expect(hint).toBeVisible();
  expect(calls).toHaveLength(2);
});

test('불량 20장으로 학습하기 전에 판단과 자동 합격에 필요한 장수를 구별한다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '평가와 자동 합격',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 40 }, (_, i) => ({
      name: i + '.png',
      path: (i < 20 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 55, i >= 20),
    })),
  );
  for (const step of ['data', 'train']) {
    await page.goto(`/p/${id}/${step}`);
    const hint = page.getByText(/평가에 쓸 불량 사진/);
    await expect(hint).toContainText('판단하려면 5장 이상');
    await expect(hint).toContainText('자동 합격 근거에는 평가용 불량 사진이 30장 이상 필요합니다.');
  }
});
