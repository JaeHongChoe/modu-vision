import { expect, test } from '@playwright/test';

// 관리자가 화면에서 하는 서버 관리. 가짜 어댑터 위에서 돈다. 실제 서비스 관리자와 백업은 백엔드 시험이 확인한다.

const PASSWORD = 'fixture-password-123';
const shots = process.env.MV_E2E_SHOTS;

test('지금 백업은 학습 중단을 확인하고 비밀번호를 입력해야 시작하며, 끝나면 결과를 알린다', async ({
  page,
}) => {
  await page.goto('/admin/storage?fake=fast&record=team-backups');
  const card = page.getByRole('region', { name: '백업', exact: true });
  await expect(card).toContainText('하루 한 번');
  await expect(card).toContainText('26시간이 지나면 알림');
  const start = card.getByRole('form', { name: '지금 백업' });
  const submit = start.getByRole('button', { name: '백업 시작' });
  await expect(start).toContainText('지금 실행 중 · 학습 1건');
  await expect(submit).toBeDisabled();
  await start.getByRole('checkbox').check();
  await submit.click();
  // 비밀번호가 없으면 보내지 않는다.
  await expect(start.getByLabel('본인 비밀번호 · 지금 백업')).toBeFocused();
  await expect(card.locator('table.backup-history tbody tr')).toHaveCount(2);
  await start.getByLabel('본인 비밀번호 · 지금 백업').fill(PASSWORD);
  await submit.click();
  await expect(card).toContainText('백업을 시작했습니다. 곧 서버 연결이 끊어지며');
  await expect(submit).toHaveCount(0);
  await expect(card).toContainText('백업이 끝났습니다.', { timeout: 20_000 });
  const rows = card.locator('table.backup-history tbody tr');
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText('예약 · 관리자 실행');
});

test('보관 개수를 줄이면 지워질 백업을 알리고, 환경 값으로 돌아갈 수 있다', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast&record=team-backups');
  const form = page.getByRole('form', { name: '보관 개수' });
  const count = form.getByLabel('예약 백업 보관 개수');
  await expect(count).toHaveValue('7');
  const save = form.getByRole('button', { name: '저장', exact: true });
  await count.fill('0');
  await expect(form).toContainText('1부터 9,999까지의 정수를 입력하십시오.');
  await expect(save).toBeDisabled();
  await count.fill('3');
  await expect(form).toContainText('최대 4개가 지워집니다');
  await form.getByLabel('본인 비밀번호 · 보관 개수').fill(PASSWORD);
  await save.click();
  await expect(form).toContainText('보관 개수를 저장했습니다.');
  const card = page.getByRole('region', { name: '백업', exact: true });
  await expect(card).toContainText('현재 3개');
  await expect(card).toContainText('MV_BACKUP_KEEP(7개)보다 우선합니다');
  await form.getByLabel('본인 비밀번호 · 보관 개수').fill(PASSWORD);
  await form.getByRole('button', { name: '서비스 환경 값 사용' }).click();
  await expect(card).toContainText('현재 7개');
});

test('복원 점검은 취소하거나 끝까지 실행할 수 있고 복원한 수량을 보인다', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast&record=team-backups');
  const card = page.getByRole('region', { name: '백업', exact: true });
  await expect(card).toContainText('복원 점검 기록이 없습니다.');
  const run = async () => {
    await card.getByLabel('본인 비밀번호 · 복원 점검').fill(PASSWORD);
    await card.getByRole('button', { name: '복원 점검 시작' }).click();
    await expect(card).toContainText('복원 점검을 진행하는 중입니다.');
  };
  await run();
  await card.getByRole('button', { name: '점검 취소' }).click();
  await expect(card).toContainText('취소됨');
  await run();
  await expect(card).toContainText('일치', { timeout: 20_000 });
  await expect(card).toContainText('프로젝트 4개 · 사진 2,016장 · 모델 6개 · 판정 350건');
  if (shots) await page.screenshot({ path: `${shots}/storage.png`, fullPage: true });
});

test('단일 사용자 설치에는 서버 관리 작업과 업그레이드 준비가 없다', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast');
  await expect(page.getByRole('region', { name: '백업', exact: true })).toContainText(
    '로그인 없는 단일 사용자 설치',
  );
  await expect(page.getByRole('button', { name: '백업 시작' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: '업그레이드 준비' })).toHaveCount(0);
});
