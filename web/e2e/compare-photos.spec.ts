import { expect, test } from '@playwright/test';

// 모델 비교의 사진별 비교: 두 모델의 같은 사진 판정을 나란히 보고, 판정이 다른 사진만 거르고, 공통 뷰어로 연다.
// 가짜 어댑터 위에서 돈다.

test('사진별 비교: 판정이 다른 사진만 보이고, 두 모델의 판정·점수가 한 줄에 있으며 크게 보기로 연다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  // 검출 예시는 박스가 있고 비교 사진이 한 쪽(40장)보다 많다.
  await page.goto('/p/sample-detection/operate/model?fake=fast&record=dense-moderate');
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await compare.press('Enter');
  const heading = page.getByRole('heading', { name: /^모델 비교 / });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport({ ratio: 1 });
  const tabs = page.getByRole('navigation', { name: '운영 묶음' });
  const bounds = (await tabs.boundingBox())!;
  expect((await heading.boundingBox())!.y).toBeGreaterThanOrEqual(bounds.y + bounds.height);
  const section = page.getByRole('region', { name: '사진별 비교' });
  await expect(section).toBeVisible();
  const count = section.getByTestId('compare-photos-count');
  await expect(count).toContainText(/판정이 다른 사진 \d+장/);
  const filter = section.getByRole('checkbox', { name: '판정이 다른 사진만' });
  await expect(filter).toBeChecked();
  const rows = section.locator('tbody tr');
  const differing = await rows.count();
  // 거른 줄은 모두 두 모델의 판정이 다르다
  for (let i = 0; i < differing; i += 1) {
    const cells = rows.nth(i).locator('td');
    const a = (await cells.nth(1).locator('.vbadge').innerText()).split(' ')[0];
    const b = (await cells.nth(2).locator('.vbadge').innerText()).split(' ')[0];
    expect(a).not.toBe(b);
  }
  // 걸러 내지 않으면 비교한 사진 전부가 보인다 (한 번에 40장, 더 보기)
  await filter.uncheck();
  await expect(count).toContainText('/ 66장');
  await expect(rows).toHaveCount(40);
  await expect(count).toContainText('40 / 66장');
  await expect(section).toContainText('박스 없음');
  await expect(section).not.toContainText('합격 0%');
  await expect(section).toContainText('최고 박스 확신도');
  await expect(section.getByLabel('모델 A').locator('option:checked')).toContainText('번호');
  await expect(section.getByLabel('모델 B').locator('option:checked')).toContainText('번호');
  await section.getByRole('button', { name: /장 더 보기/ }).click();
  await expect(rows).toHaveCount(66);
  // 놓친 불량과 과검출은 판정 옆 표지로 말한다
  await expect(section.locator('.pill', { hasText: '놓친 불량' }).first()).toBeVisible();
  // 크게 보기: 공통 뷰어, 두 모델의 판정이 제목 옆에, 박스가 사진 위에
  await filter.check();
  await rows
    .first()
    .getByRole('button', { name: /크게 보기/ })
    .click();
  const viewer = page.getByRole('dialog');
  await expect(viewer).toBeVisible();
  await expect(viewer).toContainText(/A (합격|불합격|재검).* · B (합격|불합격|재검)/);
  const tool = viewer.getByLabel('표시할 박스');
  await expect(tool).toHaveValue('both');
  await expect(viewer.locator('.photo-marks rect').first()).toBeVisible();
  await tool.selectOption('none');
  await expect(viewer.locator('.photo-marks')).toHaveCount(0);
  await tool.selectOption('0');
  await expect(viewer.locator('.photo-box-caption')).toHaveCount(1);
  await expect(viewer.locator('.photo-box-caption')).toHaveText(/^[AB] \d/);
  await viewer.getByRole('button', { name: '다음 사진' }).click();
  await expect(tool).toHaveValue('both');
  await page.keyboard.press('Escape');
  await expect(viewer).toHaveCount(0);
  // 같은 모델을 두 번 고르면 알린다
  const b = section.getByLabel('모델 B');
  const aValue = await section.getByLabel('모델 A').inputValue();
  await b.selectOption(aValue);
  await expect(section).toContainText('서로 다른 두 모델을 고르십시오.');
  await page.getByRole('button', { name: '비교 닫기' }).click();
  await expect(compare).toBeFocused();
  await expect(compare).toBeInViewport({ ratio: 1 });
  await expect(section).toHaveCount(0);
});
