import { expect, test } from '@playwright/test';

// 가짜 자료의 운영 추이·오늘 검사·결정 기록은 요일, 시각, 시간대에 따라 모양이 달라지지 않는다.
// 예전에는 일요일을 쉬는 날로 두어 일요일에는 오늘 수율이 없었고, 놓쳤을 불량이 일요일에 걸리는 화요일에는
// 그 한 장이 사라졌으며, 오늘의 결정 기록은 자정부터 5분에 한 건씩 생겨 자정 직후에는 없었다.
// 여기서는 브라우저의 시계와 시간대를 바꿔 같은 화면을 다시 본다.

test.describe('운영 현황을 연 채로 날짜가 바뀔 때', () => {
  test.use({ timezoneId: 'Asia/Seoul' });
  test('자정을 지나면 전날 마지막 라인 시각을 쓰지 않는다', async ({ page }) => {
    await page.clock.install({ time: new Date('2026-12-13T14:59:50Z') });
    await page.goto('/p/recent-screw/operate?fake=fast&record=today');
    const today = page.getByRole('region', { name: '오늘 검사' });
    const input = page.getByRole('region', { name: '입력' });
    await expect(today).toContainText('2026-12-13 00:00부터');
    await expect(input).toContainText('오늘 마지막 요청 23:59');
    await page.clock.fastForward(12_000);
    await expect(today).toContainText('2026-12-14 00:00부터');
    await expect(input).toContainText('오늘 마지막 요청 00:00');
    await expect(today.locator('.op-stats > div').first()).toContainText('230');
  });
});

const CASES = [
  { name: '일요일 낮 (UTC)', zone: 'UTC', at: '2026-12-13T10:00:00Z' },
  { name: '화요일 낮 (UTC)', zone: 'UTC', at: '2026-12-15T10:00:00Z' },
  { name: '자정 2분 뒤 (서울)', zone: 'Asia/Seoul', at: '2026-12-13T15:02:00Z' },
  { name: '자정 1분 전 (로스앤젤레스)', zone: 'America/Los_Angeles', at: '2026-12-14T07:59:00Z' },
  { name: '새해 첫날 0시 1분 (UTC+14)', zone: 'Pacific/Kiritimati', at: '2026-12-31T10:01:00Z' },
] as const;

for (const c of CASES) {
  test.describe(c.name, () => {
    test.use({ timezoneId: c.zone });
    test.beforeEach(async ({ page }) => {
      await page.clock.setFixedTime(new Date(c.at));
    });

    test('운영 현황: 오늘 검사와 운영 추이 칸에 값이 있다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate?fake=fast&record=today');
      const today = page.getByRole('region', { name: '오늘 검사' });
      await expect(today.locator('.op-stats > div')).toHaveCount(5);
      // 오늘의 합성 결정 기록은 몇 시에 열어도 230건이다
      await expect(today.locator('.op-stats > div').first()).toContainText('230');
      await expect(page.getByRole('region', { name: '입력' })).toContainText(
        /라인 판정 오늘 마지막 요청 \d\d:\d\d/,
      );
      const card = page.getByRole('region', { name: '운영 추이' });
      await expect(card.locator('.op-stats > div').first()).toContainText(/\d+\.\d%/);
      await expect(card.locator('.hold-line')).toHaveText(
        /^보류 기간 대조: 사람이 확정한 모델 합격 판단 [\d,]+장 중 불합격 0장$/,
      );
      const day = new Intl.DateTimeFormat('sv-SE', { timeZone: c.zone }).format(new Date(c.at));
      await today.getByRole('link', { name: '기록 보기' }).click();
      await expect(page.getByLabel('시작일')).toHaveValue(day);
      await expect(page.getByLabel('종료일')).toHaveValue(day);
      await expect(page.locator('.decision-position')).toContainText('최신 기록부터');
      await expect(page.locator('.decision-table tbody tr').first()).toContainText('CAM_00230.jpg');
    });

    test('운영 추이: 오늘의 수율을 읽고, 놓쳤을 불량 한 장이 23일 전에 있다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/trends?fake=fast');
      const yieldChart = page.getByRole('group', { name: /^확정분 수율\./ });
      await yieldChart.focus();
      await page.keyboard.press('End');
      const spoken = page
        .locator('.axis-chart')
        .filter({ has: page.getByRole('group', { name: /^확정분 수율\./ }) })
        .locator('p[aria-live]');
      await expect(spoken).toContainText(/확정분 수율 \d+\.\d%/);
      // 어제도 검사한 날이다
      await page.keyboard.press('ArrowLeft');
      await expect(spoken).toContainText(/확정분 수율 \d+\.\d%/);
      const hold = page.locator('.card', {
        has: page.getByRole('heading', { name: '자동 합격 보류 기간의 모델 판단 대조' }),
      });
      await expect(hold.locator('.hold-headline')).toHaveText(
        '모델 판단대로였다면 놓쳤을 불량 1장',
      );
      await expect(hold).toContainText(/마지막으로 놓쳤을 불량이 나온 날: .+ \(23일 전\)/);
      const date = await page.evaluate(() => {
        const d = new Date();
        d.setDate(d.getDate() - 23);
        return [
          d.getFullYear(),
          String(d.getMonth() + 1).padStart(2, '0'),
          String(d.getDate()).padStart(2, '0'),
        ].join('-');
      });
      await expect(hold).toContainText(date.slice(0, 4) + '년');
      await hold.locator('summary', { hasText: '현재 운영 모델 기록만 보기' }).click();
      const matches = hold
        .getByRole('table', { name: '현재 운영 모델 기록만 보기' })
        .locator('tbody tr');
      await expect(matches).toHaveCount(1);
      await expect(matches).toContainText(date);
      const zone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
      await expect(hold.getByRole('columnheader', { name: '시각 (' + zone + ')' })).toBeVisible();
      await expect(matches.getByRole('cell').first()).toHaveText(date + ' 09:05:00');
      await expect(matches.getByRole('cell').nth(4)).toHaveText('fake-0-5');
      await expect(matches.getByRole('cell').last()).toHaveText('읽지 못함');
      // 그날을 눌러 연 결정 기록의 기간은 이 시간대의 오늘이다
      await yieldChart.focus();
      await page.keyboard.press('End');
      await page.keyboard.press('Enter');
      await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
      const local = await page.evaluate(() => {
        const d = new Date();
        const p = (n: number) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
      });
      expect(new URL(page.url()).searchParams.get('from')).toBe(local);
      await expect(page.getByPlaceholder('yyyy-mm-dd').first()).toHaveValue(local);
    });

    test('결정 기록: 사진 이름으로 찾은 한 줄의 부품 번호로 그날의 기록을 찾는다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/operate/records?fake=fast');
      const search = page.getByRole('search');
      const conditions = page.locator('p', { hasText: '검색 조건:' });
      await search.getByRole('searchbox', { name: '검색어' }).fill('_0002');
      await search.getByLabel('찾을 곳').selectOption('name');
      await search.getByRole('button', { name: '검색', exact: true }).click();
      await expect(conditions).toContainText('_0002');
      const rows = page.locator('table.decision-table tbody tr');
      await expect(rows).toHaveCount(1);
      const part = (await rows.first().locator('td').nth(2).innerText()).trim();
      await search.getByRole('searchbox', { name: '검색어' }).fill(part.slice(0, 7));
      await search.getByLabel('찾을 곳').selectOption('part');
      await search.getByRole('button', { name: '검색', exact: true }).click();
      await expect(conditions).toContainText(part.slice(0, 7));
      await expect(rows).toHaveCount(24);
    });
  });
}
