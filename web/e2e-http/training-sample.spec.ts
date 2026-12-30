import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { OPENED } from './opened';
import { api, seedDetection, upload } from './site-helpers';

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`사진 다섯 장에 연달아 이름표를 붙이는 동안 평가 안내와 사진 자리가 유지된다 (${width})`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const { id } = await api<{ id: string }>('/projects', {
      name: '평가용 사진 안내',
      task: 'classification',
      variant: 'goodbad',
      normalLabel: '양품',
    });
    // 작은 화면은 한 줄에 여섯 장이다. 양품을 13장에서 18장으로 늘려도 줄 수가 같아 안내의 이동만 확인할 수 있다.
    await upload(
      id,
      Array.from({ length: 30 }, (_, i) => ({
        name: i + '.png',
        path: (i < 13 ? '양품' : '불량') + '/' + i + '.png',
        buffer: partImage(i + 55, i >= 13),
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
      await expect(hint).toHaveCount(0);
      await expect(page.getByText('평가에 쓸 사진을 다시 세고 있습니다.')).toBeVisible();
      await expect(page.getByText(/모델을 판단하려면.*사진을 추가하십시오/)).toHaveCount(0);
      expect(await position()).toBe(top);
    } finally {
      release();
      await page.unrouteAll({ behavior: 'wait' });
    }
    await expect(hint).toBeVisible();
    expect(calls).toHaveLength(2);
  });
}

// 자동 합격에 필요한 장수는 자동 합격을 연 버전에서만 말한다. 모델을 판단하는 데 필요한 장수는 어느 버전에서나 같다.
for (const opened of [false, true]) {
  test(
    `불량 20장으로 학습하기 전에 판단에 필요한 장수를 말한다 (자동 합격 ${opened ? '열림' : '닫힘'})`,
    {
      tag: opened ? OPENED : [],
    },
    async ({ page }) => {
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
        const needed = '자동 합격 근거에는 평가용 불량 사진이 30장 이상 필요합니다.';
        if (opened) await expect(hint).toContainText(needed);
        else await expect(hint).not.toContainText('자동 합격');
      }
    },
  );
}

test('평가에 쓸 양품이 없으면 사진 화면과 학습 화면이 같은 답을 한다', async ({ page }) => {
  const { id } = await seedDetection('불량 사진만 있는 검출', 40, 40);
  await page.goto(`/p/${id}/data`);
  await expect(page.getByText(/평가에 쓸 불량 사진/)).toContainText('양품 사진 0장');
  await page.goto(`/p/${id}/train`);
  const missing = page.locator('.recap > div', { hasText: '부족한 것' });
  await expect(missing).toContainText('평가에 쓸 양품 0장');
  await expect(missing).not.toContainText('없음');
});
