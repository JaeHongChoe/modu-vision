import { chooseTask } from './home';
import { expect, test, type Page } from '@playwright/test';

// 사진과 이름표·결과 화면의 다루기: 범위 선택, 칸 전체 선택, 크게 보기, 업로드 취소, 놓친 불량 먼저, 404.
// 가짜 어댑터(?fake=fast) 위에서 돈다.

async function sample(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page).toHaveTitle(/^사진과 이름표 · .+ · 모두비전$/);
}

const selbar = (page: Page) => page.getByRole('region', { name: '선택한 사진' });

test('이동 뒤 다음 쪽으로 밀린 선택 사진을 다시 보이고 이어서 옮긴다', async ({ page }) => {
  await page.goto('/?fake=fast&record=move-page');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  const good = page.locator('#bin-L1 button.thumb');
  const bad = page.locator('#bin-L2 button.thumb');
  await expect(good).toHaveCount(60);
  const id = await good.last().getAttribute('data-photo');
  await good.last().click();
  await bad.first().click();
  await selbar(page).getByRole('button', { name: '→ 양품' }).click();
  const chosen = page.locator(`[data-photo="${id}"]`);
  await expect(chosen).toHaveAttribute('aria-pressed', 'true');
  await expect(good).toHaveCount(61);
  await expect(selbar(page)).toContainText('1장 선택');
  await selbar(page).getByRole('button', { name: '→ 불량' }).click();
  await expect(page.locator(`#bin-L2 [data-photo="${id}"]`)).toBeVisible();
  await expect(selbar(page)).toHaveCount(0);
});

test('Shift로 범위를 고르고, 칸 전체를 고르고 풀 수 있다', async ({ page }) => {
  await sample(page);
  const good = page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: /^양품$/ }) });
  const thumbs = good.locator('button.thumb');
  await thumbs.nth(1).click();
  await thumbs.nth(5).click({ modifiers: ['Shift'] });
  await expect(selbar(page)).toContainText('5장 선택');
  await expect(good.locator('.count')).toContainText('5장 선택');

  const n = Number(/(\d+)장/.exec((await good.locator('.count').innerText()) ?? '')?.[1]);
  await page.getByRole('button', { name: "'양품' 칸 사진 전체 선택" }).click();
  await expect(selbar(page)).toContainText(`${n}장 선택`);
  await page.getByRole('button', { name: "'양품' 칸 선택 해제" }).click();
  await expect(selbar(page)).toHaveCount(0);

  // Esc로도 풀린다
  await thumbs.first().click();
  await page.keyboard.press('Escape');
  await expect(selbar(page)).toHaveCount(0);
});

test('사진을 크게 보고 화살표로 넘기며, 숫자 키로 그 자리에서 이름표를 옮긴다', async ({
  page,
}) => {
  await sample(page);
  const first = page.locator('[id^="bin-"] .thumb-cell').first();
  const name = await first.locator('button.thumb').getAttribute('aria-label');
  await first.hover();
  await first.getByRole('button', { name: /크게 보기$/ }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('.lb-pos')).toHaveText(/^1 \/ \d+$/);
  await page.keyboard.press('ArrowRight');
  await expect(dialog.locator('.lb-pos')).toHaveText(/^2 \/ \d+$/);
  await page.keyboard.press('ArrowLeft');
  await expect(dialog.locator('.lb-pos')).toHaveText(/^1 \/ \d+$/);
  // 위치는 사진보다 먼저 바뀔 수 있다. 새 사진이 보일 때만 선택과 이름표 이동이 허용된다.
  await expect(dialog.locator('.lb-photo')).toHaveAttribute('aria-busy', 'false');
  await expect(dialog.getByRole('button', { name: /^선택/ })).toBeEnabled();
  await page.keyboard.press('s');
  await expect(dialog.getByRole('button', { name: /^선택/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  // 보던 사진으로 포커스가 돌아온다
  await expect(page.locator(`button.thumb[aria-label="${name}"]`)).toBeFocused();
  await expect(selbar(page)).toContainText('1장 선택');

  // 두 번 눌러도 크게 본다. 다른 이름표의 숫자 키를 누르면 옮기고 같은 칸의 다음 사진을 보여 준다.
  await page.keyboard.press('Escape');
  const good = page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: /^양품$/ }) });
  const before = await good.locator('button.thumb').count();
  await good.locator('button.thumb').first().dblclick();
  await expect(dialog).toBeVisible();
  const toBad = dialog.getByRole('button', { name: /^불량으로 이동/ });
  await expect(toBad).toBeEnabled();
  await page.keyboard.press(await toBad.locator('kbd').innerText());
  await expect(page.getByText(/^이름표 변경 완료 · .+ · 사진 1장$/)).toBeVisible();
  await expect(dialog.locator('.lb-pos')).toHaveText(new RegExp(`^2 / ${before}$`));
});

test('업로드 중에는 진행과 취소가 보이고, 취소하면 무엇이 남았는지 말한다', async ({ page }) => {
  await page.goto('/?fake=slow');
  await page.getByText('양품/불량 분류', { exact: true }).click();
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/data$/);
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const panel = page.getByRole('region', { name: '사진 업로드' });
  await expect(panel).toContainText('사진 업로드 중');
  await expect(panel).toContainText(/\d+ \/ \d+장/);
  await expect(panel.getByRole('progressbar')).toBeVisible();
  await panel.getByRole('button', { name: '업로드 취소' }).click();
  await expect(page.getByText('업로드를 취소했습니다.')).toBeVisible();
  await expect(page.getByText('추가된 사진은 없습니다.')).toBeVisible();
  await page.getByRole('button', { name: '닫기' }).click();
  await expect(page.getByText('사진 폴더를 여기에 끌어다 놓으십시오')).toBeVisible();
});

test('결과는 놓친 불량(불량을 양품으로 판정)을 먼저 보여 주고, 사진을 크게 볼 수 있다', async ({
  page,
}) => {
  await sample(page);
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page).toHaveTitle(/^결과 확인 · /);
  const groups = page.locator('.wrong-group');
  await expect(groups.first()).toHaveAttribute('aria-label', '불량을 양품으로 오분류');
  await expect(groups.first().locator('.wrong').first()).toContainText(/정답\s*불량.*모델\s*양품/);
  const first = groups.first().locator('.wrong').first();
  const open = first.getByRole('button', { name: /사진 열기/ });
  await expect(open).toBeVisible();
  await expect(open.locator('span').first()).not.toHaveText('');
  await open.click();
  await expect(page.getByRole('dialog')).toContainText('정답');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: '사진 선택' })).toHaveCount(0); // 가짜 어댑터는 파일을 읽지 않는다
});

test('없는 주소는 404 화면과 처음 화면으로 가는 길을 보여 준다', async ({ page }) => {
  await page.goto('/no/such/page?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('화면을 찾을 수 없습니다');
  await expect(page).toHaveTitle('화면을 찾을 수 없습니다 · 모두비전');
  await page.getByRole('link', { name: '오늘로', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
});

test('자동 점검의 중복 사진은 어떤 파일 둘이 같은지와 이름표를 보여 준다', async ({ page }) => {
  // 샘플은 서버의 샘플처럼 중복이 없다. 중복이 있는 예시 프로젝트로 본다.
  await page.goto('/p/recent-screw/data?fake=fast');
  const dups = page.getByRole('group', { name: '중복 사진 목록' });
  await expect(dups).toBeVisible();
  await expect(dups.getByRole('listitem')).toHaveCount(2);
  await page.setViewportSize({ width: 1366, height: 768 });
  const bar = page.locator('.footdock');
  await expect(bar).toContainText('중복 2쌍');
  const check = bar.getByRole('button', { name: '중복 확인' });
  await expect(check).toBeInViewport({ ratio: 1 });
  await check.click();
  await expect(page.getByRole('dialog', { name: '중복 사진 확인' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dups.getByRole('listitem').first()).toContainText('양품');
});

test('양품 이름표는 화면에 보인 이름표의 번호와 함께 저장한다', async ({ page }) => {
  // 가짜 어댑터도 실제 서버처럼 번호가 없거나 달라진 저장을 거절한다. 번호를 빠뜨리면 첫 저장부터 실패한다.
  await sample(page);
  const normal = page.getByLabel('양품 이름표', { exact: true });
  await expect(normal).toHaveValue('양품');
  for (const label of ['', '불량', '양품']) {
    await normal.selectOption(label);
    await expect(normal).toHaveValue(label);
    await expect(normal).toBeEnabled();
  }
});

test('양품과 불량을 선택하고 첫 폴더를 추가하면 지정할 이름표를 안내한다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await chooseTask(page, '양품/불량 분류');
  // 묶음의 이름과 그 내용의 왼쪽 끝이 맞는다
  const starts = await page.locator('.classify-choice').evaluate((group) => {
    const legend = group.querySelector('legend')!;
    const left = (e: Element) =>
      e.getBoundingClientRect().left + parseFloat(getComputedStyle(e).paddingLeft);
    return [left(legend), left(group.querySelector('.radio-line')!)];
  });
  expect(Math.abs(starts[0]! - starts[1]!)).toBeLessThan(1);
  await page.getByLabel('프로젝트 이름').fill('양품 지정 안내');
  await page.getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await expect(page.locator('.title-row .eyebrow')).toHaveText(
    '양품/불량 분류 · 양품 이름표 지정 필요',
  );
  await expect(page.locator('.footbar')).not.toContainText('종류 분류로 변경');
});
