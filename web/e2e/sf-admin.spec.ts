import { expect, test, type Locator } from '@playwright/test';

// 관리하는 사람의 화면: 결정 기록의 한 줄 조건, 사람과 역할의 되돌리기, 관리 요약의 할 일, 라인 연동.

const box = async (target: Locator) => (await target.boundingBox())!;

test('결정 기록의 기간·검색·판정은 표 위 한 줄에 있고 좁으면 묶음째 다음 줄로 간다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('/p/recent-screw/operate/records?fake=fast');
  const form = page.getByRole('search');
  const controls = [
    form.getByLabel('시작일'),
    form.getByLabel('종료일'),
    form.getByRole('searchbox', { name: '검색어' }),
    form.getByLabel('찾을 곳'),
    form.getByLabel('판정'),
    form.getByRole('button', { name: '조회', exact: true }),
  ];
  const table = page.locator('table.decision-table');
  await expect(table).toBeVisible();
  const bottoms = async () => {
    const all = [];
    for (const control of controls) {
      const { y, height } = await box(control);
      all.push(Math.round(y + height));
    }
    return all;
  };
  expect(new Set(await bottoms()).size).toBe(1);
  expect((await box(table)).y).toBeGreaterThan((await bottoms())[0]!);

  // 1366x768: 표의 첫 줄이 첫 화면에 들어온다.
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(table.locator('tbody tr').first()).toBeInViewport({ ratio: 1 });
  // 더 좁으면 줄을 바꾸되 이름과 입력란은 갈라지지 않고 화면을 넘지 않는다.
  await page.setViewportSize({ width: 700, height: 900 });
  const edge = await box(form);
  for (const control of controls) {
    const at = await box(control);
    expect(at.x + at.width).toBeLessThanOrEqual(edge.x + edge.width + 1);
    expect(at.height).toBeGreaterThanOrEqual(40);
  }
  // 기간 두 칸이 한 묶음이고, 검색어·찾을 곳·판정이 한 묶음이다.
  const narrow = await bottoms();
  expect(narrow[1]).toBe(narrow[0]);
  expect(new Set(narrow.slice(2, 5)).size).toBe(1);
});

test('조회한 판정은 주소에 남고, 화면이 다시 그려져도 고르던 칸에 초점이 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/records?fake=fast');
  const form = page.getByRole('search');
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows.first()).toBeVisible();
  await form.getByLabel('판정').selectOption('불합격');
  await form.getByRole('searchbox', { name: '검색어' }).focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL((url) => url.searchParams.get('verdict') === '불합격');
  await expect(form.getByRole('searchbox', { name: '검색어' })).toBeFocused();
  await expect(rows.first()).toBeVisible();
  // 다섯째 칸이 판정이다.
  const verdicts = new Set(await rows.locator('td:nth-child(5)').allInnerTexts());
  expect([...verdicts]).toEqual(['불합격']);
  const got = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const filename = (await got).suggestedFilename();
  expect(filename).toMatch(/_결정 기록 검색 전체 기간_\d{4}-\d{2}-\d{2}_\d{4}\.csv$/);
  const status = page.locator('#main').getByRole('status');
  await expect(status.filter({ hasText: `내려받기를 시작했습니다. ${filename} ·` })).toBeVisible();
  await expect(page.getByText('파일을 내려받았습니다.')).toHaveCount(0);
});

test('결정 기록을 키보드로 지날 때 초점이 놓인 칸은 가려지지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/records?fake=fast');
  await expect(page.locator('table.decision-table tbody tr').first()).toBeVisible();
  await page.getByLabel('시작일').focus();
  const order: string[] = [];
  for (let i = 0; i < 8; i += 1) {
    const seen = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { id: el.id, open: !!top && (el === top || el.contains(top)) };
    });
    expect(seen.open, seen.id).toBe(true);
    order.push(seen.id);
    await page.keyboard.press('Tab');
  }
  expect(order.slice(0, 6)).toEqual([
    'records-from',
    'records-to',
    'records-q',
    'records-field',
    'records-verdict',
    'records-go',
  ]);
});

test('역할을 바꾼 결과는 그 사람의 줄에 보이고, 되돌리기는 앞의 역할을 다시 저장한다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  const role = page.getByLabel('민수 역할');
  const row = page.getByRole('row', { name: /민수/ });
  const before = await role.inputValue();
  await role.focus();
  await role.selectOption('inspector');
  const result = row.getByRole('status');
  await expect(result).toContainText('민수의 역할을 검사자로 바꿨습니다');
  await expect(role).toBeFocused();
  await expect(role).toBeEnabled();
  await role.selectOption('viewer');
  await expect(result).toContainText('민수의 역할을 보기 전용으로 바꿨습니다');
  const undo = row.getByRole('button', { name: '민수의 역할 변경 되돌리기' });
  await undo.click();
  await expect(result).toContainText('민수의 역할을 검사자로 되돌렸습니다');
  await expect(role).toHaveValue('inspector');
  await expect(role).toBeFocused();
  await expect(undo).toHaveCount(0);
  // 기본 역할로 돌아가는 되돌리기도 같은 길이다.
  await role.selectOption('');
  await undo.click();
  await expect(role).toHaveValue('inspector');
  await role.selectOption(before);
  await expect(role).toHaveValue(before);
  // 결과가 표 아래에 한 번 더 나오지 않는다.
  await expect(page.getByText(/민수에게 팀 전체 기본 역할\(.+\)을 적용합니다/)).toHaveCount(1);
});
