import { expect, test, type Page } from '@playwright/test';

// 관리자의 서버 관리. 백업 예약이 없고 백업 파일이 하나 있는 시험 서버에서 실제 API로 확인한다.
// 서비스 관리자를 거치는 백업 시작은 backend/tests/test_server_care_systemd_2026_12_22.py가 확인한다.

const PASSWORD = process.env.MV_TEAM_TEST_PASSWORD!;
const shots = process.env.MV_E2E_SHOTS;

async function login(page: Page) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
}

test('예약이 없으면 설치 명령을 보이고, 백업 파일은 복원 점검으로 대조한다', async ({ page }) => {
  await login(page);
  await page.goto('/admin/storage');
  const card = page.getByRole('region', { name: '백업', exact: true });
  await expect(card).toContainText('설치된 백업 예약이 없습니다.');
  await expect(card.locator('pre').first()).toContainText('deploy/install-service');
  await expect(card).toContainText('백업 예약을 설치하면 화면에서 백업을 시작할 수 있습니다.');
  await expect(card.getByRole('button', { name: '백업 시작' })).toHaveCount(0);

  const password = card.getByLabel('본인 비밀번호 · 복원 점검');
  const start = card.getByRole('button', { name: '복원 점검 시작' });
  await password.fill('not the password');
  await start.click();
  await expect(card.getByRole('form', { name: '복원 점검' }).getByRole('alert')).toBeVisible();
  await expect.poll(async () => (await password.inputValue()) === '').toBe(true);
  await password.fill(PASSWORD);
  await start.click();
  await expect(card.getByRole('row', { name: /마지막 점검/ })).toContainText('일치', {
    timeout: 120_000,
  });
  await expect(card.getByRole('row', { name: /복원한 수량/ })).toContainText('프로젝트 0개');
  if (shots) await page.screenshot({ path: `${shots}/team-storage.png`, fullPage: true });
});

test('출력 사본의 보관 기한은 우선순위를 밝히고, 빈 칸을 자동 삭제 끔으로 읽지 않는다', async ({
  page,
}) => {
  await login(page);
  await page.goto('/admin/storage');
  const card = page.getByRole('region', { name: '출력 사본 보관 기한' });
  await expect(card).toContainText('현재 자동으로 지우지 않음');
  await expect(card).toContainText('MODU_INSPECTION_COPY_RETENTION_DAYS(0일)보다 우선합니다');
  const days = card.getByLabel('보관 일수');
  const save = card.getByRole('button', { name: '저장', exact: true });
  const password = card.getByLabel('본인 비밀번호 · 출력 사본 보관 기한');
  await days.fill('');
  await expect(save).toBeDisabled();
  await days.fill('30');
  // 이 서버에는 등록한 출력 폴더도 사본도 없으므로 이미 있는 사본을 묻지 않는다.
  await expect(card.getByRole('group', { name: '이미 있는 사본' })).toHaveCount(0);
  await password.fill(PASSWORD);
  await save.click();
  await expect(card).toContainText('현재 30일');
  await expect(card).toContainText('보관 기한을 저장했습니다.');
  await expect(card).toContainText('뒤에 만든 사본에 적용합니다.');
  await page.reload();
  await expect(card).toContainText('현재 30일');
  await password.fill(PASSWORD);
  await card.getByRole('button', { name: '서비스 환경 값 사용' }).click();
  await expect(card).toContainText('현재 자동으로 지우지 않음');
});

test('업그레이드 준비는 상태와 명령을 보이고 사전 점검만 실행한다', async ({ page }) => {
  await login(page);
  await page.goto('/admin/upgrade');
  await expect(page.getByRole('heading', { level: 1, name: '업그레이드 준비' })).toBeVisible();
  await expect(page.getByRole('region', { name: '현재 상태' })).toContainText('여유 공간');
  const check = page.getByRole('region', { name: '사전 점검' });
  await check.getByRole('button', { name: '사전 점검 실행' }).click();
  await expect(check).toContainText('업그레이드할 때 바뀌는 항목이 없습니다.', {
    timeout: 120_000,
  });
  const steps = page.getByRole('region', { name: '서버에서 실행할 명령' });
  await expect(steps.getByLabel('운영 데이터 복원', { exact: true })).toContainText(
    'deploy/restore',
  );
  await expect(steps).toContainText('업그레이드 전 백업이 없어 되돌릴 버전이 없습니다.');
  await page.setViewportSize({ width: 1024, height: 768 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1024);
  if (shots) await page.screenshot({ path: `${shots}/team-upgrade.png`, fullPage: true });
});
