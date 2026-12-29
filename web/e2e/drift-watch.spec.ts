import { expect, test, type Page } from '@playwright/test';

// 운영 현황의 변화 감지: 상태 하나(정상 · 주의 · 자동 합격 보류), 바뀐 것과 사진 수, 막대그림, 다음 할 일. 가짜 어댑터.

const card = (page: Page) => page.getByRole('region', { name: '변화 감지' });
const open = (page: Page, scene = '', role = '') =>
  page.goto(
    `/p/recent-screw/operate?fake=fast&record=today${scene ? `&watch=${scene}` : ''}${role ? `&role=${role}` : ''}`,
  );

test('정상: 최근 사진이 평가 사진과 같은 범위이고 할 일이 없다', async ({ page }) => {
  await open(page);
  const c = card(page);
  await expect(c.locator('.drift-watch-state')).toContainText('정상');
  await expect(c).toContainText('최근 사진 200장이 평가 사진과 같은 범위에 있습니다.');
  await expect(c.getByRole('img', { name: /모델 점수의 구간별 사진 비율/ })).toBeVisible();
  await expect(c.getByRole('group', { name: '다음 할 일' })).toContainText('할 일이 없습니다.');
  await expect(c.getByRole('button', { name: /보류 해제/ })).toHaveCount(0);
  await expect(c.getByRole('link', { name: '날짜별 판정 변화' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/drift',
  );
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
  await expect(c).toContainText('판단에 필요한 사진 100장 중 37장을 받았습니다.');
  await expect(c.getByRole('status').filter({ hasText: '보류를 해제했습니다' })).toBeFocused();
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
