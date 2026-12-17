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
  await expect(
    page.getByText('정하지 않으면 학습에 쓸 수 있는 GPU 수(2)가 기본값입니다.'),
  ).toBeVisible();
  const gpu0 = page.locator('.gpu-card').nth(0);
  await expect(gpu0).toContainText('Example GPU 24 GiB');
  await expect(gpu0).toContainText('사용·예약 15.1 GiB / 전체 24.0 GiB · 남음 8.9 GiB');
  await expect(gpu0).toContainText('쓰고 있는 학습');
  const queue = page.getByRole('heading', { name: '서버의 학습 대기열' }).locator('..');
  const running = queue.getByRole('row').filter({
    has: page.getByRole('cell', { name: '실행 중', exact: true }),
  });
  await expect(running).toHaveCount(1);
  await expect(running.getByRole('cell').first()).toHaveText('—');
  await expect(running.getByRole('cell').last()).toHaveText('—');
  await expect(running.getByTitle('job_demo_train_0001')).toContainText('작업 demo_t');
  await expect(
    queue.getByRole('row').filter({ hasText: 'GPU 메모리 부족' }).getByRole('cell').first(),
  ).toHaveText('1');
  const gpu1 = page.locator('.gpu-card').nth(1);
  await expect(gpu1).toContainText('제품 밖의 프로세스가 이 GPU를 쓰고 있습니다');
  await page.getByRole('radio', { name: '고른 GPU만 사용' }).check();
  await expect(
    page.getByText(
      '고른 GPU가 없으면 GPU 배정이 중지됩니다. 허용한 장치가 생길 때까지 학습은 대기열에 남습니다.',
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.getByText(/고른 GPU가 없으면 GPU 학습을 접수하지 않습니다/)).toHaveCount(0);
  await page.getByRole('checkbox', { name: /^GPU 1/ }).check();
  await expect(
    page.getByText(
      '현재 선택으로 학습에 쓸 수 있는 GPU는 1장입니다. 동시에 최대 1건까지 학습합니다.',
    ),
  ).toBeVisible();
  await page.getByLabel('동시에 돌 학습 수').fill('0');
  await expect(page.getByText('1 이상 64 이하의 정수를 입력하십시오.')).toBeVisible();
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await page.getByLabel('동시에 돌 학습 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(
    page.getByText('저장했습니다. 대기 중인 학습을 포함해 다음 GPU 배정부터 적용됩니다.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText('저장했습니다. 다음 학습 접수부터 적용됩니다.')).toHaveCount(0);
  await expect(gpu0).toContainText('학습에서 제외');
  await expect(gpu1).toContainText('학습에 사용');
  await expect(gpu1.getByText('학습에 사용 허용', { exact: true })).toBeVisible();
  await page.getByRole('checkbox', { name: /^GPU 1/ }).uncheck();
  await expect(page.getByText('저장했습니다. 다음 학습 접수부터 적용됩니다.')).toHaveCount(0);
  await expect(page.getByText(/동시에 최대/)).toHaveCount(0);
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(gpu1).toContainText('학습에서 제외');
  await nav.getByRole('link', { name: '요약' }).click();
  const summary = page.locator('[aria-labelledby="summary-gpu"]');
  await expect(summary).toHaveAttribute('data-tone', 'warn');
  await expect(summary).toContainText('현재 설정으로는 GPU 학습이 대기합니다.');
});

test('GPU 상태를 읽을 수 없으면 이유를 말한다', async ({ page }) => {
  await page.goto('/admin/gpus?fake=fast,gpu-unavailable');
  await expect(page.getByRole('heading', { name: '관리자 설정' })).toHaveCount(0);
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
  await expect(note).toContainText(
    '지금 사용할 수 있는 GPU가 없어 대기 중입니다. 다른 작업의 장치 사용이 끝나면 시작합니다.',
  );
  await expect(note).not.toContainText('다른 학습이 쓰고 있어');
  await expect(page.getByTestId('training-time')).not.toHaveText(/^\s*·/);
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
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  const first = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '← 검사 목록' }).click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page
    .getByRole('heading', { level: 1, name: '자동 검사 후 다시 판정할 사진이 있습니다' })
    .waitFor({ timeout: 30_000 });
  await openFolds(page);
  return first;
}

test('오늘에서 이전 판정을 적용할 수 없는 이유를 판정 기준 변경으로 단정하지 않는다', async ({
  page,
}) => {
  await runTwice(page);
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const recheck = page.locator('.queue-row', { hasText: '다시 확인' });
  await expect(recheck).toContainText('이전 판정을 그대로 적용할 수 없습니다.');
  await expect(recheck).toContainText('판정 근거를 다시 확인하십시오.');
  await expect(recheck).not.toContainText('판정 기준이 바뀌어');
});

test('이전 판정 유지와 재검토 필요: 이유와 출처를 말하고, 다시 판정해야 복사할 수 있다', async ({
  page,
}) => {
  const first = await runTwice(page);
  // 재검토가 필요한 사진은 이어받지 못한 이전 판정(어느 검사에서 무엇으로)을 말한다
  await expect(
    page
      .getByText(
        new RegExp(
          `이전 검사 ${first.slice(0, 6)}에서 불합격으로 확정했지만 근거가 달라 다시 판정합니다`,
        ),
      )
      .first(),
  ).toBeVisible();
  await expect(page.getByText(/이전 판정을 이어받지 못해/)).toHaveCount(0);
  // 머리 문장은 이어받은 판정이 아니라 사람이 판정했던 사진을 다시 판정해야 한다고 말한다
  await expect(page.getByText(/이전 검사에서 사람이 판정한 사진 4장은/)).toBeVisible();
  // 재검토가 필요한 사진이 있으면 복사할 수 없다
  await expect(page.getByText(/재검토가 필요한 사진 4장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByText(/확정 전이어서 재검 폴더로 복사됩니다/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeDisabled();
  // 이어받은 판정은 조용한 한 줄로 누가·언제를 말하고, 이전 검사의 번호는 title에 있다
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const carried = page.locator('.carry-tag.is-quiet').first();
  await expect(carried).toContainText(/이전 판정을 이어받음 · 이전 작업자 · 2026-12-0\d/);
  await expect(carried).toHaveAttribute('title', new RegExp(`검사 ${first.slice(0, 6)}`));
  // 이어받은 판정만 보거나 빼고 볼 수 있다
  const view = page.getByLabel('이어받은 판정');
  for (const word of await page.locator('.carried-view span').all()) {
    const lines = await word.evaluate(
      (el) => el.clientHeight / parseFloat(getComputedStyle(el).lineHeight),
    );
    expect(lines).toBeLessThan(1.1);
  }
  await view.selectOption('only');
  await expect(page.locator('table.run-table tbody tr')).toHaveCount(
    await page.locator('table.run-table tbody tr .carry-tag.is-quiet').count(),
  );
  const selected = page.locator('table.run-table tbody tr .row-open');
  const count = await selected.count();
  expect(count).toBeGreaterThan(0);
  const firstChosen = await selected.first().innerText();
  await selected.first().click();
  await expect(page.locator('.review-side .name')).toHaveText(firstChosen);
  await expect(page.locator('.review-nav [aria-live]')).toHaveText(`1 / ${count}`);
  await expect(page.locator('.review-remaining')).not.toHaveText('남은 재검 없음');
  await expect(page.locator('.review-opinion')).not.toContainText('이전 검사에서 사람이');
  const status = page.locator('.decide-status');
  await expect(status).toContainText('이전 검사에서 사람이 확정한 판정 · 불합격');
  await expect(status).not.toContainText('저장됨');
  const timestamp = page.locator('.carry-quiet time');
  await expect(timestamp).toHaveText(/^2026-12-0\d \d\d:\d\d$/);
  expect(await timestamp.evaluate((el) => el.getClientRects().length)).toBe(1);
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  await pass.click();
  await expect(pass).toHaveAttribute('aria-describedby', 'decide-armed-note');
  await expect(status.locator('#decide-armed-note')).toContainText(
    '이전 검사에서 사람이 불합격으로 확정한 사진',
  );
  await expect(page.locator('.review-side .name')).toHaveText(firstChosen);
  await page.keyboard.press('Escape');
  await expect(view).toHaveValue('only');
  await view.selectOption('without');
  await expect(page.locator('table.run-table tbody .carry-tag.is-quiet')).toHaveCount(0);
  await view.selectOption('with');

  const recheck = page.getByRole('button', { name: /^9번 / });
  await expect(
    recheck.locator('xpath=ancestor::tr').getByText('재검토 필요', { exact: true }),
  ).toHaveCount(1);
  await recheck.click();
  // 한 장씩 확인: 재검토가 필요한 사진이 먼저 오고 이유를 말한다
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  await expect(
    page.getByText(
      new RegExp(`이전 검사 ${first.slice(0, 6)}에서 불합격으로 확정한 사진입니다. 이번 검사는`),
    ),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '이전 검사 열기' }).first()).toBeVisible();
  // 영역별 확인·해제는 사진 판정을 바꾸지 않는다
  await expect(page.getByText('영역 1 · 확인함')).toBeVisible();
  await expect(page.getByText(`검사 ${first.slice(0, 6)}에서 이어받음`).first()).toBeVisible();
  await expect(page.getByText('영역 2 · 아직 정하지 않음', { exact: true })).toBeVisible();
  const focus = page.locator('.review-image .zs-outlines [data-highlighted] .line rect');
  const second = page.getByRole('button', { name: '영역 2 확인' });
  await second.hover();
  await expect(focus).toHaveAttribute('x', '127');
  // 아래 영역을 확인할 때도 판정 두 가지가 온전히 보여야 한다.
  const decisions = page.locator('.decide-buttons');
  await expect(decisions).toBeInViewport({ ratio: 1 });
  const firstDismiss = page.getByRole('button', { name: '영역 1 해제' });
  await firstDismiss.focus();
  await expect(firstDismiss).toBeInViewport({ ratio: 1 });
  const decisionBox = (await decisions.boundingBox())!;
  expect((await firstDismiss.boundingBox())!.y).toBeGreaterThan(decisionBox.y + decisionBox.height);
  await expect(focus).toHaveAttribute('x', '114');
  await expect(focus).toHaveCSS('stroke-width', '3px');
  await expect(page.locator('.zs-outlines > g').last()).toHaveAttribute('data-highlighted', '1');
  // 키보드 초점을 1번에 둔 채 다른 곳을 가리키면 첫 입력은 저장하지 않고 위치부터 대조한다.
  await firstDismiss.hover();
  await second.hover();
  await expect(focus).toHaveAttribute('x', '127');
  await expect(firstDismiss).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(focus).toHaveAttribute('x', '114');
  await expect(page.getByText(/No\. 9 · 영역 1의 위치를 확인한 뒤/)).toBeVisible();
  await expect(page.getByText('영역 1 · 확인함')).toBeVisible();
  await page.keyboard.press('o');
  await expect(focus).toHaveCount(0);
  await expect(second).toBeDisabled();
  await expect(firstDismiss).toBeDisabled();
  await page.getByRole('checkbox', { name: '찾은 영역 표시' }).check();
  await expect(second).toBeEnabled();
  await second.click();
  await expect(focus).toHaveAttribute('x', '127');
  await expect(
    page.getByText('영역 2 · 확인함 · 이 검사에서 직접 정함', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.toast')).toContainText('No. 9 · 영역 2 확인을 기록했습니다.');
  await page.getByRole('button', { name: '영역 2 해제' }).click();
  await expect(page.getByText('영역 2 · 해제함')).toBeVisible();
  await expect(page.locator('.toast')).toContainText('No. 9 · 영역 2 해제를 기록했습니다.');
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();

  // 이전 판단을 그대로 이어받지 못했을 때도 한 번 눌러 합격으로 바뀌지 않는다.
  await expect(page.locator('.review-verdict')).toContainText('재검토 필요');
  const changed = await page.locator('.review-side .name').innerText();
  await pass.click();
  await expect(pass).toHaveAttribute('aria-describedby', 'decide-armed-note');
  await expect(status.locator('#decide-armed-note')).toContainText('판정 근거가 바뀐 사진입니다');
  await expect(page.locator('.review-side .name')).toHaveText(changed);
  // 두 번째 입력으로 사진을 다시 판정하면 재검토가 풀린다
  await pass.click();
  // 확정하면 다음 재검토 사진으로 넘어가므로 남은 수가 줄어든다
  await expect(page.locator('.review-side .name')).not.toHaveText(changed);
  await expect(page.getByText('No. 9 · 영역 2 해제를 기록했습니다.')).toHaveCount(0);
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
  await expect(page.getByText('학습에 사용 허용', { exact: true })).toHaveCount(0);
  // 같은 사실을 한 번만 말하고, 적용되지 않는 설정 칸과 "GPU 수가 기본값" 문장을 내놓지 않는다
  await expect(page.getByRole('status').filter({ hasText: '보이지 않' })).toHaveCount(1);
  await expect(page.getByText(/GPU 선택과 동시 학습 수 설정은 적용되지 않습니다/)).toBeVisible();
  await expect(page.getByLabel('동시에 돌 학습 수')).toHaveCount(0);
  await expect(page.getByText(/GPU 수\(\d+\)가 기본값/)).toHaveCount(0);
  // 쓰고 있는 학습이 없으면 '없음'이라고 말한다
  await expect(page.locator('.gpu-card').nth(1)).toContainText('쓰고 있는 학습: 없음');
});
