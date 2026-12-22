import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

// 학습 곡선(회차별 손실·검증 점수, 끝난 학습의 곡선 보관)과 모델의 한 장 처리 시간(잰 장치·사진 크기와 함께).
// 경쟁 제품 비교의 b6·a5. 가짜 어댑터 위에서 돈다. MV_CAPTURE_DIR을 주면 화면을 그 폴더(저장소 밖)에 남긴다.

const CAPTURE = process.env.MV_CAPTURE_DIR;

async function capture(page: Page, name: string) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  const width = page.viewportSize()?.width ?? 0;
  await page.screenshot({ path: join(CAPTURE, `fake-${name}-${width}.png`), fullPage: true });
  // 어두운 화면도 같은 자리에서 남긴다
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.screenshot({ path: join(CAPTURE, `fake-${name}-${width}-dark.png`), fullPage: true });
  await page.emulateMedia({ colorScheme: 'light' });
}

/** 단계 표시줄의 학습 단계로 간다 (가짜 어댑터는 페이지를 다시 읽으면 처음으로 돌아가므로 화면 안에서 옮긴다) */
const toTrain = (page: Page) =>
  page.getByRole('navigation', { name: /단계/ }).getByRole('button', { name: '학습' }).click();
const curvesCard = (page: Page) =>
  page
    .locator('#main .curves-panel')
    .filter({ has: page.getByRole('heading', { name: '학습 곡선' }) });

const recorded = (page: Page) => page.getByTestId('curve-progress').first();
const epochsOf = async (page: Page) =>
  Number(/(\d+)회 기록/.exec((await recorded(page).textContent()) ?? '')?.[1] ?? -1);

test('학습 중에는 곡선이 회차마다 늘고, 끝난 학습의 곡선은 학습 화면에 남는다', async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/p/recent-parts/train');
  const main = page.locator('#main');
  await main.getByText('학습 방식').click();
  await main.locator('.seg label', { hasText: '빠르게' }).click();
  await main.getByRole('button', { name: '학습 시작' }).click();

  // 진행 중: 단계 목록 아래에 곡선이 나타나고, 회차가 늘어난다
  await expect(recorded(page)).toHaveText(/^30회 중 \d+회 기록$/, { timeout: 20_000 });
  const first = await epochsOf(page);
  await expect.poll(() => epochsOf(page), { timeout: 20_000 }).toBeGreaterThan(first);
  await expect(main.getByText('학습 중에는 몇 초마다 새 회차를 더합니다.')).toBeVisible();
  await expect(main.getByRole('slider', { name: /손실 그림/ })).toBeVisible();
  await capture(page, 'curves-running');

  // 끝나면 결과로 넘어간다. 학습 화면에 다시 오면 끝난 학습의 곡선이 그대로 있다.
  await expect(page).toHaveURL(/\/result/, { timeout: 40_000 });
  await toTrain(page);
  const card = curvesCard(page);
  await expect(card.getByLabel('볼 학습')).toContainText('빠르게 학습 · 완료');
  await expect(recorded(page)).toHaveText('30회 중 30회 기록');
  await expect(card.getByText(/^검증 결과로 고른 \d+회차의 모델을 보관했습니다\.$/)).toBeVisible();
  await expect(card.getByText(/검증 점수는 검증 사진으로만 측정합니다/)).toBeVisible();
  // 분류 과제의 검증 점수: 정확도와 F1
  await expect(card.locator('.cc-legend').nth(1)).toContainText('정확도');
  await expect(card.locator('.cc-legend').nth(1)).toContainText('F1');

  // 키보드: 그림을 고르고 Home·End·화살표로 회차를 옮긴다
  const loss = card.getByRole('slider', { name: /손실 그림/ });
  await loss.focus();
  await page.keyboard.press('Home');
  await expect(loss).toHaveAttribute('aria-valuenow', '1');
  await expect(loss).toHaveAttribute('aria-valuetext', /^1회차 · 학습 손실 [\d.]+$/);
  await page.keyboard.press('ArrowRight');
  await expect(loss).toHaveAttribute('aria-valuenow', '2');
  await page.keyboard.press('End');
  await expect(loss).toHaveAttribute('aria-valuenow', '30');
  // 마우스를 올린 회차의 값을 읽는다
  const box = await loss.boundingBox();
  if (!box) throw new Error('chart has no box');
  await page.mouse.move(box.x + 60, box.y + box.height / 2);
  await expect(card.locator('.cc-readout').first()).toHaveText(/^[1-3]회차 · /);

  // 같은 값을 표로 연다: 30회차 모두
  await card.getByText('회차별 값을 표로 보기').first().click();
  await expect(card.locator('.cc-table').first().locator('tbody tr')).toHaveCount(30);
  await capture(page, 'curves-finished');

  const table = card.locator('.cc-table').first();
  const header = table.getByRole('columnheader', { name: '회차', exact: true });
  await expect(header).toHaveCSS('text-align', 'right');
  await table.locator('tbody tr').last().scrollIntoViewIfNeeded();
  await expect(table.locator('tbody tr').last()).toBeInViewport();
  await expect(table.locator('tbody tr').first()).not.toBeInViewport();
  await expect(header).toBeInViewport({ ratio: 0.95 });

  // 1920 너비에서도 그림이 칸 너비에 맞는다
  await page.setViewportSize({ width: 1920, height: 1000 });
  await expect
    .poll(async () => (await card.locator('svg.cc-svg').first().boundingBox())?.width ?? 0)
    .toBeGreaterThan(500);
});

test('모델 목록·비교·패키지 화면은 한 장 처리 시간을 잰 장치와 사진 크기와 함께 보인다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const main = page.locator('#main');
  const models = page.getByRole('table', { name: '완료한 모델' });
  await expect(models.getByRole('columnheader', { name: '한 장 처리' })).toBeVisible();
  const cell = models.getByTestId('timing-cell').first();
  await expect(cell).toContainText(/^[\d.]+ ms/);
  await expect(cell).toContainText('별도 측정 30장 중앙값');
  await expect(cell).toContainText('CPU 8스레드 · 사진 1,280×960');
  await expect(cell.locator('.timing-condition')).toHaveAttribute(
    'title',
    'CPU 연습용 가상 장치 (8스레드)',
  );

  // 기록 칸: 잰 조건 전부와 다시 재기
  await models.getByRole('button', { name: '기록된 설정 보기' }).first().click();
  const timing = main.getByTestId('model-timing');
  await expect(timing.getByRole('heading', { name: '한 장 처리 시간' })).toBeVisible();
  for (const term of ['중앙값', '95%', '장치', '사진 크기', '모델 입력', '측정한 사진'])
    await expect(timing.locator('dt', { hasText: term }).first()).toBeVisible();
  await expect(timing).toContainText('30장 (준비 판정 2장 제외)');
  await expect(timing).toContainText('95% 지점에 가장 가까운 값입니다.');
  await expect(timing).toContainText('서버에 미리 읽어 둔 사진');
  await expect(timing).toContainText('사진 전송과 화면 표시 시간은 포함하지 않습니다');
  await timing.getByRole('button', { name: '다시 측정' }).click();
  await expect(page.getByText('처리 시간을 다시 측정했습니다.')).toBeVisible();

  // 이 모델의 곡선 (펼칠 때 읽는다)
  await main.getByText('이 모델의 학습 곡선').first().click();
  await expect(recorded(page)).toHaveText(/^\d+회 중 \d+회 기록$/);
  await capture(page, 'model-timing');

  // 비교: 비교 판정에서 잰 시간도 장치·사진 크기와 함께
  const boxes = models.getByRole('checkbox');
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await main.getByRole('button', { name: '선택한 모델 비교' }).click();
  // 모델 목록 두 줄 + 비교표 두 줄
  await expect(main.getByTestId('timing-cell')).toHaveCount(4);
  await expect(main.getByTestId('timing-cell').nth(3)).toContainText('비교할 때 39장 중앙값');
  await expect(main.getByTestId('timing-cell').nth(3)).toContainText(
    'CPU 8스레드 · 사진 1,280×960',
  );

  await expect(main.getByTestId('timing-cell').nth(3)).toContainText('준비 판정 1장 제외');
  await expect(
    main.getByText(/같은 조건의 비교 기록이 있으면 다시 측정하지 않습니다/),
  ).toBeVisible();
  const comparison = page.getByRole('table', { name: '모델별 비교' });
  await expect(comparison.getByText(/이 비교에서 측정/)).toHaveCount(2);
  const measuredAt = comparison.locator('.comparison-timing time');
  await expect(measuredAt).toHaveCount(2);
  for (const stamp of await measuredAt.all()) {
    await expect(stamp).toHaveText(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(
      await stamp.evaluate((el) => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return range.getClientRects().length;
      }),
    ).toBe(1);
  }
  await expect(
    main.getByText(/저장한 판정을 그대로 쓰면 이 비교의 처리 시간 기록이 없을 수 있습니다/),
  ).toBeVisible();
  const earlier = comparison.getByText('목록의 측정 기록 보기').first();
  await earlier.click();
  await expect(comparison.getByTestId('archived-timing-cell').first()).toBeVisible();
  await expect(comparison.locator('details[open]')).toContainText('별도 측정 30장 중앙값');
  await expect(comparison.locator('details[open]')).toContainText('CPU 8스레드 · 사진 1,280×960');
  await earlier.click();
  await boxes.first().uncheck();
  await expect(page.getByRole('table', { name: '모델별 비교' })).toHaveCount(0);
  await expect(main.getByRole('button', { name: '선택한 모델 비교' })).toBeDisabled();

  // 패키지: 이 패키지를 만든 모델의 처리 시간
  await page.goto('/p/recent-screw/operate/model/package?fake=fast');
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  const pkg = main.getByTestId('model-timing');
  await expect(pkg.getByRole('heading', { level: 2, name: '한 장 처리 시간' })).toBeVisible();
  await expect(pkg).toContainText('이 패키지를 만든 모델을 이 서버에서 측정한 값입니다.');
  await expect(pkg).toContainText('이 단추로 측정할 때는 사진을 최대 30장 처리합니다.');
  await expect(pkg).toContainText('준비나 대기 시간이 길면 20초 이상 걸릴 수 있습니다.');
  await expect(pkg).not.toContainText('20초 안에 끝납니다.');
  await expect(pkg).toContainText('CPU 연습용 가상 장치 (8스레드)');
  await expect(pkg).toContainText('사진 1,280×960');
  await capture(page, 'package-timing');
});

test('한 번에 맞추는 학습은 곡선 대신 그 까닭을 말한다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/p/recent-screw/train?fake=fast');
  const main = page.locator('#main');
  await main.getByRole('button', { name: '다시 학습', exact: true }).click();
  await expect(main.getByRole('button', { name: '학습 중지' })).toBeInViewport();
  await expect(main.getByText('첫 회차가 끝나면 곡선이 나타납니다.')).toHaveCount(0);
  await expect(main.getByText(/회차별 기록을 기다리는 중/)).toHaveCount(0);
  // 두 이름표 분류의 자동 학습은 빠른 분류(동결 특징): 진행 중에는 곡선 칸을 두지 않는다
  const card = curvesCard(page);
  await expect
    .poll(async () => /\/result/.test(page.url()) || (await card.count()) > 0, { timeout: 40_000 })
    .toBe(true);
  if (/\/result/.test(page.url())) await toTrain(page);
  await expect(card.getByRole('heading', { name: '학습 곡선' })).toBeVisible();
  await expect(card).toContainText('자동 학습 · 완료');
  await expect(card.getByText(/한 번에 맞추는 방식이어서 회차별 곡선이 없습니다/)).toBeVisible();
});
