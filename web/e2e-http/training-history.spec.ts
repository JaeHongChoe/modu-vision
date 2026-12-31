import { expect, test } from '@playwright/test';
import { confirmScratchStart, fixture } from './site-helpers';

async function seed() {
  const raw = await fixture('training_history_fixture');
  return (JSON.parse(raw) as { project: string }).project;
}

test('실패한 후보를 성능 비교에 넣지 않고, 세 번째 쪽의 이전 학습과 곡선까지 연다', async ({
  page,
}) => {
  const id = await seed();
  await page.goto(`/p/${id}/train/advanced/search`);
  await confirmScratchStart(page);
  const results = page.locator('.search-progress');
  await expect(results).toContainText('후보 2개 중 1개 학습 완료');
  await expect(results).toContainText('결과로 남은 후보');
  await expect(results).toContainText('후보 간 성능 차이는 알 수 없습니다.');
  await expect(results.getByRole('progressbar')).toHaveCount(0);
  await expect(results).not.toContainText('검증에서 고른 후보');
  await page.goto(`/p/${id}/train`);
  const table = page.locator('.training-history');
  const rows = table.locator('tbody tr');
  const earlier = table.getByRole('button', { name: '더 이전 학습' });
  const newer = table.getByRole('button', { name: '더 최근 학습' });
  await expect(rows).toHaveCount(20);
  const first = await rows.first().locator('td').first().innerText();
  const sameTime = await rows.nth(1).locator('td').first().innerText();
  await expect(rows.nth(2).locator('td').first()).toHaveText(sameTime);
  // 가장 최근 학습에 곡선이 없으면 칸이 접혀 있다
  // 고른 학습의 곡선은 이 칸 안에 같은 모양으로 들어 있다. 칸은 학습을 고르는 자리로 찾는다.
  const curves = page.locator('.curves-panel').filter({ has: page.locator('#curve-run') });
  await curves.waitFor();
  const closed = page.locator('details.curves-panel > summary');
  if (await closed.count()) {
    // 접힌 동안 사람에게 보이는 학습 곡선은 접기 한 줄뿐이다
    await expect(curves.getByTestId('training-curves')).toBeHidden();
    await closed.click();
  }
  const earlyChoices = page.getByRole('combobox', { name: '볼 학습' }).locator('option');
  await expect(earlyChoices).toHaveCount(20);
  const numbers = [];
  for (const index of [1, 2]) {
    const number = await rows
      .nth(index)
      .getByText(/^학습 번호 /)
      .innerText();
    numbers.push(number);
    await expect(earlyChoices.nth(index)).toContainText(number);
    await expect(earlyChoices.nth(index)).toContainText(sameTime);
  }
  expect(numbers.sort()).toEqual(['학습 번호 2', '학습 번호 3']);
  await expect(newer).toBeDisabled();
  const cut = /\/trainings\?.*before=/;
  await page.route(cut, (route) => route.abort());
  await earlier.click();
  await expect(table.getByRole('alert')).toContainText('학습 기록을 불러오지 못했습니다.');
  await expect(rows).toHaveCount(0);
  await page.unroute(cut);
  await table.getByRole('button', { name: '다시 시도' }).click();
  await expect(rows).toHaveCount(20);
  await expect(table.getByText('2쪽 · 최근 학습부터')).toBeFocused();
  await expect(rows.first()).not.toContainText(first);
  await earlier.click();
  await expect(rows).toHaveCount(12);
  await expect(earlier).toBeDisabled();
  await expect(rows.last()).toContainText('후보 2개 중 1개가 실패');
  const last = await rows.last().locator('td').first().innerText();
  const read = /\/jobs\/search_052$/;
  await page.route(read, (route) => route.abort());
  await rows.last().getByRole('button', { name: '실패한 후보 보기' }).click();
  await expect(table.getByRole('alert')).toContainText('후보별 학습 기록을 불러오지 못했습니다.');
  await page.unroute(read);
  await table.getByRole('button', { name: '다시 시도' }).click();
  const failures = table.getByRole('region', { name: '실패한 후보', exact: true });
  await expect(failures).toContainText('후보 2 분류 정밀형 · 입력 크기 320px');
  await expect(failures).toBeFocused();
  await expect(failures).toContainText('메모리가 부족했을 수 있습니다.');
  await expect(failures).toContainText('할 일 GPU 화면에서');
  await expect(failures.getByText('CUDA out of memory')).toBeHidden();
  await failures.getByText('자세한 내용 (관리자용)').click();
  await expect(failures.getByText('CUDA out of memory')).toBeVisible();
  await table.getByRole('button', { name: '실패한 후보 접기' }).click();
  await expect(failures).toHaveCount(0);
  await expect(rows).toHaveCount(12);
  const pick = curves.getByRole('combobox', { name: '볼 학습' });
  const back = curves.getByRole('button', { name: '더 이전 학습' });
  await expect(pick.locator('option')).toHaveCount(20);
  await back.click();
  await expect(curves).toContainText('2쪽');
  await back.click();
  await expect(pick.locator('option')).toHaveCount(12);
  await expect(pick.locator('option').last()).toContainText(last);
  await expect(rows.last()).toContainText('학습 번호 052');
  await expect(pick.locator('option').last()).toContainText('학습 번호 052');
  const chartQuery = /\/trainings\/search_052\/curves$/;
  await page.route(chartQuery, (route) => route.abort());
  await pick.selectOption({ index: 11 });
  await expect(pick).toHaveValue('search_052');
  await expect(curves.getByRole('alert')).toBeVisible();
  await page.unroute(chartQuery);
  await curves.getByRole('button', { name: '다시 시도' }).click();
  const chart = curves.getByTestId('training-curves');
  await expect(chart.getByTestId('curve-progress')).toHaveText('2회 중 2회 기록');
  await expect(chart).toBeFocused();
  await expect(chart.getByRole('slider')).toHaveCount(2);
  await expect(chart).not.toContainText('정밀도 -100%');
  const score = chart.getByRole('slider', { name: /검증 점수/ });
  await expect(score).toHaveAttribute('aria-valuetext', '2회차 · 정확도 99.99% 초과');
  await score.press('Home');
  await expect(score).toHaveAttribute('aria-valuetext', '1회차 · 정확도 0.01% 미만');
  await expect(chart.getByRole('slider', { name: /손실 그림/ })).toHaveAttribute(
    'aria-valuetext',
    '2회차 · 학습 손실 0.000001',
  );
  await chart.getByText('회차별 값을 표로 보기').nth(1).click();
  const scores = chart.locator('.cc-table').nth(1);
  await expect(scores).toContainText('99.99% 초과');
  await expect(scores).toContainText('0.01% 미만');
  const candidate = chart.getByRole('combobox', { name: '후보' });
  await candidate.selectOption({ index: 1 });
  await expect(chart).toContainText('학습이 실패하기 전까지의 기록');
  await expect(score).toHaveAttribute('aria-valuetext', '3회차 · 정확도 75%');
  await candidate.selectOption({ index: 0 });
  await expect(score).toHaveAttribute('aria-valuetext', '2회차 · 정확도 99.99% 초과');
  await newer.click();
  await expect(table).toContainText('2쪽');
  await newer.click();
  await expect(rows.first()).toContainText(first);
  await expect(pick).toHaveValue('search_052');
});
