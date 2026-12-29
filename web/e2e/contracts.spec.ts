import { captureLabelPage } from './label-page';
import { expect, test, type Page } from '@playwright/test';
import { designate } from './designate';

// 백엔드가 새로 준 계약을 화면이 쓰는지: 샘플로 시작, 학습 자료 기록과 다시 평가, 비교의 상태, 학습 중 편집,
// 학습 자료 준비와 원본 확인 실패, 기존 원본 옮기기, 맡은 확인과 넘겨받기, 두 사람 확인의 지금 비율,
// 작은 결함용 타일, 허용량과 통보 주소 거절. 가짜 어댑터 위에서 돈다 (장면은 ?record=).

const usebar = (page: Page) => page.locator('.usebar');

test('샘플로 시작: 첫 화면이 시간을 말하고, 사진 → 학습 → 결과까지 다음 할 일을 하나씩 안내한다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  const line = page.locator('.sample-line');
  await expect(line).toContainText('학습과 결과 확인을 연습할 수 있습니다');
  // 시간은 첫 화면이 아니라 학습 시작 단추 앞에서 한 번만 말한다
  await expect(line).not.toContainText('30초에서 몇 분');
  await line.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.locator('.quiet-line')).toContainText('샘플 사진입니다.');
  // 다음 할 일은 머리 안내에서 한 번만 말한다
  await expect(page.locator('.data-screen p.lead')).toHaveText(
    '이름표가 틀리면 사진을 선택해 옮기십시오. 크게 보기에서는 숫자 키로 옮길 수 있습니다. 정리가 끝나면 ‘다음: 학습’을 누르십시오.',
  );
  await expect(page.locator('.quiet-line')).not.toContainText('다음: 학습');
  await expect(page.locator('.quiet-line')).not.toContainText('30초에서 몇 분');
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
  await expect(page.getByText('이름표 변경 완료 · 양품 · 사진 4장')).toBeVisible();
  // 완료 알림은 화면 아래에 붙은 학습 진행 단추를 덮지 않는다
  const toast = (await page.locator('.toast').first().boundingBox())!;
  const progress = page.getByRole('button', { name: '학습 진행 보기', exact: true });
  await expect(progress).toBeEnabled();
  await expect(page.locator('.footbar')).toContainText('이번 학습에는 시작할 때 저장한');
  await expect(page.locator('.footbar')).not.toContainText('학습할 수 있습니다.');
  await expect(page.locator('.lead').first()).not.toContainText('다음: 학습');
  const next = (await progress.boundingBox())!;
  const overlaps =
    toast.x < next.x + next.width &&
    next.x < toast.x + toast.width &&
    toast.y < next.y + next.height &&
    next.y < toast.y + toast.height;
  expect(overlaps, JSON.stringify({ toast, next })).toBe(false);
  await expect(page.locator('.quiet-line')).toContainText('고친 사진 4장은 다음 학습부터', {
    timeout: 12_000,
  });
  await expect(page.getByText(/변경할 수 없습니다/)).toHaveCount(0);
  // 학습이 끝나면 새 모델의 결과가 그 4장이 아직 반영되지 않았다고 말한다
  // 운영 모델이 있는 프로젝트는 후보 시험이 끝나도 운영 모델이 그대로이므로 학습 화면에 머문다.
  // 새 모델의 결과를 먼저 보고 지정한 뒤, 운영 기록에서도 확인한다.
  await page.locator('.quiet-line').getByRole('link', { name: '학습 진행 보기' }).click();
  // '학습 시작'으로 돌린 학습은 후보 시험이라 부르지 않는다
  await expect(page.getByRole('heading', { level: 3, name: '이전 학습 · 사진 47장' })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText('이전에 시작한 후보 시험입니다.')).toHaveCount(0);
  await page.getByRole('button', { name: '새 모델 결과 보기' }).click();
  await expect(page).toHaveURL(/\/result\/model\//);
  const line = page.locator('.result-model-line');
  await expect(line).toContainText('운영 모델이 아닙니다');
  await designate(page, line.getByRole('button', { name: '운영 모델로 지정…' }));
  await expect(line).toContainText('운영 중');
  await line.getByRole('link', { name: '운영 모델 결과 보기' }).click();
  await expect(usebar(page)).toContainText('학습할 때 고정한 사진과 이름표로 낸 값입니다', {
    timeout: 30_000,
  });
  await expect(usebar(page)).toContainText('사진 4장의 이름표나 파일이 바뀌었습니다', {
    timeout: 30_000,
  });
});

test('현재 기준으로 다시 평가: 처음 결과는 그대로 두고 기록과 부분 평가를 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=changed,slow-eval');
  const bar = usebar(page);
  await expect(bar).toContainText('그 뒤 사진 3장의 이름표나 파일이 바뀌었습니다');
  await bar.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await bar.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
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
    '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
  );
});

test('기록 없는 이전 모델은 그렇다고 말하고 다시 평가 단추가 없다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=legacy');
  await expect(usebar(page)).toContainText('학습 자료 기록이 없는 이전 모델입니다');
  await expect(usebar(page).getByRole('button', { name: '현재 기준으로 다시 평가' })).toHaveCount(
    0,
  );
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=legacy');
  const models = page.getByRole('table', { name: '완료한 모델' });
  await models.getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(models.locator('.recorded').getByText('자료 기록 없음')).toBeVisible();
});

async function compareTwo(page: Page, scene: string, project = 'recent-screw') {
  await page.goto(`/p/${project}/operate/model?fake=fast&record=${scene}`);
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  return page.locator('.comparison');
}

test('비교의 상태를 한 문장씩 말하고, 정답이 다르면 순위를 매기지 않는다', async ({ page }) => {
  // 양품·불량 예시는 두 모델의 놓친 불량 수가 같다. 순위 표시는 차이가 있는 이상 영역 예시로 본다.
  let view = await compareTwo(page, 'none', 'sample-anomaly');
  await expect(view).toContainText('같은 사진·이름표·설정으로 학습한 모델들입니다.');
  await expect(view.getByText('놓친 불량이 가장 적음')).toHaveCount(1);
  await expect(view.getByText('놓친 불량이 가장 적음')).not.toHaveClass(/\bok\b/);
  await expect(view.locator('.comparison-summary th.num').first()).toHaveCSS(
    'overflow-wrap',
    'normal',
  );
  view = await compareTwo(page, 'same-photos');
  await expect(view).toContainText('각 모델이 학습할 때의 이름표로 채점했습니다.');
  view = await compareTwo(page, 'labels');
  await expect(view).toContainText('3장의 정답 이름표가 모델마다 달라 순위를 매기지 않습니다.');
  await expect(view.getByText(/놓친 불량이 가장 적음|놓친 불량 공동 최소/)).toHaveCount(0);
  await expect(view.getByText(/놓친 불량이 적은 순서/)).toHaveCount(0);
  // 큰 프로젝트는 서버가 작업으로 넘긴다: 기다리는 단계를 말한다
  await page.goto('/p/recent-screw/operate/model?fake=fast&record=slow-eval');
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
  await expect(page.getByText(/접수 시점의 사진과 이름표/)).toBeVisible();
  await expect(page.getByText(/사진과 이름표를 고칠 수 있습니다/)).toHaveCount(1);
  await expect(page.getByText(/지금 고친 것은 다음 학습부터 반영됩니다/)).toBeVisible();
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
    '민수님이 맡은 이름표 확인을 넘겨받았습니다',
  );
  await expect(claims.getByRole('row').nth(1)).toContainText('나');

  const second = page.locator('details.adv').filter({ hasText: '두 사람 확인' });
  await expect(second.locator('summary')).toContainText('지금 꺼짐');
  await second.locator('summary').click();
  // 두 사람 확인은 꺼짐 또는 모든 합격이다 (비율 입력 없음)
  await expect(second.getByRole('radio', { name: '사용 안 함' })).toBeChecked();
  // 켜면 불합격 표본도 모두 사람이 확인한다는 것을 설정 화면에서 말한다
  await expect(second.getByTestId('second-samples')).toContainText(
    '사람 확인 없이 불합격으로 확정될 사진도 모두 재검으로 보내 사람이 확인합니다',
  );
  await second.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
  await second.getByRole('button', { name: '설정 적용' }).click();
  await expect(second.locator('summary')).toContainText('지금 켜짐');
  await expect(second.getByText('지금은 켜져 있습니다.')).toBeVisible();

  // 넘겨받은 항목은 오늘의 내 목록에서 맡은 시각과 함께 보인다 (같은 가짜 서버를 쓰도록 화면 안에서 옮긴다)
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('.queue-row').first()).toContainText(/내가 맡음 · \d{2}:\d{2}부터/);
});

test('작은 결함용 타일은 기본 끔이고, 켜면 정직한 안내와 범위 검사를 한다', async ({ page }) => {
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast');
  const settings = page.locator('details.adv').filter({ hasText: '학습 설정 바꾸기' });
  await settings.locator('summary').click();
  await expect(settings).toContainText('타일 크기(원본 픽셀) · 끔 또는 256, 512, 640, 768, 1,024');
  await expect(settings).toContainText('겹침 폭(원본 픽셀) · 0 ~ 384. 타일보다 작아야 합니다.');
  await expect(settings).not.toContainText('[0,');
  await settings.locator('summary').click();
  const fold = page.locator('details.adv').filter({ hasText: '작은 불량용 타일 학습' });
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
  await page.goto('/p/recent-parts/data?fake=fast');
  await expect(page.locator('#dropzone .allowance-line')).toHaveCount(0);
  await expect(page.locator('aside.side .allowance-line')).toContainText(
    '최근 24시간 기준으로 더 올릴 수 있는 파일 760개',
  );
  await captureLabelPage(page, 'balance', page.locator('aside.side .allowance-line'));
  await page.goto('/p/recent-bracket/data?fake=fast');
  const side = page.locator('.detside .allowance-line');
  await expect(side).toContainText('더 올릴 수 있는 파일');
  await expect(page.locator('.data-screen > .allowance-line')).toHaveCount(0);
  await captureLabelPage(page, 'balance-box', side);
  await page.goto('/p/recent-parts/data?fake=fast&record=upload-quota');
  await expect(page.locator('.allowance-line.out')).toContainText('올린 파일 수나 용량');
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
