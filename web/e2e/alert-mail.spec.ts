import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { dialogHelp } from './dialog-help';

// 메일 알림: 라인 연동 화면의 통보 주소 다음 카드와 운영 현황의 메일 전송 실패. 가짜 어댑터 위에서 돈다.
// 주소는 저장소에 남기지 않도록 실행할 때 만든다(예약된 시험용 도메인).
const at = (name: string) => [name, 'plant.test'].join('@');

const card = (page: Page) => page.locator('[aria-labelledby="alert-mail-title"]');

const noOverflow = async (page: Page, width: number) =>
  expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(width);

test('메일 알림: 받을 주소를 저장하고 시험 메일을 보낸 뒤 끈다', async ({ page }) => {
  await page.goto('/admin/line-keys?fake=fast');
  const mail = card(page);
  await expect(mail.getByRole('heading', { name: '통보(메일)' })).toBeVisible();
  // 중계 서버는 서비스 환경이 정하고 화면은 읽기만 한다. 암호는 어디에도 보이지 않는다.
  const server = mail.getByRole('definition').first();
  await expect(server).toHaveText('mail-relay.plant.test:587');
  await expect(mail).toContainText('STARTTLS (인증서 확인)');
  await expect(mail).toContainText('메일 중계 서버는 설치 관리자가 서비스 환경에서 정합니다.');
  await expect(mail.getByRole('button', { name: '시험 메일 보내기' })).toBeDisabled();
  await expect(mail.getByRole('button', { name: '메일 통보 끄기' })).toBeDisabled();
  await expect(mail.getByRole('button', { name: '받을 주소 저장' })).toBeDisabled();
  await expect(mail.getByText('아직 메일을 보낸 기록이 없습니다.')).toBeVisible();

  // 형식이 틀린 주소는 저장하지 않고 어느 주소인지 말한다
  const field = mail.getByLabel('받을 주소');
  await field.fill(`${at('quality')}\nquality-shift`);
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByRole('alert')).toHaveText('메일 주소 형식이 아닙니다: quality-shift');
  await expect(mail.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();

  // 21개는 서버에 보내기 전에 막는다
  await field.fill(Array.from({ length: 21 }, (_, i) => at(`line${i}`)).join('\n'));
  await expect(mail.getByRole('alert')).toHaveText('받을 주소는 20개까지 입력할 수 있습니다.');

  // 쉼표로 이어 써도 한 줄에 하나로 저장하고, 같은 주소는 한 번만 남긴다
  await field.fill(`${at('quality')}, ${at('shift-a')}\n${at('QUALITY')}`);
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByRole('status')).toHaveText('받을 주소 2개를 저장했습니다.');
  await expect(field).toHaveValue(`${at('quality')}\n${at('shift-a')}`);
  await expect(mail.getByRole('definition').filter({ hasText: /^켜짐$/ })).toBeVisible();
  await expect(mail).not.toContainText('보냄');
  await expect(mail.getByText('아직 메일을 보낸 기록이 없습니다.')).toBeVisible();
  await expect(mail.getByRole('table')).toHaveCount(0);
  await expect(mail.getByText('마지막 변경')).toBeVisible();

  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await expect(mail.getByText('시험 메일을 접수했습니다.', { exact: false })).toBeVisible();
  const attempts = mail.getByRole('table');
  await expect(attempts.getByRole('row').nth(1)).toContainText('시험 메일');
  await expect(attempts.getByRole('row').nth(1)).toContainText('#1 · 1번째 시도');
  await expect(attempts.getByRole('row').nth(1)).toContainText('전송함');

  // 중계 서버가 받지 않으면 실패 이유를 그대로 보인다(가짜: 'fail'이 든 주소)
  await field.fill(at('fail-desk'));
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByRole('status').first()).toHaveText('받을 주소 1개를 저장했습니다.');
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await expect(attempts.getByRole('row').nth(1)).toContainText(
    '실패: 중계 서버에 연결하지 못했습니다',
  );

  await mail.getByRole('button', { name: '메일 통보 끄기' }).click();
  const offDialog = page.getByRole('alertdialog');
  await expect(offDialog).toContainText('전송 대기');
  await expect(offDialog.getByRole('button', { name: '유지', exact: true })).toBeFocused();
  await dialogHelp(page, '유지', '메일-알림');
  await offDialog.getByRole('button', { name: '메일 통보 끄기', exact: true }).click();
  await expect(mail.getByText('메일 통보를 껐습니다.')).toBeVisible();
  await expect(mail.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();
  await expect(field).toHaveValue('');
  await expect(mail.getByRole('button', { name: '시험 메일 보내기' })).toBeDisabled();
  // 통보 주소 카드는 그대로 있고, 두 카드의 제목은 서로 겹치지 않는다 (보내는 일은 두 카드 모두 '전송')
  await expect(page.getByRole('heading', { name: '전송 상태', exact: true })).toHaveCount(1);
  await expect(page.getByRole('heading', { name: '메일 전송 상태', exact: true })).toHaveCount(1);
  await expect(page.locator('[aria-labelledby="webhook-title"]')).toBeVisible();
});

for (const theme of ['light', 'dark'] as const) {
  test(`메일 알림 카드는 넓은 화면에서 넘치지 않는다 (${theme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.goto('/admin/line-keys?fake=fast');
    const mail = card(page);
    await mail.getByLabel('받을 주소').fill(`${at('quality')}\n${at('fail-night')}`);
    await mail.getByRole('button', { name: '받을 주소 저장' }).click();
    await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
    await expect(mail.getByRole('table')).toContainText('실패');
    for (const width of [1366, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await noOverflow(page, width);
      expect(await mail.evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(
        await mail.evaluate((el) => el.clientWidth + 1),
      );
      if (process.env.MV_CAPTURE_DIR)
        await mail.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `alert-mail-${theme}-${width}.png`),
        });
    }
  });

  test(`운영 현황에서 메일 전송 실패를 보고 관리자만 다시 보낸다 (${theme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize({ width: 1366, height: 900 });
    await page.goto('/p/recent-screw/operate?fake=fast&record=failed-mail&role=inspector');
    const failures = page.getByRole('region', { name: '메일 알림 전송 실패' });
    await expect(failures).toContainText('검사 입력 중지 · 메일 전송 번호 17');
    await expect(failures).toContainText(/\d\d:\d\d · 10회 시도/);
    await expect(failures.getByRole('button', { name: '메일 다시 보내기' })).toHaveCount(0);
    await expect(failures).toContainText('관리자에게 전송 번호를 알려');
    await expect(failures.getByRole('link')).toHaveCount(0);

    await page.goto('/p/recent-screw/operate?fake=fast&record=failed-mail');
    for (const width of [1366, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await failures.getByRole('button', { name: '메일 다시 보내기' }).scrollIntoViewIfNeeded();
      await expect(failures.getByRole('button', { name: '메일 다시 보내기' })).toBeInViewport();
      await noOverflow(page, width);
      if (process.env.MV_CAPTURE_DIR)
        await failures.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `failed-mail-${theme}-${width}.png`),
        });
    }
    await expect(failures.getByRole('link', { name: '메일 설정 확인' })).toHaveAttribute(
      'href',
      '/admin/line-keys?project=recent-screw#alert-mail-title',
    );
    await failures.getByRole('button', { name: '메일 다시 보내기' }).click();
    await expect(failures.getByRole('status')).toHaveText('메일을 다시 보내도록 접수했습니다.');
    await expect(failures.getByText(/메일 전송 번호 17/)).toHaveCount(0);
    await expect(failures.getByRole('heading')).toHaveText('메일 알림 전송 실패 후 재전송');
    await expect(failures).toContainText('검사 입력 중지 · #17');
    await expect(failures).toContainText('새 전송 결과를 아직 확인하지 못했습니다.');
    await expect(failures.getByRole('link', { name: '메일 설정 확인' })).toBeVisible();
  });
}

test('메일 전송 실패가 없으면 운영 현황에 메일 칸이 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate?fake=fast');
  await expect(page.getByRole('heading', { name: '운영 현황' }).first()).toBeVisible();
  await expect(page.getByRole('region', { name: '메일 알림 전송 실패' })).toHaveCount(0);
});
