import { expect, test, type Page } from '@playwright/test';

/**
 * 이름표 품질 (가짜 어댑터): 두 사람 확인의 독립 표시와 종류별 일치 점수, 반려 사유,
 * 사람별 작업량, 화면 안 불량 정의서.
 */

async function claimSecond(page: Page, project: string) {
  await page.goto('/?fake=fast&role=manager&review=second');
  await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
  const row = page.locator('.queue-row', { hasText: project });
  await expect(row).toContainText('민수님이 먼저 확인함');
  // 이전 서버가 첫 이름표를 보내도 표시 전에 답을 드러내지 않는다.
  await expect(row.locator('.st')).toContainText('독립 표시');
  await expect(row.locator('.st')).not.toContainText('양품');
  await expect(row.locator('.st')).not.toContainText('확인 완료');
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('먼저 표시를 가리고 직접 표시');
}

async function drawBox(page: Page, from: [number, number], to: [number, number]) {
  const box = (await page.getByTestId('label-canvas').boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 6 });
  await page.mouse.up();
}

test('이름표 두 사람 확인: 먼저 이름표를 가린 채 고르고, 다르면 반려 사유를 남긴다', async ({
  page,
}) => {
  await claimSecond(page, '2라인 나사 검사');
  const bar = page.locator('.claim-bar');
  // 제출 전에는 먼저 이름표와 점수가 보이지 않고 결정할 수 없다
  await expect(bar).toContainText('독립 표시를 제출하면 일치 점수가 여기에 나오고');
  await expect(bar).not.toContainText('먼저 확인한 판정');
  await expect(bar.getByRole('button', { name: '동의' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '내 이름표 제출' })).toBeDisabled();
  await expect(page.locator('.lq-photo .zs-photo')).toBeVisible();
  await expect(page.locator('.lq-photo .zs-viewport')).toBeInViewport({ ratio: 1 });
  await page.locator('.lq-photo').getByRole('button', { name: '100%', exact: true }).click();
  await page.locator('.lq-photo').getByRole('button', { name: '맞춤', exact: true }).click();
  // 판정 자리 옆에 불량 정의서가 있다
  await expect(page.getByRole('heading', { name: /불량 정의서/ })).toBeVisible();
  // 가짜 어댑터의 먼저 이름표는 양품이다. 불량으로 골라 판정이 갈리게 한다.
  await page.getByRole('radio', { name: '불량', exact: true }).check();
  await page.getByRole('button', { name: '내 이름표 제출' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('종류별 일치 점수');
  await expect(bar.getByText('사진 점수 0% · 기준 50%')).toBeFocused();
  await expect(page.locator('.lq-result')).toContainText('먼저: 양품 · 나: 불량');
  await expect(page.locator('.lq-result')).toContainText('첫 확인자 민수님');
  await expect(page.getByText(/두 사람이 고른 이름표가 같으면 100%/)).toBeVisible();
  await expect(
    page.locator('.lq-result').getByRole('columnheader', { name: '이름표' }),
  ).toBeVisible();
  await expect(page.locator('.lq-result')).not.toContainText('내 표시에 없음');
  for (const width of [1366, 1920]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
    expect(
      await page
        .locator('.lq-result .table-scroll')
        .evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBe(0);
  }
  await expect(page.locator('.lq-result')).not.toContainText('점선');
  await expect(page.locator('.lq-result')).toContainText('반려를 검토하십시오.');
  // 맡은 항목 막대: 종류별 점수, 기준 미달이면 동의에 의견이 필요하다
  await expect(bar).toContainText('사진 점수 0% · 기준 50%');
  await expect(bar.locator('.lq-chips')).toContainText('불량 0% · 먼저 표시에 없음 1');
  await expect(bar.locator('.lq-chips')).toContainText('양품 0%');
  await bar.getByRole('button', { name: '동의' }).click();
  await expect(bar).toContainText('의견을 적으십시오.');
  await bar.getByRole('button', { name: '반려…' }).click();
  // 먼저 표시에 없는 불량이 있으면 불량 누락을 골라 둔다
  await expect(bar.getByRole('checkbox', { name: '불량 누락' })).toBeChecked();
  await bar.getByRole('checkbox', { name: '정의서 기준과 다름' }).check();
  await bar.getByLabel('의견').fill('녹 자국은 정의서의 불량 예와 같습니다.');
  await bar.getByRole('button', { name: '반려 확정' }).click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  // 반려한 사진은 이름표 확인으로 돌아가 사유와 함께 보인다 (가짜 어댑터는 새로 고치면 처음으로 돌아가므로 화면 안에서 본다)
  const back = page
    .locator('section[aria-labelledby="home-labels"] .queue-row')
    .filter({ hasText: '2라인 나사 검사' })
    .filter({ hasText: '이름표 확인' });
  await expect(back).toContainText('반려 1건 · 나님 · 불량 누락, 정의서 기준과 다름');
  await back.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.locator('.lq-rejection')).toContainText('반려 전 이름표: 양품');
  await expect(page.locator('.lightbox .lq-rejection')).toBeVisible();
  await expect(page.locator('.lightbox')).toContainText('전문가 확인 요청');
  await expect(page.locator('.lq-rejection')).toContainText(
    '녹 자국은 정의서의 불량 예와 같습니다.',
  );
});

test('박스 두 사람 확인: 직접 그린 박스와 먼저 박스를 종류별 IoU로 비교한다', async ({ page }) => {
  await claimSecond(page, '브래킷 찍힘 검출');
  await expect(page.getByRole('status').filter({ hasText: '아직 표시가 없습니다' })).toBeVisible();
  // 찍힘 정의와 기준 사진이 옆에 있다 (가짜 어댑터의 예시 정의)
  await page.locator('.db-panel summary', { hasText: '찍힘' }).click();
  await expect(page.locator('.db-panel')).toContainText('표면이 눌려 오목하게 들어간 자국입니다.');
  await page.keyboard.press('2');
  await expect(page.getByRole('radio', { name: /찍힘/ })).toBeChecked();
  await drawBox(page, [0.55, 0.55], [0.7, 0.7]);
  await expect(page.getByText('내 표시 1개')).toBeVisible();
  await drawBox(page, [0.1, 0.1], [0.2, 0.2]);
  await expect(page.getByText('내 표시 2개')).toBeVisible();
  // 고른 박스를 지운다
  await page.getByRole('button', { name: '고른 표시 지우기' }).click();
  await expect(page.getByText('내 표시 1개')).toBeVisible();
  const actual = page.getByRole('button', { name: '100%', exact: true });
  await actual.click();
  await expect(actual).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: '맞춤', exact: true }).click();
  await page.getByRole('button', { name: '내 표시 제출' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
  const table = page.locator('.lq-table');
  await expect(table.getByRole('row', { name: /찍힘/ })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /님 표시 \(점선\)/ })).toBeChecked();
  await page.getByRole('checkbox', { name: '내 표시 (실선)' }).uncheck();
  await expect(page.locator('.lq-mark.mine')).toHaveCount(0);
  await expect(page.locator('.lq-mark.first').first()).toBeVisible();
  // 다시 제출할 수 없다 (서버가 거절하는 것과 같다): 제출 단추가 없다
  await expect(page.getByRole('button', { name: '내 표시 제출' })).toHaveCount(0);
  const bar = page.locator('.claim-bar');
  const below = (await bar.textContent())?.includes('기준 미달입니다');
  if (below) await bar.getByLabel('의견 (필수)').fill('경계 크기라 같은 불량으로 봅니다.');
  await bar.getByRole('button', { name: '동의' }).click();
  await expect(page.locator('#main h1')).toHaveText('오늘');

  // 담당자: 일치 점수와 사람별 작업량
  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=manager&view=agreement');
  await expect(page.getByRole('heading', { name: '이름표 품질', level: 1 })).toBeVisible();
  // 설정과 검사 영역처럼 단계 줄이 있어 다른 단계로 갈 수 있다. 지금 있는 단계는 없다
  const steps = page.getByRole('navigation', { name: '진행 단계' });
  await expect(steps.getByRole('button', { name: '사진과 이름표', exact: true })).toBeEnabled();
  await expect(steps.locator('[aria-current="step"]')).toHaveCount(0);
  // 가짜 어댑터의 지난 기록 6건 (새로 열면 방금 낸 기록은 사라진다)
  await expect(page.getByText('독립 표시 6건 · 결정 6건 · 반려 2건')).toBeVisible();
  await expect(page.getByRole('row', { name: /작은 찍힘이 빠졌습니다/ })).toContainText(
    '반려 · 불량 누락',
  );
});

test('불량 정의서: 담당자가 정의와 기준 사진을 고치고, 라벨러는 읽기만 한다', async ({ page }) => {
  await page.goto('/p/recent-bracket/settings?fake=fast&role=manager');
  await page.getByRole('link', { name: '이름표 품질 열기' }).click();
  await expect(page.getByRole('heading', { name: '이름표 품질', level: 1 })).toBeVisible();
  await expect(page.getByText('제4판')).toBeVisible();
  const scratch = page.locator('.db-class', { hasText: '긁힘' });
  await expect(scratch).toContainText('정의가 없습니다.');
  await scratch.getByRole('button', { name: '정의 고치기' }).click();
  await scratch.getByLabel('정의').fill('표면을 따라 난 가는 선 모양의 흠입니다.');
  await scratch.getByLabel('판정 기준').fill('길이 0.5 mm 이상이면 불량입니다.');
  await scratch.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText('제5판')).toBeVisible();
  await expect(scratch).toContainText('길이 0.5 mm 이상이면 불량입니다.');
  // 경계 예 추가: 프로젝트 사진에서 고른다
  await scratch.getByRole('button', { name: '‘긁힘’ 경계 예 추가' }).click();
  const drawer = page.getByRole('dialog');
  await drawer.getByRole('listbox').getByRole('option').first().locator('button').click();
  await drawer.getByLabel('설명').fill('0.4 mm 정도: 재검으로 보냅니다');
  await drawer.getByRole('button', { name: '추가' }).click();
  await expect(page.getByText('제6판')).toBeVisible();
  await expect(scratch.locator('.db-kind.borderline')).toContainText('0.4 mm 정도');
  // 기준 사진을 크게 본다
  await scratch.locator('.db-kind.borderline .db-ref').first().click();
  await expect(page.getByRole('dialog')).toContainText('경계 예');
  await page.keyboard.press('Escape');
  // 일치 점수·작업량 보기
  // 보기 전환은 주소를 바꾼 뒤에 선택이 반영된다
  await page.getByRole('radio', { name: '사람별 작업량' }).click({ force: true });
  await expect(page.getByRole('radio', { name: '사람별 작업량' })).toBeChecked();
  await expect(page.getByRole('row', { name: /민수/ })).toBeVisible();
  await page.getByRole('radio', { name: '최근 30일' }).check({ force: true });
  await expect(page.getByText(/최근은 30일 안입니다/)).toBeVisible();
  await expect(page.getByText(/기간을 바꾸면 ‘최근’ 열만 달라집니다/)).toBeVisible();
  await expect(page.getByRole('columnheader', { name: '박스 수' })).toBeVisible();
  await expect(page.getByText(/독립 표시를 제출한 횟수/)).toBeVisible();
  // 보기 전환은 주소를 바꾼 뒤에 선택이 반영된다
  await page.getByRole('radio', { name: '일치 점수' }).click({ force: true });
  await expect(page.getByRole('radio', { name: '일치 점수' })).toBeChecked();
  await expect(page.getByRole('row', { name: /^찍힘/ })).toBeVisible();
  await page.getByLabel('일치 기준').fill('70');
  await page.getByRole('button', { name: '기준 적용' }).click();
  await expect(page.getByText('일치 기준을 70%로 바꿨습니다.')).toBeVisible();

  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=labeller&view=people');
  await expect(
    page.getByText('일치 점수와 작업량은 프로젝트 담당자와 관리자가 봅니다.'),
  ).toBeVisible();
  await expect(page.locator('.db-class').first()).toBeVisible();
  await expect(page.getByRole('button', { name: '정의 고치기' })).toHaveCount(0);
  await expect(page.getByRole('radio', { name: '사람별 작업량' })).toHaveCount(0);
});
