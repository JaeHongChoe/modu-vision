import { expect, test, type Page } from '@playwright/test';

// 모델이 본 곳 (분류): 결과 화면의 오판정 목록과 크게 보기, 재검 화면. 가짜 어댑터 위에서 돈다.
// 표시는 판정을 돕는 그림일 뿐이므로 켜고 꺼도 판정·사진 순서·확정 단추가 그대로여야 한다.

const NOTE = '이 표시는 모델이 본 곳이며, 불량의 위치가 아닙니다.';
const LIST_LINE =
  '모델이 양품으로 답한 사진은 목록에 표시하지 않으며, 크게 보기에서 켤 수 있습니다.';
const GOOD_TARGET =
  '모델의 답 ‘양품’에 기여한 곳만 표시합니다. 불량이 다른 곳에 있을 수 있으므로 사진 전체를 확인하십시오.';

/** 샘플로 시작해 학습을 마친 결과 화면까지 (시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출) */
async function sampleResult(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.locator('[data-figure="miss"]')).toHaveText('불량 1장을 놓쳤습니다.');
  await expect(page.getByTestId('stored-summary')).toHaveText(
    '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
  );
  await expect(page.getByTestId('stored-summary')).toBeInViewport();
}

test.describe('모델이 본 곳', () => {
  test('결과 화면: 모델이 양품으로 답한 사진은 목록에 그리지 않고 크게 보기에서도 꺼진 채 열리며, 지도가 없는 사진은 이유만 보인다', async ({
    page,
  }) => {
    await sampleResult(page);
    const listToggle = page.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' });
    await expect(listToggle).not.toBeChecked();
    await expect(page.getByText(NOTE)).toBeVisible();
    await expect(page.getByText(LIST_LINE)).toHaveCount(1);
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);
    await listToggle.check();
    // 첫째 사진은 놓친 불량(양품이라는 답)이라 그리지 않는다. 둘째 사진은 불량이라는 답이지만 지도가 없다.
    const missed = page.locator('.wrong-group.missed .ph-zoom');
    const falseAlarm = page.locator('.wrong-group.falseAlarm .ph-zoom');
    await expect(falseAlarm.getByText('표시 없음')).toHaveCount(1);
    await expect(missed).toHaveCount(1);
    await expect(missed.getByText('표시 없음')).toHaveCount(0);
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);
    await listToggle.uncheck();
    await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);

    await page.locator('.wrong .ph-zoom').first().click();
    const dialog = page.getByRole('dialog');
    const toggle = dialog.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    const layer = dialog.getByRole('img', { name: '모델이 본 곳' });
    // 양품으로 답한 사진은 꺼진 채 열린다.
    await expect(toggle).not.toBeChecked();
    await expect(dialog.getByText(NOTE)).toBeVisible();
    await expect(layer).toHaveCount(0);
    await toggle.check();
    await expect(layer).toBeVisible();
    // 켜면 어느 답의 근거인지와 사진 전체를 보라는 안내가 지도와 함께 보인다.
    await expect(dialog.getByText(GOOD_TARGET)).toBeVisible();
    // 진하기는 이상 영역 표시와 같은 조절이다.
    await expect(dialog.getByRole('slider', { name: /표시 진하기/ })).toBeEnabled();
    await toggle.uncheck();
    await expect(layer).toHaveCount(0);
    // 끈 동안에는 조절할 것이 없으므로 막대도 없다
    await expect(dialog.getByRole('slider', { name: /표시 진하기/ })).toHaveCount(0);
    await toggle.check();
    await expect(layer).toBeVisible();

    // 단추에 초점이 있으면 화살표 키는 단추의 것이므로 다음 사진 단추로 넘긴다.
    // 양품으로 답한 사진에서 켠 상태는 불량으로 답한 다음 사진으로도 이어지지 않는다.
    await dialog.getByRole('button', { name: '다음 사진' }).click();
    await expect(toggle).not.toBeChecked();
    await toggle.check();
    await expect(
      dialog.getByText('이 사진에는 판정 쪽으로 뚜렷하게 기여한 곳이 없습니다.'),
    ).toBeVisible();
    await expect(layer).toHaveCount(0);
    // 앞에서 켠 상태는 그 사진 한 장의 것이다. 돌아오면 다시 꺼져 있다.
    await dialog.getByRole('button', { name: '이전 사진' }).click();
    await expect(toggle).not.toBeChecked();
    await expect(layer).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(page.locator('[data-figure="miss"]')).toHaveText('불량 1장을 놓쳤습니다.');
    await expect(page.getByTestId('stored-summary')).toHaveText(
      '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
    );
  });

  test('결과 화면: 모델이 불량으로 답한 사진은 목록에 겹치고 크게 보기에서는 꺼진 채 열린다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
    await page.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' }).check();
    const thumb = page.locator('.wrong .explanation-thumb');
    await expect(thumb).toHaveCount(1);
    const photo = page.locator('.wrong .ph-zoom').first().locator('div img').first();
    await expect(thumb).toHaveCSS('object-fit', 'cover');
    await expect(photo).toHaveCSS('object-fit', 'cover');
    await expect(thumb).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    expect(await thumb.boundingBox()).toEqual(await photo.boundingBox());
    await page.locator('.wrong .ph-zoom').first().click();
    const dialog = page.getByRole('dialog');
    const toggle = dialog.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(toggle).not.toBeChecked();
    await expect(dialog.getByRole('img', { name: '모델이 본 곳' })).toHaveCount(0);
    await toggle.check();
    await expect(dialog.getByRole('img', { name: '모델이 본 곳' })).toBeVisible();
    await expect(dialog.getByText(/^모델의 답 ‘불량’에 기여한 곳만 표시합니다/)).toBeVisible();
  });

  test('재검 화면: 불량으로 답한 사진도 꺼진 채 열리고, 켜고 꺼도 사진 번호와 확정 단추가 그대로다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
      { timeout: 15_000 },
    );
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    const heading = review.getByRole('heading');
    // 처리하지 못한 사진에는 지도가 없으므로 조절도 없다.
    await expect(heading).toContainText('No. 13');
    await expect(review.getByRole('checkbox', { name: '모델이 본 곳 표시' })).toHaveCount(0);
    for (let i = 0; i < 4 && !(await heading.innerText()).includes('No. 10'); i++)
      await page.keyboard.press('ArrowRight');
    await expect(heading).toContainText('No. 10');

    const toggle = review.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(toggle).not.toBeChecked();
    await expect(review.locator('.explanation-layer')).toHaveCount(0);
    const layer = review.locator('.review-image img.explanation-layer');
    await expect(toggle).not.toBeChecked();
    await expect(layer).toHaveCount(0);
    await expect(review.getByText(NOTE)).toBeInViewport({ ratio: 1 });
    await toggle.check();
    await expect(layer).toBeVisible();
    await expect(review.getByText(/^모델의 답 ‘.+’에 기여한 곳만 표시합니다/)).toBeVisible();
    const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
    await expect(pass).toBeEnabled();
    if (process.env.SB_SHOTS)
      await page.screenshot({ path: process.env.SB_SHOTS + '/map-1366.png' });
    const verdict = await review.locator('.review-verdict').innerText();

    await toggle.uncheck();
    await expect(layer).toHaveCount(0);
    await expect(heading).toContainText('No. 10');
    await expect(pass).toBeEnabled();
    expect(await review.locator('.review-verdict').innerText()).toBe(verdict);
    await toggle.check();
    await expect(layer).toBeVisible();
    await expect(heading).toContainText('No. 10');
  });

  test('재검 화면: 모델의 답과 관계없이 다음 사진은 표시 없이 열린다', async ({ page }) => {
    const open = async () => {
      await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(
        '검사를 마쳤지만 확인할 사진이 남아 있습니다',
        { timeout: 15_000 },
      );
      await page.getByRole('button', { name: '확인 시작' }).click();
    };
    await open();
    const review = page.getByLabel('한 장씩 확인');
    const toggle = review.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    const layer = review.locator('.review-image img.explanation-layer');
    const heading = review.getByRole('heading');
    // 재검 사진을 차례로 열어 처음 상태를 지도 아래에 적힌 모델의 답과 맞춰 본다. 7의 배수에는 지도가 없다.
    const seen = { good: 0, defect: 0 };
    let last = '';
    for (let i = 0; i < 40; i++) {
      const title = await heading.innerText();
      if (title === last) break;
      last = title;
      if ((await toggle.count()) && Number(/No\. (\d+)/.exec(title)![1]) % 7) {
        const startedOn = await toggle.isChecked();
        await expect(layer).toHaveCount(startedOn ? 1 : 0);
        await toggle.check();
        await expect(layer).toBeVisible();
        const target = await review.getByText(/^모델의 답 ‘/).innerText();
        const good = target.includes(GOOD_TARGET);
        if (!good) expect(target).toContain('모델의 답 ‘불량’에');
        expect(startedOn).toBe(false);
        seen[good ? 'good' : 'defect'] += 1;
      }
      await review.locator('.zs-viewport').focus();
      await page.keyboard.press(']');
      await expect(heading)
        .not.toHaveText(title, { timeout: 500 })
        .catch(() => undefined);
    }
    expect(seen.good).toBeGreaterThan(1);
    expect(seen.defect).toBeGreaterThan(1);
    // 화면을 새로 열면 켠 상태가 남지 않는다.
    await open();
    for (let i = 0; i < 4 && !(await heading.innerText()).includes('No. 10'); i++)
      await page.keyboard.press('ArrowRight');
    await expect(heading).toContainText('No. 10');
    await expect(toggle).not.toBeChecked();
    await expect(layer).toHaveCount(0);
  });
});

test('결과 화면: 방향 정보를 다르게 읽은 평가는 사유와 다시 평가를 보이고, 다시 평가하면 안내가 없어진다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=turned-photos');
  const notice = page.getByTestId('evaluation-orientation');
  await expect(notice.getByRole('paragraph')).toHaveText(
    '평가 사진 중 방향 정보가 있는 3장을 검사와 다른 방향으로 읽어 이 평가의 수치는 검사 성능을 나타내지 않습니다. 다시 평가하면 검사가 보는 방향으로 수치를 계산합니다. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.',
  );
  await notice.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
  await expect(notice).toHaveCount(0);
  await expect(page.getByText('다시 평가한 기록 1건').first()).toBeAttached();
});

test('결과 화면: 학습 사진의 방향이 반영되지 않은 모델은 다시 평가해도 새 학습 안내가 남는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=fast&record=turned-training');
  const notice = page.getByTestId('evaluation-orientation');
  const training =
    '이 모델은 학습 사진 중 12장의 방향 정보가 반영되지 않은 상태로 학습되었습니다. 검사에서는 방향을 바로잡은 사진을 봅니다. 다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.';
  await expect(notice.getByRole('paragraph')).toHaveCount(2);
  await expect(notice.getByRole('paragraph').last()).toHaveText(training);
  await notice.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
  await expect(notice.getByRole('paragraph')).toHaveText([training]);
  await expect(notice.getByRole('button')).toHaveCount(0);
});
