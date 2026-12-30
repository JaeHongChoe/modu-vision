import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

// 운영: 여정의 다섯째 칸과 그 네 묶음(현황 · 검사 · 모델 · 기록). 가짜 어댑터 위에서 돈다.

test('팀원의 폴더 검사에서 모델 정보와 지정 권한은 서로 다른 줄에 있다', async ({ page }) => {
  await page.goto('/?fake=fast&role=team');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  // 카드의 판단은 지정할 수 없는 사람에게 지정을 시키지 않고, 권한은 자기 줄에서 한 번만 말한다
  const strip = page.getByTestId('decision-strip');
  await expect(strip.locator('.use-copy')).toContainText('놓쳤습니다.');
  await expect(strip.locator('.use-copy')).not.toContainText('지정');
  await expect(strip.locator('p').filter({ hasText: '지정' })).toHaveText([
    '운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.',
  ]);
  await page.getByRole('button', { name: '운영', exact: true }).click();
  await tabs(page).getByRole('link', { name: '검사' }).click();
  const model = page.locator('.model-note').first();
  await expect(model.locator('p').filter({ hasText: '가장 최근 학습' })).toHaveCount(1);
  await expect(model.locator('p').filter({ hasText: '운영 권한이 있는' })).toHaveText(
    '운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.',
  );
  await expect(model.getByText(/가장 최근 학습 운영 권한|번호 [a-z0-9]+ 운영 권한/)).toHaveCount(0);
  await expect(page.locator('#main').getByText(/비운영 검사.*자동 합격 근거/)).toHaveCount(1);
});

const tabs = (page: Page) => page.getByRole('navigation', { name: '운영 묶음' });

test('여정은 결과 확인과 운영을 나누고, 현황은 할 일 · 상태 · 입력 · 오늘 검사 순으로 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=today');
  const journey = page.getByRole('navigation', { name: '진행 단계' });
  await expect(journey.getByRole('button')).toHaveText([
    /오늘/,
    /사진과 이름표/,
    /학습/,
    /결과 확인/,
    /운영/,
  ]);
  // 결과 화면 맨 위가 어느 모델의 결과인지 말한다
  await expect(page.locator('.result-title')).toContainText('운영 중');
  await journey.getByRole('button', { name: '운영', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/recent-screw\/operate$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 현황');
  await expect(tabs(page).getByRole('link')).toHaveText(['현황', '검사', '모델', '결정 기록']);
  await expect(tabs(page).getByRole('link', { name: '현황' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  const headings = page.locator('#main h2');
  await expect(headings).toHaveText([
    '지금 할 일',
    '상태',
    '입력',
    '오늘 검사',
    '운영 추이',
    '변화 감지',
  ]);
  // 상태: 운영 모델과 지정한 때·사람(업그레이드 때 이전은 서버)
  await expect(page.getByText(/에 서버 지정/)).toBeVisible();
  // 오늘 검사는 결정 기록을 센 값이다
  const today = page.getByRole('region', { name: '오늘 검사' });
  await expect(today.locator('.op-stats > div')).toHaveCount(5);
  await expect(today.getByText('운영 검사', { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: '입력' })).not.toContainText('라인');
  const day = (await today.innerText()).match(/\d{4}-\d{2}-\d{2}/)?.[0];
  expect(day).toBeTruthy();
  await today.getByRole('link', { name: '기록 보기' }).click();
  await expect(page).toHaveURL(
    '/p/recent-screw/operate/records?from=' + day + '&to=' + day + '&newest=1',
  );
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows.first()).toBeVisible();
  await expect(rows.first()).toContainText('CAM_00230.jpg');
  await expect(rows.first()).toBeInViewport();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await expect(rows.first()).toContainText('CAM_00180.jpg');
  const position = page.locator('.decision-position');
  await expect(position).toBeFocused();
  await expect
    .poll(async () =>
      position.evaluate(
        (node) =>
          node.getBoundingClientRect().top >=
          document.querySelector('.op-tabs')!.getBoundingClientRect().bottom,
      ),
    )
    .toBe(true);
  await page.getByRole('button', { name: '오래된 순으로 보기' }).click();
  await expect(position).toContainText('1쪽');
  await expect(rows.first()).toContainText('CAM_00001.jpg');
  await tabs(page).getByRole('link', { name: '결정 기록', exact: true }).click();
  await expect(page.getByLabel('시작일')).toHaveValue('');
  await expect(page.getByLabel('종료일')).toHaveValue('');
  await page.goBack();
  await expect(rows.first()).toContainText('CAM_00230.jpg');
  await expect(rows.first()).toBeInViewport();
});

test('이전 주소는 운영의 새 주소로 넘어간다', async ({ page }) => {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await expect(page).toHaveURL(/\/operate\/inspect\?fake=fast$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await expect(tabs(page).getByRole('link', { name: '검사' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await page.goto('/p/recent-screw/train/advanced/models?fake=fast');
  await expect(page).toHaveURL(/\/operate\/model\?fake=fast$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 모델');
  await expect(page.getByRole('heading', { level: 2, name: '모델 목록' })).toBeVisible();
  const models = page.getByRole('table', { name: '완료한 모델' });
  await expect(models.locator('tr.in-use')).toContainText('시험 사진 40장으로 평가');
  await expect(models.locator('tr.in-use td.num').first()).toHaveText('1장');
  await models.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
  const dialog = page.getByRole('alertdialog');
  // 놓친 불량은 전체 장수와 함께 한 번만 말한다: 같은 장수를 다음 줄에 되풀이하지 않는다
  await expect(dialog.getByRole('row', { name: /^놓친 불량/ })).toContainText('시험 1장 / 7장');
  await expect(dialog.getByRole('row', { name: /^평가 사진의 불량/ })).toHaveCount(0);
  await expect(dialog.getByTestId('designation-saved-misses')).toContainText(
    '시험에서 놓친 불량 1장',
  );
  for (const column of [0, 1]) {
    const overcalls = dialog.getByRole('row', { name: /^과검출/ }).getByRole('cell');
    await expect(overcalls.nth(column)).toHaveText('시험 1장검증 1장');
  }
  await page.keyboard.press('Escape');
  await expect(models.getByRole('button', { name: '운영 모델로 지정…' }).first()).toBeFocused();
  await expect(page.getByRole('heading', { name: '운영 모델 지정 이력' })).toBeVisible();
  await page.goto('/p/recent-screw/result/package?fake=fast');
  await expect(page).toHaveURL(/\/operate\/model\/package\?fake=fast$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 패키지');
  await page.goto('/p/recent-screw/result/drift?fake=fast');
  await expect(page).toHaveURL(/\/operate\/drift\?fake=fast$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('변화 감지');
});

test('검사자는 운영에서 할 일과 검사 기록, 지정 이력, 이 프로젝트의 결정 기록을 읽는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&role=inspector');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 현황');
  await expect(page.getByRole('heading', { name: '지금 할 일' })).toBeVisible();
  await tabs(page).getByRole('link', { name: '검사' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 기록');
  await tabs(page).getByRole('link', { name: '모델' }).click();
  await expect(
    page.getByText('운영 모델은 운영 권한이 있는 프로젝트 소유자 또는 관리자가 지정합니다.'),
  ).toBeVisible();
  await expect(page.getByRole('heading', { name: '운영 모델 지정 이력' })).toBeVisible();
  await expect(page.locator('.adv-screen .page-head .lead')).toHaveText(
    '운영 모델이 언제, 왜 바뀌었는지 지정 이력에서 확인합니다.',
  );
  await expect(page.getByRole('button', { name: /운영 모델로 지정|되돌리기/ })).toHaveCount(0);
  // 다른 화면으로 가는 연결은 한 칸에 모여 있다
  await expect(
    page.getByRole('region', { name: '그 밖의 작업' }).getByRole('link', { name: '모델 패키지' }),
  ).toBeVisible();
  await tabs(page).getByRole('link', { name: '결정 기록' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
  await expect(page.locator('table.decision-table tbody tr').first()).toBeVisible();
  await page.goto('/p/recent-screw/operate/model/package?fake=fast&role=inspector');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 패키지');
  await expect(page.getByRole('button', { name: '패키지 만들기' })).toBeEnabled();
});

test('운영 모델이 없으면 현황은 다음 할 일 하나를 말한다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.locator('.result-title')).toContainText('운영 모델 아님');
  // 지정 단추와 채운 단추 하나가 내리지 않아도 보인다
  await expect(page.locator('#main .btn.primary')).toHaveCount(1);
  await expect(page.locator('#main .btn.primary')).toBeInViewport();
  await expect(page.getByRole('button', { name: '운영 모델로 지정…' })).toBeInViewport();
  await expect(page.getByRole('heading', { name: '폴더 검사' })).toHaveCount(0);
  await page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '운영', exact: true })
    .click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 현황');
  await expect(
    page
      .locator('#main')
      .getByRole('status')
      .filter({ hasText: '운영 모델을 지정하면 운영을 시작합니다' }),
  ).toBeVisible();
  await expect(page.getByRole('heading', { name: '상태' })).toHaveCount(0);
  await page.getByRole('button', { name: '결과 확인으로' }).click();
  await expect(page).toHaveURL(/\/result$/);
});

test('좁은 화면에서 키보드로 운영 묶음을 이동합니다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/p/recent-screw/operate?fake=fast');
  await tabs(page).getByRole('link', { name: '현황' }).focus();
  for (const name of ['검사', '모델', '결정 기록']) {
    await page.keyboard.press('Tab');
    const link = tabs(page).getByRole('link', { name, exact: true });
    await expect(link).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(link).toHaveAttribute('aria-current', 'page');
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(390);
    await link.focus();
  }
});

for (const theme of ['light', 'dark'] as const) {
  test(`운영 현황에서 전송 실패를 확인하고 관리자가 다시 전송을 요청합니다 (${theme})`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/p/recent-screw/operate?fake=fast&record=failed-alert&role=inspector');
    const failures = page.getByRole('region', { name: '웹훅 통보 전송 실패' });
    await expect(failures).toContainText('예약 백업 실패 · 전송 번호 42');
    await expect(failures).toContainText(/\d\d:\d\d · 10회 시도/);
    await expect(failures.getByRole('button', { name: '다시 전송 요청' })).toHaveCount(0);
    await expect(failures).toContainText('관리자에게 전송 번호를 알려');
    await expect(failures.getByRole('link')).toHaveCount(0);
    await page.goto('/p/recent-screw/operate?fake=fast&record=failed-alert');
    for (const width of [1280, 1920, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await failures.getByRole('button', { name: '다시 전송 요청' }).scrollIntoViewIfNeeded();
      await expect(failures.getByRole('button', { name: '다시 전송 요청' })).toBeInViewport();
      expect(await failures.evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(
        await failures.evaluate((el) => el.clientWidth + 1),
      );
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `alerts-${theme}-${width}.png`),
        });
    }
    await expect(failures.getByRole('link', { name: '웹훅 설정 확인' })).toHaveAttribute(
      'href',
      '/admin/line-keys?project=recent-screw#webhook-title',
    );
    await failures.getByRole('button', { name: '다시 전송 요청' }).click();
    await expect(failures.getByRole('status')).toHaveText('다시 전송을 요청했습니다.');
    await expect(failures.getByText(/전송 번호 42/)).toHaveCount(0);
    await expect(failures.getByRole('heading')).toHaveText('웹훅 통보 전송 실패 후 재전송');
    await expect(failures).toContainText('예약 백업 실패 · #42');
    await expect(failures).toContainText('새 전송 결과를 아직 확인하지 못했습니다.');
    await expect(failures.getByRole('link', { name: '웹훅 설정 확인' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      390,
    );
  });
}

test('자동 합격 예외는 어떤 유형에도 없다고 말하고, 올린 뒤 해제한 예외·되돌린 목표·다시 센 현장 확인을 현황이 알린다', async ({
  page,
}) => {
  await page.goto(
    '/p/recent-screw/operate?fake=fast&record=exception-unavailable,exception-withdrawn,miss-target-reset,minimum-reset,field-recount',
  );
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 현황');
  const main = page.locator('#main');
  for (const name of [
    /자동 합격 예외를 해제/,
    /놓친 불량 비율 목표를 기본값/,
    /최소 불량 장수를 30장/,
    /현장 확인 결과를 다시 세어/,
  ]) {
    await main.getByRole('button', { name }).click();
  }
  await expect(
    main.getByText('이전에 허용한 예외를 해제했습니다.', { exact: false }),
  ).toBeVisible();
  await expect(main.getByText('14장', { exact: false })).toBeVisible();
  await expect(
    main.getByText(
      '서버를 올릴 때 해제한 자동 합격 설정(예외, 허용 기록, 시작 조건)은 2개입니다.',
      {
        exact: false,
      },
    ),
  ).toBeVisible();
  await expect(main.getByText('놓친 불량 비율 목표를 기본값으로 되돌렸습니다')).toBeVisible();
  await expect(
    main.getByText('저장되어 있던 값 10% → 지금 값 5%.', { exact: false }),
  ).toBeVisible();
  await expect(
    main
      .getByText('되돌리기 전 기준에서 자동 합격으로 나간 판정이 3건 있습니다.', {
        exact: false,
      })
      .first(),
  ).toBeVisible();
  await expect(main.getByText('최소 불량 장수를 30장으로 올렸습니다')).toBeVisible();
  await expect(
    main.getByText('저장되어 있던 값 5장 → 지금 값 30장.', { exact: false }),
  ).toBeVisible();
  await expect(main.getByText('현장 확인 결과를 다시 세어 자동 합격을 닫았습니다')).toBeVisible();
  await expect(main.getByText('자동 합격 2개를 닫았습니다', { exact: false })).toBeVisible();
  // 읽었다고 기록하면 세 알림이 빠진다. 다시 센 현장 확인 알림은 따로 남는다.
  await main.getByRole('button', { name: '위 알림을 확인했습니다' }).click();
  await expect(main.getByText('놓친 불량 비율 목표를 기본값으로 되돌렸습니다')).toHaveCount(0);
  await expect(main.getByText('최소 불량 장수를 30장으로 올렸습니다')).toHaveCount(0);
  await expect(main.getByText('이전에 허용한 예외를 해제했습니다.', { exact: false })).toHaveCount(
    0,
  );
  await expect(main.getByText('현장 확인 결과를 다시 세어 자동 합격을 닫았습니다')).toBeVisible();
});

test('운영 현황에 상태 계산 오류로 빠진 검사 수와 복원하지 말라는 안내가 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=omitted-inspections');
  await expect(
    page.getByText(
      '검사 2건의 상태를 계산하지 못해 목록에 번호만 표시합니다. 검사 파일은 읽을 수 있으므로 백업에서 복원하지 마십시오. 서버 로그를 확인하십시오.',
    ),
  ).toBeVisible();
});

test('지정 이력 조회에 실패하면 그 자리에서 다시 조회할 수 있다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=history-error');
  const history = page.locator('section[aria-labelledby^="designations-"]');
  await expect(history).toContainText('지정 이력을 불러오지 못했습니다.');
  await expect(history.getByRole('button', { name: '다시 시도' })).toBeVisible();
});
