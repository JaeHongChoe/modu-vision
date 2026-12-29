import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const group = (page: Page) => page.getByRole('group', { name: '확인할 운영 알림' });
const lines = (page: Page) => group(page).locator('.op-notice-toggle');
const open = (page: Page, scene: string) =>
  // 라인 기록의 알림은 라인 연동을 연 서버에만 있다
  page.goto(
    `/p/recent-screw/operate?fake=fast${scene.includes('line-') ? ',opened' : ''}&record=` + scene,
  );
const all =
  [
    'many-notices',
    'reject-stop',
    'files-changed',
    'many-rejects',
    'pass-changes',
    'line-pass-withdrawn',
    'pass-copy-missing',
    'returned-inherited',
    'omitted-inspections',
    'exception-withdrawn',
    'minimum-reset',
    'miss-target-reset',
    'field-recount',
    'failed-alert',
    'failed-mail',
    'pilot-readiness',
  ].join(',') + '&line-photos=full';

async function capture(page: Page, state: string) {
  if (process.env.MV_CAPTURE_DIR && !test.info().repeatEachIndex)
    await page.screenshot({
      path: join(process.env.MV_CAPTURE_DIR, state + '-' + page.viewportSize()!.width + '.png'),
    });
}

async function firstAction(page: Page) {
  const todo = page.getByRole('region', { name: '지금 할 일' });
  await expect(todo.getByRole('heading')).toBeInViewport({ ratio: 1 });
  await expect(todo.locator('.op-todo-row :is(button,a)').first()).toBeInViewport({ ratio: 1 });
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test.describe(`운영 알림 ${width}`, () => {
    test.use({ viewport: { width, height } });

    test('긴 이름의 사본 12개도 알림을 먼저 보이고 첫 동작과 마지막 사본에 닿는다', async ({
      page,
    }) => {
      await open(page, 'long-copies&role=manager');
      const copies = group(page)
        .getByRole('list', { name: '사본을 확인할 사진' })
        .getByRole('listitem');
      await expect(copies).toHaveCount(12);
      await expect(copies.first()).toBeInViewport();
      await firstAction(page);
      await capture(page, 'long-copies');
      await copies.last().scrollIntoViewIfNeeded();
      await expect(copies.last()).toBeInViewport();
      await firstAction(page);
    });

    test('불합격이 많은 날은 첫 줄에 수와 확인 방법을 표시한다', async ({ page }) => {
      await open(page, 'daily-rejections');
      await expect(page.locator('.page-head .lead')).toHaveText(
        '오늘 검사한 20장 중 18장이 불합격입니다. 촬영 조건과 모델을 확인하십시오.',
      );
      await expect(page.getByText('검사 목록에 확인할 사진이 없습니다.')).toHaveCount(0);
      await firstAction(page);
      await capture(page, 'daily');
    });

    test('판정 기록 유실과 통보 중단을 오늘과 운영 현황에서 알리고 확인한 뒤 지운다', async ({
      page,
    }) => {
      await page.goto('/?fake=fast&record=lost-ledger-address&role=manager');
      const note = page.locator('.held-note').filter({ hasText: '판정 기록 유실' });
      await expect(note).toContainText('통보 주소를 다시 입력');
      await capture(page, 'loss-home');
      await note.getByRole('link', { name: '운영 현황 보기' }).click();
      await expect(group(page)).toContainText('판정 기록과 통보 주소가 유실되었습니다');
      await expect(group(page).getByRole('link', { name: '통보 주소 설정' })).toHaveAttribute(
        'href',
        '/p/recent-screw/settings#webhook-title',
      );
      await capture(page, 'loss-address');
      await group(page).getByRole('button', { name: '판정 기록 유실을 확인했습니다' }).click();
      await expect(group(page)).toBeHidden();
      await page.goBack();
      await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
      await expect(note).toBeHidden();
    });

    test('통보 주소를 쓰지 않던 프로젝트는 판정 기록 유실만 알린다', async ({ page }) => {
      await open(page, 'lost-ledger');
      await expect(group(page)).toContainText('판정 기록이 유실되었습니다');
      await expect(group(page)).not.toContainText('통보 주소');
      await capture(page, 'loss-only');
    });

    test('통보 주소가 없던 판정 기록 유실보다 긴급 알림이 먼저 나온다', async ({ page }) => {
      await open(page, 'lost-ledger,many-rejects,field-recount');
      await expect(lines(page)).toHaveCount(3);
      await expect(lines(page).first()).toContainText('97건');
      await expect(lines(page).nth(1)).toContainText('판정 기록이 유실되었습니다');
      await capture(page, 'loss-order');
    });

    test('없을 때와 조회 실패, 한두 종류는 본문까지 표시', async ({ page }) => {
      await open(page, '');
      await firstAction(page);
      await expect(group(page)).toBeHidden();
      await capture(page, 'empty');
      await open(page, 'notice-error');
      await expect(
        group(page).getByRole('button', { name: '운영 상태 다시 불러오기' }),
      ).toBeVisible();
      await capture(page, 'error');
      for (const scene of ['returned-inherited', 'returned-inherited,field-recount']) {
        await open(page, scene);
        await expect(group(page).getByText(/업데이트하면서 이어받은 판정 3건/)).toBeVisible();
        if (scene.includes(','))
          await expect(group(page)).toContainText('자동 합격 2개를 닫았습니다');
        await expect(lines(page)).toHaveCount(0);
        await firstAction(page);
        await capture(page, scene.includes(',') ? 'two' : 'one');
      }
    });

    test('세 종류부터 키보드로 열고 닫으며 두 번 갱신해도 위치와 초점 유지', async ({ page }) => {
      await page.clock.install();
      await open(page, 'notice-refresh,field-recount,returned-inherited,pass-changes#op-notices');
      await expect(group(page)).toBeFocused();
      await expect(group(page)).toBeInViewport({ ratio: 1 });
      await expect(lines(page)).toHaveCount(3);
      await firstAction(page);
      await capture(page, 'three');
      await page.keyboard.press('Tab');
      const toggle = group(page).getByRole('button', { name: /이어받은 판정 일부/ });
      await expect(toggle).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(toggle).toHaveAttribute('aria-expanded', 'true');
      await capture(page, 'expanded');
      const y = (await toggle.boundingBox())!.y;
      for (const n of [2, 3]) {
        await page.clock.fastForward(16_000);
        await expect(
          group(page).getByRole('button', { name: new RegExp('목록에서 제외.*' + n + '건') }),
        ).toBeVisible();
        await expect(toggle).toBeFocused();
        await expect(toggle).toHaveAttribute('aria-expanded', 'true');
        expect((await toggle.boundingBox())!.y).toBeCloseTo(y, 0);
      }
      await page.keyboard.press('Space');
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(lines(page).first()).toContainText('목록에서 제외');
    });

    test('읽는 중에 들어온 급한 알림은 맨 위에 두고 읽던 본문은 접지 않는다', async ({ page }) => {
      await page.clock.install();
      await open(page, 'notice-refresh,late-files-changed,field-recount,returned-inherited');
      const read = group(page).getByText(/업데이트하면서 이어받은 판정 3건/);
      await expect(read).toBeVisible();
      await expect(lines(page)).toHaveCount(0);
      const link = group(page).getByRole('link').first();
      await link.focus();
      await page.clock.fastForward(16_000);
      await expect(lines(page)).toHaveCount(4);
      await expect(lines(page).first()).toContainText('운영 모델 파일 변경');
      await expect(
        group(page).getByRole('button', { name: '운영 모델 다시 지정…' }),
      ).toBeInViewport({ ratio: 1 });
      await expect(read).toBeVisible();
      await expect(link).toBeFocused();
      await expect(lines(page).last()).toContainText('목록에서 제외');
      await expect(lines(page).last()).toHaveAttribute('aria-expanded', 'false');
      await firstAction(page);
      await capture(page, 'late');
    });

    test('여덟 줄은 한 화면에, 열 줄은 낮은 화면에서만 내부 스크롤', async ({ page }) => {
      for (const n of [8, 10]) {
        await open(
          page,
          'line-pass-withdrawn,returned-inherited,field-recount,pass-changes' +
            (n === 10 ? ',minimum-reset,miss-target-reset' : ''),
        );
        await expect(lines(page)).toHaveCount(n);
        await firstAction(page);
        await expect
          .poll(() => group(page).evaluate((el) => el.scrollHeight > el.clientHeight))
          .toBe(n === 10 && width === 1366);
      }
    });

    test('모든 종류의 제목, 우선순위와 바로 실행할 두 단추', async ({ page }) => {
      await open(page, all);
      await expect(lines(page)).toHaveCount(29);
      const titles = await lines(page).allInnerTexts();
      expect(new Set(titles).size).toBe(titles.length);
      expect(titles.every((s) => /[\d,]+건/.test(s))).toBe(true);
      await expect(lines(page).first()).toContainText('자동 불합격 중지');
      await expect(lines(page).nth(1)).toContainText('운영 모델 파일 변경');
      await expect(lines(page).nth(2)).toContainText('97건');
      // 세 번에 걸쳐 바뀐 기록 9건을 변경 횟수가 아닌 기록 수로 적는다.
      await expect(
        lines(page).filter({ hasText: '프로젝트 설정에 따라 합격이 바뀐 기록' }),
      ).toContainText('9건');
      await expect(
        group(page).getByRole('link', { name: /기준 (다시 맞추기|맞춤 보기)/ }),
      ).toBeInViewport();
      const action = group(page).getByRole('button', { name: '운영 모델 다시 지정…' });
      await expect(action).toBeInViewport();
      await firstAction(page);
      await capture(page, 'all');
      await action.click();
      await expect(page.getByRole('alertdialog')).toBeVisible();
      await page.keyboard.press('Escape');
      for (const toggle of await lines(page).all()) {
        await toggle.click();
        await expect(toggle).toHaveAttribute('aria-expanded', 'true');
        const body = page.locator('[id="' + (await toggle.getAttribute('aria-controls')) + '"]');
        await expect(body).toBeVisible();
        await toggle.click();
      }
    });

    test('연결하지 못한 불합격 97건을 사유별 안내와 함께 20건씩 확인', async ({ page }) => {
      await open(page, 'many-rejects');
      const list = group(page).getByRole('list', { name: '확인할 불합격 기록' });
      await expect(group(page)).toContainText('불합격 기록 97건');
      await expect(list).toBeHidden();
      await firstAction(page);
      await capture(page, 'folded');
      await group(page).getByText('확인할 불합격 기록', { exact: true }).click();
      for (let i = 0; i < 5; i++) {
        if (i) await group(page).getByRole('button', { name: '다음' }).click();
        await expect(list.getByRole('listitem')).toHaveCount(i === 4 ? 17 : 20);
        await expect(list.getByRole('listitem').first()).toContainText(
          '사진 ' + (i * 20 + 1) + '번',
        );
        await expect(group(page)).not.toContainText('이 사진을 다시 판정하십시오');
        await expect(group(page)).toContainText('원본 사진의 복원을 요청하십시오');
        await expect(group(page)).toContainText('프로젝트 전체의 합격 보류가 풀리며');
        if (!i) await capture(page, 'records');
      }
      await expect(list).toContainText('사진 97번');
      await expect(group(page).getByRole('button', { name: '다음' })).toBeDisabled();
      await group(page).getByRole('button', { name: '이전' }).click();
      await expect(list).toContainText('사진 61번');
    });

    test('세 차례의 합격 변경을 한 제목과 개별 기록 링크로 표시', async ({ page }) => {
      await open(page, 'pass-changes');
      await expect(group(page).getByText(/프로젝트 설정에 따라 합격이 바뀐 기록/)).toHaveCount(1);
      const links = group(page).getByRole('link');
      await expect(links).toHaveCount(3);
      for (let i = 0; i < 3; i++)
        await expect(links.nth(i)).toHaveAttribute(
          'href',
          '/p/recent-screw/operate/records?change=change-' + i,
        );
      await firstAction(page);
      await capture(page, 'changes');
      await group(page).locator('summary').first().click();
      await expect(
        group(page)
          .getByText(/메일에는 건수와 목록을/)
          .first(),
      ).toBeVisible();
      await capture(page, 'change-open');
    });
  });
}

test('검사자에게 서버 백업 예약을 요청하지 않는다', async ({ page }) => {
  const title = page.getByText(/백업 예약의 자동 실행 설정/);
  await open(page, 'pilot-readiness');
  await expect(title).toBeVisible();
  await open(page, 'pilot-readiness&role=inspector');
  await expect(page.getByRole('heading', { name: '지금 할 일' })).toBeVisible();
  await expect(title).toHaveCount(0);
});
