import { expect, test, type Page } from '@playwright/test';

// 결과를 보는 모든 역할은 모델에 대한 같은 안내를 읽고, 거절된 내려받기와 확인할 수 없는 이름표는 다음 행동을 말한다.

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
] as const;

async function shot(page: Page, name: string) {
  const folder = process.env.MV_E2E_SHOTS;
  if (folder)
    await page.screenshot({ path: `${folder}/${name}-${page.viewportSize()!.width}.png` });
}

for (const size of SIZES) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    for (const role of ['inspector', 'viewer'] as const)
      test(`${role}: 학습 결과는 담당자의 화면과 같은 안내를 보인다`, async ({ page }) => {
        const open = (record: string) =>
          page.goto(`/p/recent-screw/result?fake=fast&role=${role}&record=${record}`);
        await open('uncompared,region-lost');
        const uncompared = page.getByTestId('designated-uncompared');
        const lost = page.getByTestId('region-lost');
        await expect(uncompared).toContainText('고정한 평가 사진으로 비교하지 않고 지정했습니다.');
        await expect(uncompared).toBeInViewport();
        await expect(uncompared.getByRole('link')).toHaveCount(0);
        await expect(lost).toContainText(
          '가리지 않은 사진으로 학습했습니다. 담당자가 다시 학습해야 합니다.',
        );
        await expect(lost).toBeInViewport();
        await shot(page, `s480-sentences-${role}`);

        await open('files-changed');
        const stopped = page.getByTestId('files-changed');
        await expect(stopped).toContainText('프로젝트 소유자 또는 관리자에게 이 내용을 알리고');
        await expect(stopped).toBeInViewport();
        await expect(stopped.getByRole('button')).toHaveCount(0);
        await expect(page.locator('.pill.bad', { hasText: '자동 판정 중지' })).toBeInViewport();
        await expect(uncompared).toHaveCount(0);
        await expect(lost).toHaveCount(0);
        await shot(page, `s480-stopped-${role}`);
      });

    test('같은 모델을 다시 지정하는 창의 열은 운영 모델이다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate?fake=fast&record=files-changed');
      await page.getByRole('button', { name: '운영 모델 다시 지정…' }).first().click();
      const dialog = page.getByRole('alertdialog');
      await expect(
        dialog.getByRole('columnheader', { name: '운영 모델', exact: true }),
      ).toBeVisible();
      await expect(dialog.getByText('새 운영 모델', { exact: true })).toHaveCount(0);
      await shot(page, 's481-dialog');
    });

    test('판정 기록을 내려받지 못한 이유는 단추 아래에 보인다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/records?fake=fast&record=decisions-refused');
      for (const name of ['CSV로 내려받기', 'JSON 줄로 내려받기']) {
        await page.getByRole('button', { name }).click();
        const refusal = page
          .getByRole('alert')
          .filter({ hasText: '계속 바뀌어 내려받지 못했습니다' });
        await expect(refusal).toBeInViewport();
        await shot(page, `s469-decisions-${name.startsWith('CSV') ? 'csv' : 'jsonl'}`);
      }
    });

    test('내려받기 단추가 창의 맨 아래에 있어도 거절한 이유가 보인다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/records?fake=fast&record=decisions-refused');
      const button = page.getByRole('button', { name: 'CSV로 내려받기' });
      await expect(button).toBeEnabled();
      await button.evaluate((it) =>
        window.scrollBy({
          top: it.getBoundingClientRect().bottom + 4 - window.innerHeight,
          behavior: 'instant',
        }),
      );
      await button.click();
      await expect(
        page.getByRole('alert').filter({ hasText: '계속 바뀌어 내려받지 못했습니다' }),
      ).toBeInViewport({ ratio: 1 });
    });

    test('적용한 양품 이름표를 확인할 수 없는 사진은 누구에게 물을지 말한다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=normal-unknown');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await page.getByRole('button', { name: '확인 시작' }).click({ timeout: 30_000 });
      const said = page.getByText('어떤 부품이 양품인지 프로젝트 담당자에게 확인한 뒤');
      await expect(said).toBeInViewport();
      await shot(page, 's428-review');
    });
  });
}
