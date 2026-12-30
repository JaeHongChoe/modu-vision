import { expect, test, type Page } from '@playwright/test';
import { openFaultApp } from './fault-app';
import { chooseTask } from './home';

test.use({ viewport: { width: 1366, height: 768 } });

async function reading(page: Page) {
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
  await page.goto('/?fake=fast');
  await chooseTask(page, '문자 읽기');
  await page.getByLabel('프로젝트 이름').fill('문자 확인 123');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await expect(page.locator('.photo-strip button')).toHaveCount(8);
}

async function drag(page: Page, x: number, y: number, endX: number, endY: number) {
  const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
  await expect(stage).toBeVisible();
  const box = (await stage.boundingBox())!;
  await page.mouse.move(box.x + x * box.width, box.y + y * box.height);
  await page.mouse.down();
  await page.mouse.move(box.x + endX * box.width, box.y + endY * box.height, { steps: 5 });
  await page.mouse.up();
}

const next = (page: Page) => page.getByRole('button', { name: '다음: 학습' });
const create = (page: Page) => page.getByRole('button', { name: '리더 만들기', exact: true });

async function answers(page: Page) {
  await reading(page);
  await drag(page, 0.05, 0.15, 0.45, 0.45);
  await drag(page, 0.55, 0.55, 0.95, 0.85);
  await expect(page.locator('.region-box')).toHaveCount(2);
  await next(page).click();
  await page.getByLabel('정답 사진 추가').selectOption({ index: 1 });
  await page.getByLabel(/의 영역 1 정답/).fill('LEFT');
  await page.getByLabel(/의 영역 2 정답/).fill('RIGHT');
  await expect(create(page)).toBeEnabled();
}

async function result(page: Page) {
  await create(page).click();
  await page.getByRole('button', { name: '결과 확인으로 이동' }).click();
  await expect(page.getByLabel('영역 1 전사')).toBeVisible();
}

test('A1 영역의 위아래 순서가 바뀌면 학습 정답도 같은 영역을 따라간다', async ({ page }) => {
  await answers(page);
  await page.getByRole('button', { name: '사진과 이름표로 이동' }).click();
  await drag(page, 0.75, 0.7, 0.75, 0.17);
  await expect(page.locator('.region-box').first()).toHaveAttribute('aria-label', /왼쪽 17[567]/);
  await next(page).click();
  await expect(create(page)).toBeVisible();
  await expect(page.locator('.footbar .why')).not.toContainText(
    '서버의 문자 읽기 모델을 확인하는 중입니다.',
  );
  await result(page);
  await expect(page.getByLabel('영역 1 전사')).toHaveValue('RIGHT');
  await expect(page.getByLabel('영역 2 전사')).toHaveValue('LEFT');
});

test('A1 삭제한 영역을 되돌리면 그 정답도 돌아온다', async ({ page }) => {
  await answers(page);
  await page.getByRole('button', { name: '사진과 이름표로 이동' }).click();
  const boxes = page.locator('.region-box');
  await boxes.first().focus();
  await page.keyboard.press('Delete');
  await expect(boxes).toHaveCount(1);
  await page.keyboard.press('Control+z');
  await expect(boxes).toHaveCount(2);
  await next(page).click();
  await expect(page.getByLabel(/의 영역 1 정답/)).toHaveValue('LEFT');
  await expect(page.getByLabel(/의 영역 2 정답/)).toHaveValue('RIGHT');
});

test('A2 확정한 전사를 선택하면 직접 입력한 정답으로 리더를 만들 수 없다', async ({ page }) => {
  await answers(page);
  await page.getByRole('radiogroup', { name: '정답을 가져올 곳' }).getByText('확정한 전사').click();
  await expect(page.getByLabel(/의 영역 1 정답/)).toHaveCount(0);
  await expect(create(page)).toBeDisabled();
});

test('A2 직접 입력으로 돌아오면 두 정답이 그대로 남는다', async ({ page }) => {
  await answers(page);
  const source = page.getByRole('radiogroup', { name: '정답을 가져올 곳' });
  await source.getByText('확정한 전사').click();
  await expect(create(page)).toBeDisabled();
  await source.getByText('직접 입력').click();
  await expect(page.getByLabel(/의 영역 1 정답/)).toHaveValue('LEFT');
  await expect(page.getByLabel(/의 영역 2 정답/)).toHaveValue('RIGHT');
  await expect(create(page)).toBeEnabled();
});

test('A3 사진을 바꿨다가 돌아와도 수정 중인 전사를 보존한다', async ({ page }) => {
  await answers(page);
  await result(page);
  const input = page.getByLabel('영역 1 전사');
  await expect(input).toHaveValue('LEFT');
  await input.fill('EDIT');
  const photo = page.locator('#tr-photo');
  await photo.selectOption({ index: 1 });
  await expect(input).toHaveValue('');
  await photo.selectOption({ index: 0 });
  await expect(input).toBeVisible();
  const value = await input.inputValue();
  expect(value).toBe('EDIT');
});

test('A4 참조 사진을 바꾼 뒤 지난 사진의 검출 제안은 채택할 수 없다', async ({ page }) => {
  await reading(page);
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).click();
  await expect(page.getByText('KA-387600', { exact: true })).toBeVisible();
  const second = page.locator('.photo-strip button').nth(1);
  await second.click();
  await expect(second).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByText('KA-387600', { exact: true })).toHaveCount(0);
  await expect(page.locator('.region-box')).toHaveCount(0);
});

test('A4 이전 사진의 검출 응답이 늦게 와도 다시 나타나지 않는다', async ({ page }) => {
  await reading(page);
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now() + 1500));
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).dispatchEvent('click');
  await page.locator('.photo-strip button').nth(1).dispatchEvent('click');
  await page.clock.runFor(500);
  await page.locator('.photo-strip button').first().dispatchEvent('click');
  await page.clock.runFor(500);
  await expect(page.getByText('KA-387600', { exact: true })).toHaveCount(0);
});

test('B4 리더 추가 학습이 대기 중이면 측정하지 않은 진척률을 표시하지 않는다', async ({ page }) => {
  await answers(page);
  await create(page).click();
  await expect(page.getByRole('heading', { name: '리더를 만들었습니다' })).toBeVisible();
  const tune = page.getByRole('region', { name: '추가 학습' });
  await tune.getByLabel('학습 횟수').fill('30');
  await tune.getByRole('button', { name: '추가 학습 시작' }).click();
  await expect(tune.getByText(/대기 중입니다|학습하는 중입니다/)).toBeVisible();
  const value = await tune
    .locator('[role=progressbar]')
    .evaluateAll((nodes) => nodes.map((node) => node.getAttribute('aria-valuenow')));
  expect(value).toEqual([null]);
});

test('C4 검출 제안 채택을 되돌리면 다시 채택할 수 있다', async ({ page }) => {
  await reading(page);
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).click();
  const proposal = page.getByText('KA-387600', { exact: true }).locator('xpath=ancestor::li');
  await proposal.getByRole('button', { name: '영역으로 채택' }).click();
  const boxes = page.locator('.region-box:not(.proposal)');
  await expect(boxes).toHaveCount(1);
  await page.keyboard.press('Control+z');
  await expect(boxes).toHaveCount(0);
  const button = proposal.getByRole('button');
  await expect(button).toBeEnabled();
  await page.keyboard.press('Control+y');
  await expect(boxes).toHaveCount(1);
  await expect(button).toBeDisabled();
});

test('D1 키보드로 영역 하나를 삭제한 뒤에도 편집기에 초점이 남는다', async ({ page }) => {
  await reading(page);
  await drag(page, 0.05, 0.15, 0.45, 0.45);
  await drag(page, 0.55, 0.55, 0.95, 0.85);
  const boxes = page.locator('.region-box:not(.proposal)');
  await expect(boxes).toHaveCount(2);
  await boxes.first().focus();
  await page.keyboard.press('?');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Control+z');
  await page.keyboard.press('Escape');
  await expect(boxes).toHaveCount(2);
  await expect(boxes.first()).toBeFocused();
  await page.keyboard.press('Delete');
  await expect(boxes).toHaveCount(1);
  await expect(boxes.first()).toBeFocused();
  await page.keyboard.press('Backspace');
  await expect(boxes).toHaveCount(0);
  await expect(page.getByRole('application', { name: /참조 사진 위의 영역 편집/ })).toBeFocused();
});

test('A3 다른 전사가 저장되면 두 값을 비교하고 내 입력을 새 판에 저장한다', async ({ page }) => {
  await answers(page);
  await result(page);
  const input = page.getByLabel('영역 1 전사');
  await input.fill('MINE');
  const id = await page.locator('#tr-photo').inputValue();
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'CSV 파일 고르기' }).click();
  await (
    await chooser
  ).setFiles({
    name: 't.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(`photoId,region,text,revision\n${id},1,OTHER,1\n${id},2,RIGHT,1\n`),
  });
  await expect(page.getByText('임시 저장: OTHER · RIGHT')).toBeVisible();
  await expect(input).toHaveValue('MINE');
  const save = page.getByRole('button', { name: '임시 저장', exact: true });
  await expect(save).toBeDisabled();
  await page.getByRole('button', { name: '내 입력 유지 후 계속 편집' }).click();
  await save.click();
  await expect(page.getByText('임시 저장: MINE · RIGHT')).toBeVisible();
});

test('D15 저장 도중 더 입력하고 다른 화면을 봐도 새 수정 번호로 저장한다', async ({ page }) => {
  await openFaultApp(page, '/?fake=fast');
  await answers(page);
  await result(page);
  await page.evaluate(() => {
    const site = window.runFaults.api.site!;
    const save = site.saveTranscript;
    site.saveTranscript = async (...args) => {
      site.saveTranscript = save;
      await new Promise<void>((resolve) =>
        window.addEventListener('release-save', () => resolve(), { once: true }),
      );
      return save(...args);
    };
  });
  const input = page.getByLabel('영역 1 전사');
  const save = page.getByRole('button', { name: '임시 저장', exact: true });
  await input.fill('SENT');
  await save.click();
  await expect(page.getByRole('button', { name: '저장하는 중…' })).toBeVisible();
  await input.fill('LATER');
  await page.evaluate(() => window.dispatchEvent(new Event('release-save')));
  await expect(page.getByText('임시 저장: SENT · RIGHT')).toBeVisible();
  await expect(page.getByText('임시 저장했습니다.', { exact: true })).toHaveCount(0);
  await expect(page.getByText('저장하지 않은 전사가 있습니다.')).toBeVisible();
  await page.goBack();
  await expect(create(page)).toBeVisible();
  await page.goForward();
  await expect(input).toHaveValue('LATER');
  await save.click();
  await expect(page.getByText('임시 저장: LATER · RIGHT')).toBeVisible();
  await expect(page.getByText('임시 저장했습니다.', { exact: true })).toBeVisible();
});

test('A2 참조 사진의 모든 전사를 확정한 리더에서만 정답을 가져온다', async ({ page }) => {
  await answers(page);
  await result(page);
  const choose = async () => {
    await page.goBack();
    const source = page.getByRole('radiogroup', { name: '정답을 가져올 곳' });
    await source.getByText('확정한 전사').click();
    await page.locator('#transcript-model').selectOption({ index: 1 });
  };
  await choose();
  await expect(page.getByText(/영역 2개 중 0개 전사 확정/)).toBeVisible();
  await expect(create(page)).toBeDisabled();
  await page.goForward();
  await page.getByRole('button', { name: '확정', exact: true }).click();
  await expect(page.getByText('확정한 전사: LEFT · RIGHT')).toBeVisible();
  await choose();
  await expect(page.getByText(/영역 2개 중 2개 전사 확정/)).toBeVisible();
  await create(page).click();
  await expect(page.getByRole('heading', { name: '리더를 만들었습니다' })).toBeVisible();
});

test('A3 한 글자씩 빠르게 입력한 전사를 빠짐없이 저장한다', async ({ page }) => {
  await answers(page);
  await result(page);
  const field = page.getByLabel('영역 1 전사');
  await field.fill('');
  await expect(field).toHaveValue('');
  await field.pressSequentially('ABCDEFGHIJKLMNO');
  await expect(field).toHaveValue('ABCDEFGHIJKLMNO');
  await page.getByRole('button', { name: '임시 저장', exact: true }).click();
  await expect(page.getByText('임시 저장: ABCDEFGHIJKLMNO · RIGHT')).toBeVisible();
});
