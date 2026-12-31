import { expect, test, type Page } from '@playwright/test';
import { designate } from './designate';
import { look } from './look';

// 만들기와 고급 학습(설정해서 학습 · 모델 목록과 비교 · 후보 시험). 가짜 어댑터 위에서 돈다.

const advanced = (page: Page) => page.locator('#main');

async function open(page: Page, flags = 'fast', view = 'settings') {
  await page.goto(`/p/recent-screw/train/advanced/${view}?fake=${flags}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  await expect(page.getByRole('navigation', { name: '고급 학습 구역' })).toBeVisible();
}

test('학습 화면은 한 번에 시작하는 길이 짧고, 고급은 첫 모델 뒤에 입구 하나로 간다', async ({
  page,
}) => {
  // 첫 모델 전에는 고급 학습·화질 개선을 그리지 않는다
  await page.goto('/p/recent-parts/train?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: '학습 시작' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '결과가 만족스럽지 않으면' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /고급|화질 개선/ })).toHaveCount(0);
  await page.getByText('학습 방식', { exact: false }).first().click();
  await expect(page.locator('details.adv')).toContainText('첫 모델을 만든 뒤에는 ‘고급’');
  await expect(page.locator('details.adv')).not.toContainText('아래에서');
  // 단계 이름과 단추 이름이 같다: 학습
  await expect(
    page.getByRole('navigation', { name: /단계/ }).getByRole('button', { name: '학습' }),
  ).toHaveAttribute('aria-current', 'step');

  await page.goto('/p/recent-screw/train?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습된 모델이 있습니다');
  await expect(page.getByRole('button', { name: '결과 보기' })).toBeVisible();
  await expect(page.getByRole('button', { name: '다시 학습' })).toBeEnabled();
  // 단추 위에는 사진, 부족한 것, 예상 시간의 세 줄만 있고 단추는 그 바로 아래에 있다
  await expect(page.locator('.recap dt')).toHaveText(['사진', '부족한 것', '예상 시간']);
  // 이름이 하나: 접는 박스는 '학습 방식', '고급'은 고급 학습 하나
  await expect(page.getByText('고급 설정')).toHaveCount(0);
  await expect(page.locator('details.adv summary')).toContainText('학습 방식');
  await expect(page.getByRole('heading', { name: '결과가 만족스럽지 않으면' })).toHaveCount(1);
  await expect(page.getByRole('button', { name: '화질 개선 열기' })).toHaveCount(0);
  // 모델 카드·목록·후보 시험은 이 화면에 없다
  await expect(page.locator('.model-card, table, .candidate')).toHaveCount(0);
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  expect(height).toBeLessThan(1300);
  await page.locator('details.adv summary').first().click();
  await expect(page.locator('details.adv')).toContainText('아래에서 ‘고급’을 누르십시오');
  await page.getByRole('button', { name: '고급', exact: true }).click();
  await expect(page).toHaveURL(/\/train\/advanced\/settings(\?|$)/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  // 뒤로 가기는 만들기로 돌아온다
  await page.goBack();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습된 모델이 있습니다');
});

test('다시 학습을 누르기 전에 현재 강도와 후보 수, 이전 고급 학습 조건의 적용 여부를 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train?fake=fast');
  const again = page.getByRole('button', { name: '다시 학습', exact: true });
  const note = page.locator('#retrain-plan');
  await expect(page.locator('.train-acts button').nth(1)).toHaveText('학습 모델 비교');
  await expect(page.locator('.train-acts button.primary')).toHaveText('운영 모델 결과 보기');
  await expect(again).toHaveAccessibleDescription(
    /보통.*후보를 최대 2개.*고급 학습 조건을 자동으로 불러오지 않습니다/,
  );
  const fold = page.locator('details.adv summary');
  for (const [speed, plan] of [
    ['꼼꼼하게', /꼼꼼하게.*후보를 최대 4개/],
    ['빠르게', /빠르게.*기본 모델 1개/],
    ['보통', /보통.*후보를 최대 2개/],
  ] as const) {
    await fold.click();
    await page
      .getByRole('radiogroup', { name: '학습 강도' })
      .getByRole('radio', { name: speed })
      .check();
    await expect(note).toBeVisible();
    await expect(note).toHaveText(plan);
    await fold.click();
    await expect(again).toHaveAccessibleDescription(plan);
  }
});

test('운영 모델을 둔 채 다시 학습하면 최근 모델과 운영 모델을 함께 고를 수 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train?fake=fast');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  const models = page.getByRole('button', { name: '학습 모델 비교' });
  await expect(models).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/운영 모델은 지정할 때까지 바뀌지 않습니다/)).toBeVisible();
  await expect(page.locator('.train-acts button.primary')).toHaveText('새 모델 결과 보기');
  await expect(models).not.toHaveClass(/primary/);
  await page.getByRole('button', { name: '새 모델 결과 보기' }).click();
  await expect(page.locator('.result-title')).toContainText('학습 강도 보통');
  await page.goBack();
  await models.click();
  const picks = page
    .getByRole('table', { name: '완료한 모델' })
    .getByRole('checkbox', { checked: true });
  await expect(picks).toHaveCount(2);
  // 학습 강도는 모델마다 '평가·설정 보기' 안에 있다: 다시 학습한 후보 둘은 보통, 운영 모델은 빠르게
  const speeds: [RegExp, number, string][] = [
    [/^빠른 분류/, 2, '학습 강도 보통'],
    [/^분류 정밀형/, 1, '학습 강도 빠르게'],
  ];
  for (const [name, count, speed] of speeds) {
    const rows = page
      .locator('.model-table tbody tr')
      .filter({ has: page.getByRole('checkbox', { name }) });
    await expect(rows).toHaveCount(count);
    for (let index = 0; index < count; index++) {
      const row = rows.nth(index);
      await row.getByRole('button', { name: '평가·설정 보기' }).click();
      await expect(
        page.locator('.model-table .model-facts').getByText(speed, { exact: true }),
      ).toHaveCount(1);
      await row.getByRole('button', { name: '평가·설정 접기' }).click();
    }
  }
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await expect(compare).toBeEnabled();
  await picks.first().uncheck();
  await expect(picks).toHaveCount(1);
  await expect(compare).toBeDisabled();
});

test('구역은 주소가 있고 키보드로 옮긴다', async ({ page }) => {
  await open(page);
  const nav = page.getByRole('navigation', { name: '고급 학습 구역' });
  await expect(nav.getByRole('link')).toHaveText([
    '설정해서 학습',
    '모델 목록과 비교',
    '후보 시험',
    '화질 개선',
  ]);
  await expect(nav.getByRole('link', { name: '설정해서 학습' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await nav.getByRole('link', { name: '모델 목록과 비교' }).focus();
  await page.keyboard.press('Enter');
  // 모델 목록은 운영 → 모델에 있다
  await expect(page).toHaveURL(/\/operate\/model$/);
  await expect(page.getByRole('heading', { level: 2, name: '모델 목록' })).toBeVisible();
  await page.goBack();
  await nav.getByRole('link', { name: '후보 시험' }).focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/train\/advanced\/search$/);
  await expect(page.getByRole('heading', { level: 2, name: '후보 시험' })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/train\/advanced\/settings(\?|$)/);
});

test('메모리를 추정할 수 없는 패치 모델은 점검 한계와 학습 도중 중단 가능성을 밝힌다', async ({
  page,
}) => {
  await open(page);
  const panel = advanced(page);
  await panel.getByText(/실험용 모델 \d+개 보기/).click();
  await panel.getByText('원본 패치 경량형', { exact: true }).click();
  await expect(panel).toContainText('학습을 시작하지 않고 설정을 확인합니다.');
  await panel.getByRole('button', { name: '시작 전 점검' }).click();
  await expect(panel).toContainText(
    '이 모델은 GPU 메모리 예상 사용량을 계산하지 않습니다. 학습 중에 메모리가 부족하면 중단될 수 있습니다.',
  );
  await expect(panel).not.toContainText('서버가 다시 확인합니다.');
  await expect(page).toHaveURL('/p/recent-screw/train/advanced/settings?fake=fast');
});

test('설정해서 학습: 읽을 수 있는 이름, 한 번만 말하는 이용 허락, 기본값이 보이는 칸', async ({
  page,
}) => {
  await open(page);
  await expect(advanced(page).getByText(/학습 시작 버튼이 씁니다/)).toBeVisible();
  const cards = advanced(page).locator('.model-card');
  // 서버 카탈로그: 기본 모델 둘과 실험용 패치 모델 넷
  await expect(cards).toHaveCount(6);
  await expect(cards.nth(2)).toContainText('원본 패치 경량형');
  await expect(cards.nth(2)).toContainText('실험용');
  await expect(cards.nth(2)).toContainText(
    '실험용. 양품과 불량 이름표로 학습합니다. 사진에 불량 위치를 표시할 필요는 없습니다. 원본 해상도에서 불량 위치 후보를 표시합니다. 실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다.',
  );
  await expect(cards.nth(2)).not.toContainText('불량 위치를 칠한');
  await expect(cards.nth(2)).not.toContainText('Apache-2.0');
  await expect(cards.first()).not.toContainText('실험용');
  await expect(cards.first()).toContainText('분류 경량형');
  await expect(cards.first()).not.toContainText('efficientnet_b0');
  await expect(cards.first()).toContainText('기본');
  await expect(cards.first()).toContainText('사진 전체의 종류 분류');
  await expect(cards.first()).toContainText('1.9 ms/장');
  // 이용 허락 이름과 출처는 화면에 펼치지 않고 지원 문의용 말풍선에만 둔다
  await expect(cards.first()).toHaveAttribute('title', /코드 이용 허락: Apache-2.0/);
  // 이용 허락 경고는 구역에 한 번, 모델마다는 상태 표시만
  await advanced(page)
    .getByText(/실험용 모델 \d+개 보기/)
    .click();
  await expect(advanced(page).getByText(/이용 허락이 확정되지 않았습니다/)).toHaveCount(1);
  await expect(advanced(page).getByText('가중치 허락 확인 필요')).toHaveCount(2);
  await expect(advanced(page).getByText('사전 학습 파일 사용 시', { exact: true })).toHaveCount(2);
  await expect(advanced(page).getByText(/^가중치 허락 확인됨/)).toHaveCount(0);
  await expect(cards.first()).not.toContainText('고객에게');
  await expect(advanced(page)).not.toContainText('example.invalid');
  // 기본값이 칸에 보인다 (설정은 접혀 있다가 펼치면 보인다)
  await expect(advanced(page).getByLabel('최대 회차')).toBeHidden();
  await advanced(page).getByText('학습 설정 바꾸기').click();
  await expect(advanced(page).getByLabel('최대 회차')).toHaveAttribute('placeholder', '30');
  await expect(advanced(page).getByLabel('학습률')).toHaveAttribute('placeholder', '0.001');
  await expect(advanced(page).getByText('기본값: 30 · 허용 범위 1 ~ 200')).toBeVisible();
  // 서버가 정한 기본값만 보인다: 분할 비율은 서버의 [0.7, 0.15, 0.15]이고, 값을 지어내지 않는다
  await expect(advanced(page).getByText('기본값: 70% / 15% / 15%')).toBeVisible();
  await expect(advanced(page).getByText(/첫 학습에서 정한 사진 분할을 유지합니다/)).toBeVisible();
  await expect(page.locator('#adv-split-0')).toHaveCount(0);
  await expect(advanced(page).getByText('기본값: 8 · 허용 범위 2 ~ 32')).toBeVisible();
  await expect(advanced(page).getByText('서버가 정함')).toHaveCount(0);
  const aug = advanced(page).getByLabel('사진 변형(증강)');
  await expect(aug).toContainText('기본값 표준');
  await expect(aug).toContainText('없음 — 크기 맞춤·정규화');
  await expect(aug).toContainText('강하게 — 방향 보존');
  await expect(advanced(page)).not.toContainText(/\b(none|standard|strong)\b/);
  await expect(advanced(page).getByText('허용 범위 1 ~ 200')).toBeVisible();
  await expect(advanced(page).getByText(/학습 횟수의 상한입니다/)).toBeVisible();
  // 모델을 바꾸면 그 모델의 범위로 그린다
  await cards.nth(1).click();
  await expect(advanced(page).getByLabel('입력 크기', { exact: true })).toBeVisible();
});

test('처음부터 학습하는 검출은 최대 회차까지 기다리고, 사전 학습 가중치를 켜면 10회차를 기다린다고 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast');
  await advanced(page).getByText('학습 설정 바꾸기').click();
  const patience = advanced(page).getByLabel('개선 없이 기다릴 회차');
  const epochs = advanced(page).getByLabel('최대 회차');
  await expect(epochs).toHaveAttribute('placeholder', '30');
  await expect(patience).toHaveAttribute('placeholder', '30');
  await epochs.fill('80');
  await expect(patience).toHaveAttribute('placeholder', '80');
  await look(page, 'detector-patience', patience);
  await advanced(page).getByLabel('사전 학습 가중치 사용').check();
  await expect(patience).toHaveAttribute('placeholder', '10');
});

test('범위를 벗어난 값은 보내지 않고, 서버가 GPU 메모리를 이유로 거절하면 시작하지 않았다고 알린다', async ({
  page,
}) => {
  await open(page);
  const start = advanced(page).getByRole('button', { name: '이 설정으로 학습' });
  await expect(
    advanced(page).getByText('고친 설정이 없습니다. 기본 버튼과 같은 설정으로 학습합니다.'),
  ).toBeVisible();
  await advanced(page).getByText('학습 설정 바꾸기').click();
  await advanced(page).getByLabel('최대 회차').fill('500');
  await start.click();
  await expect(advanced(page).getByText('1 ~ 200 사이로 입력하십시오.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  await advanced(page).getByLabel('최대 회차').fill('5');
  await advanced(page).getByLabel('한 번에 보는 사진 수').fill('32');
  await advanced(page).getByLabel('입력 크기', { exact: true }).selectOption('320');
  await expect(advanced(page).getByText('고친 설정 3개로 학습합니다.')).toBeVisible();
  // 시작을 누르면 서버의 시작 전 점검(dry run)이 먼저 돈다. 모자라면 학습을 접수하지 않는다.
  let started = 0;
  page.on('request', (r) => {
    if (r.url().includes('/training') && r.method() === 'POST') started++;
  });
  await start.click();
  const refusal = advanced(page).getByRole('alert').filter({ hasText: '시작 전 점검 결과' });
  await expect(refusal).toContainText('GPU 메모리가 모자랍니다');
  await expect(refusal).toContainText('예상 사용량은 11.0 GiB');
  await expect(refusal).toContainText('가용 메모리 8.0 GiB의 80%인 한도 6.4 GiB');
  await expect(refusal).toContainText('다시 점검하십시오');
  expect(started).toBe(0);
  // 학습은 시작되지 않았고 설정은 그대로다 (구역을 옮겨도 입력이 남는다)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  await expect(advanced(page).getByLabel('최대 회차')).toHaveValue('5');
  await page.getByRole('link', { name: '후보 시험' }).click();
  await page.getByRole('link', { name: '설정해서 학습' }).click();
  await expect(advanced(page).getByLabel('최대 회차')).toHaveValue('5');
  // 줄이면 시작하고, 만들기 화면의 진행으로 돌아간다
  await advanced(page).getByLabel('한 번에 보는 사진 수').fill('8');
  // 설정을 바꾸면 이전 점검 결과는 지워진다. 점검만 눌러도 학습은 시작하지 않는다.
  await expect(refusal).toHaveCount(0);
  await advanced(page).getByRole('button', { name: '시작 전 점검' }).click();
  await expect(advanced(page).getByText(/GPU 메모리에 들어갑니다/)).toBeVisible();
  await expect(advanced(page)).toContainText(
    '예상 사용량은 3.0 GiB, 가용 메모리는 8.0 GiB, 한도는 6.4 GiB',
  );
  await expect(advanced(page)).toContainText('실제 사용량은 다를 수 있습니다.');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  await start.click();
  await expect(page).toHaveURL(/\/train$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await expect(page).toHaveURL(/\/result\/model\//, { timeout: 20_000 });
  await expect(page.locator('.result-title')).toContainText('운영 모델이 아닙니다');
});

test('이어 학습: 가중치가 있는 모델에서 시작하고, 계약이 다르면 서버의 이유를 보인다', async ({
  page,
}) => {
  await open(page);
  await advanced(page).getByText('이전 모델에서 이어 학습').click();
  const warm = advanced(page).getByLabel('이어 학습할 모델');
  await expect(warm.locator('option')).toHaveCount(3);
  // 다른 종류의 모델(b3)에서 이어 학습 → 서버가 거절
  const options = await warm.locator('option').allTextContents();
  const b3 = options.find((t) => t.startsWith('분류 정밀형')) as string;
  await warm.selectOption({ label: b3 });
  await expect(advanced(page).getByText('이전 모델의 가중치에서 이어 학습합니다.')).toBeVisible();
  await expect(advanced(page).getByText(/분류 정밀형의 가중치에서 시작합니다/)).toBeVisible();
  await advanced(page).getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(
    advanced(page).getByRole('alert').filter({ hasText: '학습을 시작하지 않았습니다' }),
  ).toContainText('이전 모델의 클래스 순서, 레시피 또는 입력 계약이 다릅니다.');
  // 같은 종류에서 이어 학습 → 시작
  const b0 = options.find((t) => t.startsWith('분류 경량형')) as string;
  await warm.selectOption({ label: b0 });
  await advanced(page).getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
});

test('모델 목록과 비교: 개수는 음수가 아니고 전체 사진 수 안에서 보이며, 차이는 참고로만 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 모델');
  const rows = advanced(page).locator('table.model-table tbody tr');
  await expect(rows.first()).toContainText('묶음 A');
  await expect(rows.first()).toContainText('분류 정밀형');
  // 레시피 식별자는 화면 글자에 없고 짧은 모델 번호로 구별한다
  await expect(rows.first()).not.toContainText('efficientnet_b3');
  await expect(rows.first()).toContainText(/번호 [0-9a-f]{6}/);
  // 기록된 설정은 한국어 값으로
  await advanced(page).getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(advanced(page).getByText('기록된 학습 설정')).toBeVisible();
  await expect(
    advanced(page).getByText('사진 분할: 학습 33장 · 검증 40장 · 시험 40장'),
  ).toBeVisible();
  // 운영 모델 지정: 확인 창에서 검증 결과를 보고 사유와 함께 지정한다
  await designate(page, advanced(page).getByRole('button', { name: '운영 모델로 지정…' }).first());
  await expect(page.getByText('운영 모델을 지정했습니다.', { exact: false })).toBeVisible();
  await expect(advanced(page).locator('.pill', { hasText: '운영 중' })).toHaveCount(1);
  // 지정 이력: 업그레이드 때 이전한 기록 위에 방금 지정이 쌓인다
  const history = advanced(page).getByRole('table', { name: /운영 모델 지정 이력/ });
  await expect(history.locator('tbody tr')).toHaveCount(2);
  await expect(history.locator('tbody tr').first()).toContainText('시험에서 지정');
  await expect(history.locator('tbody tr').last()).toContainText('업그레이드 때 이전');
  // 비교
  const compare = advanced(page).getByRole('button', { name: '선택한 모델 비교' });
  await expect(compare).toBeDisabled();
  await advanced(page)
    .getByRole('checkbox', { name: /비교에 넣기/ })
    .nth(0)
    .check();
  await advanced(page)
    .getByRole('checkbox', { name: /비교에 넣기/ })
    .nth(1)
    .check();
  await compare.click();
  const table = advanced(page).getByRole('table', { name: '모델별 비교' });
  await expect(table).toBeVisible();
  const headers = await table.locator('thead th').allInnerTexts();
  expect(headers.slice(0, 4).map((h) => h.replace(/\s+/g, ' '))).toEqual([
    '모델',
    '놓친 불량 (불량을 합격 후보로)',
    '과검출 (양품을 불합격)',
    '사람이 확인할 사진',
  ]);
  // 음수 개수는 없다: 각 칸은 '0장' 이상이고, 어떤 칸에도 '-숫자'가 없다
  // 모델 이름의 만든 날짜(2026-12-08)는 빼고 본다
  const text = (await table.locator('tbody').innerText()).replace(/\d{4}-\d{2}-\d{2}/g, '');
  expect(text).not.toMatch(/-\s?\d/);
  const counts = await table.locator('tbody td.num').evaluateAll((cells) =>
    cells
      .map((c) => (c.firstChild?.textContent ?? '').trim())
      .filter((t) => /장$/.test(t))
      .map((t) => Number(t.replace('장', ''))),
  );
  expect(counts.length).toBeGreaterThanOrEqual(6);
  for (const n of counts) expect(n).toBeGreaterThanOrEqual(0);
  await advanced(page).getByText('비교 기준과 세는 방법').click();
  await expect(advanced(page).getByText(/같은 40장 가운데 해당하는 사진 수/)).toBeVisible();
  // 운영 모델과의 차이는 작은 참고 글자이고, 운영 모델 줄에는 없다
  await expect(table.locator('.diff').first()).toContainText(/운영 모델(보다|과)/);
  for (const width of [1366, 1920]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
    expect(
      await table.evaluate((el) => el.parentElement!.scrollWidth <= el.parentElement!.clientWidth),
    ).toBe(true);
    await expect(table.locator('.diff').first()).toHaveCSS('white-space', 'normal');
  }
  await expect(
    table
      .locator('tbody tr', { has: page.locator('.pill', { hasText: '운영 중' }) })
      .locator('.diff'),
  ).toHaveCount(0);
  await expect(
    advanced(page).getByText(/시험 사진 기준 \(모델을 고르는 데 쓰지 않은 숫자\)/),
  ).toBeVisible();
  await expect(
    advanced(page).getByText(/독립적인 최종 성능 근거로 다시 쓸 수 없습니다/),
  ).toBeVisible();
  await expect(table.getByText('놓친 불량 공동 최소')).toHaveCount(2);
  // 결과·검사·패키지는 지정한 모델을 쓴다고 알린다
  await page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '결과 확인', exact: true })
    .click();
  await expect(page.locator('.result-title')).toContainText('운영 중');
  // 나중에 학습한 모델의 지정을 권하는 카드에는 폴더 검사가 없다: 그 검사는 운영 모델로 돈다
  await expect(page.getByTestId('designation-candidate')).toBeVisible();
  // 칸의 첫 줄이므로 위에 구분선이 없다
  await expect(page.getByTestId('designation-candidate')).toHaveCSS('border-top-width', '0px');
  await expect(page.locator('.usebar').getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(
    0,
  );
  await page.getByRole('button', { name: '운영', exact: true }).click();
  await page.getByRole('link', { name: '검사', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect$/);
  await expect(page.locator('.inspection .model-note')).toContainText('운영 중');
});

test('후보 시험: 예산을 먼저 보이고, 후보별 진행을 보이며, 중지하고, 다른 화면에 갔다 와도 이어서 본다', async ({
  page,
}) => {
  await open(page, '', 'search');
  const search = advanced(page).getByRole('region', { name: '후보 시험' });
  await expect(search.getByText('시작하기 전에: 학습 횟수')).toBeVisible();
  await expect(
    search.getByText('후보 2개를 차례로 학습합니다. 학습 시간이 후보 수만큼 듭니다.'),
  ).toBeVisible();
  await search.getByLabel('학습 횟수(예산)').selectOption('3');
  await expect(search.getByText('후보 3개를 차례로 학습합니다.')).toBeVisible();
  await search.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(search.getByRole('heading', { name: '후보 시험 진행 중' })).toBeVisible();
  await expect(search.getByText('후보 3개 중 1개 학습 시작')).toBeVisible();
  await expect(search.locator('.candidate').first()).toContainText('학습 중');
  await expect(search.locator('.candidate').first()).toContainText('분류');
  // 다른 화면에 갔다 오면 만들기가 진행 중임을 알리고, 거기서 진행을 이어서 본다
  await page.getByRole('button', { name: '결과 확인' }).click();
  await page.getByRole('button', { name: '학습', exact: true }).click();
  await expect(page.getByRole('button', { name: '다시 학습' })).toBeDisabled();
  await page.getByRole('button', { name: '진행 보기' }).click();
  await expect(page).toHaveURL(/\/train\/advanced\/search$/);
  await expect(search.getByText('이전에 시작한 후보 시험입니다.')).toBeVisible();
  // 중지: 확인 뒤 중지하는 중 → 중지됨, 대기 후보는 취소
  await search.getByRole('button', { name: '후보 시험 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(search.getByRole('heading', { name: '후보 시험을 중지했습니다' })).toBeVisible({
    timeout: 10_000,
  });
  await expect(search.locator('.candidate').nth(2)).toContainText('취소됨');
});

test('후보 시험이 끝나면 검증으로 고른 후보를 보이고, 검증 숫자임을 말한다', async ({ page }) => {
  await open(page, 'fast', 'search');
  const search = advanced(page).getByRole('region', { name: '후보 시험' });
  await search.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(search.getByRole('heading', { name: '후보 시험을 마쳤습니다' })).toBeVisible({
    timeout: 15_000,
  });
  await expect(search.getByText('검증에서 고른 후보')).toBeVisible();
  await expect(search.getByText(/후보 \d+개 중 \d+개 학습 완료/)).toBeVisible();
  await expect(
    search.getByText(
      /불량을 양품으로 오분류한 사진을 모두 셉니다. 확신도가 낮아 재검으로 보낸 사진도 포함합니다/,
    ),
  ).toBeVisible();
  await expect(
    search
      .getByText(
        /검증: 불량을 양품으로 오분류 \d+장 · 과검출 \d+장 · (?:재검|사람이 확인할 사진) \d+장/,
      )
      .first(),
  ).toBeVisible();
  await expect(search.getByText(/이 숫자는 검증 사진으로 구한 것이며/)).toBeVisible();
  // 후보 직접 지정: 2~4개
  await search.getByRole('radio', { name: '직접 지정' }).check({ force: true });
  await expect(search.getByRole('button', { name: '후보 빼기' }).first()).toBeDisabled();
});

for (const view of ['settings', 'models', 'search']) {
  test(`태블릿 폭에서 ${view} 구역이 가로로 넘치지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width: 820, height: 1100 });
    if (view === 'models') {
      await page.goto('/p/recent-screw/operate/model?fake=fast');
      await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 모델');
    } else await open(page, 'fast', view);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}
