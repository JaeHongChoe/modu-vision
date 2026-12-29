import { expect, test } from '@playwright/test';

const drift = (scene = '', role = 'manager') =>
  `/p/recent-screw/operate/drift?fake=fast&role=${role}${scene ? '&field=' + scene : ''}`;
const field = (scene = '') =>
  `/p/recent-screw/operate/model/field?fake=fast&role=manager${scene ? '&field=' + scene : ''}`;

test('변화 감지: 기간마다 상태 한 줄, 추세, 허용 범위와 비교, 근거 사진이 있는 알림', async ({
  page,
}) => {
  await page.goto(drift());
  const main = page.locator('#main');
  await expect(page.getByRole('heading', { name: '변화 감지', level: 1 })).toBeVisible();
  await expect(page.locator('#drift-state')).toHaveText('허용 범위를 벗어난 항목이 2개 있습니다');
  // 검사량과 판정 구성은 한 그림, 판정은 색과 무늬로
  await expect(page.getByRole('img', { name: /^최근 7일 검사 [\d,]+장\./ })).toBeVisible();
  await expect(page.locator('.trend-bars g[data-total]')).toHaveCount(7);
  const review = page.getByRole('row', { name: /^재검률/ });
  await expect(review).toContainText('20% 이하');
  await expect(review).toContainText(/[\d,]+장 중 [\d,]+장/);
  await expect(page.getByRole('row', { name: /^합격 → 불합격 변경률/ })).toContainText(
    /[\d,]+장 중 [\d,]+장/,
  );
  await expect(review).toContainText('벗어남 · 1일');
  await expect(review.locator('[data-out="true"]')).toHaveCount(1);
  await expect(page.getByRole('row', { name: /^합격 → 불합격 변경률/ })).toContainText('정상 범위');
  await expect(main).toContainText(
    /사람이 확인한 [\d,]+장 중 모델의 합격·불합격 판정을 뒤집은 사진은 [\d,]+장입니다/,
  );
  // 날짜 경계에 쓰는 서버의 시간대와 기준 시각을 밝힌다.
  const zone = 'Asia/Seoul'; // 시연 자료의 현장
  await expect(main).toContainText(`현장 시간대 ${zone}의 0시를 기준으로`);
  await expect(main).not.toContainText('이 컴퓨터 시각');
  await expect(main.locator('select')).toHaveCount(0);
  // 알림: 새 날짜부터, 근거 사진과 보관하지 않은 사진 표시
  const alerts = page.locator('.alert-list > li');
  await expect(alerts).toHaveCount(2);
  await expect(alerts.first()).toContainText('밝기 변화 31% · 허용 25% 이하');
  await expect(page.getByRole('img', { name: '근거 사진 1', exact: true }).first()).toBeVisible();
  await expect(main.getByText('원본을 보관하지 않은 사진').first()).toBeVisible();
  const many = alerts.filter({ hasText: '재검률' });
  await expect(many.getByText('1–8 / 11장')).toBeVisible();
  await many.getByRole('button', { name: '다음', exact: true }).click();
  await expect(many.getByText('9–11 / 11장')).toBeVisible();

  await page.getByRole('radio', { name: '30일' }).check({ force: true });
  await expect(page.locator('.trend-bars g[data-total]')).toHaveCount(30);
  await expect(page.locator('#drift-state')).toHaveText('허용 범위를 벗어난 항목이 3개 있습니다');
  await expect(alerts).toHaveCount(3);
});

test.describe('변화 감지 · 하루 시작', () => {
  test.use({ timezoneId: 'America/New_York' });
  test('서울에서 하루를 세는 시작 시각과 아직 끝나지 않은 마지막 날을 표시한다', async ({
    page,
  }) => {
    await page.goto(drift());
    await page.locator('summary', { hasText: '세는 방법' }).click();
    await expect(
      page.getByText(
        /현장 시간대 Asia\/Seoul의 0시를 기준으로 \d{4}-\d\d-\d\d부터 날마다 셉니다. 마지막 날은 현재까지입니다./,
      ),
    ).toBeVisible();
    await page.locator('summary', { hasText: '허용 범위' }).click();
    await page.getByLabel('재검률', { exact: true }).fill('20.01');
    await page.getByRole('button', { name: '허용 범위 저장' }).click();
    await expect(page.getByRole('row', { name: /^재검률/ })).toContainText('20.01% 이하');
    await expect(page.locator('summary', { hasText: '허용 범위' })).toContainText('재검률 20.01%');
  });
});

test('변화 감지: 운영 모델을 바꾸기 전의 날은 비지 않고 이전 모델로 표시한다', async ({ page }) => {
  await page.goto(drift('switched'));
  await expect(page.locator('.page-head .lead')).toContainText(
    /현재 운영 모델이 판정한 사진만 셉니다\(\d+월 \d+일부터\)\./,
  );
  await expect(page.locator('.drift-facts li').filter({ hasText: '이전 모델' })).toContainText(
    '108장',
  );
  await expect(page.locator('.trend-bars [data-series="other"]')).toHaveCount(3);
});

test('변화 감지: 허용 범위를 바꾸면 상태 줄과 판단이 바로 바뀐다', async ({ page }) => {
  await page.goto(drift());
  await page.locator('summary', { hasText: '허용 범위' }).click();
  await page.getByLabel('재검률', { exact: true }).fill('30');
  await page.getByRole('button', { name: '허용 범위 저장' }).click();
  await expect(page.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await expect(page.locator('#drift-state')).toHaveText('허용 범위를 벗어난 항목이 1개 있습니다');
  await expect(page.getByRole('row', { name: /^재검률/ })).toContainText('30% 이하');
});

test('변화 감지의 빈 상태는 무엇이 언제 생기는지 한 번만 말한다', async ({ page }) => {
  await page.goto(drift('empty'));
  await expect(
    page.getByRole('heading', { name: '최근 30일 동안 검사한 기록이 없습니다' }),
  ).toBeVisible();
  await expect(page.locator('#main table')).toHaveCount(0);
  await expect(page.locator('#main')).not.toContainText('알 수 없음');
  await expect(page.locator('summary', { hasText: '허용 범위' })).toBeVisible();

  // 집계만 지정 전이면 모델이 없다고 하지 않고 다시 확인한다.
  await page.goto(drift('none'));
  await expect(page.getByText('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.')).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('운영 모델이 아직 없습니다');

  const undesignated = (role: string) =>
    `/p/sample-detection/operate/drift?fake=fast&record=dense-moderate,saved-evaluation&field=none&role=${role}`;
  await page.goto(undesignated('manager'));
  await expect(page.getByRole('heading', { name: '운영 모델이 아직 없습니다' })).toBeVisible();
  await expect(page.getByRole('link', { name: '결과 확인으로' })).toBeVisible();

  await page.goto(undesignated('viewer'));
  await expect(
    page.getByText('운영 모델은 운영 권한이 있는 프로젝트 소유자 또는 관리자가 지정합니다.'),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: '결과 확인으로' })).toHaveCount(0);

  await page.goto(drift('short'));
  // 맨 위는 운영 현황의 칸과 같은 상태를 말하고, 모르는 항목은 그 줄이 이유와 함께 말한다
  await expect(page.locator('#drift-state')).toHaveText(
    '최근 사진 200장이 평가 사진과 같은 범위에 있습니다.',
  );
  await expect(page.getByRole('row', { name: /^합격 → 불합격 변경률/ })).toContainText(
    '아직 알 수 없음',
  );
  await expect(page.getByRole('row', { name: /^합격 → 불합격 변경률/ })).toContainText(
    '모델이 합격으로 본 사진을 사람이 다시 확인한 기록이 아직 없습니다.',
  );
  await expect(page.getByRole('row', { name: /^재검률/ })).toContainText('정상 범위');

  await page.goto(drift('error'));
  await expect(page.getByRole('alert')).toContainText('서버에 연결하지 못했습니다');
  await expect(page.getByRole('heading', { name: '변화 감지', level: 1 })).toBeVisible();
});

test('현장에서 배운 것: 요약, 재학습 권유, 판정한 사진 보내기와 평가 사진 고정', async ({
  page,
}) => {
  await page.goto(field());
  await expect(page.getByRole('heading', { name: '현장에서 배운 것', level: 1 })).toBeVisible();
  await expect(page.locator('.stat-row')).toContainText('이름표를 확인한 현장 사진');
  await expect(page.getByRole('link', { name: '다시 학습하기' })).toBeVisible();
  await page.locator('summary', { hasText: '판정한 사진 보내기' }).click();
  const pick = page.getByLabel('사람이 판정한 사진');
  await pick.selectOption({ index: 1 });
  await page.getByRole('button', { name: '이름표 후보로 보내기' }).click();
  await expect(
    page.getByRole('status').filter({ hasText: '이름표 후보로 보냈습니다' }),
  ).toContainText('판정한 사람: 민수');
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await expect(page.getByText(/이미 프로젝트에 있거나 학습 자료에 포함된 사진/)).toBeVisible();
  await pick.selectOption({ index: 2 });
  await page.getByRole('button', { name: '평가 목록에 담기' }).click();
  await expect(page.getByRole('button', { name: '이름표 후보로 보내기' })).toBeDisabled();
  await expect(page.getByRole('heading', { name: '평가 목록 1장' })).toBeVisible();
  await page.getByRole('button', { name: '평가 사진으로 고정' }).click();
  await page.getByRole('button', { name: '고정', exact: true }).click();
  await expect(page.getByText('평가 사진 1장을 고정했습니다.')).toBeVisible();
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  await expect(page.getByRole('heading', { name: '변화 감지', level: 1 })).toBeVisible();
});

test('현장에서 배운 것의 빈 상태와 제안된 이름표 검토', async ({ page }) => {
  await page.goto(field('empty'));
  await expect(page.getByText(/아직 이름표 후보로 보낸 현장 사진이 없습니다/)).toBeVisible();
  await expect(page.getByRole('link', { name: '다시 학습하기' })).toHaveCount(0);
  await page.goto(field());
  await page.locator('summary', { hasText: '제안된 이름표 검토' }).click();
  await expect(page.getByRole('group', { name: '현장_001.jpg' })).toBeVisible();
  await expect(page.getByText('제안한 판정: 불합격')).toBeVisible();
  await expect(page.getByText('1 / 4')).toBeVisible();
});

test('고정 사진 비교로 연결하면 비교를 펼쳐서 보여 준다', async ({ page }) => {
  await page.goto(field() + '#compare');
  const comparison = page.locator('#compare[open] > summary');
  await expect(comparison).toBeInViewport({ ratio: 1 });
  await comparison.click();
  await expect(comparison).toHaveCount(0);
});
