import { expect, test, type Page } from '@playwright/test';

// 자동 합격(확인하고 쓰기), 목표 미검률·먼저 허용(프로젝트 설정), 보류 한 줄과 재검 순서, 두 단계 멈춤, 샘플 표지. 가짜 어댑터 위에서 돈다.
// 가짜 양품/불량 결과: 검증 불량 7장 중 1장 놓침(보류). ?record=auto-pass-open 이면 60장 모두 막음(허용).

const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });

test('보류: 상태 낱말·한 문장·진행 한 줄·주 단추 하나, 숫자와 순위는 근거 보기 안에만 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  const box = evidence(page);
  await expect(box).toBeVisible();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box).toContainText('모델이 양품으로 본 사진도 사람이 확인합니다');
  await expect(box).toContainText('불량 86개 더 확인되면 자동 합격을 엽니다');
  await expect(box.getByRole('progressbar')).toHaveAttribute(
    'aria-label',
    '자동 합격에 필요한 불량 확인 93개 중 7개',
  );
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toHaveClass(/primary/);
  // 상한·95%·순위는 첫 화면에 없다
  await expect(box).not.toContainText('52.1%');
  await expect(box).not.toContainText('95%');
  await expect(box.getByRole('table')).toHaveCount(0);
  // 짧은 상태 표시 (지난번 710 px)
  const height = (await box.boundingBox())?.height ?? 999;
  expect(height).toBeLessThan(240);
  // 현장 적용은 다른 주 단추를 권하지 않는다: 폴더 검사는 보조 단추
  await expect(page.locator('.usebar .btn.primary')).toHaveCount(0);
  await expect(page.locator('.usebar')).toContainText('자동 합격 보류 중이므로');

  await box.getByRole('button', { name: /근거 보기/ }).click();
  // 숫자끼리 맞는다: 결과의 불량 7장 중 6장 검출 ↔ 근거의 7개 중 6개 막음·1개 놓침
  await expect(page.locator('.facts')).toContainText('불량 7장 중 6장 검출');
  await expect(box).toContainText('7개 (6개 막음 · 1개 놓침)');
  await expect(box).toContainText('지금 근거로는 52.1% 이하라고만 말할 수 있습니다 (목표 5% 이하)');
  await expect(box).toContainText('불량 86개 더');
  await expect(box).toContainText('보증하지 않습니다');
  await expect(box).toContainText('상위 10%(4장)만 보아도 목록에 있던 불량 2장 중 2장');
  await box.locator('summary', { hasText: '구간별 표' }).click();
  const table = box.getByRole('table');
  await expect(table.locator('caption')).toContainText(
    '자동 불합격으로 먼저 빠진 불량은 이 표에 없습니다',
  );
  await expect(table.getByRole('row')).toHaveCount(5);
  await expect(table.getByRole('row', { name: /상위 5%/ })).toContainText('2 / 34장');
});

test('허용: 무엇을 확인했는지와 애매한 사진은 계속 재검이라는 것을 말하고, 보증으로 읽히지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
  const box = evidence(page);
  await expect(box.getByText('허용', { exact: true })).toBeVisible();
  await expect(page.locator('.facts')).toContainText('불량 60장 중 60장 검출');
  await expect(box).toContainText('따로 확인한 불량 60개로 목표를 충족해');
  await expect(box).toContainText('판단이 애매한 사진은 계속 재검으로 보내며');
  await expect(box).toContainText('보증은 아닙니다');
  await expect(box.getByRole('progressbar')).toHaveCount(0);
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toHaveCount(0);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText('60개 (모두 막음)');
  await expect(box).toContainText('4.9% 이하 (목표 5% 이하 · 충족)');
  await expect(box.getByRole('table')).toHaveCount(0);
  await expect(page.locator('.usebar .btn.primary')).toHaveText('폴더 검사 시작');
});

test('먼저 허용은 프로젝트 설정의 자동 합격 기준에만 있고, 근거를 다시 보이고 문구를 그대로 입력해야 하며, 결과로 돌아가는 길이 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=manager');
  const box = evidence(page);
  await expect(box.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await box.getByRole('link', { name: /자동 합격 기준/ }).click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  // 고정 머리글에 제목이 가리지 않는다
  const top = (await card.getByRole('heading', { name: '자동 합격 기준' }).boundingBox())?.y ?? 0;
  const header = (await page.locator('header').first().boundingBox())?.height ?? 0;
  expect(top).toBeGreaterThanOrEqual(header);
  await card.getByRole('button', { name: /먼저 허용/ }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('불량이 그대로 통과할 수 있습니다');
  await expect(dialog.getByRole('row', { name: /따로 확인한 불량/ })).toContainText(
    '7개 (놓침 1개)',
  );
  await expect(dialog.getByRole('row', { name: /놓칠 수 있는 비율/ })).toContainText('최대 52.1%');
  const input = dialog.getByLabel(/'자동 합격 허용'를 그대로 입력하십시오/);
  await expect(input).toBeFocused();
  await input.fill('허용');
  await dialog.getByRole('button', { name: '허용', exact: true }).click();
  await expect(dialog.getByText('입력한 문구가 다릅니다.')).toBeVisible();
  await expect(input).toHaveAttribute('aria-invalid', 'true');
  await input.fill('자동 합격 허용');
  await dialog.getByRole('button', { name: '허용', exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(card).toContainText('계정이');
  await page.getByRole('link', { name: '확인하고 쓰기로 돌아가기' }).click();
  await expect(box.getByText('담당자 허용', { exact: true })).toBeVisible();
  await expect(box).toContainText('불량이 통과할 수 있습니다');
  await page.goBack();
  await card.getByRole('button', { name: '허용 해제' }).click();
  await page.getByRole('link', { name: '확인하고 쓰기로 돌아가기' }).click();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
});

test('담당자가 목표 미검률을 바꾸면 허용 여부와 필요한 불량 수만 다시 판단한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=manager#pass-evidence');
  await evidence(page)
    .getByRole('link', { name: /자동 합격 기준/ })
    .click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(card).toBeVisible();
  const field = card.getByLabel('목표 미검률 (%)');
  await expect(field).toHaveValue('5');
  await expect(card).toContainText('불량 100개 중 합격으로 빠져나갈 수 있는 수를 5개 이하로');
  await expect(card).toContainText('허용 여부만 새 목표로 다시 판단합니다');
  await expect(card.getByLabel('확인으로 보낼 양품 비율 (%)')).toHaveCount(0);
  await field.fill('60');
  await expect(card.getByText('0.1 이상 50 이하로 입력하십시오.')).toBeVisible();
  await expect(card.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await field.fill('10');
  await expect(card).toContainText('수를 10개 이하로');
  await card.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card.getByText(/저장했습니다/)).toBeVisible();
  await expect(card.getByText('지금 목표 10%')).toBeVisible();
  // 같은 근거, 새 목표: 상한은 그대로이고 필요한 불량 수만 달라진다
  await page.getByRole('link', { name: '확인하고 쓰기에서 결과 보기' }).click();
  const box = evidence(page);
  await expect(box).toContainText('불량 39개 더 확인되면 자동 합격을 엽니다');
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText('52.1% 이하라고만 말할 수 있습니다 (목표 10% 이하)');
});

test('담당자가 아니면 근거는 보이지만 기준으로 가는 길은 없고 담당자가 정한다고 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&role=team');
  const box = evidence(page);
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box.getByRole('link', { name: /자동 합격 기준/ })).toHaveCount(0);
  await expect(box).toContainText('담당자가 프로젝트 설정에서 정합니다');
});

test('보류 중에는 폴더 검사도 합격 후보를 재검으로 보내고, 검사 결과·한 장씩 확인·오늘이 한 줄로 말한다. 목록은 불량 가능성을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 서버처럼 합격이 없다 (모두 재검 또는 불합격)
  await expect(page.locator('.run-counts > div').first()).toContainText('0');
  await expect(page.locator('.held-note')).toContainText('자동 합격 보류 중');
  // 순서를 만든 값이 열로 보인다
  await expect(page.locator('table.run-table thead')).toContainText('불량 가능성');
  // 점수가 없는 사진(처리 실패)이 먼저이고 사람이 꼭 본다고 말한다. 그다음은 불량 가능성 높음부터
  await expect(page.locator('table.run-table tbody tr').first()).toContainText('점수 없음');
  await expect(page.locator('table.run-table tbody')).toContainText('높음');
  await page
    .getByRole('button', { name: /확인 시작/ })
    .first()
    .click();
  await expect(page.locator('.review .order-note')).toContainText('불량 가능성이 높은 순서');
  await expect(page.locator('.review .order-note')).not.toContainText('보류하는 동안');
  await expect(page.locator('.review .held-note')).toBeVisible();
  await expect(page.locator('.review-side .suspicion')).toBeVisible();
  // 한 장씩 확인에서는 집계 카드를 두지 않는다
  await expect(page.locator('.run-counts')).toHaveCount(0);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('#home-review')).toHaveText('재검 확인');
  await expect(page.locator('.queue-row .held-note').first()).toContainText('자동 합격 보류 중');
  await page
    .locator('.queue-row .held-note')
    .first()
    .getByRole('link', { name: '근거 보기' })
    .click();
  await expect(evidence(page).getByRole('button', { name: /근거 보기/ })).toHaveAttribute(
    'aria-expanded',
    'true',
  );
});

test('이상 영역: 보류 근거와, 양품만으로 정한 모델의 불량 검증 없음', async ({ page }) => {
  await page.goto('/p/sample-anomaly/result?fake=fast');
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
  await page.goto('/p/sample-anomaly/result?fake=fast&record=anomaly-good-only');
  const box = evidence(page);
  await expect(box.getByText('불량 검증 없음', { exact: true })).toBeVisible();
  await expect(box).toContainText('상위 10%의 사진은 사람이 확인합니다');
  await expect(box.getByRole('link', { name: '불량 사진 추가' })).toBeVisible();
  await expect(page.locator('.usebar .btn.primary')).toHaveCount(0);
});

test('만들기의 중지는 접수(중지하는 중) 뒤 서버 확인이 와야 중지됨이 되고, 빠른 분류 기록을 보인다', async ({
  page,
}) => {
  await page.goto('/');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await page.getByRole('button', { name: '학습 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지하는 중');
  await expect(page.getByRole('button', { name: '중지하는 중…' })).toBeDisabled();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다', {
    timeout: 10_000,
  });
  await expect(page.locator('.lead')).toContainText('장치 반납을 확인했습니다');

  // 오늘의 목록에 샘플 표지가 붙는다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await expect(
    page.locator('.recent-row').first().getByText('샘플', { exact: true }),
  ).toBeVisible();
});

test('기본 학습은 빠른 분류로 기록되고 걸린 시간을 보이며, 이어 학습할 수 없는 모델은 고르는 목록에서 빠진다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
  // 주소를 새로 열면 가짜 서버가 비워지므로 화면 안에서 고급 → 모델 목록으로 간다
  await page.getByRole('button', { name: '고급', exact: true }).click();
  await page.getByRole('link', { name: '모델 목록과 비교' }).click();
  await expect(page.getByText(/학습에 걸린 시간 12\.4초/).first()).toBeVisible();
  await page.getByRole('link', { name: '설정해서 학습' }).click();
  await page.locator('summary', { hasText: '이어 학습' }).click();
  await expect(
    page.getByText('지금까지 만든 모델은 이어 학습을 지원하지 않습니다.', { exact: false }),
  ).toBeVisible();
});
