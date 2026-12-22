import { expect, test } from '@playwright/test';
import { chooseTask, openMoreTasks } from './home';

// 첫 화면(오늘)·사진과 이름표의 도구 메뉴·관리의 권한. 가짜 어댑터 위에서 돈다.

test('새 검사는 세 카드이고, 다른 유형은 접혀 있으며, 고른 카드 바로 아래에서 이름을 정해 시작한다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  const main = page.locator('#main');
  await page.setViewportSize({ width: 1366, height: 768 });
  const jump = main.getByRole('button', { name: '새 검사 만들기', exact: true });
  await expect(jump).toBeInViewport();
  await jump.click();
  await expect(main.locator('#home-create')).toBeFocused();
  await expect(main.locator('#home-create')).toBeInViewport();
  const cards = main.locator('fieldset.taskcards').first().locator('.taskcard');
  await expect(cards).toHaveCount(3);
  await expect(cards.locator('.t')).toHaveText([
    '양품/불량 분류',
    '불량 위치 검출',
    '불량 영역 분할',
  ]);
  // 실험용 유형은 접힘 안에 있고 실험용 표시가 붙는다. 서버가 못 하는 유형(가짜의 이상 영역)은 아예 없다
  await expect(main.getByRole('radio', { name: /^문자 읽기/ })).toBeHidden();
  // 접힌 제목은 실험용임을 말하고, 이 서버가 제공하는 실험용 유형 이름을 보조 글씨로 보인다
  await expect(main.locator('details.more-tasks > summary')).toHaveText(
    '실험용 검사 유형 문자 읽기 · 사진 복원',
  );
  await openMoreTasks(page);
  await expect(main.getByRole('radio', { name: /^문자 읽기 실험용/ })).toBeVisible();
  await expect(main.getByRole('radio', { name: /^사진 복원 실험용/ })).toBeVisible();
  await expect(main.getByText(/준비 중/)).toHaveCount(0);

  // 이름 칸은 아직 없다. 카드를 고르면 그 카드 바로 아래에 붙는다
  await expect(page.getByLabel('프로젝트 이름')).toHaveCount(0);
  await chooseTask(page, '불량 위치 검출');
  const card = await main.locator('.taskcard', { hasText: '불량 위치 검출' }).boundingBox();
  const name = await page.getByLabel('프로젝트 이름').boundingBox();
  await expect(page.getByLabel('팀 전체 기본 역할')).toHaveValue('viewer');
  expect(card && name).toBeTruthy();
  expect((name?.y ?? 0) - ((card?.y ?? 0) + (card?.height ?? 0))).toBeLessThan(120);
  // 시작 단추는 이름 칸과 같은 높이에 있다
  const start = await main
    .getByRole('button', { name: '프로젝트 만들기', exact: true })
    .boundingBox();
  expect(
    Math.abs((start?.y ?? 0) + (start?.height ?? 0) - ((name?.y ?? 0) + (name?.height ?? 0))),
  ).toBeLessThan(3);

  // 종류 분류는 분류 카드 안의 선택이다
  await chooseTask(page, '종류 분류');
  await expect(main.getByRole('radio', { name: /^여러 종류/ })).toBeChecked();
  await page.getByLabel('프로젝트 이름').fill('부품 종류 시험');
  await page.getByLabel('프로젝트 이름').press('Enter');
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await expect(
    page.getByText(
      '사진 폴더를 선택하십시오. 하위 폴더 이름으로 이름표를 만듭니다. 가져온 뒤 이름표 옆의 이름 변경에서 바꿀 수 있습니다.',
    ),
  ).toBeVisible();
});

test('재검이 남은 검사가 있으면 첫 블록이 재검이고, 확인 시작은 한 장씩 확인으로 바로 들어간다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  // 검사가 없으면 재검 블록도 없다
  await expect(page.getByRole('heading', { name: '이어하기' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '재검 확인' })).toHaveCount(0);

  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  const runUrl = page.url().replace(/\?.*$/, '');

  await page.getByRole('link', { name: '모두비전 오늘' }).click();
  const blocks = page.locator('#main .home-block h2');
  // 재검 확인이 먼저, 이름표 확인은 따로. 프로젝트가 다섯 개 이하이면 위에 나온 프로젝트도 이어하기에 남는다.
  await expect(blocks.first()).toHaveText('재검 확인');
  await expect(blocks).toHaveText(['재검 확인', '이름표 확인', '이어하기', '새 검사']);
  await expect(page.locator('.recent-row', { hasText: '2라인 나사 검사' })).toHaveCount(1);
  const item = page
    .locator('.queue-row', { hasText: '2라인 나사 검사' })
    .filter({ hasText: '재검' });
  await expect(item).toContainText('맡은 사람 없음');
  await expect(page.getByRole('region', { name: '재검 확인' })).toContainText(
    '이 목록에서는 다른 사람이 맡은 사진을 뺍니다.',
  );
  // 이어하기에는 프로젝트마다 다음 할 일이 한 줄씩 있고, 접을 것이 없으니 모두 보기 단추도 없다
  await expect(
    page
      .locator('section[aria-labelledby="home-resume"]')
      .getByRole('button', { name: /모두 보기/ }),
  ).toHaveCount(0);
  await expect(page.locator('.recent-row', { hasText: '포장 부품 종류' })).toContainText(
    '다음: 사진과 이름표 정리',
  );
  await item.getByRole('button', { name: /확인 시작/ }).click();
  await expect(page).toHaveURL(runUrl);
  await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeVisible();
});

test('도구 메뉴는 제목 줄에 있고 키보드로 열고 닫으며, 고른 도구는 서랍으로 열린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  const tools = page.locator('#main').getByRole('button', { name: '도구' });
  await expect(tools).toHaveAttribute('aria-haspopup', 'menu');
  // 제목 줄에 있다: 제목과 같은 높이
  const title = await page.getByRole('heading', { level: 1 }).boundingBox();
  const button = await tools.boundingBox();
  expect(Math.abs((title?.y ?? 0) - (button?.y ?? 0))).toBeLessThan(24);
  await tools.focus();
  await page.keyboard.press('Enter');
  const menu = page.getByRole('menu');
  await expect(menu.getByRole('menuitem')).toHaveText([
    '이름표 가져오기',
    '이름표 내보내기',
    '제외한 사진',
    '스냅샷',
    '촬영 정보 불러오기(CSV)',
    /^불량 사진 합성\s*고급$/,
  ]);
  await expect(menu.getByRole('menuitem').first()).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(menu.getByRole('menuitem').nth(1)).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu).toHaveCount(0);
  await expect(tools).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  const drawer = page.getByRole('dialog', { name: '불량 사진 합성' });
  await expect(drawer).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(drawer).toHaveCount(0);
  await expect(tools).toBeFocused();
});

test('820 폭의 여정 막대는 가지 않은 단계도 짧은 이름을 남긴다', async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1100 });
  await page.goto('/p/recent-parts/data?fake=fast');
  const steps = page.getByRole('navigation', { name: '진행 단계' });
  await expect(steps.locator('.lb-short:visible')).toHaveText(['오늘', '학습', '결과', '운영']);
  await expect(steps.locator('li.cur .lb')).toHaveText('사진과 이름표');
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(820);
});

test('서버 폴더: 관리에서 서버 폴더를 등록·이름 변경·해제하고, 검사 화면은 그래도 내 컴퓨터의 사진을 기본으로 고른다', async ({
  page,
}) => {
  await page.goto('/admin/folders?fake=fast');
  await expect(
    page.getByText(
      '판정별 복사 폴더를 배출기나 제어기에 연결하지 마십시오. 사진이 어느 부품의 것인지는 증명되지 않습니다.',
    ),
  ).toBeVisible();
  await expect(page.getByRole('heading', { level: 1, name: '서버 폴더' })).toBeVisible();
  const table = page.locator('table.folder-table');
  await expect(table).toContainText('2라인 입고');
  await expect(table).toContainText('사용 가능');
  await expect(page.getByText('등록할 수 있는 경로: /srv/modu/line')).toBeVisible();
  // 허용 경로 밖은 서버가 이유와 함께 거절한다
  await page.getByLabel('이름', { exact: true }).fill('3라인 입고');
  await page.getByLabel('입력 폴더 경로').fill('/tmp/elsewhere');
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('허용한 경로 안의 폴더');
  await page.getByLabel('입력 폴더 경로').fill('/srv/modu/line/line3/incoming');
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByText("'3라인 입고'를 등록했습니다.")).toBeVisible();
  await expect(table.locator('tbody tr')).toHaveCount(2);
  await page.getByRole('button', { name: "'3라인 입고' 이름 변경" }).click();
  await page.getByLabel("'3라인 입고'의 새 이름").fill('3라인');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(table).toContainText('3라인');
  await page.getByRole('button', { name: "'3라인' 등록 해제" }).click();
  await expect(page.getByRole('alertdialog')).toContainText('실제 폴더와 파일은 지우지 않습니다');
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(table.locator('tbody tr')).toHaveCount(1);

  // 등록 폴더가 있어도 기본은 내 컴퓨터의 사진이다 (모르는 사이 서버의 다른 사진을 검사하지 않게)
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await expect(page.getByRole('radio', { name: '내 컴퓨터의 사진' })).toBeChecked();
  await expect(page.getByText(/폴더 감시는 제공하지 않습니다/)).toHaveCount(0);
});

test('서버 폴더의 한글 이름과 기본 복사 이름이 겹치면 등록하지 않는다', async ({ page }) => {
  await page.goto('/admin/folders?fake=fast');
  const name = page.locator('#folder-name'),
    add = page.getByRole('button', { name: '등록', exact: true });
  const root = (await page.getByText(/등록할 수 있는 경로:/).innerText()).split(': ')[1];
  await name.fill('2라인 입고'.normalize('NFD'));
  await page.locator('#folder-input').fill(root + '/in');
  await add.click();
  await expect(page.getByRole('alert')).toContainText('같은 이름의 등록 폴더');
  await name.fill('3라인 입고');
  await page.locator('#folder-output').fill(root + '/out');
  await page.getByLabel('판정별 복사 폴더 표시 이름 (선택)').fill('2라인 입고 · 판정별 복사 폴더');
  await add.click();
  await expect(page.getByRole('alert')).toContainText('같은 이름의 판정별 복사 폴더');
  await expect(page.locator('.folder-table tbody tr')).toHaveCount(1);
});

test('폴더 검사: 기본은 내 컴퓨터의 사진이고, 서버 폴더를 고르면 목록이 와도 그대로다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await expect(page.getByRole('radio', { name: '내 컴퓨터의 사진' })).toBeChecked();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.waitForTimeout(500);
  await expect(page.getByRole('radio', { name: '서버 폴더' })).toBeChecked();
});

test('학습 중에 오늘로 돌아오면 이어하기가 학습 진행 화면을 연다', async ({ page }) => {
  await page.goto('/');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const heading = page.getByRole('heading', { level: 1 });
  await expect(heading).toHaveText('모델 학습 중');
  await page.getByRole('link', { name: /오늘로 · 현재 프로젝트/ }).click();
  const row = page.locator('.recent-row', { hasText: '샘플' }).first();
  await expect(row).toContainText('모델 학습 중');
  await expect(row).toContainText('다음: 학습 진행 확인');
  await row.getByRole('button', { name: /학습 진행 확인/ }).click();
  await expect(page).toHaveURL(/\/train$/);
  await expect(heading).toHaveText('모델 학습 중');
});
