import { expect, test } from '@playwright/test';
import { confirmKey } from '../e2e/confirm';
import { fixture } from './site-helpers';

/**
 * 진짜 백엔드의 한 장씩 확인: 불합격 사진을 이어서 확인하고, 목록을 읽기 전에는 장수를 말하지 않으며, 재검으로 돌아온
 * 합격은 서버가 준 사유를 말한다. 검사 영역의 경계는 EXIF 방향으로 바로 세운 사진의 같은 자리에 있다.
 */
test('재검과 불합격을 이어서 확인하고 돌아온 합격의 사유와 검사 영역을 본다', async ({ page }) => {
  test.setTimeout(120_000);
  const { project, run } = JSON.parse(await fixture('review_walk_fixture')) as {
    project: string;
    run: string;
  };
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${project}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
  const heading = page.locator('.review h2 .mono');
  const remaining = page.locator('.review-remaining');
  const closing = page.locator('.review-done');
  const status = page.locator('.decide-status');
  const ready = () => page.locator('.review[data-confirm-photo]').waitFor();
  await expect(heading).toHaveText('No. 1');
  await expect(remaining).toHaveText('남은 사진 2장');

  await test.step('검사 영역의 경계가 바로 세운 사진의 어두운 판과 겹친다', async () => {
    await ready();
    const where = () =>
      page.evaluate(() => {
        const photo = document.querySelector('.review-image .zs-photo')!.getBoundingClientRect();
        const box = document
          .querySelector('.review-image .zs-region .line rect')!
          .getBoundingClientRect();
        return [
          (box.left - photo.left) / photo.width,
          (box.top - photo.top) / photo.height,
          (box.right - photo.left) / photo.width,
          (box.bottom - photo.top) / photo.height,
          photo.height / photo.width,
        ].map((n) => Math.round(n * 100) / 100);
      });
    expect(await where()).toEqual([0.1, 0.2, 0.6, 0.9, 1.5]);
    // 그 자리의 안쪽은 어둡고 바깥쪽은 밝다: 화면이 받은 사진도 같은 방향이다.
    const shades = await page.evaluate(() => {
      const image = document.querySelector<HTMLImageElement>('.review-image .zs-photo')!;
      const canvas = Object.assign(document.createElement('canvas'), { width: 400, height: 600 });
      const draw = canvas.getContext('2d')!;
      draw.drawImage(image, 0, 0, 400, 600);
      const at = (x: number, y: number) => draw.getImageData(x, y, 1, 1).data[0]!;
      return { inside: [at(50, 130), at(230, 530)], outside: [at(30, 110), at(250, 550)] };
    });
    expect(Math.max(...shades.inside)).toBeLessThan(90);
    expect(Math.min(...shades.outside)).toBeGreaterThan(160);
    await page.locator('.zs-viewport').press('+');
    await expect.poll(async () => (await where()).slice(0, 4)).toEqual([0.1, 0.2, 0.6, 0.9]);
  });

  await test.step('같은 사진의 불합격이 합격을 재검으로 돌려보내고, 화면은 그 사유를 말한다', async () => {
    await confirmKey(page, 'f');
    await expect(heading).toHaveText('No. 2');
    await expect(page.locator('.review-last')).toContainText('No. 1 · 불합격으로 확정');
    // 모델이 합격으로 보지 않은 사진의 합격은 한 번 더 누른다.
    await confirmKey(page, 'p');
    await expect(page.locator('.decide-armed')).toBeVisible();
    await confirmKey(page, 'Enter');
    await expect(page.locator('.review-last')).toContainText('No. 2');
    await expect(status).toContainText(
      '합격 의견을 냈습니다 · 같은 사진에 합격이 아니라는 사람의 판정이 있습니다',
    );
    await expect(status).not.toContainText('지금은 재검입니다');
  });

  await test.step('불합격 목록에서 첫 사진을 연다', async () => {
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    await page.locator('tr[data-inspection-row="3"] .row-open').click();
    await expect(heading).toHaveText('No. 3');
    await ready();
  });

  await test.step('불합격 세 장을 이어서 확정하면 끝났다고 말한다', async () => {
    for (const [id, left] of [
      [3, 3],
      [4, 2],
      [5, 1],
    ] as const) {
      await expect(heading).toHaveText(`No. ${id}`);
      await expect(remaining).toHaveText(`남은 사진 ${left}장`);
      await expect(closing).toHaveCount(0);
      await confirmKey(page, 'f');
    }
    await expect(closing).toContainText(/장 확인을 마쳤습니다\(합격 0 · 불합격 \d+\)/);
  });
});

test('다시 연 화면은 목록을 읽기 전에 장수와 순서를 말하지 않는다', async ({ page }) => {
  test.setTimeout(120_000);
  const { project, run } = JSON.parse(await fixture('review_walk_fixture')) as {
    project: string;
    run: string;
  };
  await page.goto(`/p/${project}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
  const heading = page.locator('.review h2 .mono');
  for (const id of [1, 2]) {
    await expect(heading).toHaveText(`No. ${id}`);
    await confirmKey(page, 'f');
  }
  // 이 단추가 사진 한 장을 먼저 여는 길이다. 그 화면을 새로 고치면 목록이 사진보다 늦게 온다.
  await page.getByRole('link', { name: '불합격 사진 확인' }).click();
  await expect(heading).toHaveText('No. 3');
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/photos\?[^#]*verdict=/, async (route) => {
    await held;
    await route.continue();
  });
  await page.reload();
  await expect(heading).toHaveText('No. 3');
  await page.locator('.review[data-confirm-photo]').waitFor();
  const remaining = page.locator('.review-remaining');
  await expect(remaining).toHaveText('');
  await expect(page.getByText('재검, 불합격, 확정한 재검, 합격 순서입니다.')).toBeHidden();
  release();
  await expect(remaining).toHaveText('남은 사진 3장');
});
