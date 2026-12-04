import { expect, test, type Page } from '@playwright/test';

const settings = (role: string, scene = '') =>
  '/p/recent-screw/settings?fake=fast&role=' + role + (scene ? '&review=' + scene : '');

for (const role of ['admin', 'manager', 'team', 'labeller', 'inspector', 'viewer']) {
  test(role + ' 화면 접근', async ({ page }) => {
    await page.goto(settings(role));
    if (role === 'admin' || role === 'manager') {
      await expect(page.getByRole('heading', { name: '프로젝트 설정', level: 1 })).toBeVisible();
      // 접근은 두 선택지이고, 지정한 사람만으로 바꾸기 전에 접근을 잃는 사람을 보여 준다
      await page.getByRole('radio', { name: /^지정한 사람만/ }).check();
      await expect(page.getByRole('status').filter({ hasText: '민수' })).toContainText(
        '1명이 이 프로젝트를 열 수 없게 됩니다',
      );
      await page.getByRole('button', { name: '지정한 사람만 허용' }).click();
      await expect(page.getByRole('radio', { name: /^지정한 사람만/ })).toBeChecked();
      await expect(page.getByText(/접근을 지정한 사람만으로 바꿨습니다/)).toBeVisible();
      await page.getByLabel('민수 역할').selectOption('inspector');
      await expect(page.getByLabel('민수 역할')).toHaveValue('inspector');
      await expect(page.getByText(/민수의 역할을 검사자로 바꿨습니다/)).toBeVisible();
      await expect(page.getByRole('row', { name: /민수/ })).toContainText(
        '검사 결과를 확인하고 판정을 확정합니다.',
      );
      // 관리자 줄은 이름과 역할이 겹쳐 읽히지 않는다
      await expect(page.getByRole('row', { name: /^관리자/ })).toContainText('관리자 (서버)');
    } else {
      await expect(page.getByRole('alert')).toContainText('프로젝트 설정은 담당자가 바꿉니다');
      await expect(page.getByRole('alert')).toContainText(
        role === 'team'
          ? '팀원'
          : { labeller: '라벨러', inspector: '검사자', viewer: '보기 전용' }[role]!,
      );
    }
    for (const path of ['data', 'train', 'result']) {
      await page.goto('/p/recent-screw/' + path + '?fake=fast&role=' + role);
      if (path === 'train' && ['labeller', 'inspector', 'viewer'].includes(role))
        await expect(page.getByRole('alert')).toContainText('학습은 담당자와 팀원이 시작합니다');
      else await expect(page.locator('#main h1')).toBeVisible();
    }
  });
}

test('설정의 입력과 단추는 페이지 폭으로 늘어나지 않고, 저장은 상태 줄로 알린다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(settings('manager'));
  await expect(page.getByRole('heading', { name: '프로젝트 설정', level: 1 })).toBeVisible();
  await expect(page.locator('#main fieldset legend:not(.sr)')).toHaveCount(0);
  const main = await page.locator('#main').boundingBox();
  for (const control of await page.locator('#main select, #main .btn, #main input').all()) {
    if (!(await control.isVisible())) continue;
    const box = (await control.boundingBox())!;
    expect(box.width).toBeLessThan(main!.width * 0.5);
  }
  await page.locator('summary', { hasText: '두 사람 확인' }).click();
  await page.getByLabel('다시 확인할 비율').fill('30');
  await page.getByRole('button', { name: '비율 적용' }).click();
  await expect(page.getByRole('status').filter({ hasText: '30%로 적용했습니다' })).toBeVisible();
  await expect(page.getByText('저장했습니다.')).toHaveCount(0);
});

test('큰 팀은 이름으로 찾고 10명씩 넘겨 본다', async ({ page }) => {
  await page.goto(settings('manager', 'many'));
  await expect(page.locator('.people-table tbody tr')).toHaveCount(10);
  await expect(page.getByText('1–10 / 26명')).toBeVisible();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await expect(page.getByText('11–20 / 26명')).toBeVisible();
  await page.getByLabel('이름으로 찾기').fill('작업자 07');
  await expect(page.locator('.people-table tbody tr')).toHaveCount(1);
  await page.getByLabel('이름으로 찾기').fill('없는 이름');
  await expect(page.getByText('‘없는 이름’에 맞는 사람이 없습니다.')).toBeVisible();
});

test('이름표 확인: 프로젝트와 할 일로 묶고, 맡은 상태를 줄마다 보인다', async ({ page }) => {
  await page.goto('/?fake=fast&role=labeller');
  await expect(page.getByRole('heading', { name: '이름표 확인', level: 2 })).toBeVisible();
  const row = page.locator('.queue-row', { hasText: '2라인 나사 검사' }).first();
  await expect(row).toContainText('이름표 확인');
  await expect(row).toContainText('맡은 사람 없음');
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page).toHaveURL(/\/data/);
  await expect(page.locator('.claim-bar')).toContainText('내가 맡은 확인');
  await page.goto('/?fake=fast&role=labeller');
  await expect(page.getByRole('heading', { name: '이름표 확인', level: 2 })).toBeVisible();
});

async function openSecond(page: Page) {
  await page.goto('/?fake=fast&role=manager&review=second');
  await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
  await expect(page.locator('.queue-row').first()).toContainText('두 사람 확인');
  const row = page.locator('.queue-row').first();
  const project = await row.locator('.nm').innerText();
  await expect(row).toContainText('민수님이 먼저 확인함');
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.locator('.claim-bar')).toContainText('민수님이 먼저 확인한 판정');
  return project;
}

test('두 사람 확인: 다른 의견을 남기면 설정의 판정이 갈린 사진에 보인다', async ({ page }) => {
  const project = await openSecond(page);
  await expect(page.locator('#main img').first()).toBeVisible();
  await page.getByLabel('의견', { exact: true }).fill('이름표를 다시 확인합니다.');
  await page.getByRole('button', { name: '다른 의견' }).click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  // 위 확인 목록에 나온 프로젝트는 이어하기에서 접혀 있으므로 모두 보기로 연다
  await page
    .locator('section[aria-labelledby="home-resume"]')
    .getByRole('button', { name: /모두 보기/ })
    .click();
  await page.getByRole('button', { name: "'" + project + "' 더보기", exact: true }).click();
  await page.getByRole('menuitem', { name: '프로젝트 설정' }).click();
  await page.locator('summary', { hasText: '두 사람 확인' }).click();
  await expect(page.getByRole('row', { name: /이름표를 다시 확인합니다/ })).toContainText('민수');
});

test('보기 전용은 사진·결과·변화 감지를 읽기만 한다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast&role=viewer');
  await expect(page.getByRole('heading', { name: '사진과 이름표', level: 1 })).toBeVisible();
  await expect(page.locator('.view-grid li').first()).toBeVisible();
  await page.goto('/p/recent-screw/result?fake=fast&role=viewer');
  await expect(page.getByRole('heading', { name: '확인하고 쓰기', level: 1 })).toBeVisible();
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  await expect(page.getByRole('heading', { name: '변화 감지', level: 1 })).toBeVisible();
  await page.locator('summary', { hasText: '허용 범위' }).click();
  await expect(page.getByText('허용 범위는 프로젝트 담당자가 바꿉니다.')).toBeVisible();
  await expect(page.getByRole('link', { name: '확인하고 쓰기' })).toBeVisible();
});
