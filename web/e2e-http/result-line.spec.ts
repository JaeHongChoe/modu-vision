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
    // 수치는 접힌 `기준 적용 전 판정과 상세 수치`에 있다. 펼쳐 둔 채로 견준다.
    const caption = page.locator('.score .cap').first();
    await page.locator('.result-figures > summary').click();
    await expect(caption).toBeVisible();
    const text = await caption.innerText();
    // 펼치려고 화면을 내렸으므로 화면이 아니라 문서에서의 자리를 잰다.
    const evidence = page.locator('#pass-evidence');
    const place = () =>
      Promise.all(
        [strip, evidence].map((part) =>
          part.evaluate((el) => el.getBoundingClientRect().top + window.scrollY),
        ),
      );
    const before = await place();
    await shot(page, `result-line-${width}-checking`);
    release();
    await expect(note).toHaveCount(0);
    await expect(page.getByText('검사 영역을 확인하고 있습니다.')).toBeHidden();
    await expect(caption).toHaveText(text);
    const after = await place();
    expect(Math.abs(after[0]! - before[0]!)).toBeLessThan(1);
    expect(Math.abs(after[1]! - before[1]!)).toBeLessThan(8);
    await shot(page, `result-line-${width}-checked`);
  });
}

test('검사자의 결과는 검사 영역이 바뀐 뒤에도 합격 후보를 사람이 확인한다고 한 번 말한다', async ({
  page,
  request,
}) => {
  const { classification: id } = JSON.parse(await fixture('evaluation_charts_fixture')) as {
    classification: string;
  };
  const base = `/api/v2/projects/${id}`;
  const changed = await request.put(base + '/inspection-region', {
    data: {
      expectedRevision: 0,
      include: [
        {
          kind: 'rect',
          points: [
            [0, 0],
            [0.93, 0.92],
          ],
        },
      ],
      outside: 'review',
      exclude: [],
    },
  });
  await expect(changed).toBeOK();
  await page.route('**' + base, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.access = {
      role: 'inspector',
      actions: ['read', 'inspect', 'review', 'export'],
      canDesignate: false,
    };
    await route.fulfill({ response, json: data });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/result`);
  await expect(page.getByTestId('result-region')).toContainText('이전 검사 영역');
  // 다시 평가할 때까지 이전 평가로 만든 결론과 자동 합격 카드는 없다
  await expect(page.getByTestId('decision-strip')).toHaveCount(0);
  await expect(page.locator('#pass-evidence')).toHaveCount(0);
  const said = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';
  await expect(page.locator('main').getByText(said)).toBeInViewport({ ratio: 1 });
  expect((await page.locator('main').innerText()).split(said)).toHaveLength(2);
  await shot(page, 'result-hold-inspector');
});
