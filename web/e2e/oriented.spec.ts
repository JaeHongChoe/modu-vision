import { expect, test } from '@playwright/test';
import { openTool } from './home';

// 회전 박스(검출): 편집기에서 그리고 돌리고 머리 방향을 정하며, 모델 카탈로그·결과·새 사진 판정(축 정렬 크롭)을 본다.
// 가짜 어댑터 위에서 돈다. 서버 규칙과의 일치는 e2e-http/oriented.spec.ts가 실제 백엔드로 확인한다.

test('편집기: 회전 박스를 그리고 숫자·키보드·손잡이로 돌리고, 머리 방향을 한 번에 뒤집는다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('radio', { name: '회전 박스' }).check({ force: true });
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  const b = (await stage.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.25, b.y + b.height * 0.4);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.6, b.y + b.height * 0.5, { steps: 6 });
  await page.mouse.up();
  const box = page.locator('button.box.rotated').first();
  await expect(box).toBeVisible();
  await expect(box).toHaveAttribute('data-angle', '0');

  const angle = page.getByLabel('각도 (도)');
  await angle.fill('-57.52883677261273');
  expect(await angle.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.getByLabel('각도 (도)').fill('30');
  await page.getByRole('button', { name: '적용' }).click();
  await expect(box).toHaveAttribute('data-angle', '30');
  await expect(box).toHaveCSS('transform', /matrix/);

  const picker = page.getByRole('radiogroup', { name: '새 박스 모양' });
  await picker.getByRole('radio', { name: '축 정렬' }).check({ force: true });
  await expect(box).toHaveAttribute('data-angle', '30');
  await expect(page.getByRole('button', { name: '축 정렬 박스로 바꾸기' })).toBeVisible();
  await box.focus();
  await page.keyboard.press('.');
  await expect(box).toHaveAttribute('data-angle', '31');
  await page.keyboard.press(',');
  await expect(box).toHaveAttribute('data-angle', '30');
  await page.keyboard.press('Shift+.');
  await expect(box).toHaveAttribute('data-angle', '45');
  await page.keyboard.press('Shift+,');
  await expect(box).toHaveAttribute('data-angle', '30');

  // 숫자가 아니면 읽지 않는다
  await page.getByLabel('각도 (도)').fill('abc');
  await expect(page.getByText('숫자로 입력하십시오.')).toBeVisible();
  await page.getByLabel('각도 (도)').fill('100');
  await page.getByRole('button', { name: '적용' }).click();
  await expect(box).toHaveAttribute('data-angle', '-80');

  // 손잡이로 돌리기
  const handle = page.locator('.rotate-handle').first();
  const hb = (await handle.boundingBox())!;
  const bb = (await box.boundingBox())!;
  await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
  await page.mouse.down();
  await page.mouse.move(bb.x + bb.width / 2, bb.y - 80, { steps: 6 });
  await page.mouse.up();
  await expect
    .poll(async () => Math.abs(Number(await box.getAttribute('data-angle'))))
    .toBeLessThan(8);

  // 방향 있음 설정은 기본이 꺼져 있다
  await expect(page.getByRole('checkbox', { name: '방향 있음' })).not.toBeChecked();
  await expect(page.getByText('이 프로젝트는 방향 있음이 꺼져 있습니다.')).toBeVisible();
  await page.getByRole('checkbox', { name: '방향 있음' }).click();
  await expect(page.getByRole('checkbox', { name: '방향 있음' })).toBeChecked();
  await expect(page.getByText('머리 방향: 모름')).toBeVisible();
  await box.focus();
  await page.getByRole('button', { name: /머리 방향 정하기/ }).click();
  await expect(page.locator('.head-arrow.fwd').first()).toBeVisible();
  await page.getByRole('button', { name: /머리 방향 뒤집기/ }).click();
  await expect(page.locator('.head-arrow.back').first()).toBeVisible();
  await box.focus();
  await page.keyboard.press('h');
  await expect(page.locator('.head-arrow.fwd').first()).toBeVisible();

  // 이름표 교환: 회전 형식이 있고, 내보내기에 DOTA·YOLO OBB·LabelMe가 있다
  await openTool(page, '이름표 가져오기');
  await expect(page.getByRole('radio', { name: /DOTA/ })).toBeVisible();
  await page.getByRole('radio', { name: /YOLO OBB/ }).check({ force: true });
  await expect(page.getByText('첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인했습니다')).toBeVisible();
  await page.keyboard.press('Escape');
  await openTool(page, '이름표 내보내기');
  await expect(page.getByText(/LabelMe는 축 정렬 박스와 회전 박스를 함께/)).toBeVisible();
  await expect(page.getByText(/DOTA와 YOLO OBB는 모든 박스가 회전 박스일 때만/)).toBeVisible();
  for (const name of ['DOTA로 내보내기', 'YOLO OBB로 내보내기', 'LabelMe로 내보내기'])
    await expect(page.getByRole('button', { name })).toBeVisible();
});

test('모델 카탈로그의 회전 박스 모델 둘, 결과의 각도 지표, 새 사진의 축 정렬 크롭과 정방향 불가', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast');
  const main = page.locator('#main');
  // 회전 박스 모델은 실험용이라 접혀 있다
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  const rotated = main.locator('.model-card').filter({ hasText: '회전 박스 검출' });
  await expect(rotated.getByText('가중치 허락 확인 필요')).toHaveCount(0);
  await expect(rotated.getByText('용도: 길쭉한 부품의 축 정렬', { exact: true })).toBeVisible();
  await expect(rotated.getByText('실험용', { exact: true })).toBeVisible();
  await expect(rotated).toContainText('사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다');
  expect((await rotated.innerText()).match(/실험용/g)).toHaveLength(1);
  await expect(main.getByText('용도: 실제 사진의 회전 박스 후보 검토')).toBeVisible();
  // RF-DETR은 이 서버에 환경이 없다고 말한다
  await expect(main.getByText(/이 서버에 회전 박스 학습 환경이 없어/)).toBeVisible();
  await main.getByRole('radio', { name: /회전 박스 검출/ }).check({ force: true });
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 40_000 });

  const metrics = page.getByRole('heading', { name: '회전 박스 지표' }).locator('xpath=..');
  await expect(metrics).toBeVisible();
  await expect(metrics).toContainText('검증 사진 24장');
  await expect(metrics).toContainText('검사 정책의 점수 하한');
  await expect(metrics).toContainText('위치 적중 쌍의 평균 회전 IoU');
  await metrics.locator('summary').click();
  await expect(metrics.getByText(/다른 후보가 짝이 될 수 있습니다/)).toBeVisible();
  await expect(metrics).toContainText('2.3°');
  for (const rate of await metrics.locator('tbody td:nth-child(-n+3)').all()) {
    const lines = await rate.evaluate((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return range.getClientRects().length;
    });
    expect(lines).toBe(1);
  }
  await expect(metrics).toContainText('3개 이하');

  // 새 사진(예시): 정렬됨이면 크롭을 받는다
  await page.getByRole('button', { name: '예시 사진 1로 판정' }).click();
  const section = page.getByRole('region', { name: '회전 박스 판정' });
  await expect(section.getByText('정렬됨')).toBeVisible();
  await expect(section.getByRole('img', { name: /축 정렬 크롭/ })).toBeVisible();
  const dl = page.waitForEvent('download');
  await section.getByRole('button', { name: /크롭 PNG 내려받기/ }).click();
  expect((await dl).suggestedFilename()).toBe('sample.png'.replace('.png', '-축정렬.png'));
  // 정방향은 이 프로젝트에 해당하지 않거나 사용할 수 없다고 말하고, 크롭을 정방향이라고 부르지 않는다
  await expect(section.getByText(/정방향은 해당하지 않습니다/)).toBeVisible();
  await expect(section.getByText('축 정렬 크롭을 정방향이라고 부르지 않습니다')).toBeVisible();
  await expect(page.getByText('정방향 크롭')).toHaveCount(0);
});

test('승인되지 않은 파일로 시작하는 회전 박스 모델은 시작을 누르면 확인을 요구하고, 확인한 뒤에만 시작한다', async ({
  page,
}) => {
  const main = page.locator('#main');
  const confirm = main.locator('.start-confirm input[type=checkbox]');
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast,rotated-unapproved');
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  await main.getByRole('radio', { name: /RF-DETR/ }).check({ force: true });
  await expect(confirm).toHaveCount(0);
  const start = main.getByRole('button', { name: '이 설정으로 학습' });
  await start.click();
  await expect(main.getByText(/deploy\/register-pretrained 명령으로/)).toBeVisible();
  await expect(confirm).not.toBeChecked();
  // 확인하지 않고 다시 누르면 다시 묻는다
  await start.click();
  await expect(confirm).not.toBeChecked();
  await expect(page).toHaveURL(/\/train\/advanced\/settings/);
  await confirm.check();
  await start.click();
  await expect(page).toHaveURL(/\/(train|result)$/, { timeout: 40_000 });
});

test('후보 시험도 승인되지 않은 파일로 시작하는 회전 박스 후보가 있으면 확인한 뒤에만 시작한다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/train/advanced/search?fake=fast,rotated-unapproved');
  const search = page.locator('#main').getByRole('region', { name: '후보 시험' });
  await search.getByRole('radio', { name: '직접 지정' }).check({ force: true });
  await search.locator('.candidate-row select').first().selectOption({ value: 'rfdetr_nano_obb' });
  const start = search.getByRole('button', { name: '후보 시험 시작' });
  await start.click();
  const confirm = search.locator('.start-confirm input[type=checkbox]');
  await expect(confirm).not.toBeChecked();
  await expect(search.getByText(/deploy\/register-pretrained 명령으로/)).toBeVisible();
  await confirm.check();
  await start.click();
  await expect(search.getByRole('heading', { name: '후보 시험 진행 중' })).toBeVisible();
});

test('위쪽 가장자리의 회전 박스도 손잡이를 직접 끌 수 있다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('radio', { name: '회전 박스' }).check({ force: true });
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  const b = (await stage.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.25, b.y + 1);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.56, b.y + b.height * 0.1, { steps: 6 });
  await page.mouse.up();
  const box = stage.locator('button.box.rotated.sel');
  await expect(box).toHaveAttribute('data-angle', '0');
  const handle = box.locator('.rotate-handle');
  const h = (await handle.boundingBox())!;
  expect(h.y).toBeGreaterThanOrEqual(b.y);
  expect(h.y + h.height).toBeLessThanOrEqual(b.y + b.height);
  const label = (await box.locator('.bl').boundingBox())!;
  expect(label.y).toBeGreaterThan(h.y + h.height);
  await page.mouse.move(h.x + h.width / 2, h.y + h.height / 2);
  await page.mouse.down();
  await page.mouse.move(h.x - 22, h.y + h.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => Number(await box.getAttribute('data-angle'))).toBeGreaterThan(5);
});
