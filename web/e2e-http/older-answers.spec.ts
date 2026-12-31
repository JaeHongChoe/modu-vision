import { expect, test, type Page } from '@playwright/test';
import { fixture } from './site-helpers';

/** 요청 하나를 서버의 답까지 받아 두고, 놓을 때까지 화면에 주지 않는다. 답은 붙잡은 때의 것이다. */
async function hold(page: Page, url: string | RegExp) {
  let answered!: () => void;
  let release!: () => void;
  let delivered!: () => void;
  const got = new Promise<void>((r) => (answered = r));
  const wait = new Promise<void>((r) => (release = r));
  const sent = new Promise<void>((r) => (delivered = r));
  await page.route(
    url,
    async (route) => {
      const response = await route.fetch();
      answered();
      await wait;
      // 화면이 그 요청을 이미 끝냈을 수 있다
      await route.fulfill({ response }).catch(() => undefined);
      delivered();
    },
    { times: 1 },
  );
  return { got, sent, release };
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  const viewport = { width, height };

  test(`다른 창에서 판정 기준을 저장하기 전에 물은 예상량을 지금의 판단으로 보이지 않는다 (${width})`, async ({
    browser,
  }) => {
    const { classification: id } = JSON.parse(
      await fixture('evaluation_charts_fixture', '--test'),
    ) as Record<string, string>;
    const reading = await browser.newContext({ viewport });
    const saving = await browser.newContext({ viewport });
    try {
      const reader = await reading.newPage();
      const writer = await saving.newPage();
      const verdict = (page: Page) =>
        page.getByTestId('decision-strip').locator('[data-model-use]');
      await writer.goto(`/p/${id}/result`);
      const before = await verdict(writer).innerText();
      await writer.locator('[data-testid="threshold-fold"] > summary').click();
      const panel = writer.getByTestId('threshold-preview');
      await panel.getByRole('slider', { name: '판정 기준' }).press('End');
      await panel.getByRole('button', { name: '판정 기준 저장…' }).click();

      // 읽는 창은 저장 전의 설정을 읽고 예상량을 묻는다. 그 답은 저장 뒤에 온다.
      const old = await hold(reader, '**/routing-forecast');
      await reader.goto(`/p/${id}/result`);
      await old.got;
      await writer
        .getByRole('alertdialog')
        .getByRole('button', { name: '저장', exact: true })
        .click();
      await expect(writer.getByText('판정 기준을 저장했습니다.')).toBeVisible();
      await expect(verdict(writer)).toHaveText('이 모델로 검사하지 마십시오.');
      expect(before).not.toContain('이 모델로 검사하지 마십시오.');
      await expect(verdict(reader)).toHaveCount(0);
      old.release();
      await old.sent;
      await expect(verdict(reader)).toHaveText('이 모델로 검사하지 마십시오.');
    } finally {
      await reading.close();
      await saving.close();
    }
  });

  test(`이름표를 저장하기 전에 시작한 결과 조회가 늦게 와도 고친 표시가 남는다 (${width})`, async ({
    page,
  }) => {
    const { too_few: id } = JSON.parse(await fixture('model_use_fixture')) as Record<
      string,
      string
    >;
    await page.setViewportSize(viewport);
    await page.goto(`/p/${id}/result`);
    const edit = page.getByRole('button', { name: '이름표 바꾸기' });
    await expect(edit).toBeVisible();
    const old = await hold(page, /\/results\?includeCurrentLabels=true$/);
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await old.got;
    await edit.click();
    const fixed = page.locator('.wrong.fixed');
    await expect(fixed).toHaveCount(1);
    old.release();
    await old.sent;
    // 늦은 답이 화면에 닿을 시간을 준다. 없어지지 않는 것을 보는 시험이라 기다릴 표시가 없다.
    await page.waitForTimeout(1500);
    await expect(fixed).toHaveCount(1);
  });
}
