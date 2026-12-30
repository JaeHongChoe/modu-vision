import { resultInspection } from './result-actions';
import { expect, test } from '@playwright/test';

// 샘플 여정: 시작 → 사진과 이름표 → 만들기 → 결과 확인 → 폴더 검사.
// ?fake=fast 는 가짜 어댑터의 시간을 10배 빠르게 한다.
test('샘플로 시작해서 검사 실행까지 끝까지 간다', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 1. 시작
  await page.goto('/?fake=fast&record=ending-holds');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  // 프로젝트 이름 바꾸기와 삭제 (삭제는 영구 삭제를 분명히 말한다).
  // 프로젝트가 다섯 개 이하라서 이어하기에 모두 나온다 (접힘 없음).
  await expect(
    page
      .locator('section[aria-labelledby="home-resume"]')
      .getByRole('button', { name: /모두 보기/ }),
  ).toHaveCount(0);
  await page.getByRole('button', { name: "'포장 부품 종류' 더보기" }).click();
  await page.getByRole('menuitem', { name: '이름 변경' }).click();
  await page.getByLabel("'포장 부품 종류'의 새 이름").fill('포장 부품');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText("프로젝트 이름을 '포장 부품'으로 변경했습니다.")).toBeVisible();
  await page.getByRole('button', { name: "'포장 부품' 더보기" }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    '영구적으로 삭제되며 복구할 수 없습니다',
  );
  await expect(page.getByRole('alertdialog')).toContainText('같은 사진의 합격을 보류한 기록 3건');
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(page.locator('.recent-row', { hasText: '포장 부품' })).toHaveCount(0);
  await page.getByRole('button', { name: '샘플로 시작' }).click();

  // 2. 사진과 이름표
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  // 서버의 샘플처럼 양품 12 · 불량 12장, 모두 이름표가 있고 양품 이름표가 정해져 있어 경고가 없다
  await expect(page.getByLabel('양품 이름표')).toHaveValue('양품');
  await expect(page.getByText('모든 사진에 이름표가 있습니다.')).toBeVisible();
  const checks = page.getByRole('complementary', { name: '자동 점검' });
  await expect(checks).toContainText('학습을 막는 문제를 찾지 못했습니다');
  await expect(checks).not.toContainText('권장합니다');
  await expect(checks).not.toContainText('중복');
  await expect(checks).not.toContainText('차이가 큽니다');
  await expect(page.getByText('사진 24장 · 이름표 2개로 학습할 수 있습니다.')).toBeVisible();
  await page.getByRole('button', { name: /다음: 학습/ }).click();

  // 3. 만들기
  await expect(page).toHaveURL(/\/train$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await expect(page.getByRole('button', { name: '학습 중지' })).toBeVisible();

  // 4. 결과 확인 (끝나면 저절로 넘어온다)
  await expect(page).toHaveURL(/\/result$/, { timeout: 20_000 });
  await expect(page.locator('[data-figure="miss"]')).toHaveText('불량 1장을 놓쳤습니다.');
  await expect(page.getByTestId('stored-summary')).toHaveText(
    '시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출',
  );
  await expect(page.getByTestId('stored-summary')).toBeInViewport();
  await expect(page.getByText('오판정 사진', { exact: false }).first()).toBeVisible();
  await page.getByRole('button', { name: '예시 사진 2로 판정' }).click();
  await expect(page.locator('.vbadge')).toHaveText('불합격');
  // 자동 합격 보류 중이라 폴더 검사는 권하는 일(주 단추)이 아니다
  await (await resultInspection(page)).click();

  // 5. 폴더 검사 (현장 적용): 시작 → 끝난 뒤에도 재검이 남으면 끝났다고 하지 않는다
  await expect(page).toHaveURL(/\/operate\/inspect$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );

  expect(errors).toEqual([]);
});
