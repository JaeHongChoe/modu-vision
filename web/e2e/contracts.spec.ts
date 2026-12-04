import { expect, test, type Page } from '@playwright/test';

// 백엔드가 새로 준 계약을 화면이 쓰는지: 샘플로 시작, 학습 자료 기록과 다시 평가, 비교의 상태, 학습 중 편집,
// 학습 자료 준비와 원본 확인 실패, 기존 원본 옮기기, 맡은 확인과 넘겨받기, 두 사람 확인의 지금 비율,
// 작은 결함용 타일, 허용량과 통보 주소 거절. 가짜 어댑터 위에서 돈다 (장면은 ?record=).

const usebar = (page: Page) => page.locator('.usebar');

test('샘플로 시작: 첫 화면이 시간을 말하고, 사진 → 학습 → 결과까지 다음 할 일을 하나씩 안내한다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  const line = page.locator('.sample-line');
  await expect(line).toContainText('학습부터 결과까지');
  await expect(line).toContainText('30초에서 몇 분');
  await line.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.locator('.quiet-line')).toContainText('다음: 학습을 누르십시오');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  const guide = page.locator('.guide-card');
  await expect(guide).toContainText('샘플 프로젝트');
  await expect(guide).toContainText('30초에서 몇 분 뒤 결과 화면으로');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.locator('.result-sample')).toContainText('샘플 결과입니다');
  await page.locator('.result-sample').getByRole('link', { name: '오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
});

test('학습 중에도 사진을 고칠 수 있고, 고친 장수는 다음 학습부터 반영된다고 말한다', async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.goto('/p/recent-screw/train');
  await page.getByRole('button', { name: '다시 학습' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  // 학습 중 편집을 막는 문장은 없고, 다음 학습부터 반영된다는 조용한 줄만 있다
  await expect(page.getByText(/학습 중에도 사진과 이름표를 고칠 수 있습니다/)).toBeVisible();
  await page.getByRole('link', { name: '사진과 이름표로 돌아가기' }).click();
  await expect(page.locator('.quiet-line')).toContainText('다음 학습부터 반영됩니다');
  await page.getByRole('button', { name: '이름표 없는 사진 모두 선택' }).click();
  await page.getByRole('button', { name: '→ 양품' }).click();
  await expect(page.getByText(/4장을 '양품'\(으\)로 이동했습니다/)).toBeVisible();
  await expect(page.locator('.quiet-line')).toContainText('고친 사진 4장은 다음 학습부터', {
    timeout: 12_000,
  });
  await expect(page.getByText(/변경할 수 없습니다/)).toHaveCount(0);
  // 학습이 끝나면 새 모델의 결과가 그 4장이 아직 반영되지 않았다고 말한다
  await page.locator('.quiet-line').getByRole('link', { name: '학습 진행 보기' }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await expect(usebar(page)).toContainText('학습할 때 고정한 사진과 이름표로 낸 값입니다', {
    timeout: 30_000,
  });
  await expect(usebar(page)).toContainText('사진 4장의 이름표나 파일이 바뀌었습니다', {
    timeout: 30_000,
  });
});

test('현재 이름표로 다시 평가: 처음 결과는 그대로 두고 기록과 부분 평가를 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=changed,slow-eval');
  const bar = usebar(page);
  await expect(bar).toContainText('그 뒤 사진 3장의 이름표나 파일이 바뀌었습니다');
  await bar.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
  await expect(
    bar.getByRole('status').filter({ hasText: '평가 순서를 기다리는 중' }),
  ).toBeVisible();
  await expect(bar.getByRole('status').filter({ hasText: '채점하는 중' })).toBeVisible();
  await expect(bar.getByText('다시 평가했습니다.')).toBeVisible({ timeout: 10_000 });
  const history = bar.locator('details.record-history');
  await expect(history.locator('summary')).toContainText('다시 평가한 기록 1건');
  await expect(history.locator('summary')).toContainText('부분 평가');
  await history.locator('summary').click();
  await expect(history.getByRole('row').nth(1)).toContainText('6 / 7장');
  await expect(history.getByRole('row').nth(1)).toContainText('뺀 사진: 파일이 바뀜 1');
  // 학습 당시 숫자(제목)는 바뀌지 않는다
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '검증 사진 40장 중 38장 정답',
  );
});

test('기록 없는 이전 모델은 그렇다고 말하고 다시 평가 단추가 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=legacy');
  await expect(usebar(page)).toContainText('학습 자료 기록이 없는 이전 모델입니다');
  await expect(usebar(page).getByRole('button', { name: '현재 이름표로 다시 평가' })).toHaveCount(
    0,
  );
  await page.goto('/p/recent-screw/train/advanced/models?fake=fast&record=legacy');
  await expect(
    page.getByRole('table', { name: '완료한 모델' }).getByText('자료 기록 없음'),
  ).toHaveCount(2);
});

async function compareTwo(page: Page, scene: string) {
  await page.goto(`/p/recent-screw/train/advanced/models?fake=fast&record=${scene}`);
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  return page.locator('.comparison');
}

test('비교의 상태를 한 문장씩 말하고, 정답이 다르면 순위를 매기지 않는다', async ({ page }) => {
  let view = await compareTwo(page, 'none');
  await expect(view).toContainText('같은 사진·이름표·설정으로 학습한 모델들입니다.');
  await expect(view.getByText('놓친 불량이 가장 적음')).toHaveCount(1);
  view = await compareTwo(page, 'same-photos');
  await expect(view).toContainText('각 모델이 학습할 때의 이름표로 채점했습니다.');
  view = await compareTwo(page, 'labels');
  await expect(view).toContainText('3장의 정답 이름표가 모델마다 달라 순위를 매기지 않습니다.');
  await expect(view.getByText('놓친 불량이 가장 적음')).toHaveCount(0);
  await expect(view.getByText(/놓친 불량이 적은 순서/)).toHaveCount(0);
  // 큰 프로젝트는 서버가 작업으로 넘긴다: 기다리는 단계를 말한다
  await page.goto('/p/recent-screw/train/advanced/models?fake=fast&record=slow-eval');
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  await expect(
    page.getByRole('status').filter({ hasText: '비교 순서를 기다리는 중' }),
  ).toBeVisible();
  await expect(page.locator('.comparison')).toBeVisible({ timeout: 10_000 });
});

test('학습 접수 뒤 자료 준비가 첫 칸의 진행으로 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/train?record=transfer');
  await page.getByRole('button', { name: '다시 학습' }).click();
  await expect(page.getByText(/기존 사진 원본을 보관하는 중 · [\d,]+ \/ 4,800장/)).toBeVisible();
  await expect(page.getByText('학습은 접수되었습니다.', { exact: false })).toBeVisible();
  await expect(page.getByText(/사진 원본을 확인하는 중 · \d+ \/ \d+장/)).toBeVisible();
});

test('원본 확인에 실패하면 어느 사진인지와 고치는 길을 말한다', async ({ page }) => {
  await page.goto('/p/recent-screw/train?fake=fast&record=integrity');
  await page.getByRole('button', { name: '다시 학습' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '사진 원본을 확인하지 못해 학습을 멈췄습니다',
  );
  await expect(page.locator('.integrity-list li')).toHaveCount(3);
  await expect(
    page.getByText(/저장 공간에서 이 프로젝트의 사진 폴더를 확인하고 재색인/),
  ).toBeVisible();
  await page.getByRole('link', { name: '저장 공간 열기' }).click();
  await expect(page).toHaveURL(/\/admin\/storage\?project=recent-screw/);
  const card = page.locator('[aria-labelledby="originals-title"]');
  await expect(card.getByRole('status').first()).toContainText(
    /기존 사진 원본을 보관 저장소로 옮기는 중 · [\d,]+ \/ 4,800장 · 약 .+ 남음/,
  );
  await card.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(card.getByText('사진 48장이 색인과 같습니다.')).toBeVisible();
  await card.getByRole('button', { name: '재색인' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '재색인' }).click();
  await expect(card.getByText('사진 48장으로 색인을 다시 만들었습니다.')).toBeVisible();
});

test('관리자만 보는 원본 옮기기가 일부 실패하면 사진을 알려 준다', async ({ page }) => {
  await page.goto('/admin/storage?fake=fast&record=transfer-partial');
  await expect(
    page.getByText('사진 2장의 원본을 옮기지 못했습니다.', { exact: false }),
  ).toBeVisible();
  await page.locator('summary').filter({ hasText: '옮기지 못한 사진' }).click();
  await expect(page.getByText('IMG_0412.jpg')).toBeVisible();
});

test('맡은 확인: 누가 언제부터 맡았는지 보고 담당자가 넘겨받는다, 두 사람 확인은 지금 비율을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  const claims = page.locator('details.adv').filter({ hasText: '맡은 확인' });
  await claims.locator('summary').click();
  await expect(claims.locator('summary')).toContainText('1건 맡음');
  await expect(
    claims.getByText('맡은 지 30분이 지나면 자동으로 풀립니다.', { exact: false }),
  ).toBeVisible();
  const row = claims.getByRole('row').nth(1);
  await expect(row).toContainText('민수');
  await expect(row).toContainText(/\d{2}:\d{2} · 1[12]분 전/);
  await row.getByRole('button', { name: /민수님이 맡은 이름표 확인 넘겨받기/ }).click();
  await claims.getByLabel('메모').fill('교대 시간');
  await claims.getByRole('button', { name: '넘겨받기', exact: true }).click();
  await expect(claims.getByRole('status')).toContainText(
    '민수님이 맡은 이름표 확인을(를) 넘겨받았습니다',
  );
  await expect(claims.getByRole('row').nth(1)).toContainText('나');

  const second = page.locator('details.adv').filter({ hasText: '두 사람 확인' });
  await expect(second.locator('summary')).toContainText('지금 0%');
  await second.locator('summary').click();
  await expect(second.getByLabel('다시 확인할 비율')).toHaveValue('0');
  await second.getByLabel('다시 확인할 비율').fill('30');
  await second.getByRole('button', { name: '비율 적용' }).click();
  await expect(second.locator('summary')).toContainText('지금 30%');
  await expect(second.getByText('지금 적용된 비율은 30%입니다.')).toBeVisible();

  // 넘겨받은 항목은 오늘의 내 목록에서 맡은 시각과 함께 보인다 (같은 가짜 서버를 쓰도록 화면 안에서 옮긴다)
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('.queue-row').first()).toContainText(/내가 맡음 · \d{2}:\d{2}부터/);
});

test('작은 결함용 타일은 기본 끔이고, 켜면 정직한 안내와 범위 검사를 한다', async ({ page }) => {
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast');
  const fold = page.locator('details.adv').filter({ hasText: '작은 결함용 타일 학습' });
  await expect(fold.locator('summary')).toContainText('기본 끔');
  await fold.locator('summary').click();
  await expect(fold).toContainText('다른 사진에서는 나아지지 않았습니다');
  await expect(fold).toContainText('오래 걸립니다');
  await fold.getByLabel('사진을 타일로 나눠 학습').check();
  await expect(fold.getByLabel('타일 크기(원본 픽셀)')).toHaveValue('1024');
  await expect(fold.getByLabel('겹침 폭(원본 픽셀)')).toHaveValue('256');
  await expect(fold.locator('summary')).toContainText('켬 · 1024px, 겹침 256px');
  await fold.getByLabel('겹침 폭(원본 픽셀)').fill('2000');
  await page.getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(fold.getByRole('alert')).toContainText('0 ~ 384 사이로 입력하십시오.');
  await expect(page.getByText('표시된 칸을 고친 뒤 시작하십시오.')).toBeVisible();
  // 회전 모델에는 타일이 없다
  await fold.getByLabel('사진을 타일로 나눠 학습').uncheck();
  await expect(fold.locator('summary')).toContainText('기본 끔');
});

test('허용량에 닿으면 언제 풀리는지 말한다', async ({ page }) => {
  await page.goto('/p/recent-parts/data?fake=fast&record=upload-quota');
  await page.getByRole('button', { name: '폴더 선택', exact: true }).first().click();
  await expect(page.getByText(/약 3시간 20분 뒤\(.+\)부터 다시 올릴 수 있습니다/)).toBeVisible();
  await page.goto('/p/recent-parts/train?fake=fast&record=job-quota');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '진행 중인 작업이 하나 끝나면 바로' }),
  ).toBeVisible();
  // 시작하기 전에도 이 계정의 작업 허용량을 다 썼다고 말한다
  await expect(page.locator('.allowance-line.out')).toContainText('지금 모두 쓰고 있습니다');
});

test('사내망 통보 주소는 허용 목록 등록을 요청하라고 한다', async ({ page }) => {
  await page.goto('/admin/line-keys?fake=fast');
  await page.getByLabel('수신 주소').fill('https://10.24.8.19/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '통보 허용 목록에 등록하고' }),
  ).toBeVisible();
});
