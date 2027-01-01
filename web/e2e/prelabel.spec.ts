import { expect, test, type Page } from '@playwright/test';
import { prelabelPanel } from '../src/messages.editor';
import { trainingState } from '../src/messages.trainingState';
import { look } from './look';

// 사전 박스: 예산 선택, 진행, 편집기 검수와 키보드. 가짜 어댑터 위에서 돈다.

async function trainedLocation(page: Page, flags = 'fast') {
  await page.goto(`/p/recent-bracket/data?fake=${flags}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await page.getByRole('button', { name: /사진과 이름표/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
}

async function makeProposals(page: Page) {
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  // 권장 개수 한 단추 (다른 개수는 접힘 안)
  const start = page.getByRole('button', {
    name: /^사전 박스 만들기 \(잘못된 박스 사진당 평균 3개 이하 · 권장\)/,
  });
  await expect(start).toBeVisible({ timeout: 20_000 });
  await start.click();
  await expect(
    page.getByText(/사진 \d+장을 처리했습니다. 사전 박스가 없는 사진도 직접 확인하십시오/),
  ).toBeVisible({
    timeout: 20_000,
  });
}

test('예산을 계산하고 사진당 잘못된 박스 수를 골라 사전 박스를 만든다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await trainedLocation(page);
  const next = page.getByRole('button', { name: '다음: 학습' });
  const panel = page.getByRole('region', { name: '사전 박스' }).or(page.locator('.prelabel-panel'));
  await expect(panel).toContainText('마치면 사전 박스를 만들 수 있습니다');
  await expect(next).toBeInViewport({ ratio: 1 });
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  const three = page.getByRole('radio', { name: /잘못된 박스 사진당 평균 3개 이하/ });
  await expect(
    page.getByRole('button', {
      name: /사전 박스 만들기 \(잘못된 박스 사진당 평균 3개 이하 · 권장\)/,
    }),
  ).toBeVisible({ timeout: 20_000 });
  // 통계는 한 문장으로
  await expect(panel).toContainText('검증 사진 195장 · 불량 위치를 찾은 비율 58.1%');
  await expect(panel).not.toContainText('박스 겹침 0.5');
  await expect(three).toBeHidden();
  await expect(next).toBeInViewport({ ratio: 1 });
  await page.getByText('다른 개수 선택').click();
  await expect(three).toBeChecked();
  await expect(panel).toContainText(
    '어느 불량의 위치도 짚지 못한 사전 박스만 잘못된 박스로 셉니다',
  );
  await expect(panel).toContainText(
    '같은 불량을 여러 번 짚은 사전 박스는 여기에 포함되지 않습니다',
  );
  await expect(panel).toContainText(
    '잘못된 박스는 사진당 평균 3개입니다. 제안 수 중앙값 3개 · 90% 지점 35개',
  );
  await expect(panel).toContainText('사전 박스 수가 상한에 걸린 사진 2장');
  await expect(
    page.getByRole('radio', { name: /잘못된 박스 사진당 평균 10개 이하/ }),
  ).toBeEnabled();
  await page.getByRole('radio', { name: /잘못된 박스 사진당 평균 5개 이하/ }).check();
  await page
    .getByRole('button', { name: /사전 박스 만들기 \(잘못된 박스 사진당 평균 5개 이하\)/ })
    .click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  // 만든 뒤에는 한 줄 막대로 접힌다
  await expect(
    page.getByText(/사진 \d+장을 처리했습니다. 사전 박스가 없는 사진도 직접 확인하십시오/),
  ).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByRole('radio', { name: /잘못된 박스 사진당 평균 5개 이하/ })).toBeHidden();
  await expect(next).toBeInViewport({ ratio: 1 });
});

test('검증 사진이 부족하면 만들 수 없다고 장수와 함께 말한다', async ({ page }) => {
  await trainedLocation(page, 'fast,prelabel-insufficient');
  await expect(page.locator('.prelabel-panel')).toContainText(
    '검증 사진 12장(최소 20장), 불량이 있는 검증 사진 3장(최소 5장)',
  );
  await expect(page.locator('.prelabel-panel')).toContainText(
    '확인을 마친 사진이 모두 약 134장 있어야',
  );
  await expect(page.getByRole('button', { name: '사전 박스 만들기' })).toHaveCount(0);
});

test('제안할 박스가 없는 모델이면 할 일과, 그대로 다시 학습해도 거의 같다는 사실을 말한다', async ({
  page,
}) => {
  await trainedLocation(page, 'fast,prelabel-none');
  const panel = page.locator('.prelabel-panel');
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  await expect(panel.getByText(prelabelPanel.noProposals, { exact: true })).toBeVisible({
    timeout: 20_000,
  });
  await expect(panel.getByText(trainingState.sameAgain, { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /^사전 박스 만들기/ })).toHaveCount(0);
  await look(page, 'prelabel-none', panel);
});

test('초안 정확도 맞추기를 중지하면 처리한 검증 사진 수를 알리고 다시 계산할 수 있다', async ({
  page,
}) => {
  await trainedLocation(page);
  const panel = page.locator('.prelabel-panel');
  const calculate = panel.getByRole('button', { name: '초안 정확도 맞추기' });
  await page.locator('.prelabel-panel > summary').click();
  await calculate.click();
  await panel.getByRole('button', { name: '중지', exact: true }).click();
  await expect(panel).toContainText(
    /초안 정확도 맞추기를 중지했습니다. 사진 195장 중 \d+장을 처리했습니다/,
  );
  await expect(panel).not.toContainText('이미 만든 사전 박스');
  await expect(calculate).toBeEnabled();
});

test('만드는 중에 중지할 수 있다', async ({ page }) => {
  await trainedLocation(page, 'fast');
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  const start = page.getByRole('button', { name: /^사전 박스 만들기/ });
  await expect(start).toBeVisible({ timeout: 20_000 });
  await start.click();
  await page.getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByText(/사전 박스 만들기를 중지했습니다/)).toBeVisible({ timeout: 10_000 });
  await expect(page.locator('.prelabel-panel')).toContainText(/사진 \d+장 중 \d+장을 처리했습니다/);
});

test('편집기: 제안은 점선으로 사람 박스와 구분하고 이름표로 세지 않으며 키보드로 검수한다', async ({
  page,
}) => {
  await trainedLocation(page);
  await makeProposals(page);
  const proposals = page.locator('.box.proposal');
  // 첫 사진: 제안이 있고, 사람이 그린 박스 수는 그대로다
  await expect(proposals.first()).toBeVisible();
  await expect(proposals.first()).toHaveCSS('border-top-style', 'dashed');
  const visibleTag = page.locator('.box.proposal .bl');
  await expect(visibleTag).toHaveCount(1);
  await expect(visibleTag).toHaveText('사전 박스 1 · 우선');
  const firstArea = await proposals.first().boundingBox();
  expect((await visibleTag.boundingBox())!.y).toBeGreaterThan(firstArea!.y + firstArea!.height);
  await expect(page.locator('.proposal-current')).toHaveText('사전 박스 1 · 긁힘 · 점수 93%');
  await expect(page.locator('.proposal-list > li.on')).toContainText('우선 · 93%');
  await expect(page.locator('.proposal-list > li.on .proposal-state')).toBeVisible();
  await page.keyboard.press('n');
  await expect(visibleTag).toHaveText('사전 박스 2 · 추가');
  await expect(page.locator('.proposal-current')).toHaveText('사전 박스 2 · 찍힘 · 점수 74%');
  const isolate = page.getByRole('button', { name: '선택한 사전 박스만 표시' });
  await isolate.click();
  await expect(proposals).toHaveCount(1);
  await expect(visibleTag).toHaveText('사전 박스 2 · 추가');
  await page.getByRole('button', { name: '이전 사전 박스', exact: true }).click();
  await expect(visibleTag).toHaveText('사전 박스 1 · 우선');
  await isolate.click();
  await expect(proposals).toHaveCount(2);
  const humanCount = await page.locator('.boxlist li button[data-key^="bs-"]').count();
  await expect(page.locator('.proposal-side')).toContainText(
    '채택하기 전까지 이름표로 세지 않습니다.',
  );

  // 목록 아래의 단추는 이전·다음·수정 후 채택 세 개. 사진 확인 완료는 사전 박스를 모두 정한 뒤에 나온다.
  const pending = await proposals.count();
  await expect(page.locator('.proposal-side .row button')).toHaveCount(3);
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toHaveCount(0);

  // 별도 초안과 제안은 한 번에 하나만 표시한다. 숨겨진 제안은 키로도 검수할 수 없다.
  await expect(page.locator('.draft-layer')).toHaveCount(0);
  await page.getByRole('button', { name: /별도 초안/ }).click();
  await expect(page.locator('.draft-bar')).toBeVisible();
  await expect(page.locator('.draft-bar kbd')).toHaveCount(0);
  await expect(proposals).toHaveCount(0);
  for (const key of ['a', 'r', 'c', 'Shift+A']) await page.keyboard.press(key);
  await page.getByRole('button', { name: '사전 박스 검수로 돌아가기' }).click();
  await expect(proposals).toHaveCount(pending);
  await expect(page.locator('.draft-bar')).toHaveCount(0);
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount);
  // 원본 비교 중에는 보이지 않는 제안을 채택하거나 수정·제외할 수 없다.
  await page.keyboard.press('o');
  await expect(proposals.first()).toBeHidden();
  await expect(page.locator('.proposal-side .row button:disabled')).toHaveCount(3);
  for (const key of ['a', 'r', 'e', 'ArrowRight', 'Enter', 'c']) await page.keyboard.press(key);
  await expect(proposals).toHaveCount(pending);
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount);
  await page.keyboard.press('o');
  await expect(proposals.first()).toBeVisible();
  await expect(page.locator('.proposal-side .row button:enabled')).toHaveCount(3);

  // A: 채택 → 사람 박스가 하나 늘고 제안이 하나 줄어든다
  await page.keyboard.press('a');
  await expect(proposals).toHaveCount(pending - 1);
  await expect(visibleTag).toHaveText('사전 박스 2 · 추가');
  await expect(page.locator('.box[data-box-id] .bl').last()).toHaveCSS('z-index', '3');
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 1);

  // 채택한 박스에 초점이 있어도 E 뒤에는 제안만 움직인다. 취소하면 두 박스 모두 원위치다.
  const accepted = page.locator('.stage button[data-box-id]').last();
  await page.locator('.boxlist li button[data-key^="bs-"]').last().click();
  await expect(accepted).toBeFocused();
  const original = await accepted.boundingBox();
  const proposal = page.locator('.box.proposal.sel');
  const proposalStart = await proposal.boundingBox();
  await page.keyboard.press('e');
  await expect(proposal).toBeFocused();
  await expect(accepted).toBeDisabled();
  await page.keyboard.press('Shift+ArrowRight');
  await expect(page.getByText(/Ctrl 또는 Alt와 화살표로 크기를/)).toBeVisible();
  expect((await proposal.boundingBox())!.x).toBeGreaterThan(proposalStart!.x);
  expect(await accepted.boundingBox()).toEqual(original);
  await page.keyboard.press('Escape');
  await expect(accepted).toBeEnabled();
  expect(await proposal.boundingBox()).toEqual(proposalStart);
  expect(await accepted.boundingBox()).toEqual(original);
  // N: 다음 제안, E: 수정 후 채택 (화살표로 옮기고 Enter)
  if ((await proposals.count()) > 1) await page.keyboard.press('n');
  await page.keyboard.press('e');
  await expect(page.getByText(/수정 중입니다/)).toBeVisible();
  const before = await page.locator('.box.proposal.sel').boundingBox();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  const after = await page.locator('.box.proposal.sel').boundingBox();
  expect(after!.x).toBeGreaterThan(before!.x);
  await page.keyboard.press('Enter');
  await expect(page.getByText(/수정 중입니다/)).toHaveCount(0);
  await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 2);

  // R: 제외하면 사람 박스는 늘지 않는다
  const remaining = await proposals.count();
  if (remaining > 0) {
    await page.keyboard.press('r');
    await expect(proposals).toHaveCount(remaining - 1);
    await expect(page.locator('.boxlist li button[data-key^="bs-"]')).toHaveCount(humanCount + 2);
  }
  // 남은 제안을 모두 제외한 뒤 사진 확인 완료
  while ((await proposals.count()) > 0) {
    const n = await proposals.count();
    await page.keyboard.press('r');
    await expect(proposals).toHaveCount(n - 1);
  }
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toBeVisible();
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  // 확인하면 다음 사진이 열린다. 답은 돌아와서도 옆 칸에 있다.
  await expect(
    page.locator('.toast', { hasText: /번 사진을 박스 \d+개로 확인했습니다/ }),
  ).toBeVisible();
  await page.keyboard.press('[');
  await expect(page.getByText('worker님이 확인을 완료했습니다.')).toBeVisible();
  await page.getByText('검수 기록').click();
  await expect(page.getByText(/채택 2\(수정 1\) · 제외 \d+ · 직접 추가 0/)).toBeVisible();
  await expect(page.getByText(/활성 검수 시간 \d+초/)).toBeVisible();
  // ]: 다음 사진으로
  await page.keyboard.press(']');
  await expect(page.locator('.strip button[aria-pressed="true"]')).toHaveAttribute(
    'aria-label',
    /IMG_/,
  );
});

test('제안이 없는 사진도 Shift+N으로 검수 기록과 확인 상태를 함께 남긴다', async ({ page }) => {
  await trainedLocation(page);
  await makeProposals(page);
  await page.keyboard.press(']');
  await expect(page.locator('.box.proposal')).toHaveCount(3);
  await page.keyboard.press(']');
  await expect(
    page.getByText('이 사진에는 채택한 사전 박스가 없습니다.', { exact: false }),
  ).toBeVisible();
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('Shift+N');
  await expect(page.locator('.reduced-photo')).toBeVisible();
  await page.waitForTimeout(1100); // 물음을 읽을 시간이 지난 뒤의 누름만 답이다
  await page.keyboard.press('Shift+N');
  await expect(page.locator('.box.proposal')).toHaveCount(1);
  await page.keyboard.press('[');
  await expect(page.getByText('worker님이 불량 없음으로 확인했습니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: /확인 완료/ })).toHaveCount(0);
});

test('사전 박스가 있는 확인한 사진은 고치거나 되돌려 확인 전이 되면 그때마다 한 줄로 알린다', async ({
  page,
}) => {
  await trainedLocation(page);
  await makeProposals(page);
  await page.keyboard.press(']');
  await expect(page.locator('.box.proposal')).toHaveCount(3);
  await page.keyboard.press(']');
  await expect(
    page.getByText('이 사진에는 채택한 사전 박스가 없습니다.', { exact: false }),
  ).toBeVisible();
  const number = (await page.getByText(/^\d+ \/ 24$/).textContent())!.split(' / ')[0]!;
  const reopened = page.locator('.toast', {
    hasText: `${number}번 사진이 확인 전으로 바뀌었습니다. 내용을 보고 다시 확인하십시오.`,
  });
  const confirmed = page.getByText('worker님이 확인을 완료했습니다.');
  const labels = page.locator('.boxlist li button[data-key^="bs-"]');
  const before = await labels.count();
  const add = async (count: number) => {
    await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
    await page.keyboard.press('Enter');
    await expect(labels).toHaveCount(count);
  };
  const confirm = async () => {
    await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
    await page.getByRole('button', { name: /사진 확인 완료/ }).click();
    // 확인하면 다음 사진이 열린다
    await expect(page.getByText(`${Number(number) + 1} / 24`, { exact: true })).toBeVisible();
    await page.keyboard.press('[');
    await expect(confirmed).toBeVisible();
  };
  await add(before + 1);
  // 확인하지 않은 사진을 고칠 때는 알릴 것이 없다.
  await expect(reopened).toHaveCount(0);
  await confirm();
  // 고침
  await add(before + 2);
  await expect(reopened).toBeVisible();
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toBeVisible();
  await expect(reopened).toHaveCount(0, { timeout: 15_000 });
  // 다시 확인한 뒤 박스를 옮기고 되돌린다. 확인됨이던 단계로 돌아가도 서버에는 확인 전으로 남으므로 다시 알린다.
  await confirm();
  await labels.last().click();
  await page.keyboard.press('ArrowRight');
  await expect(reopened).toBeVisible();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await expect(reopened).toHaveCount(0, { timeout: 15_000 });
  await page.keyboard.press('Control+z');
  await expect(reopened).toBeVisible();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await expect(page.getByRole('button', { name: /사진 확인 완료/ })).toBeVisible();
  await expect(confirmed).toHaveCount(0);
});

test('앞 사진의 늦은 저장 오류는 번호를 알리고 현재 수정 중인 제안을 보존한다', async ({
  page,
}) => {
  await trainedLocation(page, 'fast,prelabel-stale');
  await makeProposals(page);
  await expect(page.getByText('15 / 24', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /^제외/ }).first()).toBeEnabled();
  await page.keyboard.press('r');
  await expect(page.getByText('검수 기록을 저장하고 있습니다.')).toBeVisible();
  await page.keyboard.press(']');
  await expect(page.locator('.box.proposal')).toHaveCount(3);
  await expect(page.getByRole('button', { name: /^수정 후 채택/ })).toBeEnabled();
  await page.keyboard.press('e');
  await page.keyboard.press('Shift+ArrowRight');
  const editing = page.locator('.box.proposal.editing');
  await expect(editing).toHaveCount(1);
  const moved = await editing.boundingBox();
  await expect(
    page.getByText(
      /15번 사진의 사전 박스 검수 기록을 확인하십시오.*사진이나 이름표가 다른 곳에서 바뀌었습니다/,
    ),
  ).toBeVisible();
  await expect(editing).toHaveCount(1);
  expect(await editing.boundingBox()).toEqual(moved);
  await page.keyboard.press('Escape');
  await page.keyboard.press('[');
  await expect(page.locator('.box.proposal')).toHaveCount(2);
});

test('서버가 오래된 사진이라고 거절하면 최신 상태를 다시 읽고 이유를 알린다', async ({ page }) => {
  await trainedLocation(page, 'fast,prelabel-stale');
  await makeProposals(page);
  await expect(page.locator('.box.proposal').first()).toBeVisible();
  await page.keyboard.press('a');
  await expect(page.getByText(/사진이나 이름표가 다른 곳에서 바뀌었습니다/).first()).toBeVisible();
  // 다시 읽은 뒤에는 같은 동작이 통한다
  const before = await page.locator('.box.proposal').count();
  await page.keyboard.press('a');
  await expect(page.locator('.box.proposal')).toHaveCount(before - 1);
});

test('첫 화면에서 누른 A를 선택한 사전 박스에 한 번만 적용한다', async ({ page }) => {
  await trainedLocation(page);
  const labels = page.locator('.boxlist li button[data-key^="bs-"]');
  const before = await labels.count();
  // 화면을 그리기 직전에 누른 키를 재현한다. 표시 기록 응답이나 다음 프레임을 기다리지 않는다.
  const [first] = await Promise.all([
    page.evaluate(
      () =>
        new Promise<{ id: string; count: number }>((resolve) => {
          const observer = new MutationObserver(() => {
            const boxes = document.querySelectorAll<HTMLElement>('.box.proposal');
            if (!boxes.length) return;
            observer.disconnect();
            const selected = document.querySelector<HTMLElement>('.box.proposal.sel');
            resolve({ id: selected?.dataset.proposalId ?? '', count: boxes.length });
            window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', cancelable: true }));
          });
          observer.observe(document.body, { childList: true, subtree: true });
        }),
    ),
    makeProposals(page),
  ]);
  expect(first.id).not.toBe('');
  await expect(page.locator('.box.proposal')).toHaveCount(first.count - 1);
  await expect(labels).toHaveCount(before + 1);
  await expect(page.locator(`[data-key="bs-${first.id}"]`)).toHaveCount(1);
});

test('모서리를 끌어 사람 박스의 크기를 바꾼다', async ({ page }) => {
  await trainedLocation(page);
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  const box = page.locator('.stage button.box:not(.proposal)').last();
  await expect(box).toHaveClass(/sel/);
  const handle = box.locator('.corner-handle.nw');
  await expect(handle).toBeVisible();
  // 사진 보기 도구 막대만큼 사진이 내려가 있다: 마우스로 누르기 전에 화면 안으로 올린다
  await box.scrollIntoViewIfNeeded();
  const b0 = (await box.boundingBox())!;
  const h = (await handle.boundingBox())!;
  await page.mouse.move(h.x + 6, h.y + 6);
  await page.mouse.down();
  await page.mouse.move(h.x + 18, h.y + 14, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => (await box.boundingBox())!.width).toBeLessThan(b0.width - 5);
  const b1 = (await box.boundingBox())!;
  expect(b1.x).toBeGreaterThan(b0.x);
  expect(b1.x + b1.width).toBeCloseTo(b0.x + b0.width, 0);
});
