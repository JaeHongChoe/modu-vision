import { expect, test, type Page } from '@playwright/test';

// 서버 GPU 상태와 설정, 학습 대기 이유, 이전 판정 유지와 재검토 필요. 가짜 어댑터 위에서 돈다.

test('서버 GPU: 장치별 메모리와 쓰고 있는 학습을 보이고, 관리자 설정을 저장한다', async ({
  page,
}) => {
  await page.goto('/admin/gpus?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '서버 GPU' })).toBeVisible();
  // 관리는 네 단계 밖이다: 여정 막대가 없고, 구역은 서버·생산 라인으로 묶인다
  await expect(page.getByRole('navigation', { name: '진행 단계' })).toHaveCount(0);
  const nav = page.getByRole('navigation', { name: '관리 구역' });
  await expect(nav.getByRole('link', { name: 'GPU' })).toHaveAttribute('aria-current', 'page');
  await expect(nav).toContainText('서버');
  await expect(nav).toContainText('생산 라인');
  // 동시 학습 수는 정하지 않으면 서버가 보고한 GPU 수가 기본값이다
  await expect(page.getByLabel('동시에 돌 학습 수')).toHaveValue('2');
  await expect(page.getByText('정하지 않으면 이 서버의 GPU 수(2)가 기본값입니다.')).toBeVisible();
  const gpu0 = page.locator('.gpu-card').nth(0);
  await expect(gpu0).toContainText('Example GPU 24GB');
  await expect(gpu0).toContainText('사용 15.1 GB / 전체 24.0 GB · 남음 8.9 GB');
  await expect(gpu0).toContainText('쓰고 있는 학습');
  const gpu1 = page.locator('.gpu-card').nth(1);
  await expect(gpu1).toContainText('제품 밖의 프로세스가 이 GPU를 쓰고 있습니다');
  await page.getByRole('radio', { name: '고른 GPU만 사용' }).check();
  await expect(page.getByText(/고른 GPU가 없으면 GPU 학습을 접수하지 않습니다/)).toBeVisible();
  await page.getByRole('checkbox', { name: /^GPU 1/ }).check();
  await page.getByLabel('동시에 돌 학습 수').fill('0');
  await expect(page.getByText('1 이상 64 이하의 정수를 입력하십시오.')).toBeVisible();
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await page.getByLabel('동시에 돌 학습 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('저장했습니다. 다음 학습 접수부터 적용됩니다.')).toBeVisible();
  await expect(gpu0).toContainText('학습에서 제외');
  await expect(gpu1).toContainText('학습에 사용');
});

test('GPU 상태를 읽을 수 없으면 이유를 말한다', async ({ page }) => {
  await page.goto('/admin/gpus?fake=fast,gpu-unavailable');
  await expect(
    page.getByRole('alert').filter({ hasText: '서버가 GPU 사용 상태를 읽지 못했습니다' }),
  ).toBeVisible();
});

test('학습이 장치를 기다리면 이유를 말하고 관리자에게 서버 GPU로 가는 길을 준다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train?fake=fast,gpu-wait');
  await page.getByRole('button', { name: /^(학습 시작|다시 학습)$/ }).click();
  const note = page.locator('.wait-note');
  await expect(note).toContainText('학습이 대기 중입니다');
  await expect(note).toContainText('모든 GPU를 다른 학습이 쓰고 있어 대기 중입니다');
  await expect(note.getByRole('link', { name: '서버 GPU 보기' })).toHaveAttribute(
    'href',
    '/admin/gpus',
  );
});

/** 판정 기준과 보관·보고서는 접혀 있다 (확인할 사진이 남아 있을 때). 펼쳐서 본다. */
async function openFolds(page: Page) {
  await page.evaluate(() =>
    document
      .querySelectorAll('details.run-fold')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );
}

async function runTwice(page: Page) {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  const first = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '← 검사 목록' }).click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page
    .getByRole('heading', { level: 1, name: '검사를 마쳤지만 다시 확인할 사진이 있습니다' })
    .waitFor({ timeout: 30_000 });
  await openFolds(page);
  return first;
}

test('이전 판정 유지와 재검토 필요: 이유와 출처를 말하고, 다시 판정해야 복사할 수 있다', async ({
  page,
}) => {
  const first = await runTwice(page);
  await expect(
    page.getByText(/이전 판정을 이어받지 못해 다시 판정해야 합니다/).first(),
  ).toBeVisible();
  // 재검토가 필요한 사진이 있으면 복사할 수 없다
  await expect(page.getByText(/재검토가 필요한 사진 4장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeDisabled();
  // 이어받은 판정은 조용한 한 줄로 누가·언제를 말하고, 이전 검사의 번호는 title에 있다
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const carried = page.locator('.carry-tag.is-quiet').first();
  await expect(carried).toContainText(/이전 판정을 이어받음 · 이전 작업자 · 2026-12-0\d/);
  await expect(carried).toHaveAttribute('title', new RegExp(`검사 ${first.slice(0, 6)}`));
  // 이어받은 판정만 보거나 빼고 볼 수 있다
  const view = page.getByLabel('이어받은 판정');
  await view.selectOption('only');
  await expect(page.locator('table.run-table tbody tr')).toHaveCount(
    await page.locator('table.run-table tbody tr .carry-tag.is-quiet').count(),
  );
  await view.selectOption('without');
  await expect(page.locator('table.run-table tbody .carry-tag.is-quiet')).toHaveCount(0);
  await view.selectOption('with');

  await page.getByRole('button', { name: /^9번 / }).click();
  // 한 장씩 확인: 재검토가 필요한 사진이 먼저 오고 이유를 말한다
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  await expect(
    page.getByText(/이 사진을 사람이 다시 판정하기 전에는 검사를 끝난 것으로 보지 않고/),
  ).toBeVisible();
  // 영역별 확인·해제는 사진 판정을 바꾸지 않는다
  await expect(page.getByText('영역 1 · 확인함')).toBeVisible();
  await expect(page.getByText(`검사 ${first.slice(0, 6)}에서 이어받음`).first()).toBeVisible();
  await page.getByRole('button', { name: '영역 2 확인' }).click();
  await expect(page.getByText('영역 2 · 확인함')).toBeVisible();
  await page.getByRole('button', { name: '영역 2 해제' }).click();
  await expect(page.getByText('영역 2 · 해제함')).toBeVisible();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();

  // 사진을 다시 판정하면 재검토가 풀린다
  await page.getByRole('button', { name: '합격으로 확정', exact: true }).click();
  // 확정하면 다음 재검토 사진으로 넘어가므로 남은 수가 줄어든다
  await page.getByRole('button', { name: '목록으로' }).click();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 3장을 다시 판정하기 전에는/)).toBeVisible();
});

test('서버 프로그램에 GPU가 보이지 않으면 물리 장치가 학습에 쓰이는 것처럼 보이지 않는다', async ({
  page,
}) => {
  await page.goto('/admin/gpus?fake=fast,gpu-hidden');
  await expect(
    page.getByRole('status').filter({ hasText: '한 장도 보이지 않습니다' }),
  ).toBeVisible();
  await expect(page.locator('.gpu-card').nth(0)).toContainText('학습에 쓸 수 없음');
  await expect(page.locator('.gpu-card').nth(1)).toContainText('보이지 않아 쓸 수 없음');
  await expect(page.getByText('학습에 사용', { exact: true })).toHaveCount(0);
});
