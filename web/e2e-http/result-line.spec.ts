import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import { fixture } from './site-helpers';

// 검사 영역 확인이 늦게 끝나도 결과 화면의 숫자와 단추가 움직이지 않는다.
// 학습하지 않고 저장한 모델 파일과 합성 사진을 쓴다. MV_CAPTURE_DIR가 있으면 화면을 그 폴더에 남긴다 (저장소 밖).

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) await page.screenshot({ path: join(dir, `${name}.png`), animations: 'disabled' });
};

for (const width of [1366, 1920]) {
  test(`검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (${width})`, async ({ page }) => {
    const { classification: id } = JSON.parse(await fixture('evaluation_charts_fixture')) as {
      classification: string;
    };
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route('**/routing-forecast', async (route) => {
      await held;
      await route.continue();
    });
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
    await page.goto(`/p/${id}/result`);
    const note = page.getByTestId('result-region');
    const strip = page.getByTestId('decision-strip');
    await expect(note).toHaveText('검사 영역을 확인하고 있습니다.');
    // 모델 이름 줄은 따로 읽어 온다. 그 줄이 채워진 뒤의 자리와 견준다.
    await expect(page.getByText('평가한 모델의 이름을 확인하는 중…')).toHaveCount(0);
    const caption = page.locator('.score .cap').first();
    const text = await caption.innerText();
    const before = (await strip.boundingBox())!.y;
    await shot(page, `result-line-${width}-checking`);
    release();
    await expect(note).toHaveCount(0);
    await expect(page.getByText('검사 영역을 확인하고 있습니다.')).toBeHidden();
    await expect(caption).toHaveText(text);
    expect((await strip.boundingBox())!.y).toBe(before);
    await shot(page, `result-line-${width}-checked`);
  });
}
