import { expect, test } from '@playwright/test';

/** 판정별 복사 폴더가 확인되지 않아 사본이 기다리는 동안, 풀 수 있는 사람과 담당자가 여는 화면마다 그 사실이 보인다. */
const SCENE = 'fake=fast&record=copy-folder-held';
const HOLD = '판정별 복사 폴더를 아직 확인하지 않아 사본을 넣지 않고 미뤄 둡니다.';

test('관리 요약은 확인을 기다리는 복사 폴더와 사본 알림을 정상이라고 하지 않고, 확인하는 화면을 연다', async ({
  page,
}) => {
  await page.goto(`/admin?${SCENE}`);
  const alerts = page.locator('.summary-tile').filter({
    has: page.getByRole('heading', { name: '알림', exact: true }),
  });
  await expect(alerts).toHaveAttribute('data-tone', 'warn');
  await expect(alerts).toContainText('확인이 필요한 합격 사본 3건');
  await expect(alerts).not.toContainText('조치할 알림이 없습니다');
  await alerts.getByRole('link', { name: '관리자의 확인을 기다리는 판정별 복사 폴더 1개' }).click();
  await expect(page).toHaveURL(/\/admin\/folders/);
});

test('관리 요약은 합격 폴더에 남아 기다리는 사본도 센다', async ({ page }) => {
  await page.goto('/admin?fake=fast&record=pass-copy-leaving');
  const alerts = page.locator('.summary-tile').filter({
    has: page.getByRole('heading', { name: '알림', exact: true }),
  });
  await expect(alerts).toHaveAttribute('data-tone', 'warn');
  await expect(alerts).toContainText('확인이 필요한 합격 사본 24건');
  await expect(alerts).not.toContainText('조치할 알림이 없습니다');
});

test('폴더 등록 화면은 확인할 폴더를 표시 하나로 보이고, 누르면 까닭이 열리며, 확인은 지우는 단추처럼 보이지 않는다', async ({
  page,
}) => {
  await page.goto(`/admin/folders?${SCENE}`);
  const row = page.locator('.folder-table tbody tr').filter({ hasText: '3라인 입고' });
  const reason = row.getByText('이전 버전에서 등록한 판정별 복사 폴더입니다.');
  await expect(reason).toBeHidden();
  const mark = row.getByText('확인 필요', { exact: true });
  await mark.click();
  await expect(reason).toBeVisible();
  await mark.click();
  await expect(reason).toBeHidden();
  const confirm = row.getByRole('button', { name: "'3라인 입고' 복사 폴더 확인" });
  const fits = await confirm.evaluate((button) => {
    const text = document.createRange();
    text.selectNodeContents(button);
    const [inner, outer] = [text.getBoundingClientRect(), button.getBoundingClientRect()];
    return Math.min(inner.left - outer.left, outer.right - inner.right);
  });
  expect(fits).toBeGreaterThanOrEqual(8);
  await confirm.click();
  const yes = page.getByRole('alertdialog').getByRole('button', { name: '등록한 폴더가 맞음' });
  await expect(yes).toHaveClass(/\bprimary\b/);
  await expect(yes).not.toHaveClass(/\bdanger\b/);
  await yes.click();
  await expect(row.getByText('사용 가능')).toBeVisible();
});

test('담당자의 오늘 화면은 사본이 기다리는 프로젝트와 풀 수 있는 사람을 한 줄로 말한다', async ({
  page,
}) => {
  await page.goto(`/?${SCENE}&role=manager`);
  const line = page.getByRole('status').filter({ hasText: '사본 대기' });
  await expect(line).toHaveCount(1);
  await expect(line).toContainText(HOLD);
  await expect(line).toContainText('서버 관리자가 관리 → 서버 폴더에서 복사 폴더 확인을');
  await expect(line.getByRole('link', { name: '운영 현황 보기' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate#op-notices',
  );
  await page.goto(`/?${SCENE}&role=inspector`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText(HOLD)).toHaveCount(0);
});

test('실시간 검사의 시작 화면과 결과 화면은 고른 복사 폴더에 사본을 넣지 않고 있다고 말한다', async ({
  page,
}) => {
  await page.goto(`/p/recent-screw/operate/inspect?${SCENE}`);
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await expect(page.getByText(HOLD)).toHaveCount(0); // 복사할 폴더를 고르기 전
  await page.locator('summary', { hasText: '고급 설정' }).click();
  await page.getByLabel('판정한 사진을 복사할 폴더').selectOption('검사 보관');
  await expect(page.getByText(HOLD)).toBeVisible();
  await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  await expect(page.getByText(HOLD)).toBeVisible();
});
