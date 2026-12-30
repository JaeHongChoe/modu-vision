import { expect, test, type Page } from '@playwright/test';

// 운영 현황의 변화 감지: 상태 하나(정상 · 주의 · 자동 합격 보류), 바뀐 것과 사진 수, 막대그림, 다음 할 일. 가짜 어댑터.

const card = (page: Page) => page.getByRole('region', { name: '변화 감지' });
const open = (page: Page, scene = '', role = '', daily = 'quiet') =>
  page.goto(
    // 날짜별 판정 변화(field=)도 허용 범위 안인 장면이다. 벗어난 항목이 있는 장면은 따로 시험한다.
    `/p/recent-screw/operate?fake=fast&record=today&field=${daily}${scene ? `&watch=${scene}` : ''}${role ? `&role=${role}` : ''}`,
  );

test('정상: 최근 사진이 평가 사진과 같은 범위이고 할 일이 없다', async ({ page }) => {
  await open(page);
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('정상');
  await expect(c).toContainText('최근 사진 200장이 평가 사진과 같은 범위에 있습니다.');
  await expect(c.getByRole('img', { name: /모델 점수의 구간별 사진 비율/ })).toBeVisible();
  await expect(c).toContainText('라인 검사대 1의 최근 사진을 비교한 결과입니다.');
  await expect(c).toContainText('판정하지 못한 사진 1장');
  await expect(c.getByRole('group', { name: '다음 할 일' })).toContainText('할 일이 없습니다.');
  await expect(c.getByRole('button', { name: /보류 해제/ })).toHaveCount(0);
  await expect(c.getByRole('link', { name: '변화 감지', exact: true })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/drift',
  );
});

test('오늘 사진이 거의 모두 불합격이면 정상 대신 확인이 필요하다고 말한다', async ({ page }) => {
  await open(page, 'rejected');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('확인 필요');
  await expect(c.locator('.drift-watch-state')).toContainText(
    '오늘 검사한 20장 중 18장이 불합격입니다. 촬영 조건과 모델을 확인하십시오.',
  );
  await expect(c).not.toContainText('평가 사진과 같은 범위에 있습니다.');
  await expect(c.getByRole('group', { name: '다음 할 일' })).toContainText('카메라 위치');
});

test('주의: 무엇이 언제부터 몇 장에서 바뀌었는지와 카메라·조명 점검을 알린다', async ({ page }) => {
  await open(page, 'caution');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('주의');
  await expect(c).toContainText(
    '최근 사진 200장 중 32장(16%)의 밝기가 학습 사진의 범위를 벗어났습니다. 대부분 낮아졌습니다.',
  );
  await expect(c).toContainText(/부터 이 상태입니다\./);
  await expect(c.getByRole('img', { name: /밝기의 구간별 사진 비율/ })).toBeVisible();
  const next = c.getByRole('group', { name: '다음 할 일' });
  await expect(next).toContainText('카메라 위치, 렌즈의 오염, 조명과 노출');
  await expect(next.getByRole('link', { name: '촬영 안내' })).toHaveAttribute(
    'href',
    '/help/capture-guide',
  );
  // 주의는 알리기만 한다: 해제할 보류가 없다
  await expect(c.getByRole('button', { name: /보류 해제/ })).toHaveCount(0);
  await c.getByText('자세히').click();
  const table = c.getByRole('table', { name: '항목별 비교' });
  await expect(table.getByRole('row', { name: /밝기/ })).toContainText('주의');
  await expect(table.getByRole('row', { name: /모델 점수/ })).toContainText('범위 안');
  const inputs = c.getByRole('table', { name: '입력별 상태' });
  await expect(inputs.getByRole('row', { name: /라인 검사대 1/ })).toContainText('주의');
  await expect(inputs.getByRole('row', { name: /올린 사진/ })).toContainText('정상');
});

test('자동 합격 보류: 담당자가 확인한 내용을 적어 해제하고, 해제한 뒤 받은 사진으로 다시 판단한다', async ({
  page,
}) => {
  await open(page, 'held');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('자동 합격 보류');
  await expect(c).toContainText(
    '최근 사진 200장의 모델 점수가 평가 때와 달라졌습니다. 불량 쪽으로 옮겨 갔습니다.',
  );
  await expect(c).toContainText(
    /에 자동 합격을 보류했습니다 \(판단한 사진 200장\)\. 합격 후보는 사람이 확인합니다\./,
  );
  await expect(c).toContainText('보류의 원인이 된 입력: 라인 검사대 1.');
  await expect(c.getByRole('group', { name: '다음 할 일' })).toContainText('다시 학습하고');
  await c.getByRole('button', { name: '확인하고 보류 해제…' }).click();
  const form = c.getByRole('form', { name: '변화 감지의 자동 합격 보류 해제' });
  await form.getByRole('button', { name: '취소' }).click();
  const trigger = c.getByRole('button', { name: '확인하고 보류 해제…' });
  await expect(trigger).toBeFocused();
  await trigger.click();
  await expect(form).toContainText('다른 이유의 자동 합격 보류는 그대로 남습니다.');
  const confirm = form.getByRole('button', { name: '보류 해제' });
  await expect(confirm).toBeDisabled();
  await form.getByLabel('확인한 내용').fill('조명을 교체하고 같은 조건으로 다시 촬영함');
  await confirm.click();
  await expect(c.locator('.drift-watch-state')).toContainText('판단 전');
  await expect(c).toContainText('변화를 판단할 사진을 모으고 있습니다.');
  await expect(c.getByRole('status').filter({ hasText: '보류를 해제했습니다' })).toBeFocused();
  await expect(c).toContainText(
    '라인 검사대 1: 사진 37장을 비교했습니다. 변화는 100장부터 판단하고, 200장을 확인할 때까지 비교를 계속합니다.',
  );
  await c.getByText('자세히').click();
  await expect(c).toContainText('admin 계정이 해제: 조명을 교체하고 같은 조건으로 다시 촬영함');
});

test('자동 합격 보류: 담당자가 아니면 해제 단추 대신 누가 해제하는지 알린다', async ({ page }) => {
  await open(page, 'held', 'team');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('자동 합격 보류');
  await expect(c.getByRole('button', { name: /보류 해제/ })).toHaveCount(0);
  await expect(c).toContainText(
    '보류 해제와 보류 시점 변경은 프로젝트 담당자나 관리자만 할 수 있습니다.',
  );
});

test('자동 합격 보류: 측정값이 돌아와도 저절로 풀리지 않고 그렇다고 말한다', async ({ page }) => {
  await open(page, 'recovered');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('자동 합격 보류');
  await expect(c).toContainText('측정값은 평가 사진의 범위로 돌아왔습니다.');
  await expect(c.getByRole('button', { name: '확인하고 보류 해제…' })).toBeVisible();
});

test('비교 기준 없음: 합격 후보를 사람이 확인하고, 담당자가 평가 사진으로 기준을 만든다', async ({
  page,
}) => {
  await open(page, 'no-reference');
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('비교 기준 없음');
  await expect(c).toContainText('비교 기준이 없어 최근 사진이 달라졌는지 판단할 수 없습니다.');
  await c.getByRole('button', { name: '비교 기준 만들기' }).click();
  await expect(c.locator('.drift-watch-state')).toContainText('판단 전');
});

test('보류하기 전의 자동 합격: 언제부터 몇 장인지 보이고, 담당자가 한 번에 재검으로 보낸다', async ({
  page,
}) => {
  await open(page, 'held');
  const earlier = card(page).getByRole('group', { name: '보류하기 전의 자동 합격' });
  await expect(earlier).toContainText(/라인 검사대 1: .*쯤부터 달라진 것으로 보입니다\./);
  await expect(earlier).toContainText('사진 42장은 다시 확인해야 합니다.');
  await expect(earlier).toContainText('부품이 어디에 있는지 먼저 확인하십시오.');
  await earlier.getByText('사진 42장 보기').click();
  await expect(earlier.getByRole('row')).toHaveCount(43);
  await expect(earlier.getByRole('row', { name: /part-042\.png/ })).toContainText('P-1042');
  await card(page).getByRole('button', { name: '확인하고 보류 해제…' }).click();
  const form = card(page).getByRole('form', { name: '변화 감지의 자동 합격 보류 해제' });
  await expect(form).toContainText('자동 합격 42장을 아직 다시 확인하지 않았습니다.');
  await form.getByRole('button', { name: '취소' }).click();
  await earlier.getByRole('button', { name: '모두 재검으로 보내기…' }).click();
  await expect(earlier).toContainText('이미 움직인 부품은 바뀌지 않습니다.');
  await earlier.getByRole('button', { name: '재검으로 보내기', exact: true }).click();
  await expect(earlier.getByRole('status')).toContainText('모두 42장입니다.');
  await expect(earlier).toContainText('다시 확인할 자동 합격이 남아 있지 않습니다.');
  await expect(earlier.getByRole('button')).toHaveCount(0);
  await expect(card(page).locator('.drift-watch-state')).toContainText('자동 합격 보류');
});

test('보류하기 전의 자동 합격: 담당자가 아니면 목록만 본다', async ({ page }) => {
  await open(page, 'held', 'team');
  const earlier = card(page).getByRole('group', { name: '보류하기 전의 자동 합격' });
  await expect(earlier).toContainText('사진 42장은 다시 확인해야 합니다.');
  await expect(earlier.getByRole('button')).toHaveCount(0);
});

test('날짜별로 벗어난 항목은 정상을 앞서고, 보류나 불합격이 몰린 날의 문장은 앞서지 않는다', async ({
  page,
}) => {
  const beyond = '허용 범위를 벗어난 항목이 2개 있습니다 (재검률, 밝기 변화).';
  const state = card(page).locator('.drift-watch-state');
  await open(page, '', '', 'alert');
  await expect(state).toContainText('범위 벗어남' + beyond);
  await expect(card(page)).toContainText('최근 사진 200장이 평가 사진과 같은 범위에 있습니다.');
  await expect(card(page).getByRole('group', { name: '다음 할 일' })).toContainText('근거 사진');
  for (const [scene, words] of [
    ['held', '자동 합격 보류최근 사진 200장의 모델 점수가'],
    ['caution', '주의최근 사진 200장 중 32장'],
    ['no-reference', '비교 기준 없음이 운영 모델에는 비교 기준이 없습니다.'],
    ['rejected', '확인 필요오늘 검사한 20장 중 18장이 불합격입니다.'],
  ] as const) {
    await open(page, scene, '', 'alert');
    await expect(state).toContainText(words);
    await expect(state).not.toContainText(beyond);
    await expect(card(page)).toContainText(beyond);
  }
});

test('운영 현황의 칸과 변화 감지 화면은 같은 상태를 말한다', async ({ page }) => {
  for (const scene of ['', 'held', 'caution', 'no-reference', 'rejected', 'collecting']) {
    await open(page, scene);
    const state = card(page).locator('.drift-watch-state');
    await expect(state.locator('.pill')).toBeVisible();
    const said = [await state.locator('.pill').innerText(), await state.locator('p').innerText()];
    await page.goto(
      `/p/recent-screw/operate/drift?fake=fast&field=quiet${scene ? '&watch=' + scene : ''}`,
    );
    const top = page.locator('.drift-watch-state');
    await expect(top.locator('.pill')).toHaveText(said[0]!);
    await expect(page.locator('#drift-state')).toHaveText(said[1]!);
  }
});

test('앞선 합격을 재검으로 보내면서 사본을 옮기지 못하면 그 자리와 화면 위에 경고가 남는다', async ({
  page,
}) => {
  await page.goto(
    '/p/recent-screw/operate?fake=fast&record=today,pass-copy-leaving&field=quiet&watch=held',
  );
  const c = card(page);
  const warnings = page.locator('[data-withdrawal]').getByRole('alert');
  await expect(warnings).toHaveCount(1);
  await expect(warnings).toBeInViewport({ ratio: 1 });
  await expect(c.locator('[data-withdrawal]')).toHaveCount(0);
  await c.getByRole('button', { name: /재검으로/ }).first().click();
  const again = page.getByRole('alertdialog').getByRole('button', { name: /재검으로/ });
  if (await again.count()) await again.click();
  const here = c.locator('[data-withdrawal]').getByRole('alert');
  await expect(here).toContainText('합격 폴더에서 사본을 옮기지 못했습니다.');
  await expect(here).toBeInViewport({ ratio: 1 });
  await expect(here.locator('button, a, summary')).toHaveCount(0);
  await page.waitForTimeout(500);
  await expect(here).toBeVisible();
});
