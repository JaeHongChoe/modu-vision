import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

// 서버 GPU 상태와 설정, 학습 대기 이유, 이전 판정 유지와 재검토 필요. 가짜 어댑터 위에서 돈다.

test('서버 GPU: 장치별 메모리와 쓰고 있는 학습을 보이고, 관리자 설정을 저장한다', async ({
  page,
}) => {
  await page.goto('/admin/gpus?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '서버 GPU' })).toBeVisible();
  // 관리는 네 단계 밖이다: 여정 막대가 없고, 구역은 서버·검사와 통보로 묶인다
  await expect(page.getByRole('navigation', { name: '진행 단계' })).toHaveCount(0);
  const nav = page.getByRole('navigation', { name: '관리 구역' });
  await expect(nav.getByRole('link', { name: 'GPU' })).toHaveAttribute('aria-current', 'page');
  await expect(nav).toContainText('서버');
  await expect(nav).toContainText('검사와 통보');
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
  await page.goto('/p/recent-screw/train?fake=fast,gpu-held');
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
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  const first = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '검사 목록', exact: true }).click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page
    .getByRole('heading', { level: 1, name: '자동 검사 후 다시 판정할 사진이 있습니다' })
    .waitFor({ timeout: 30_000 });
  await openFolds(page);
  return first;
}

test('한 장씩 확인에서 거꾸로 이동한 초점을 고정한 확정 단추가 가리지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await runTwice(page);
  await page.getByRole('button', { name: /^9번 / }).click();
  const side = page.locator('.review-side');
  const overlay = side.getByRole('checkbox', { name: '찾은 영역 표시' });
  const decisions = side.locator('.decide-buttons');
  await expect(side.locator('.decide-btn.pass')).toBeEnabled();
  await overlay.focus();
  await page.keyboard.press('Tab');
  await expect(overlay).not.toBeFocused();
  // 스크롤되는 설명의 아래 끝에 걸친 표시 설정도 그 아래의 확정 단추에 가려지면 안 된다.
  await overlay.evaluate((input) => {
    const panel = input.closest('.review-info')!;
    panel.scrollTop += input.getBoundingClientRect().top - panel.getBoundingClientRect().bottom + 4;
  });
  await page.keyboard.press('Shift+Tab');
  await expect(overlay).toBeFocused();
  await expect(decisions).toBeInViewport({ ratio: 1 });
  const bar = (await decisions.boundingBox())!;
  const box = (await overlay.boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(bar.y);
  // 확정 단추는 옆 칸의 아래 끝에 있다 (칸의 안쪽 여백만큼 떨어져서)
  const card = (await side.boundingBox())!;
  expect(bar.y + bar.height).toBeGreaterThan(card.y + card.height - 26);
  await expect(overlay).toBeInViewport({ ratio: 1 });
});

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
  await expect(
    page.getByText(/\d+장을 확인해야 합니다\. 이 중 4장은 앞선 판정이 있어 다시 판정합니다\./),
  ).toBeVisible();
  // 재검토가 필요한 사진이 있으면 복사할 수 없다
  await expect(page.getByText(/재검토가 필요한 사진 4장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByText(/확정 전이어서 재검 폴더로 복사됩니다/)).toHaveCount(0);
  await page.getByLabel('판정별 복사 폴더').selectOption('검사 보관');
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
  // 줄의 단추는 '확인'이고 사진의 이름은 그 줄의 머리 칸에 있다
  const firstChosen = await page.locator('table.run-table tbody tr th').first().innerText();
  await selected.first().click();
  await expect(page.locator('.review-side .name')).toHaveText(firstChosen);
  await expect(page.locator('.review-nav')).toContainText('이어받은 판정만');
  await expect(page.locator('.review-remaining')).not.toHaveText('남은 사진 없음');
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
  // 불량으로 확인한 영역과 해제한 영역을 사진의 판정과 따로 보인다
  await expect(page.getByText('영역 1 · 불량으로 확인함')).toBeVisible();
  await expect(page.getByText(`검사 ${first.slice(0, 6)}에서 이어받음`).first()).toBeVisible();
  await expect(page.getByText('영역 2 · 아직 정하지 않음', { exact: true })).toBeVisible();
  const focus = page.locator('.review-image .zs-outlines [data-highlighted] .line rect');
  const second = page.getByRole('button', { name: '영역 2 불량 확인' });
  await second.hover();
  await expect(focus).toHaveAttribute('x', '127');
  // 아래 영역을 확인할 때도 판정 두 가지가 온전히 보여야 한다.
  const decisions = page.locator('.decide-buttons');
  await expect(decisions).toBeInViewport({ ratio: 1 });
  const firstDismiss = page.getByRole('button', { name: '영역 1 해제' });
  await firstDismiss.focus();
  await expect(firstDismiss).toBeInViewport({ ratio: 1 });
  const decisionBox = (await decisions.boundingBox())!;
  const dismissBox = (await firstDismiss.boundingBox())!;
  expect(dismissBox.y + dismissBox.height).toBeLessThanOrEqual(decisionBox.y);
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
  await expect(page.getByText('영역 1 · 불량으로 확인함')).toBeVisible();
  await page.keyboard.press('o');
  await expect(focus).toHaveCount(0);
  await expect(second).toBeDisabled();
  await expect(firstDismiss).toBeDisabled();
  await page.getByRole('checkbox', { name: '찾은 영역 표시' }).check();
  await expect(second).toBeEnabled();
  await second.click();
  await expect(focus).toHaveAttribute('x', '127');
  await expect(
    page.getByText('영역 2 · 불량으로 확인함 · 이 검사에서 직접 정함', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.toast')).toContainText('No. 9 · 영역 2 불량 확인을 기록했습니다.');
  // 키로도 답한다 (S167 a): N은 다음 영역을 표시하고, 표시한 영역에만 U와 B가 듣는다.
  await page.keyboard.press('n');
  await expect(focus).toHaveAttribute('x', '114');
  await page.keyboard.press('n');
  await expect(focus).toHaveAttribute('x', '127');
  await page.keyboard.press('u');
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

/** 가짜 서버의 기억을 잃지 않도록 주소를 다시 읽지 않고 화면 안에서 검사를 연다. */
const openRun = (page: Page, run: string) =>
  page.evaluate((path) => {
    window.history.pushState({}, '', path);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }, `/p/recent-screw/operate/inspect/${run}`);

test('원래 검사에서 판정이 바뀌면 이어받은 판정을 거두고, 돌아온 사진은 그 이유를 말한다', async ({
  page,
}) => {
  const first = await runTwice(page);
  const second = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const carried = page
    .locator('table.run-table tbody tr')
    .filter({ has: page.locator('.carry-tag.is-quiet') })
    .first();
  const label = (await carried.locator('.row-open').getAttribute('aria-label')) as string;
  const no = /^(\d+)번 /.exec(label)?.[1] as string;
  expect(label).toContain('불합격');

  // 원래 검사에서 같은 사진의 판정을 합격으로 바꾼다 (불량 쪽 사진이라 두 번 눌러야 기록된다)
  await openRun(page, first);
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page.getByRole('button', { name: new RegExp(`^${no}번 `) }).click();
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  await pass.click();
  await expect(pass).toHaveAttribute('aria-describedby', 'decide-armed-note');
  await pass.click();
  await expect(page.locator('.review-last')).toContainText('기록했습니다');

  // 그 판정을 이어받았던 검사: 사진이 재검토로 돌아왔고, 근거가 달라진 것이 아니라 원래 판정이 바뀌었다고 말한다
  await openRun(page, second);
  await page
    .getByRole('heading', { level: 1, name: '자동 검사 후 다시 판정할 사진이 있습니다' })
    .waitFor();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 5장을 다시 판정하기 전에는/)).toBeVisible();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const returned = page
    .getByRole('row')
    .filter({ has: page.getByRole('button', { name: new RegExp(`^${no}번 `) }) });
  await expect(returned.getByText('재검토 필요', { exact: true })).toHaveCount(1);
  await expect(returned).toContainText(
    `검사 ${first.slice(0, 6)}의 불합격 확정이 바뀌었거나 취소되어 다시 판정합니다.`,
  );
  await expect(returned).not.toContainText('근거가 달라');
  await expect(returned.locator('.carry-tag.is-quiet')).toHaveCount(0);
  await returned.getByRole('button', { name: new RegExp(`^${no}번 `) }).click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  const panel = page.locator('.carry-panel');
  await expect(panel).toContainText(
    `검사 ${first.slice(0, 6)}에서 불합격으로 확정한 판정을 이어받았던 사진입니다. 그 뒤 원래 검사에서 판정이 바뀌었거나 취소되어 이어받은 판정을 거두었습니다.`,
  );
  await expect(panel.getByRole('button', { name: '이전 사진과 비교' })).toBeVisible();
  await expect(page.locator('.review-verdict')).toContainText('재검토 필요');
  await confirmKey(page, 'p');
  const confirmation = page.locator('#decide-armed-note');
  await expect(confirmation).toContainText('원래 검사에서 판정이 바뀌었거나 취소되었습니다.');
  await expect(confirmation).not.toContainText('판정 근거가 바뀐');
  await expect(page.locator('.review-verdict')).toContainText('재검토 필요');
  // 사람이 다시 판정하면 재검토가 풀리고 이유도 사라진다
  await confirmKey(page, 'f');
  await page.getByRole('button', { name: '목록으로' }).click();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 4장을 다시 판정하기 전에는/)).toBeVisible();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await expect(returned.getByText('재검토 필요', { exact: true })).toHaveCount(0);
  await expect(returned).not.toContainText('바뀌었거나 취소되어');
});

test('운영 현황은 업데이트하면서 재검으로 되돌린 이어받은 판정의 수를 알린다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=returned-inherited');
  const notice = page
    .locator('.warn')
    .filter({ hasText: '이어받은 판정 일부를 재검으로 되돌렸습니다' });
  await expect(notice).toContainText('이어받은 판정 3건을 재검으로 되돌렸습니다');
  await expect(notice).toContainText('해당 사진을 다시 판정하십시오.');
  await expect(notice.getByRole('link', { name: '검사 목록 보기' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect',
  );
  // 되돌린 것이 없으면 말하지 않는다
  await page.goto('/p/recent-screw/operate?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText('이어받은 판정 일부를 재검으로 되돌렸습니다')).toHaveCount(0);
});

test('운영 현황은 사진을 알 수 없는 불합격 기록마다 해결 방법을 알린다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=unlinked-reject');
  const notice = page.getByRole('group', {
    name: '어느 사진의 것인지 확인할 수 없는 불합격 기록이 있어 합격을 내보내지 않습니다',
  });
  await notice.getByText('확인할 불합격 기록', { exact: true }).click();
  const rows = notice.getByRole('list', { name: '확인할 불합격 기록' }).getByRole('listitem');
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0).getByRole('link', { name: '검사 열기' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect/7c1e40aa9b2d4f0e8a6b5c3d2e1f0a9b',
  );
  await expect(rows.nth(1).getByRole('link')).toHaveCount(0);
  await expect(notice).toContainText('이 검사의 백업 복원을 요청하십시오.');
  await expect(rows.nth(2).getByRole('link', { name: '다시 판정' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect/line/line-0f3a',
  );
  await expect(notice).toContainText('그 밖에 19건이 더 있습니다.');
});

test('운영 현황은 근거 판정이 바뀐 라인 합격과 아직 반영하지 못한 되돌림을 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast,opened&record=line-pass-withdrawn');
  const toggles = page.locator('#op-notices .op-notice-toggle');
  await expect(toggles).toHaveCount(5);
  for (const toggle of await toggles.all()) await toggle.click();
  const line = page.getByRole('group', { name: '라인에 합격으로 답한 부품을 확인하십시오' });
  await expect(line).toContainText('라인에 합격으로 답한 사진 2장의 근거가 된 사람의 판정이');
  await expect(line).toContainText('집계에서는 합격이 아닌 재검으로 셉니다.');
  const rows = line.getByRole('list', { name: '다시 판정할 라인 사진' }).getByRole('listitem');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('원래 판정 변경 · part-000731.png · 부품 번호 P-000731');
  await expect(rows.nth(0).getByRole('link', { name: '다시 판정' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect/line/line-0f3a',
  );
  // 사진이 보관되지 않은 기록도 재검 화면에서 판정한다. 부품을 직접 확인해야 한다는 것을 함께 알린다
  await expect(rows.nth(1)).toContainText('원래 판정 확인 불가 · part-000698.png');
  await expect(rows.nth(1)).toContainText(
    '사진이 보관되지 않은 기록입니다. 부품을 직접 확인한 뒤 판정하십시오.',
  );
  await expect(rows.nth(1).getByRole('link', { name: '다시 판정' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect/line/line-0f3b',
  );
  // 업데이트가 이전 버전의 라인 합격을 어떻게 처리했는지 수로 알린다
  const upgraded = page
    .locator('.op-notice-row')
    .filter({ hasText: '이전 버전의 라인 합격을 다시 확인했습니다' });
  await expect(upgraded).toContainText('재검으로 바꾼 기록 1건, 원래 판정을 확인할 수 없어');
  await expect(upgraded).toContainText('그대로 유지한 기록 14건입니다.');
  // 되돌린 확정이 기록에 남지 않은 이전 버전의 기록은 합격으로 세지 않고 수로 알린다
  const legacy = page
    .locator('.op-notice-row')
    .filter({ hasText: '이전 버전의 판정 기록 일부를 재검으로 보았습니다' });
  await expect(legacy).toContainText('검사 사진 2장과 라인 기록 1건은');
  await expect(legacy).toContainText('합격으로 세지 않습니다.');
  await expect(legacy.getByRole('link', { name: '검사 목록 보기' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/inspect',
  );
  // 두 사람 확인 대상인데 한 사람의 판정만으로 합격이 된 라인 기록은 바꾸지 않고 건수와 목록으로 알린다
  const single = page.getByRole('group', {
    name: '한 사람의 판정으로 합격이 된 라인 사진이 있습니다',
  });
  await expect(single).toContainText('한 사람의 판정만으로 합격이 된 라인 기록이 21건 있습니다');
  await expect(single).toContainText('기록은 바꾸지 않았습니다.');
  const singles = single
    .getByRole('list', { name: '한 사람이 합격으로 판정한 라인 사진' })
    .getByRole('listitem');
  await expect(singles).toHaveCount(1);
  await expect(singles.nth(0)).toContainText('part-000702.png · 부품 번호 P-000702');
  await expect(single).toContainText('그 밖에 20건이 더 있습니다.');
  const pending = page
    .locator('.op-notice-row')
    .filter({ hasText: '바뀐 판정을 아직 반영하지 못한 검사가 있습니다' });
  await expect(pending).toContainText('이어받은 판정 2건을 해당 검사에 아직 반영하지 못했습니다.');
  await expect(pending).toContainText('반영을 마칠 때까지 해당 검사는 열리지 않습니다.');
  // 해당하는 것이 없으면 말하지 않는다
  await page.goto('/p/recent-screw/operate?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText('라인에 합격으로 답한 부품을 확인하십시오')).toHaveCount(0);
  await expect(page.getByText('이전 버전의 라인 합격을 다시 확인했습니다')).toHaveCount(0);
  await expect(page.getByText('이전 버전의 판정 기록 일부를 재검으로 보았습니다')).toHaveCount(0);
  await expect(page.getByText('한 사람의 판정으로 합격이 된 라인 사진이 있습니다')).toHaveCount(0);
  await expect(page.getByText('바뀐 판정을 아직 반영하지 못한 검사가 있습니다')).toHaveCount(0);
});

test('운영 현황은 합격을 거둔 뒤 합격 폴더에서 찾지 못했거나 옮기지 못한 사본을 알린다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-missing');
  const notice = page.getByRole('group', { name: '합격을 거둔 사진의 사본을 확인하십시오' });
  await expect(notice).toContainText(
    '합격 판정을 거둔 사진의 사본 1개가 판정별 복사 폴더의 합격 폴더에 없습니다. 다음 공정에서 이미 가져갔을 수 있으니 해당 부품을 확인하십시오.',
  );
  await expect(notice).toContainText(
    '재검 폴더와 불합격 폴더에 이름에 ‘합격에서_옮김’이 들어 있는 파일이 있는지도 확인하십시오.',
  );
  await expect(notice).toContainText('사본 1개를 현재 판정의 폴더로 아직 옮기지 못했습니다.');
  await expect(notice).toContainText('그 밖에 사본 2개는 현재 판정의 폴더로 옮겼습니다.');
  const items = notice.getByRole('list', { name: '사본을 확인할 사진' }).getByRole('listitem');
  await expect(items).toHaveCount(3);
  await expect(items.filter({ hasText: 'cam1-000219.png' })).toContainText(
    '등록 해제한 폴더에 남음 · cam1-000219.png',
  );
  await expect(items.filter({ hasText: 'cam2-000482.png' })).toContainText(
    '합격 폴더에 없음 · cam2-000482.png · 출하 검사 결과',
  );
  await expect(items.filter({ hasText: 'cam2-000517.png' })).toContainText(
    '옮기지 못함 · cam2-000517.png',
  );
  await expect(items.filter({ hasText: 'cam2-000517.png' })).toContainText(
    '지금 합격 폴더, 옮길 곳 불합격 폴더',
  );
  await expect(notice).not.toContainText('2라인 입고');
  await expect(notice).toContainText('현장 시간대');
  await expect(items.filter({ hasText: 'cam2-000482.png' })).toContainText(
    '검사 번호 run-li · No. 14',
  );
  await expect(items.filter({ hasText: 'cam2-000517.png' })).toContainText(
    '검사 번호 run-li · No. 21',
  );
  await expect(
    items.filter({ hasText: 'cam2-000482.png' }).getByRole('link', { name: '검사 보기' }),
  ).toHaveAttribute('href', '/p/recent-screw/operate/inspect/run-live-3');
  // 업데이트가 이전 버전의 사본을 정리했으면 몇 장을 어떻게 했는지 말한다
  const upgraded = page
    .locator('.warn')
    .filter({ hasText: '업데이트하면서 합격 폴더의 사본을 정리했습니다' });
  await expect(upgraded).toContainText('이전 버전이 합격 폴더에 복사해 둔 사본은 3장입니다');
  await expect(upgraded).toContainText(
    '2장은 재검 폴더로 옮겼습니다. 1장은 합격 폴더에 없었습니다. 해당 부품을 확인하십시오.',
  );
  // 확인할 사본이 없으면 말하지 않는다
  await page.goto('/p/recent-screw/operate?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText('합격을 거둔 사진의 사본을 확인하십시오')).toHaveCount(0);
  await expect(page.getByText('업데이트하면서 합격 폴더의 사본을 정리했습니다')).toHaveCount(0);
});

test('다른 이름으로 옮긴 사본은 두 경로를, 옮기지 못한 사본은 까닭을 알린다', async ({ page }) => {
  const address = '/p/recent-screw/operate?fake=fast&record=pass-copy-missing,pass-copy-noted';
  await page.goto(address + '&role=manager');
  const notice = page.getByRole('group', { name: '합격을 거둔 사진의 사본을 확인하십시오' });
  await expect(notice).toContainText('판정별 복사 폴더에서 직접 확인할 항목이 2건 있습니다.');
  const item = (name: string) => notice.getByRole('listitem').filter({ hasText: name });
  await expect(item('cam2-000523.png')).toContainText(
    '서버가 만든 사본인지 확인하지 못해 옮기지 않음',
  );
  await expect(item('cam2-000523.png').getByRole('button')).toHaveCount(0);
  await expect(item('cam2-000531.png')).toContainText(
    '이름이 같은 다른 파일(불합격/run-live-3-25-cam2-000531.png)이 있어 합격 폴더의 사본을 다른 이름으로 옮김: 불합격/run-live-3-25-cam2-000531 (보존 4f1c2ab0).png',
  );
  await expect(item('cam2-000102.png')).toContainText('서버가 만들지 않은 파일이 있어 지우지 않음');
  await item('cam2-000531.png').getByRole('button', { name: '확인 내용 기록' }).click();
  await expect(notice.getByRole('form')).toContainText('No. 25');
  await notice.getByRole('form').getByRole('button', { name: '취소' }).click();
  // 원래 폴더에 합격 사본이 남아 있을 수 있어 메모로 대기 항목을 없앨 수 없다.
  await expect(item('cam2-000127.png')).toContainText(
    '사본을 만든 폴더가 아닌 다른 폴더가 연결되어 있음',
  );
  await expect(item('cam2-000127.png').getByRole('button')).toHaveCount(0);
  await expect(item('cam2-000128.png').getByRole('button')).toHaveCount(0);
  await item('cam2-000531.png').getByRole('button', { name: '확인 내용 기록' }).click();
  await notice.getByRole('form').getByRole('textbox').fill('불합격 폴더에서 두 파일을 확인함');
  await notice.getByRole('form').getByRole('button', { name: '기록' }).click();
  await expect(item('cam2-000531.png')).toHaveCount(0);
  await expect(item('cam2-000127.png')).toHaveCount(1);
  await expect(item('cam2-000128.png')).toHaveCount(1);
  await page.goto(address + '&role=inspector');
  await expect(notice).toContainText('표시된 부품과 파일을 확인한 뒤');
  await expect(notice.getByRole('button')).toHaveCount(0);
});

test('합격 폴더에 없던 사본은 담당자가 확인한 내용을 적어야 알림에서 빠지고 검사자는 지울 수 없다', async ({
  page,
}) => {
  const title = '합격을 거둔 사진의 사본을 확인하십시오';
  // 검사자는 알림을 보지만 기록할 수 없다
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-missing&role=inspector');
  const seen = page.getByRole('group', { name: title });
  await expect(seen.getByRole('listitem')).toHaveCount(3);
  await expect(seen.getByRole('button')).toHaveCount(0);
  await expect(seen).toContainText(
    '해당 부품을 확인한 뒤 프로젝트 담당자 또는 서버 관리자에게 확인 내용 기록을 요청하십시오. 기록하기 전에는 이 알림이 남습니다.',
  );
  // 담당자: 합격 폴더에 없던 사본에만 기록 단추가 있다. 아직 옮기지 못한 사본은 다른 폴더에 그대로 있다
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-missing&role=manager');
  const notice = page.getByRole('group', { name: title });
  const items = notice.getByRole('list', { name: '사본을 확인할 사진' }).getByRole('listitem');
  await expect(items).toHaveCount(3);
  await expect(items.filter({ hasText: 'cam2-000517.png' }).getByRole('button')).toHaveCount(0);
  await items
    .filter({ hasText: 'cam2-000482.png' })
    .getByRole('button', { name: '확인 내용 기록' })
    .click();
  const form = notice.getByRole('form', { name: '확인 내용 기록' });
  await expect(form).toContainText('cam2-000482.png의 사본에 대해 확인한 내용을 기록합니다.');
  await expect(form).toContainText('검사 번호 run-li · No. 14');
  await expect(form).toContainText('출하 검사 결과');
  await expect(form).not.toContainText('No. 21');
  // 내용 없이는 기록되지 않는다
  await form.getByRole('button', { name: '기록', exact: true }).click();
  await expect(form).toContainText('확인한 내용을 입력하십시오.');
  await expect(items).toHaveCount(3);
  await form
    .getByLabel('확인한 내용')
    .fill('출하 전 창고에서 해당 부품을 회수해 재검으로 보냈습니다.');
  await form.getByRole('button', { name: '기록', exact: true }).click();
  // 기록한 사본은 목록에서 빠지고, 옮기지 못한 사본은 남는다
  await expect(items).toHaveCount(2);
  await expect(items.filter({ hasText: 'cam2-000517.png' })).toContainText(
    '옮기지 못함 · cam2-000517.png',
  );
  await expect(notice).toContainText(
    '직접 확인해야 하는 항목 가운데 1건은 담당자가 확인한 내용을 기록했습니다.',
  );
  await expect(notice.getByRole('form')).toHaveCount(0);
  await expect(items.filter({ hasText: 'cam2-000517.png' }).getByRole('button')).toHaveCount(0);
});

test('사람이 처리할 사본은 대기 중인 사본이 많아도 먼저 나오고, 나머지는 다음 목록에서 모두 볼 수 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-many&role=manager');
  const notice = page.getByRole('group', { name: '합격을 거둔 사진의 사본을 확인하십시오' });
  const items = notice.getByRole('list', { name: '사본을 확인할 사진' }).getByRole('listitem');
  await expect(items).toHaveCount(20);
  const task = page.getByRole('heading', { name: '지금 할 일' });
  await expect(task).toBeInViewport({ ratio: 1 });
  expect((await task.boundingBox())!.y).toBeGreaterThan((await notice.boundingBox())!.y);
  const frame = page.locator('.op-notices');
  expect(await frame.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  await expect(items.filter({ hasText: 'cam1-000031.png' })).toContainText(
    '사본을 넣었던 폴더인지 알 수 없음 · cam1-000031.png',
  );
  await expect(items.filter({ hasText: 'cam1-000031.png' })).toContainText(
    '/srv/vision/line1/out · run-live-2-31-cam1-000031.png',
  );
  await expect(items.filter({ hasText: 'cam2-000032.png' })).toContainText(
    '합격 폴더에 들어갔는지 알 수 없음 · cam2-000032.png',
  );
  await expect(
    items.filter({ hasText: 'cam2-000032.png' }).getByRole('button', { name: '확인 내용 기록' }),
  ).toBeVisible();
  await expect(notice).toContainText('그 밖에 5건이 더 있습니다.');
  await notice.getByRole('button', { name: '다음 목록 보기' }).click();
  await expect(items).toHaveCount(25);
  await expect(notice.getByRole('button', { name: '다음 목록 보기' })).toHaveCount(0);
  await expect(notice).not.toContainText('더 있습니다');
  // 넣었던 폴더인지 알 수 없는 사본은 꺼냈는지 밝혀야 기록된다
  await items
    .filter({ hasText: 'cam1-000031.png' })
    .getByRole('button', { name: '사본을 꺼냈음을 기록' })
    .click();
  await notice.getByLabel('확인한 내용').fill('예전 공유 폴더에서 파일을 꺼냈습니다.');
  await notice.getByRole('button', { name: '기록', exact: true }).click();
  await expect(notice).toContainText('사본을 꺼냈는지 확인한 뒤 표시하십시오.');
  await notice.getByRole('checkbox').check();
  await notice.getByRole('button', { name: '기록', exact: true }).click();
  // 합격을 거둔 사본이 없으면 남은 것 가운데 사람이 확인할 일이 제목이 된다
  const rest = page.getByRole('group', { name: '합격 사본이 만들어졌는지 확인하십시오' });
  await expect(rest).toBeVisible();
  await expect(notice).toHaveCount(0);
  await expect(rest).not.toContainText('cam1-000031.png');
  await expect(rest.getByRole('listitem').filter({ hasText: 'cam2-000032.png' })).toContainText(
    'cam2-000032.png',
  );
});

test('서버가 폴더를 확인하다가 찾은 사본은 어디로 옮겼는지 보이고, 담당자가 기록할 때까지 남는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-found&role=manager');
  const notice = page.getByRole('group', {
    name: '합격 폴더에 합격 기록이 없는 사본이 있었습니다',
  });
  const items = notice.getByRole('list', { name: '사본을 확인할 사진' }).getByRole('listitem');
  await expect(items).toHaveCount(3);
  // 행의 차례에 기대지 않는다.
  const moved = items.filter({ hasText: '합격 폴더에서 재검 폴더로 옮김' });
  const inPlace = items.filter({ hasText: '아직 합격 폴더에 있음' });
  await expect(moved).toHaveCount(1);
  await expect(moved).toContainText(
    '같은 폴더에 이름이 같고 내용이 다른 파일이 있어 둘 다 남겼습니다: run-live-3-41-cam2-000041.png',
  );
  await expect(inPlace).toHaveCount(1);
  await expect(items.filter({ hasText: '지금 불합격 폴더, 기록에는 합격 폴더' })).toHaveCount(1);
  await moved.getByRole('button', { name: '확인 내용 기록' }).click();
  await notice.getByLabel('확인한 내용').fill('부품을 찾아 재검으로 보냈습니다.');
  await notice.getByRole('button', { name: '기록', exact: true }).click();
  await expect(items).toHaveCount(2);
  // 아직 합격 폴더에 있는 사본은 꺼냈다고 밝혀야 기록된다
  await inPlace.getByRole('button', { name: '사본을 꺼냈음을 기록' }).click();
  await notice.getByLabel('확인한 내용').fill('파일을 꺼내고 부품을 확인했습니다.');
  await notice.getByRole('checkbox').check();
  await notice.getByRole('button', { name: '기록', exact: true }).click();
  // 남은 것은 다른 폴더에 있는 합격 사본이고, 제목도 그 일을 말한다
  const rest = page.getByRole('group', { name: '합격 사진의 사본이 합격 폴더에 없습니다' });
  await expect(rest.getByRole('listitem')).toHaveCount(1);
  await expect(rest).toContainText('다시 합격으로 확정하십시오');
});

test('사본의 이름으로 합격 폴더에 있던 다른 파일은 판정한 사진이 아니라고 말하고, 담당자가 기록할 때까지 남는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-replaced&role=manager');
  const notice = page.getByRole('group', {
    name: '합격 폴더에 판정한 사진과 내용이 다른 파일이 있었습니다',
  });
  const items = notice.getByRole('list', { name: '사본을 확인할 사진' }).getByRole('listitem');
  await expect(items).toHaveCount(1);
  await expect(items).toContainText('판정한 사진과 내용이 다른 파일');
  await expect(items).toContainText('불합격/run-live-3-44-합격에서_옮김-cam2-000044.png');
  await expect(items).toContainText('합격 폴더에서의 이름: run-live-3-44-cam2-000044.png');
  await items.getByRole('button', { name: '확인 내용 기록' }).click();
  await notice.getByLabel('확인한 내용').fill('부품을 찾아 재검으로 보냈습니다.');
  await notice.getByRole('button', { name: '기록', exact: true }).click();
  await expect(items).toHaveCount(0);
});

test('합격이 끝난 사진의 사본이 합격 폴더에 남아 있을 수 있는 동안 그 수를 화면 위의 제목이 한 번 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=pass-copy-leaving&role=inspector');
  const notice = page.getByRole('group', {
    name: '현재 판정의 폴더로 옮기지 못한 사본이 있습니다',
  });
  await expect(page.locator('.project-warnings b')).toHaveText(
    '합격 취소 미완료 · 프로젝트 전체 · 사본 24개',
  );
  await expect(notice).not.toContainText('합격이 아니게 된 사진의 사본');
  await expect(notice.getByRole('listitem').filter({ hasText: 'cam2-000200.png' })).toContainText(
    '지금 합격 폴더, 옮길 곳',
  );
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
