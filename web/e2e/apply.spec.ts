import { expect, test, type Locator, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

/** 한 장씩 확인에서 점수가 없는 사진(처리 실패, 몇 장인지는 처리 시점에 따라 다르다)을 지나 목표 번호까지 넘긴다 */
async function stepTo(page: Page, heading: Locator, no: string) {
  for (let i = 0; i < 4 && !(await heading.innerText()).includes(no); i++)
    await page.keyboard.press('ArrowRight');
  await expect(heading).toContainText(no);
}

// 영역 분할(마스크 편집·결과), 폴더 검사(현장 적용), 모델 패키지. 가짜 어댑터 위에서 돈다.
// ?fake=fast 는 가짜 어댑터의 시간을 10배 빠르게 한다.

async function segmentationProject(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(
    page.getByRole('heading', { name: '사진 폴더를 여기에 끌어다 놓으십시오' }),
  ).toBeVisible();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toBeVisible({
    timeout: 15_000,
  });
}

const stage = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });

async function ready(page: Page) {
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
}

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('편집 영역이 없습니다');
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * ((from[0] + to[0]) / 2), box.y + box.height * to[1], {
    steps: 4,
  });
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 4 });
  await page.mouse.up();
}

test('마스크 편집: 칠하고, 되돌리고, 다각형·사각형·지우개와 키보드로 그리고, 저장하면 확인한 사진이 늘어난다', async ({
  page,
}) => {
  await segmentationProject(page);
  await expect(page.getByText('확인한 사진 10 / 14장')).toBeVisible();
  // 아직 확인하지 않은 사진(11번째)으로 간다
  await page.getByRole('button', { name: /IMG_011/ }).click();
  await ready(page);
  await expect(page.getByText('확인 전', { exact: true })).toBeVisible();
  await expect(page.getByText('칠한 영역이 없습니다.')).toBeVisible();

  // 브러시: 종류 1번 키, B 키
  await stage(page).focus();
  await page.keyboard.press('1');
  await expect(page.getByRole('button', { name: '균열 (1번 키)' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.keyboard.press('b');
  await expect(page.getByRole('radio', { name: '브러시' })).toBeChecked();
  await drag(page, [0.2, 0.3], [0.5, 0.4]);
  await expect(page.getByText(/저장 전 1획/)).toBeVisible();
  await expect(page.getByText('칠한 종류: 균열')).toBeVisible();

  // 되돌리기와 다시 실행
  await page.keyboard.press('Control+z');
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: '다시 실행' })).toBeEnabled();
  await page.keyboard.press('Control+Shift+z');
  await expect(page.getByText(/저장 전 1획/)).toBeVisible();

  // 사각형
  await page.keyboard.press('r');
  await drag(page, [0.6, 0.6], [0.8, 0.8]);
  await expect(page.getByText(/저장 전 2획/)).toBeVisible();

  // 다각형: 세 점을 누르고 Enter로 닫는다
  await page.keyboard.press('p');
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('편집 영역이 없습니다');
  for (const [x, y] of [
    [0.1, 0.7],
    [0.3, 0.7],
    [0.2, 0.9],
  ] as const)
    await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
  await page.keyboard.press('Enter');
  await expect(page.getByText(/저장 전 3획/)).toBeVisible();

  // 지우개
  await page.keyboard.press('e');
  await drag(page, [0.2, 0.3], [0.3, 0.3]);
  await expect(page.getByText(/저장 전 4획/)).toBeVisible();

  // 키보드로 찍기: 방향키로 십자 표시를 옮기고 Space
  await page.keyboard.press('b');
  await stage(page).focus();
  await page.keyboard.press('Space'); // 십자 표시를 나타낸다
  await page.keyboard.press('ArrowRight');
  await expect(page.getByText(/십자 표시 위치 \d+, \d+/)).toBeVisible();
  await page.keyboard.press('Space');
  await expect(page.getByText(/저장 전 5획/)).toBeVisible();

  // 확대·맞춤 (공용 사진 보기: 배율은 원본 픽셀 기준)
  const zoom = page.locator('.zs-zoom');
  const fitted = await zoom.innerText();
  await page.getByRole('button', { name: '확대' }).click();
  await expect(zoom).not.toHaveText(fitted);
  await page.getByRole('button', { name: '맞춤' }).click();
  await expect(zoom).toHaveText(fitted);

  // 저장
  await page.keyboard.press('Control+s');
  await expect(page.getByText('저장했습니다.')).toBeVisible();
  await expect(page.getByText('확인한 사진 10 / 14장')).toBeVisible();
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
  await expect(page.getByText('확인 전', { exact: true })).toBeVisible();
  // 저장은 확인이 아니다. C로 확인하면 다음 사진이 열리므로 돌아와 상태를 본다.
  await page.keyboard.press('c');
  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();
  await page.keyboard.press('[');
  await expect(page.getByText('확인됨', { exact: true })).toBeVisible();
});

test('불량 없음으로 저장하고, 저장하지 않은 변경은 사진을 옮길 때 저장한다', async ({ page }) => {
  await segmentationProject(page);
  await page.getByRole('button', { name: /IMG_012/ }).click();
  await ready(page);
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  // 시험용 그림은 마스크보다 작아서 원본 해상도로 본 면적이 없다.
  const noDefect = page.getByRole('button', { name: '불량 없음으로 저장' });
  await noDefect.click();
  await expect(page.locator('.reduced-photo')).toContainText('한 번 더 누르십시오.');
  await expect(page.getByText('확인한 사진 10 / 14장')).toBeVisible();
  await page.waitForTimeout(1100);
  await noDefect.click();
  await expect(
    page.getByText('12번 사진을 불량 없음으로 표시했습니다.', { exact: true }),
  ).toBeVisible();
  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();

  await page.getByRole('button', { name: /IMG_014/ }).click();
  await ready(page);
  await stage(page).focus();
  await page.keyboard.press('1');
  await page.keyboard.press('b');
  await drag(page, [0.3, 0.3], [0.6, 0.5]);
  await expect(page.getByText(/사진을 옮기면 변경을 저장합니다/)).toBeVisible();
  await page.keyboard.press('PageUp');
  await expect(page.getByText(/^14번 사진은 영역이 저장되었고 확인 전입니다/)).toBeVisible();
  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();
  await page.getByRole('button', { name: '14번 사진 열기' }).click();
  await ready(page);
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect(page.getByText('확인한 사진 12 / 14장')).toBeVisible();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page).toHaveURL(/\/train$/);
  await expect(page.locator('.toast')).toHaveCount(0, { timeout: 800 });
});

test('결과: 놓친 불량이 먼저이고 자동 합격 보류를 알리며, 정답 마스크와 놓친 영역을 겹쳐 보고 기준을 바꾼다', async ({
  page,
}) => {
  await segmentationProject(page);
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await page.waitForURL(/\/result$/, { timeout: 20_000 });
  await expect(page.locator('.verdict-hero')).toContainText('시험 불량');
  await expect(
    page.getByRole('status').filter({ hasText: '모델 학습이 완료되었습니다.' }),
  ).toHaveCount(1);
  await expect(page.locator('.toast')).toHaveCount(0, { timeout: 800 });
  await expect(page.getByText('자동 합격 보류 중', { exact: true })).toBeVisible();
  await expect(
    page.getByText(/따로 둔 시험의 불량 중 판정 기준으로는 합격인 사진이 있습니다/),
  ).toBeVisible();
  await page.locator('summary', { hasText: '종류별 표, 사진별 판정과 판정 기준' }).click();
  await expect(
    page.getByRole('heading', {
      level: 2,
      name: '평가 사진 8장 (시험 6장 · 검증 2장)',
      exact: true,
    }),
  ).toBeVisible();
  // 묶음 순서: 놓친 불량 → 재검 → 과검출
  const titles = await page.locator('.wrong-group h3').allInnerTexts();
  expect(titles[0]).toContain('놓친 불량');
  // 불량 종류별 결과 표
  await expect(page.getByRole('table', { name: '불량 종류별 따로 둔 시험 결과' })).toBeVisible();

  // 크게 보기: 정답 마스크, 놓친 영역, 잘못 표시한 영역을 켜고 끈다
  await page.locator('button.ph-zoom').first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('checkbox', { name: /정답 영역/ })).toBeChecked();
  await dialog.getByRole('checkbox', { name: /놓친 영역/ }).uncheck();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);

  // 기준: 막대를 옮기면 미리 보기 문장이 바뀌고, 저장하면 알린다
  const slider = page.getByRole('slider', { name: '불합격 기준 (영역 확률)' });
  await expect(page.getByText(/놓친 불량, 재검, 과검출 순서로/)).toBeVisible();
  const criteria = page.locator('.threshold-card');
  await slider.fill('30');
  await expect(criteria).toContainText('30% 이상은 불합격, 30% 미만은 합격 후보입니다.');
  await expect(criteria).not.toContainText('30% 이상은 재검');
  await slider.fill('90');
  await expect(criteria).toContainText('70% 이상 90% 미만은 재검, 70% 미만은 합격 후보입니다.');
  await expect(criteria).toContainText('비운영 검사이면 합격 후보도 재검합니다.');
  await expect(page.getByText(/이 기준을 시험 사진에 적용하면/)).toBeVisible();
  await page.getByRole('button', { name: '기준 저장' }).click();
  const change = page.getByRole('alertdialog', { name: '불합격 기준을 변경하시겠습니까?' });
  await expect(change).toContainText('합격 후보 범위가 넓어져 불량을 놓칠 수 있습니다.');
  await change.getByRole('button', { name: '취소' }).click();
  await expect(change).toBeHidden();
  await page.getByRole('button', { name: '기준 저장' }).click();
  await change.getByRole('button', { name: '변경한 기준 저장' }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();

  // 새 사진 판정: 모델이 찾은 영역
  await page.locator('#testdrop').getByRole('button', { name: '사진 선택' }).waitFor();
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.locator('#testdrop').getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles({
    name: 'x.png',
    mimeType: 'image/png',
    buffer: Buffer.from('x'.repeat(2000)),
  });
  await expect(page.locator('#testres .vbadge')).toBeVisible();
  await expect(page.locator('#testres')).toContainText('모델이 찾은 영역');
  const single = page.locator('#testres').getByRole('button', { name: /크게 보기$/ });
  await single.press('Enter');
  await expect(dialog.locator('.lb-help')).toHaveText('Esc 닫기 · ? 모든 단축키');
  await expect(dialog.locator('.lb-nav, .lb-pos')).toHaveCount(0);
  await expect(dialog.getByRole('button', { name: '100%' })).toBeVisible();
  await page.keyboard.press('?');
  const sheet = page.getByRole('dialog', { name: '단축키' });
  await expect(sheet).toContainText('화면에 맞춤');
  await expect(sheet).not.toContainText(/이전·다음 사진|처음·마지막 사진/);
  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await expect(dialog.locator(':focus')).toHaveCount(1);
  await page.keyboard.press('Escape');
  await expect(single).toBeFocused();

  // 현장 적용: 이 장면의 모델은 검증 영역을 찾지 못해 제목이 검사하지 말라고 한다.
  // 그래서 폴더 검사는 두지 않고 다음 할 일 한 문장만 둔다. 모델 패키지는 운영 → 모델에 있다
  // (서버가 분할 좌표 모듈을 담은 패키지를 만든다).
  await expect(page.locator('.verdict-hero')).toContainText('하나도 찾지 못했습니다');
  const use = page.locator('.usebar');
  await expect(use).toContainText('이 모델로 검사하지 마십시오');
  await expect(page.getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(0);
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await expect(page.getByRole('button', { name: '모델 패키지' })).toHaveCount(0);
  await expect(page.getByText(/패키지 내보내기는 아직 제공하지 않습니다/)).toHaveCount(0);
  await page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '운영', exact: true })
    .click();
  await page
    .getByRole('navigation', { name: '운영 묶음' })
    .getByRole('link', { name: '모델', exact: true })
    .click();
  await expect(page.getByRole('link', { name: '모델 패키지' })).toBeVisible();
});

test.describe('폴더 검사', () => {
  test('시작 → 끝난 뒤에도 재검이 남으면 끝났다고 하지 않고 → 재검을 한 장씩 확정하면 끝난다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
    // 판정 기준을 고르는 막대는 이 화면에 없다
    await expect(page.getByRole('slider')).toHaveCount(0);
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
      { timeout: 15_000 },
    );
    // 합격 수만으로 끝난 것으로 읽히지 않는다: 재검 대기와 확인 필요가 먼저 보인다
    const counts = page.getByRole('group', { name: '판정별 사진 수' });
    const waiting = counts.locator('.c').filter({ hasText: '확인 대기' });
    await expect(waiting.locator('span')).toHaveText('확인 대기');
    await expect(waiting).toHaveText('확인 대기 8장');
    // 불합격과 재검이 먼저: 기본 필터는 확인 필요
    const first = page.locator('table.run-table tbody tr').first();
    await expect(first).toContainText('재검');
    // 처리하지 못한 사진은 합격이 아니라 재검이다 (이유를 말한다)
    await expect(page.getByText('모델이 이 사진을 처리하지 못했습니다.').first()).toBeVisible();
    // 이 검사가 쓴 판정 기준: 서버가 접수 때 기록한 값과 출처·시각 (확인할 사진이 남아 있어 접혀 있다)
    await page.locator('details.run-fold > summary').first().click();
    await expect(page.getByRole('heading', { name: '이 검사가 쓴 판정 기준' })).toBeVisible();
    await expect(
      page.getByText(/각 사진은 판정할 때의 운영 모델과 설정으로 판정합니다/),
    ).toBeVisible();
    await expect(page.getByText(/합격으로 예측한 사진: 확신도 60% 미만이면 재검/)).toBeVisible();
    // 판정으로 거르기
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    await expect(page.locator('table.run-table tbody tr').first()).toContainText('불합격');
    await page.getByRole('button', { name: '확인 시작', exact: true }).click();
    await expect(page.locator('.review-remaining')).toHaveText('남은 사진 8장');
    await expect(page.locator('.review h2')).toContainText('No. 13');
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: /^재검·불합격/ }).check({ force: true });
    // 결과 파일은 장수 아래에 보고서와 함께 있다
    await expect(page.getByRole('link', { name: '결과 파일(CSV) 내려받기' })).toHaveAttribute(
      'download',
      /\.csv$/,
    );

    // 한 장씩 확인: 첫 사진은 불량 가능성이 가장 높은 재검, 번호가 보인다
    await page.getByRole('button', { name: '확인 시작' }).click();
    const review = page.getByLabel('한 장씩 확인');
    await expect(review.getByRole('group', { name: '사진 넘기기' })).not.toContainText(
      /\d+ \/ \d+/,
    );
    await expect(review.getByLabel('처리 불가 사유')).toBeVisible();
    await expect(review.locator('.review-side')).not.toContainText('P 합격으로 확정');
    await page.keyboard.press('?');
    const shortcuts = page.getByRole('dialog', { name: /단축키/ });
    await expect(shortcuts).toContainText('이전·다음 사진');
    await expect(shortcuts).not.toContainText('불합격으로 확정');
    await page.keyboard.press('Escape');
    await expect(shortcuts).toBeHidden();
    // 서버 순서(order=defect): 점수가 없는 사진(13번, 처리 실패)이 먼저, 그다음 불량 가능성이 가장 높은 10번
    await expect(review.getByRole('heading')).toContainText('No. 13');
    await stepTo(page, review.getByRole('heading'), 'No. 10');
    // 키보드: 다음/이전, 확정 → 되돌리기 (다음은 그다음으로 의심이 큰 20번)
    await page.keyboard.press('ArrowRight');
    await expect(review.getByRole('heading')).toContainText('No. 20');
    await page.keyboard.press('ArrowLeft');
    await expect(review.getByRole('heading')).toContainText('No. 10');
    await expect(review.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    // 확정은 누른 즉시 서버에 기록된다 (모델이 불량으로 본 사진의 합격은 두 번). 되돌리기도 기록으로 남는다.
    await confirmKey(page, 'p');
    await confirmKey(page, 'Enter');
    await expect(page.getByText('합격으로 확정해 서버에 기록했습니다.')).toBeVisible();
    await page.keyboard.press('z');
    await expect(
      page.getByText(/확정을 되돌렸습니다\. 이 사진은 다시 재검 대기이며/).first(),
    ).toBeVisible();
    // 확정을 연달아 누르면 다음 재검으로 넘어가며 하나씩 기록된다 (처리하지 못한 사진은 합격으로 확정할 수 없어 불합격으로 확정한다)
    for (let i = 0; i < 8; i++) {
      const reason = review.getByLabel('처리 불가 사유');
      if (await reason.isVisible()) {
        await reason.fill('파일이 손상되어 다시 받습니다.');
        await review.getByRole('button', { name: '불합격으로 마감' }).click();
      } else {
        await expect(
          review.getByRole('button', { name: '불합격으로 확정', exact: true }),
        ).toBeEnabled();
        await confirmKey(page, 'f');
      }
      await page.waitForTimeout(200);
    }
    await expect(
      page.getByText(/(합격|불합격|처리 불가 마감)으로 확정해 서버에 기록했습니다\./).first(),
    ).toBeVisible({
      timeout: 10_000,
    });
    await expect(review.locator('.review-done')).toContainText(
      '모델이 불합격으로 본 사진 5장은 사람이 확인하지 않았습니다.',
    );
    await page.keyboard.press('Escape');
    // 마지막 확정까지 기록되면 비로소 끝났다고 한다
    await expect(review).toBeHidden();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사를 마쳤습니다', {
      timeout: 15_000,
    });
    // 끝난 검사에 기다리는 사진이 없으면 ‘확인 대기 0장’이라고 쓰지 않는다
    await expect(page.getByRole('group', { name: '판정별 사진 수' })).not.toContainText(
      '확인 대기',
    );
    await page.getByRole('radio', { name: '재검 0', exact: true }).check();
    const rows = page.locator('table.run-table tbody tr');
    await expect(page.getByText('이 판정의 사진이 없습니다.')).toBeVisible();
    await expect(rows).toHaveCount(0);
    const original = page.getByRole('checkbox', { name: '자동 판정으로 거르기' });
    await original.check();
    await expect(rows).toHaveCount(8);
    await expect(rows.first()).toContainText('불합격으로 확정');
    await original.uncheck();
    const rejected = page.getByRole('radio', { name: /^불합격 / });
    await rejected.check();
    const count = Number((await rejected.locator('..').innerText()).replace(/[^0-9]/g, ''));
    expect(count).toBeGreaterThanOrEqual(8);
    await expect(rows).toHaveCount(count);
  });

  test('자동 불합격은 두 번 눌러 합격으로 번복하거나 불합격으로 확정할 수 있다', async ({
    page,
  }) => {
    await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    const first = page.locator('table.run-table tbody tr').first();
    await expect(first).toContainText('자동 불합격');
    await first.getByRole('button').first().click();
    const review = page.getByLabel('한 장씩 확인');
    const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
    await pass.click();
    await expect(review.locator('#decide-armed-note')).toBeVisible();
    await expect(review.locator('.saved-mark')).toHaveCount(0);
    await pass.click();
    // 방금 확정한 사진 번호와 판정이 한 줄로 남고, 되돌리기는 그 줄에 하나만 있다 (같은 내용의 알림은 띄우지 않는다)
    await expect(review.locator('.review-last')).toContainText(
      /No\. \d+ · 합격으로 확정해 서버에 기록했습니다\./,
    );
    await expect(review.locator('.review-done')).toHaveCount(0);
    await expect(review.getByRole('button', { name: '확정 되돌리기' })).toHaveCount(1);
    await expect(page.locator('.toast')).toHaveCount(0);
    // 확정하면 다음 불합격이 열린다. 되돌리면 어떻게 되는지는 그 사진에 적혀 있다.
    await page.keyboard.press('[');
    await expect(
      review.getByText(/모델이 불합격으로 본 사진의 합격을 되돌리면 자동 불합격으로 돌아갑니다/),
    ).toBeVisible();
    await page.keyboard.press('z');
    await expect(
      page.getByText(/확정을 되돌렸습니다.*자동 판정으로 돌아갔으며/).first(),
    ).toBeVisible();
    await review.getByRole('button', { name: '목록으로' }).click();
    await first.getByRole('button').first().click();
    await review.getByRole('button', { name: '불합격으로 확정', exact: true }).click();
    await expect(page.getByText('불합격으로 확정해 서버에 기록했습니다.')).toBeVisible();
  });

  test('중지: 확인한 뒤 멈추고, 처리하지 못한 사진을 알린다', async ({ page }) => {
    await page.goto('/p/recent-screw/operate/inspect');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    await page.getByRole('button', { name: '검사 중지' }).click();
    await expect(page.getByRole('alertdialog')).toContainText('검사를 중지하시겠습니까?');
    await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 중지했', {
      timeout: 10_000,
    });
    await expect(page.getByText(/처리하지 못한 사진 \d+장/).first()).toBeVisible();
    await expect(page.getByText(/판정과 재검 목록에 포함되지 않습니다/)).toBeVisible();
    await expect(page.getByRole('button', { name: '새 검사 준비' })).toBeEnabled();
    await expect(page.getByText(/처리하지 못한 사진은 합격으로 세지 않고 재검/)).toHaveCount(0);
    // 기록에 남는다
    await page.getByRole('button', { name: '새 검사 준비' }).click();
    await expect(page).toHaveURL(/\/operate\/inspect$/);
  });

  test('모델이 없는 프로젝트는 시작할 수 없고 만들기로 안내한다', async ({ page }) => {
    await page.goto('/p/recent-parts/operate/inspect?fake=fast');
    await expect(page.getByText('학습을 마친 모델이 없습니다', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '학습으로 이동' })).toBeVisible();
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toHaveCount(0);
  });

  test('태블릿 폭에서 가로로 넘치지 않는다', async ({ page }) => {
    await page.setViewportSize({ width: 820, height: 1100 });
    await page.goto('/p/recent-screw/operate/inspect?fake=fast');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 마쳤', {
      timeout: 15_000,
    });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});

test.describe('모델 패키지', () => {
  test('만들고(만드는 중 → 준비됨), 내용·입력 규격·이용 안내를 보고, zip을 내려받는다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/operate/model/package?fake=fast');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 패키지');
    await expect(page.getByText(/패키지를 만들 때의 판정 기준/)).toBeVisible();
    // 보고서 단추는 위의 글에 붙지 않는다
    const note = (await page.locator('.page-head > .model-note').last().boundingBox())!;
    const report = page.locator('.page-head').getByRole('button', { name: /보고서/ });
    expect((await report.boundingBox())!.y - note.y - note.height).toBeGreaterThanOrEqual(12);
    await page.getByRole('button', { name: '패키지 만들기' }).click();
    await expect(page.getByText('서버가 패키지를 만드는 중입니다…')).toBeVisible();
    await expect(page.getByRole('heading', { name: '패키지를 만들었습니다' })).toBeVisible();
    const files = page.getByRole('table', { name: '패키지에 들어 있는 파일' });
    await expect(files).toContainText('model.onnx');
    await expect(files).toContainText('metadata.json');
    await expect(files).toContainText('LICENCE.txt');
    await expect(page.getByText('224 × 224 픽셀')).toBeVisible();
    await expect(page.getByText('0: 양품 · 1: 불량')).toBeVisible();
    await expect(page.getByText('60% (패키지를 만들 때의 값)')).toBeVisible();
    await expect(page.locator('.package-ready')).toContainText('‘다시 만들기’를 누르십시오.');
    await expect(page.locator('.package')).not.toContainText('내려받은 순간의 값');
    await expect(page.locator('pre.licence')).toContainText('가중치 이용 안내');
    await expect(page.getByText(/이용 허락을 뜻하지 않습니다/)).toBeVisible();
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('link', { name: 'zip 내려받기' }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/\.zip$/);
    expect(await download.failure()).toBeNull();
    await expect(
      page.getByText('브라우저에 내려받기를 요청했습니다. 저장한 파일을 확인하십시오.'),
    ).toBeVisible();
    await expect(page.getByText('내려받았습니다.', { exact: true })).toHaveCount(0);
  });

  test('실패하면 서버가 알려 준 이유를 formal 문장으로 보이고 다시 시도할 수 있다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/operate/model/package?fake=fast,package-fail');
    await page.getByRole('button', { name: '패키지 만들기' }).click();
    const alert = page.getByRole('alert');
    await expect(alert).toContainText('패키지를 만들지 못했습니다');
    await expect(alert).toContainText('내보낼 수 없습니다');
    await expect(alert.getByRole('button', { name: '다시 시도' })).toBeVisible();
  });

  test('만드는 도중 취소할 수 있다', async ({ page }) => {
    await page.goto('/p/recent-screw/operate/model/package');
    await page.getByRole('button', { name: '패키지 만들기' }).click();
    await page.getByRole('button', { name: '취소' }).click();
    await expect(page.getByText('패키지 만들기를 취소했습니다.')).toBeVisible();
    await expect(page.getByRole('button', { name: '패키지 만들기' })).toBeVisible();
  });

  test('모델이 없으면 만들 수 없다고 안내한다', async ({ page }) => {
    await page.goto('/p/recent-parts/operate/model/package?fake=fast');
    await expect(page.getByText('학습을 마친 모델이 없습니다', { exact: true })).toBeVisible();
    await expect(page.getByText(/학습을 마친 모델이 없습니다/)).toHaveCount(1);
    await expect(page.getByRole('button', { name: '학습으로 이동' })).toBeVisible();
  });

  test('검사자는 패키지에 쓸 모델이 없을 때 학습을 요청할 사람을 확인한다', async ({ page }) => {
    await page.goto('/p/recent-parts/operate/model/package?fake=fast&role=inspector');
    await expect(page.getByText(/품질 담당자에게 모델 학습을 요청하십시오/)).toBeVisible();
    await expect(page.locator('#main')).not.toContainText('운영 모델 지정을 요청하십시오');
    await expect(page.getByText(/학습을 마친 모델이 없습니다/)).toHaveCount(1);
    await expect(page.getByText(/학습으로 이동|사진과 이름표로 이동/)).toHaveCount(0);
    await expect(page.getByRole('button', { name: '패키지 만들기' })).toHaveCount(0);
  });
});
