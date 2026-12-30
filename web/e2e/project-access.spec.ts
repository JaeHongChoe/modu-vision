import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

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
        '설정이나 역할을 바꾸려면 프로젝트 담당자나 서버 관리자에게 요청하십시오.',
      );
      // 이 사람이 할 수 없는 일(소유자의 역할 복구)은 설명하지 않는다
      await expect(page.getByRole('alert')).not.toContainText('소유자');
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
  await page.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
  await page.getByRole('button', { name: '설정 적용' }).click();
  await expect(
    page.getByRole('status').filter({ hasText: '두 사람 확인을 켰습니다' }),
  ).toBeVisible();
  await expect(page.getByText('저장했습니다.')).toHaveCount(0);
});

test('검토 속도는 비운영 검사에서 내린 판정도 포함한다고 알린다', async ({ page }) => {
  await page.goto(settings('manager'));
  await page.locator('summary', { hasText: '두 사람 확인' }).click();
  await expect(page.getByText(/비운영 검사에서 내린 판정도 포함합니다/)).toBeVisible();
});

test('두 사람 확인: 첫 확인자의 이름과 의견 표시 안 함은 확인 설정 옆에서 켜고 끄며, 담당자는 사람별 검토 속도를 본다', async ({
  page,
}) => {
  await page.goto(settings('manager'));
  await page.locator('summary', { hasText: '두 사람 확인' }).click();
  const blind = page.getByRole('checkbox', {
    name: '첫 확인자의 이름과 의견을 표시하지 않고 확인',
  });
  // 처음에는 켜져 있다
  await expect(blind).toBeChecked();
  await blind.uncheck();
  await expect(page.getByRole('status').filter({ hasText: '표시하도록 바꿨습니다' })).toBeVisible();
  // 두 사람 확인을 켜도 이 설정은 그대로다
  await page.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
  await page.getByRole('button', { name: '설정 적용' }).click();
  await expect(
    page.getByRole('status').filter({ hasText: '두 사람 확인을 켰습니다' }),
  ).toBeVisible();
  await expect(blind).not.toBeChecked();
  await blind.check();
  await expect(
    page.getByRole('status').filter({ hasText: '표시하지 않도록 바꿨습니다' }),
  ).toBeVisible();

  const pace = page.getByRole('table', { name: '검토 속도' });
  await expect(pace.locator('thead')).toContainText('검토자판정1초 안측정 안 됨');
  await expect(pace.locator('tbody tr').first()).toHaveText(/민수\s*42\s*3\s*1/);
  await page.getByLabel('기간', { exact: true }).selectOption({ label: '최근 30일' });
  await expect(pace.locator('tbody tr')).toHaveCount(2);
  // Reopen the queue through the operator view after enabling blind review.
  await page.goto(
    '/p/recent-screw/operate/inspect?fake=fast&role=manager&review=second-inspection',
  );
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  await confirmKey(page, 'f');
  await expect(page.locator('.review-last')).toContainText('기록했습니다');
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
  const row = page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
  await expect(row).toBeVisible();
  await expect(row).not.toContainText('불합격');
});

test('사람과 역할: 기본 역할 선택지는 무엇이 적용되는지 말한다', async ({ page }) => {
  await page.goto(settings('admin'));
  const role = page.getByLabel('민수 역할');
  // 같은 이름의 선택지가 둘로 보이지 않게, 개별 역할이 없을 때의 선택지는 '기본 역할 (…)'이다
  await expect(role.locator('option').first()).toHaveText(/^기본 역할 \(.+\)$/);
  await role.selectOption('inspector');
  await expect(page.getByText(/민수의 역할을 검사자로 바꿨습니다/)).toBeVisible();
  await role.selectOption('');
  await expect(page.getByText(/민수에게 팀 전체 기본 역할\(.+\)을 적용합니다/)).toBeVisible();
});

test('좁은 화면에서 팀 기본 역할을 바꿀 수 있다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(settings('admin'));
  const role = page.getByLabel('팀 전체 기본 역할');
  await role.selectOption('viewer');
  await page.getByRole('button', { name: '기본 역할 저장' }).click();
  await expect(page.getByText('기본 역할을 저장했습니다.')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('열 명 이하의 프로젝트에서도 표시 이름으로 역할을 찾아 목록을 복원한다', async ({ page }) => {
  await page.goto(settings('manager'));
  const table = page.locator('.people-table tbody tr');
  await expect(table.first()).toBeVisible();
  const total = await table.count();
  expect(total).toBeGreaterThan(1);
  expect(total).toBeLessThanOrEqual(10);
  const search = page.getByRole('searchbox', { name: '이름으로 찾기' });
  const name = await table
    .first()
    .locator('th')
    .evaluate((node) => node.firstChild!.textContent!);
  await search.fill(name);
  await expect(table).toHaveCount(1);
  await expect(table).toContainText(name);
  await search.fill('없는 사용자');
  await expect(page.getByText('‘없는 사용자’에 맞는 사람이 없습니다.')).toBeVisible();
  await search.clear();
  await expect(table).toHaveCount(total);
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
  await expect(page.locator('.claim-bar')).toContainText('독립 표시를 제출하면');
  return project;
}

test('두 사람 확인: 반려하면 설정의 이견이 있는 사진에 보인다', async ({ page }) => {
  const project = await openSecond(page);
  await expect(page.locator('#main img').first()).toBeVisible();
  // 독립 표시(이름표)를 먼저 낸다
  await page.locator('.lq-classes input').first().check();
  await page.getByRole('button', { name: /^내 (이름표|표시) 제출$/ }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
  await page.getByRole('button', { name: '반려…' }).click();
  await page.getByRole('checkbox', { name: '정의서 기준과 다름' }).check();
  await page.getByLabel(/^의견/).fill('이름표를 다시 확인합니다.');
  await page.getByRole('button', { name: '반려 확정' }).click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  // 프로젝트가 다섯 개 이하라서 위 확인 목록에 나온 프로젝트도 이어하기에 그대로 있다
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
  await expect(page.locator('.result-title').getByRole('heading', { level: 1 })).toBeVisible();
  // 검사 기록과 변화 감지는 운영에서 본다
  await page.getByRole('link', { name: '운영으로' }).click();
  await expect(page.getByRole('heading', { name: '운영 현황', level: 1 })).toBeVisible();
  // 운영 현황의 변화 감지 카드에서 날짜별 판정 변화 화면으로 간다
  await page.getByRole('link', { name: '변화 감지', exact: true }).click();
  await expect(page.getByRole('heading', { name: '변화 감지', level: 1 })).toBeVisible();
  await page.locator('summary', { hasText: '허용 범위' }).click();
  await expect(page.getByText('허용 범위는 프로젝트 담당자가 바꿉니다.')).toBeVisible();
  await expect(page.getByRole('link', { name: '운영 현황' })).toBeVisible();
});

test('재검 맡기: 맡은 사진을 확정하면 같은 검사의 다음 재검으로 이어 간다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const row = page.locator('.queue-row', { hasText: '재검' }).first();
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  const heading = page.locator('.review h2 .mono');
  await expect(heading).toBeVisible();
  const first = await heading.innerText();
  await expect(page.getByRole('group', { name: '사진 넘기기' })).toContainText('재검·불합격');
  const claim = page.locator('.review .claim-bar');
  await expect(claim).toContainText('내가 맡은 확인');
  await expect(claim.getByRole('button', { name: '맡기 해제' })).toBeEnabled();
  await page.keyboard.press(']');
  await expect(heading).not.toHaveText(first);
  await expect(claim).toHaveCount(0);
  await page.keyboard.press('[');
  await expect(heading).toHaveText(first);
  await expect(claim).toBeVisible();
  await expect(page.locator('.review-remaining')).toHaveText(/^남은 사진 \d+장$/);
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
  await confirmKey(page, 'f');
  await expect(page.getByText(/불합격으로 확정해 서버에 기록했습니다/).first()).toBeVisible();
  // 맡은 한 장에서 멈추지 않고 같은 검사의 다음 재검을 보인다
  await expect(heading).not.toHaveText(first);
  await expect(claim).toHaveCount(0);
});
