import { expect, test } from '@playwright/test';

// 편집 기록과 초안 작업 이어 보기 (r3-editor). 가짜 어댑터 위에서 돈다.
// 다시 불러온 뒤의 획 복구와 저장한 마스크 되돌리기는 실제 서버 시험(e2e-http/editor-history.spec.ts)에 있다.

test.use({ viewport: { width: 1600, height: 900 } });
// 도우미 창을 닫아 두어 편집 칸이 펼쳐진 채로 연다
test.beforeEach(({ page }) =>
  page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0')),
);

test('박스 편집기의 되돌리기·다시 실행 단추: 할 것이 없으면 누를 수 없고 남은 단계를 알려 준다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  const undo = page.getByRole('button', { name: '되돌리기', exact: true });
  const redo = page.getByRole('button', { name: '다시 실행', exact: true });
  const group = page.getByRole('group', { name: '편집 기록' });
  await expect(group).toBeVisible();
  await expect(undo).toBeDisabled();
  await expect(redo).toBeDisabled();
  await expect(undo).toHaveAttribute('aria-keyshortcuts', /Control\+Z/);
  const boxes = page.locator('.stage button.box:not(.proposal)');
  const before = await boxes.count();
  for (let i = 0; i < 2; i++) {
    await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
    await page.keyboard.press('Enter');
  }
  await expect(boxes).toHaveCount(before + 2);
  await expect(undo).toHaveAttribute('title', /2단계 남음/);
  await undo.click();
  await expect(boxes).toHaveCount(before + 1);
  await expect(redo).toHaveAttribute('title', /1단계 남음/);
  await page.locator('h1').click();
  await page.keyboard.press('Control+Shift+z');
  await expect(boxes).toHaveCount(before + 2);
  await expect(redo).toBeDisabled();
});

test('서버가 다시 시작되어 멈춘 초안 작업은 편집기를 다시 열면 알려 준다', async ({ page }) => {
  // 자동 초안을 꺼 두어 새 작업이 알림을 덮지 않게 한다
  await page.addInitScript(() => localStorage.setItem('mv.drafts.auto.recent-bracket', 'off'));
  await page.goto('/p/recent-bracket/data?fake=fast,draft-job-interrupted');
  await expect(page.locator('.draft-status')).toContainText(
    '서버가 다시 시작되어 초안 작업이 멈췄습니다',
  );
});

test('라벨링 보조의 초안을 한꺼번에 채택한 것은 되돌리기 한 번으로 모두 되돌아간다', async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem('mv.drafts.auto.recent-bracket', 'off'));
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('button', { name: 'IMG_001.jpg, 확인됨' }).click();
  const boxes = page
    .getByRole('group', { name: /마우스로 드래그/ })
    .locator('button.box:not(.proposal)');
  await expect(boxes.first()).toBeVisible({ timeout: 15_000 });
  const count = await boxes.count();
  await boxes.first().click();
  await page.keyboard.press('f');
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  await expect(bar.getByText(/이 사진의 초안 [2-9]\d*개|이 사진의 초안 \d{2,}개/)).toBeVisible();
  const n = Number((await bar.locator('.draft-count').innerText()).match(/(\d+)개/)![1]);
  await page.keyboard.press('Shift+A');
  await expect(boxes).toHaveCount(count + n);
  await page.getByRole('button', { name: '되돌리기', exact: true }).click();
  await expect(boxes).toHaveCount(count);
  await page.getByRole('button', { name: '다시 실행', exact: true }).click();
  await expect(boxes).toHaveCount(count + n);
});
