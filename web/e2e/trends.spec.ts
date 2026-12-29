import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';

// 운영 추이: 일별 수율·재검률, 불량 종류 Pareto, 자동 합격 보류 기간의 모델 판단 대조, 부품 번호·사진 이름 검색.
// 가짜 어댑터의 합성 값 위에서 돈다 (api/fake/trends.ts).

const h1 = (page: Page) => page.getByRole('heading', { level: 1 });

async function noSideScroll(page: Page) {
  const size = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    view: document.documentElement.clientWidth,
  }));
  expect(size.scroll).toBeLessThanOrEqual(size.view);
}

test('현황의 운영 추이 칸에서 운영 추이를 열고, 그림을 키보드로 읽고 그날의 기록으로 간다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast');
  const card = page.getByRole('region', { name: '운영 추이' });
  await expect(card.getByText('확정분 수율 (14일)')).toBeVisible();
  await expect(card.locator('.op-stats > div')).toHaveCount(3);
  // 합성 자료의 놓쳤을 불량은 23일 전이라 14일 칸에는 확정한 장수와 불합격 0장이 보인다
  await expect(card.locator('.hold-line')).toHaveText(
    /^보류 기간 대조: 사람이 확정한 모델 합격 판단 [\d,]+장 중 불합격 0장$/,
  );
  await card.getByRole('link', { name: '운영 추이 보기' }).click();
  await expect(h1(page)).toHaveText('운영 추이');
  await expect(page).toHaveURL(/\/operate\/trends/);
  // 다섯 숫자: 검사, 확정분 수율, 재검률, 불합격, 확인 대기
  await expect(page.locator('.trends-kpis > div')).toHaveCount(5);
  await expect(page.locator('.trends-kpis')).toContainText('확정분 수율');
  // 평소처럼 확인 대기가 적으면 주의 줄은 없다
  await expect(page.getByTestId('yield-caution')).toHaveCount(0);
  // 축 이름과 단위
  const daily = page.getByRole('group', { name: /^검사 장수와 판정\./ });
  await expect(daily).toBeVisible();
  await expect(daily.locator('text.ac-axis-name').first()).toHaveText('검사 (장)');
  const yieldChart = page.getByRole('group', { name: /^확정분 수율\./ });
  const axis = yieldChart.locator('text.ac-axis-name').first();
  await expect(axis).toBeVisible();
  expect(
    await axis.evaluate(
      (label) =>
        label.getBoundingClientRect().left - label.closest('svg')!.getBoundingClientRect().left,
    ),
  ).toBeGreaterThanOrEqual(0);
  await expect(yieldChart.locator('text.ac-tick').filter({ hasText: '100.0%' })).toHaveCount(1);
  // 키보드: 끝으로 가면 오늘, 말풍선과 읽기 프로그램 안내가 같이 바뀐다
  await yieldChart.focus();
  await page.keyboard.press('End');
  await expect(yieldChart.locator('.chart-tip')).toBeVisible();
  const spoken = page
    .locator('.axis-chart')
    .filter({ has: page.getByRole('group', { name: /^확정분 수율\./ }) })
    .locator('p[aria-live]');
  // 가짜 자료는 요일과 무관하게 오늘과 어제에 늘 검사가 있다 (쉬는 날은 오늘부터 센 날 수로 정한다)
  await expect(spoken).toContainText(/확정분 수율 \d+\.\d%/);
  await page.keyboard.press('ArrowLeft');
  await expect(spoken).not.toBeEmpty();
  await page.keyboard.press('Escape');
  await expect(yieldChart.locator('.chart-tip')).toHaveCount(0);
  // Enter는 그날의 결정 기록을 연다 (날짜가 기록 화면의 기간 칸에 들어간다)
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await expect(h1(page)).toHaveText('결정 기록');
  const from = new URL(page.url()).searchParams.get('from');
  expect(from).toMatch(/^\d{4}-\d\d-\d\d$/);
  await expect(page.getByPlaceholder('yyyy-mm-dd').first()).toHaveValue(from!);
});

for (const key of ['Home', 'Escape', 'End']) {
  test(`운영 추이에서 ${key} 키를 쓴 뒤 포인터를 움직이지 않고 누르면 그 자리의 기록이 열린다`, async ({
    page,
  }) => {
    const defect = key === 'End';
    await page.goto('/p/recent-screw/operate/trends?fake=fast&days=90');
    const chart = page.getByRole('group', {
      name: defect ? /^불량 종류 Pareto 그림\./ : /^검사 장수와 판정\./,
    });
    const range = await page
      .getByText(/\d{4}-\d\d-\d\d ~ \d{4}-\d\d-\d\d/)
      .first()
      .innerText();
    const last = range.split(' ~ ')[1]!.slice(0, 10);
    await chart.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.mouse.move(1, 1);
    await chart.focus();
    const area = await chart.locator('rect.ac-hit').boundingBox();
    const x = area!.x + (defect ? 2 : area!.width - 2);
    await page.mouse.move(x, area!.y + area!.height / 2);
    const tip = chart.locator('.chart-tip b');
    await expect(tip).toBeVisible();
    const pointed = await tip.innerText();
    if (defect) expect(pointed).toBe('긁힘');
    await page.keyboard.press(key);
    if (key === 'Escape') await expect(tip).toHaveCount(0);
    else await expect(tip).not.toHaveText(pointed);
    await page.mouse.down();
    await page.mouse.up();
    await expect(h1(page)).toHaveText('결정 기록');
    const params = new URL(page.url()).searchParams;
    if (defect) expect(params.get('type')).toBe(pointed);
    else expect([params.get('from'), params.get('to')]).toEqual([last, last]);
  });
}

test('운영 추이의 첫 눈금과 끝 눈금은 키보드로 고른 날짜의 세로선에 맞는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  for (const days of [7, 30, 90, 365]) {
    await page.goto(`/p/recent-screw/operate/trends?fake=fast&days=${days}`);
    await expect(
      page.getByRole('radio', { name: days === 365 ? '1년' : `${days}일`, exact: true }),
    ).toBeChecked();
    const charts = page.locator('[aria-labelledby="trends-daily"] .axis-chart-focus');
    await expect(charts).toHaveCount(3);
    await page.evaluate(async () => {
      await document.fonts.ready;
    });
    for (const chart of await charts.all()) {
      await chart.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      const tip = chart.locator('.chart-tip b');
      for (const edge of ['Home', 'End']) {
        await page.mouse.move(1, 1);
        await chart.press(edge);
        await expect(chart.locator('line.ac-guide')).toHaveCount(1);
        const date = await tip.innerText();
        const { x, y, offset, gap } = await chart.evaluate((node, edge) => {
          const svg = node.querySelector('svg')!;
          const dates = [...svg.querySelectorAll(':scope > text.ac-tick')].map((t) =>
            t.getBoundingClientRect(),
          );
          const label = edge === 'Home' ? dates[0]! : dates.at(-1)!;
          const guide = svg.querySelector('line.ac-guide')!.getBoundingClientRect();
          const { left, right } = svg.getBoundingClientRect();
          const x = label.left + label.width / 2;
          const area = svg.querySelector('rect.ac-hit')!.getBoundingClientRect();
          return {
            x,
            y: area.top + area.height / 2,
            offset: Math.abs(x - guide.left),
            gap: Math.min(
              dates[0]!.left - left,
              right - dates.at(-1)!.right,
              ...dates.slice(1).map((d, i) => d.left - dates[i]!.right),
            ),
          };
        }, edge);
        expect(offset, `${days}일 · ${edge}`).toBeLessThan(1);
        expect(gap).toBeGreaterThan(0);
        await chart.press('Escape');
        await expect(tip).toHaveCount(0);
        await page.mouse.move(x, y);
        await expect(tip).toHaveText(date);
      }
    }
  }
});

test('보류 기간의 대조는 놓쳤을 불량을 먼저 말하고, 기준을 바꾸지 않는다고 적는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast');
  const hold = page.getByRole('heading', { name: '자동 합격 보류 기간의 모델 판단 대조' });
  await expect(hold).toBeVisible();
  const card = page.locator('.card', { has: hold });
  await expect(card).toContainText(
    '자동 합격 기준을 바꾸지 않으며, 기준을 완화하는 근거가 되지 않습니다.',
  );
  await expect(card.locator('.hold-headline')).toHaveText('모델 판단대로였다면 놓쳤을 불량 1장');
  await expect(card.locator('.hold-figures > div').first()).toContainText('사람이 불합격으로 확정');
  await expect(card).toContainText(/마지막으로 놓쳤을 불량이 나온 날: .+ \(\d+일 전\)/);
  await expect(card.getByRole('img', { name: /^놓쳤을 불량 사진/ })).toHaveCount(1);
  // 판정을 권하는 말이 없다
  await expect(card).not.toContainText(/절감|줄일 수|열어도|권장/);
  await expect(card).toContainText(
    '검색 중에는 위 기간과 검색 조건에 맞는 기록을 최신순으로 최대 200건씩 내려받습니다. 검색을 해제하면 조회한 기간의 결정 기록 전체를 표와 같은 순서로 최대 1,000건씩 내려받습니다.',
  );
  const fold = card.locator('summary', { hasText: '현재 운영 모델 기록만 보기' });
  await fold.click();
  const held = card.getByRole('table', { name: '현재 운영 모델 기록만 보기' });
  const shown = held.locator('tbody tr');
  await expect(shown).toHaveCount(1);
  await expect(shown.first()).toContainText('불합격');
  const labels = card
    .getByRole('radiogroup', { name: '보류 중 모델이 합격으로 판단한 사진' })
    .locator('label');
  const ensureFit = async () => {
    await expect(labels).toHaveCount(2);
    expect(
      await labels.evaluateAll((ll) => ll.map((l) => Math.max(0, l.scrollWidth - l.clientWidth))),
    ).toEqual([0, 0]);
  };
  await ensureFit();
  await card.getByRole('radio', { name: '보류 중 판단 전체' }).check();
  await ensureFit();
  await expect(shown).toHaveCount(10);
  const first = await shown.first().locator('td').nth(1).innerText();
  await card.getByRole('button', { name: '다음', exact: true }).click();
  await expect(shown).toHaveCount(10);
  await expect(shown.first().locator('td').nth(1)).not.toHaveText(first);
  await expect(card.getByText('2쪽', { exact: true })).toBeVisible();
  await card.getByRole('button', { name: '이전', exact: true }).click();
  await expect(shown.first().locator('td').nth(1)).toHaveText(first);
  await card.getByRole('radio', { name: '놓쳤을 불량', exact: true }).check();
  await expect(shown).toHaveCount(1);
  await expect(shown.first()).toContainText('불합격');
  await fold.click();
  await card.getByRole('button', { name: '이 사진들의 결정 기록 보기' }).click();
  await expect(h1(page)).toHaveText('결정 기록');
  await expect(page.getByText('검색 조건:')).toBeVisible();
  await expect(page.locator('p', { hasText: '검색 조건:' })).toContainText(
    '보류 중 모델이 합격으로 판단한 사진',
  );
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('불합격');
});

test('보류 중에 놓쳤을 불량이 없으면 보류 사진 전체의 결정 기록만 연다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&days=7');
  const card = page.locator('.card', {
    has: page.getByRole('heading', { name: '자동 합격 보류 기간의 모델 판단 대조' }),
  });
  await expect(card.locator('.hold-headline')).toHaveText(/사람이 확정한 [\d,]+장 중 불합격 0장/);
  await expect(card.getByRole('button', { name: '이 사진들의 결정 기록 보기' })).toHaveCount(0);
  await expect(card).toContainText(
    /조회 기간 이전.+마지막으로 놓쳤을 불량이 나온 날: \d{4}년.+\(23일 전\)/,
  );
  await card.locator('summary', { hasText: '그날의 불합격 기록 보기' }).click();
  const row = card.getByRole('table', { name: '그날의 불합격 기록 보기' }).locator('tbody tr');
  await expect(row).toHaveCount(1);
  await expect(row).toContainText('불합격');
  await card.getByRole('button', { name: '보류 중 판단한 사진의 결정 기록 보기' }).click();
  await expect(h1(page)).toHaveText('결정 기록');
  const filters = new URL(page.url()).searchParams;
  expect(filters.get('held')).toBe('1');
  expect(filters.has('verdict')).toBe(false);
  await expect(page.locator('p', { hasText: '검색 조건:' })).toContainText(
    '보류 중 모델이 합격으로 판단한 사진',
  );
  await expect(page.locator('table.decision-table tbody tr').first()).toBeVisible();
});

test('운영 추이에서 말풍선이 선택한 막대와 점을 가리지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/operate/trends?fake=fast');
  const charts = page.locator('.axis-chart-focus');
  await expect(charts).toHaveCount(4);
  for (const chart of await charts.all()) {
    await chart.evaluate((node) => node.scrollIntoView({ block: 'center' }));
    for (const pos of ['Home', 'middle', 'End']) {
      await page.mouse.move(1, 1);
      if (pos === 'middle') {
        const area = (await chart.locator('rect.ac-hit').boundingBox())!;
        await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2);
      } else await chart.press(pos);
      await expect(chart.locator('.chart-tip')).toBeVisible();
      const gap = await chart.evaluate((node) => {
        const x = node.querySelector('line.ac-guide')!.getBoundingClientRect().left;
        const tip = node.querySelector('.chart-tip')!.getBoundingClientRect();
        const plot = node.getBoundingClientRect();
        const title = node.querySelector('text.ac-axis-name')!.getBoundingClientRect();
        const marks = [
          ...node.querySelectorAll('rect.pc-bar,g[data-total] rect,circle.active'),
        ].map((mark) => mark.getBoundingClientRect());
        const half = Math.max(
          0,
          ...marks.filter((r) => Math.abs(r.left + r.width / 2 - x) < 1).map((r) => r.width / 2),
        );
        return Math.min(
          tip.top - title.bottom,
          plot.bottom - tip.bottom,
          tip.left - plot.left,
          plot.right - tip.right,
          Math.max(tip.left - x, x - tip.right) - half,
        );
      });
      expect(gap, pos).toBeGreaterThanOrEqual(0);
      await chart.press('Escape');
      await expect(chart.locator('.chart-tip')).toHaveCount(0);
    }
  }
});

test('불량 종류 Pareto에서 종류를 누르면 그 종류의 불합격 기록만 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&days=90');
  await expect(page.getByRole('radio', { name: '90일' })).toBeChecked();
  const pareto = page.getByRole('group', { name: /^불량 종류 Pareto 그림\./ });
  await expect(pareto).toBeVisible();
  await expect(pareto.locator('rect.pc-bar.vital').first()).toBeVisible();
  await expect(pareto.locator('[data-limit="0.8"]')).toHaveCount(1);
  await expect(pareto.locator('text.ac-axis-name')).toHaveText(['장수 (장)', '누적 (%)']);
  const table = page.getByRole('table', { name: '불량 종류별 불합격' });
  await expect(table.locator('tbody tr').first()).toContainText('긁힘');
  await expect(table.locator('tbody tr').last()).toContainText('100.0%');
  // 키보드로 첫 막대를 골라 연다
  await pareto.focus();
  await page.keyboard.press('Home');
  await expect(pareto.locator('.chart-tip')).toContainText('긁힘');
  await page.keyboard.press('Enter');
  await expect(h1(page)).toHaveText('결정 기록');
  await expect(page.locator('p', { hasText: '검색 조건:' })).toContainText('불량 종류 긁힘');
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows.first()).toBeVisible();
  for (const text of await rows.allInnerTexts()) expect(text).toContain('불합격');
});

test('운영 추이에서 긴 검색어를 자르지 않고 부품 번호와 사진 이름의 검색 범위를 안내한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast');
  await page.getByText('부품 번호·사진 이름 검색', { exact: true }).click();
  const finder = page.getByRole('search', { name: '부품 번호·사진 이름 검색' });
  const input = finder.getByRole('searchbox', { name: '검색어' });
  const submit = finder.getByRole('button', { name: '조회', exact: true });
  const long = 'a'.repeat(128) + '2';
  await input.focus();
  await page.keyboard.insertText(long);
  await expect(input).toHaveValue(long);
  await expect(input).toHaveAttribute('aria-invalid', 'true');
  await expect(input).toHaveAccessibleDescription(/앞뒤 공백을 제외하고 128자/);
  await expect(page.getByRole('alert')).toContainText(
    /부품 번호는 앞부분.*사진 이름은 구별되는 부분/,
  );
  await expect(submit).toBeDisabled();
  await input.press('Enter');
  await expect(h1(page)).toHaveText('운영 추이');
  await noSideScroll(page);

  // 서버는 유니코드 코드 포인트로 센다. 끝 글자가 UTF-16 두 단위여도 자르지 않는다.
  const limit = 'a'.repeat(127) + String.fromCodePoint(0x20000);
  await input.fill(' ' + limit + ' ');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(submit).toBeEnabled();
  await input.press('Enter');
  await expect(h1(page)).toHaveText('결정 기록');
  expect(new URL(page.url()).searchParams.get('q')).toBe(limit);
  await expect(page.getByRole('searchbox', { name: '검색어' })).toHaveValue(limit);
});

test('결정 기록을 부품 번호와 사진 이름으로 찾는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/records?fake=fast');
  await expect(h1(page)).toHaveText('결정 기록');
  const search = page.getByRole('search');
  const conditions = page.locator('p', { hasText: '검색 조건:' });
  // 합성 기록의 0002번 사진에는 부품 번호가 있다 (세 장마다 한 장은 부품 번호가 없다)
  await search.getByRole('searchbox', { name: '검색어' }).fill('_0002');
  await search.getByLabel('찾을 곳').selectOption('name');
  await search.getByRole('button', { name: '조회', exact: true }).click();
  await expect(conditions).toContainText('_0002');
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('_0002.png');
  await expect(page.getByText(/검색 조건에 맞는 기록을 최신순으로 최대 200건씩/)).toBeVisible();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 줄로 내려받기' }).click();
  const chunks: Buffer[] = [];
  for await (const chunk of await (await downloaded).createReadStream()) chunks.push(chunk);
  const lines = Buffer.concat(chunks).toString().trim().split('\n');
  expect(lines).toHaveLength(1);
  await expect(
    page.getByText(/_결정 기록 검색 전체 기간_\d{4}-\d{2}-\d{2}_\d{4}\.jsonl · 1건$/),
  ).toBeVisible();
  expect(JSON.parse(lines[0] as string).name).toContain('_0002.png');
  // 셋째 칸이 부품 번호다 (첫 칸은 시각)
  const part = (await rows.first().locator('td').nth(2).innerText()).trim();
  expect(part).toMatch(/^P\d{6}-0002$/);
  // 부품 번호는 앞부분으로 찾는다: 그날의 기록만 남는다 (앞 검색의 한 줄이 남아 있는 동안에는 통과하지 않는다)
  const prefix = part.slice(0, 7);
  await search.getByRole('searchbox', { name: '검색어' }).fill(prefix.toLowerCase());
  await search.getByLabel('찾을 곳').selectOption('part');
  await search.getByRole('button', { name: '조회', exact: true }).click();
  await expect(conditions).toContainText(prefix.toLowerCase());
  await expect(rows).toHaveCount(24);
  for (const text of await rows.locator('td:nth-child(3)').allInnerTexts())
    expect(text.trim().startsWith(prefix)).toBe(true);
  await search.getByRole('button', { name: '검색 해제' }).click();
  await expect(page.getByText('검색 조건:')).toHaveCount(0);
  await expect(page.locator('table.decision-table thead')).toContainText('부품 번호');
});

test('검색 결과의 다음 파일은 이어지는 행만 별도 이름으로 받고 실제 건수를 표시한다', async ({
  page,
}) => {
  // 최근 24일 중 14일을 조회한다. 첫 번째 카메라는 하루 18장으로 252건이다.
  await page.clock.setFixedTime(new Date('2026-06-24T18:00:00+09:00'));
  await page.goto('/p/recent-screw/operate/records?fake=fast&from=2026-06-11&to=2026-06-24');
  await page.getByRole('searchbox', { name: '검색어' }).fill('cam1_');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  const start = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const stem = /_결정 기록 검색 2026-06-11~2026-06-24_2026-06-24_1800/.source;
  expect((await start).suggestedFilename()).toMatch(new RegExp(`${stem}\\.csv$`));
  await expect(page.getByText(new RegExp(`${stem}\\.csv · 200건`))).toBeVisible();
  const end = page.waitForEvent('download');
  const more = page.getByRole('button', { name: '다음 파일 내려받기 (최대 200건)' });
  await more.click();
  expect((await end).suggestedFilename()).toMatch(new RegExp(`${stem}-2\\.csv$`));
  await expect(page.getByText(new RegExp(`${stem}-2\\.csv · 52건$`))).toBeVisible();
  await expect(more).toHaveCount(0);
});

test('기간을 제한하지 않은 검색은 24일치 기록을 중복 없이 세 파일에 담는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/records?fake=fast');
  await page.getByRole('searchbox', { name: '검색어' }).fill('cam1_');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  const more = page.getByRole('button', { name: '다음 파일 내려받기 (최대 200건)' });
  const ids: string[] = [];
  for (const [index, count] of [200, 200, 32].entries()) {
    const download = page.waitForEvent('download');
    await (index ? more : page.getByRole('button', { name: 'CSV로 내려받기' })).click();
    const file = await download;
    const name = file.suggestedFilename();
    expect(name).toMatch(
      new RegExp(
        `_결정 기록 검색 전체 기간_\\d{4}-\\d{2}-\\d{2}_\\d{4}${index ? `-${index + 1}` : ''}\\.csv$`,
      ),
    );
    await expect(page.getByText(`${name} · ${count}건`, { exact: true })).toBeVisible();
    const rows = (await readFile(await file.path(), 'utf8')).trim().split(/\r?\n/).slice(1);
    expect(rows).toHaveLength(count);
    for (const row of rows) {
      expect(row).toContain(',cam1_');
      ids.push(row.split(',')[0]!);
    }
  }
  expect(new Set(ids).size).toBe(432);
  expect(ids[0]).toBe('fake-23-34');
  expect(ids.at(-1)).toBe('fake-0-0');
  await expect(more).toHaveCount(0);
});

test('주별 집계 기간은 표와 말풍선에서 연도를 포함하고 같은 기간을 가리킨다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&days=365');
  const card = page.locator('[aria-labelledby="trends-daily"]');
  await expect(page.getByRole('radio', { name: '1년' })).toBeChecked();
  await card.getByText('표로 보기', { exact: true }).click();
  const table = card.getByRole('table');
  const dates = table.getByRole('rowheader');
  await expect(dates).toHaveCount(53);
  const displayed = await dates.allTextContents();
  expect.soft(displayed.filter((day) => /^\d{4}년 /.test(day))).toHaveLength(53);
  expect.soft(await table.getByRole('columnheader').first().innerText()).toBe('주별 집계 기간');
  const chart = card.locator('.axis-chart-focus').first();
  await chart.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await page.mouse.move(1, 1);
  for (const [key, i] of [
    ['Home', 52],
    ['End', 0],
  ] as const) {
    await chart.press(key);
    await expect(chart.locator('.chart-tip b')).toHaveText(displayed[i]!);
    expect.soft(displayed[i]).toMatch(/^\d{4}년 /);
  }
});

test('1년은 주마다 묶고, 기록이 없거나 서버가 응답하지 않으면 그렇게 말한다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast');
  await page.locator('.seg label', { hasText: '1년' }).click();
  await expect(page).toHaveURL(/days=365/);
  await expect(page.getByText(/주마다\(월요일 시작\) 묶었습니다/)).toBeVisible();
  await expect(
    page.getByText('첫 주와 마지막 주에는 조회 기간에 해당하는 날만 포함합니다.'),
  ).toBeVisible();
  await expect(page.locator('text.ac-axis-name', { hasText: '주 (시작일)' }).first()).toBeVisible();
  await page.goto('/p/recent-screw/operate/trends?fake=fast&field=empty');
  await expect(page.getByRole('heading', { name: '이 기간에 검사 기록이 없습니다' })).toBeVisible();
  await expect(
    page.getByText(
      /자동 합격을 보류한 상태에서 현재 운영 모델.*이 합격으로 판단한 사진이 없습니다/,
    ),
  ).toBeVisible();
  await page.goto('/p/recent-screw/operate/trends?fake=fast&field=error');
  await expect(page.getByRole('alert')).toContainText('서버에 연결하지 못했습니다');
});

for (const [width, scheme] of [
  [1366, 'light'],
  [1920, 'dark'],
] as const) {
  test(`운영 추이는 ${width}px ${scheme === 'dark' ? '어두운' : '밝은'} 화면에서 옆으로 넘치지 않고 글자가 보인다`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height: 900 });
    for (const days of [30, 365]) {
      await page.goto(`/p/recent-screw/operate/trends?fake=fast&days=${days}`);
      await expect(page.locator('.trends-kpis')).toBeVisible();
      await noSideScroll(page);
      // 축 글자색이 바탕과 구별된다
      const contrast = await page.evaluate(() => {
        const tick = document.querySelector('text.ac-tick') as SVGTextElement;
        const card = tick.closest('.card') as HTMLElement;
        return [getComputedStyle(tick).fill, getComputedStyle(card).backgroundColor];
      });
      expect(contrast[0]).not.toBe(contrast[1]);
    }
  });
}

test('첫날처럼 확인 대기가 많으면 확정분 수율과 함께 확인 대기의 몫과 주의를 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&field=first-day');
  const card = page.getByRole('region', { name: '운영 추이' });
  await expect(card.getByText('확정분 수율 (14일)')).toBeVisible();
  // 18 ÷ (18 + 58) = 23.7%. 확인 대기 274 ÷ 350 = 78.3%
  await expect(card.locator('.op-stats > div').first()).toContainText('23.7%');
  await expect(card.locator('.op-stats > div').first()).toContainText(
    '판정이 정해진 76장 중 합격 18장',
  );
  await expect(card.locator('.op-stats > div').nth(1)).toContainText('전체 350장 중 292장');
  await expect(card).toContainText('대기 274장');
  await expect(card).toContainText('나중에 확정한');

  await expect(card.locator('.op-stats > div').first()).toContainText('확인 대기 78.3%');
  await expect(card.getByTestId('yield-caution')).toContainText(
    '확인 대기가 검사의 78.3%입니다. 확정분 수율은 확정된 사진만으로 계산하므로',
  );
  await card.getByRole('link', { name: '운영 추이 보기' }).click();
  const yieldKpi = page.locator('.trends-kpis > div').nth(1);
  await expect(yieldKpi).toContainText('확정분 수율');
  await expect(yieldKpi).toContainText('확인 대기 78.3%');
  await expect(page.getByTestId('yield-caution')).toBeVisible();
});
