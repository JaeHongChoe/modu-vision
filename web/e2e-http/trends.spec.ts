import { OPENED } from './opened';
import { expect, test } from '@playwright/test';
import { partImage } from './images';
import {
  api,
  call,
  openPhotos,
  requirePassCandidates,
  switchableRoute,
  trainFast,
  unrouteSettled,
  until,
  uploadGoodAndBad,
} from './site-helpers';

/**
 * 진짜 백엔드의 운영 추이: 운영 모델로 검사하고 사람이 재검을 마친 뒤, 화면의 숫자(검사·수율·재검률·불합격·확인 대기,
 * 보류 기간 대조, 불량 종류)가 서버의 운영 추이 응답과 같고, 결정 기록을 사진 이름으로 찾을 수 있는지 본다.
 * 사진은 모두 시험이 만든 합성 PNG다.
 */
test.use({ timezoneId: 'Pacific/Honolulu' });

type Clock = { day: string; timeZone: string; start: string; end: string };
// 경계 자체와 바로 직전의 날짜를 따로 대조한다.
function expectStart(instant: string | null, day: string, zone: string) {
  const clock = new Intl.DateTimeFormat('sv-SE', { timeZone: zone });
  expect(instant).toBeTruthy();
  const time = Date.parse(instant!);
  expect(clock.format(time)).toBe(day);
  expect(clock.format(time - 1)).toBe(
    new Date(Date.parse(day) - 86400000).toISOString().slice(0, 10),
  );
}

type Row = { id: string; name: string; verdict: string; decisionRevision: number };
type Trends = {
  preparing: unknown;
  timeZone: string;
  start: string;
  end: string;
  totals: {
    total: number;
    passed: number;
    failed: number;
    pending: number;
    routed: number;
    yieldRate: number | null;
    reviewRate: number | null;
  };
  pareto: { type: string | null; count: number }[];
  hold: {
    held: number;
    confirmedPass: number;
    confirmedFail: number;
    open: number;
  } | null;
};

test('운영 추이에서 기간을 바꾸다 조회가 끊겨도 검색어가 남고 새 기간을 확인해야 검색한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '검색 기간 확인',
    task: 'classification',
  });
  const path = '/p/' + id + '/operate/trends';
  await page.goto(path);
  await page.getByText('부품 번호·사진 이름 검색', { exact: true }).click();
  const input = page.getByRole('searchbox', { name: '검색어' });
  const submit = page.getByRole('search').getByRole('button', { name: '검색', exact: true });
  const phrase = '안쪽_홈%2';
  await input.fill(phrase);

  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  const seven = '**/operation-trends?days=7';
  await page.route(seven, async (route) => {
    await delayed;
    await route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } });
  });
  try {
    const week = page.getByRole('radio', { name: '7일', exact: true });
    await week.click();
    await expect(week).toBeChecked();
    await expect(page.getByText('운영 추이를 불러오는 중…')).toBeVisible();
    await expect(input).toBeVisible();
    await expect(input).toHaveValue(phrase);
    await input.fill('');
    await expect(input).toBeVisible();
    await input.fill(phrase);
    await expect(submit).toBeDisabled();
    await input.press('Enter');
    await expect(page).toHaveURL(/trends\?days=7/);
  } finally {
    release();
  }
  const warning = page.getByRole('alert').filter({ hasText: '서버의 저장 공간이 부족합니다.' });
  await expect(warning).toBeVisible();
  await expect(input).toHaveValue(phrase);
  await expect(submit).toBeDisabled();
  await input.press('Enter');
  await expect(page).toHaveURL(/trends\?days=7/);
  await unrouteSettled(page);
  const response = page.waitForResponse(seven);
  await warning.getByRole('button', { name: '다시 시도' }).click();
  const { start, end }: Trends = await (await response).json();
  await expect(input).toHaveValue(phrase);
  await expect(submit).toBeEnabled();
  await input.press('Enter');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
  const query = new URL(page.url()).searchParams;
  expect([query.get('q'), query.get('from'), query.get('to')]).toEqual([phrase, start, end]);
  await expect(page.getByText('조건에 맞는 기록이 없습니다.')).toBeVisible();
});

const rate = (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`);
const count = (n: number) => `${n.toLocaleString('ko-KR')}장`;

// 뒤의 절반은 라인 요청의 시각과 자동 합격을 허용한 상태의 화면이므로 두 잠금을 연 서버에서 돈다.
test(
  '운영 추이: 화면의 숫자가 서버의 결정 기록 집계와 같고, 결정 기록을 사진 이름으로 찾는다',
  { tag: OPENED },
  async ({ page }) => {
    test.setTimeout(900_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));

    const { id } = await api<{ id: string }>('/projects', {
      name: 'e2e 운영 추이',
      task: 'classification',
      normalLabel: '양품',
    });
    const base = `/projects/${id}`;
    // 30장이 안 되어야 저장 평가가 검증 사진의 것이다 (아래의 '검증 사진').
    await uploadGoodAndBad(id, '양품', '불량', 10);
    const model = await trainFast(id);
    // 자동 합격 보류의 대조에는 모델이 합격으로 본 사진이 있어야 한다.
    await requirePassCandidates(id, model, { 추이1: partImage(701, false) });

    // 기록이 없으면 운영 추이는 비어 있다고 말한다
    await page.goto(`/p/${id}/operate/trends`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 추이');
    await expect(
      page.getByRole('heading', { name: '이 기간에 검사 기록이 없습니다' }),
    ).toBeVisible();

    await api(`${base}/models/${model}/active`, { reason: '운영 추이 시험' }, 'PUT');
    const form = new FormData();
    for (const i of Array.from({ length: 11 }, (_, k) => k))
      form.append(
        'files',
        new Blob([new Uint8Array(partImage(700 + i, i % 2 === 0))]),
        `추이${i}.png`,
      );
    const start = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
      method: 'POST',
      body: form,
    });
    expect(start.status).toBeLessThan(300);
    const run = `${base}/inspections/${start.body.id}`;
    await until(
      '운영 검사',
      () => api<{ processed: number; state: string }>(run),
      (r) => r.processed === 11 && r.state !== 'running' && r.state !== 'accepted',
    );
    // 재검 사진의 앞 절반은 불합격, 나머지는 합격으로 사람이 확정하고 하나는 남긴다
    const info = await api<{ policyRevision: string }>(run);
    const review = (await api<{ items: Row[] }>(`${run}/photos?verdict=REVIEW&limit=100`)).items;
    const decided = review.slice(0, Math.max(0, review.length - 1));
    await openPhotos(
      run,
      decided.map((r) => r.id),
    );
    for (const [k, r] of decided.entries())
      await api(`${run}/photos/${r.id}/decision`, {
        decision: k % 2 === 0 ? 'NG' : 'OK',
        revision: r.decisionRevision,
        policyRevision: info.policyRevision,
      });

    const reader = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
    const clock = await api<Clock>(base + '/operation-day');
    const zone = clock.timeZone;
    const server = await call<Trends>(`${base}/operation-trends?days=30`, {
      headers: { 'X-Modu-Timezone': reader },
    });
    expect(server.status).toBe(200);
    const trends = server.body;
    expect(trends.preparing).toBeNull();
    expect(trends.timeZone).toBe(zone);
    expect(trends.end).toBe(clock.day);
    expect(trends.totals.total).toBe(11);
    expect(trends.totals.routed).toBe(review.length);
    expect(trends.totals.passed + trends.totals.failed + trends.totals.pending).toBe(11);
    expect(trends.totals.pending).toBe(review.length - decided.length);

    // 도우미가 연 기간은 30일로 바뀌면 안 된다. 지원하지 않는 값은 기본값을 사용한다.
    for (const days of [1, 14, 366, 0, 367]) {
      const period = days > 0 && days <= 366 ? days : 30;
      const loaded = page.waitForResponse((response) =>
        response.url().endsWith(`/operation-trends?days=${period}`),
      );
      await page.goto(`/p/${id}/operate/trends?days=${days}`);
      expect((await loaded).status()).toBe(200);
      await expect(page.getByRole('radio', { name: `${period}일`, exact: true })).toBeChecked();
      await expect(page.locator('.trends-kpis b').first()).toHaveText(count(trends.totals.total));
    }

    // 화면: 다섯 숫자가 서버와 같다
    await page.goto(`/p/${id}/operate/trends?days=30`);
    await expect(page.getByRole('radio', { name: '30일' })).toBeChecked();
    const kpis = page.locator('.trends-kpis > div');
    await expect(kpis).toHaveCount(5);
    await expect(kpis.nth(0).locator('b')).toHaveText(count(trends.totals.total));
    await expect(kpis.nth(1).locator('b')).toHaveText(rate(trends.totals.yieldRate));
    await expect(kpis.nth(1).locator('span')).toHaveText('확정분 수율');
    await expect(kpis.nth(2).locator('b')).toHaveText(rate(trends.totals.reviewRate));
    await expect(kpis.nth(3).locator('b')).toHaveText(count(trends.totals.failed));
    await expect(kpis.nth(4).locator('b')).toHaveText(count(trends.totals.pending));
    // 합격 후보가 확인을 기다리면 수율 대신 확인 대기 장수를, 아니면 수율의 근거와 확인 대기의 몫을 보인다
    await expect(kpis.nth(1)).toContainText(
      trends.totals.yieldRate === null
        ? `확인 대기 ${count(trends.totals.pending)}`
        : `판정이 정해진 ${count(trends.totals.passed + trends.totals.failed)} 중 합격 ${count(trends.totals.passed)}`,
    );
    if (trends.totals.yieldRate !== null)
      await expect(kpis.nth(1)).toContainText(
        `확인 대기 ${rate(trends.totals.pending / trends.totals.total)}`,
      );
    await expect(kpis.nth(2)).toContainText(`전체 11장 중 ${count(review.length)}`);
    const scale = page.getByRole('checkbox', {
      name: '수율과 재검률의 세로축을 0~100%로 고정',
      exact: true,
    });
    await expect(scale).not.toBeChecked();
    const pair = page.locator('.trends-pair .axis-chart');
    await expect(pair).toHaveCount(2);
    const auto = await pair.locator('text.ac-axis-name').allTextContents();
    await scale.check();
    for (const chart of await pair.all()) {
      await expect(chart.locator('text.ac-tick').filter({ hasText: /%$/ })).toHaveText([
        '0.0%',
        '25.0%',
        '50.0%',
        '75.0%',
        '100.0%',
      ]);
      await expect(chart).not.toContainText('구간 확대');
    }
    await expect(kpis.nth(1).locator('b')).toHaveText(rate(trends.totals.yieldRate));
    await expect(kpis.nth(2).locator('b')).toHaveText(rate(trends.totals.reviewRate));
    const annual = '**/operation-trends?days=365';
    let release!: () => void;
    const waiting = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(annual, async (route) => {
      await waiting;
      await route.fulfill({ status: 503, json: {} });
    });
    await page.getByRole('radio', { name: '1년' }).click();
    try {
      await expect(page.getByText('운영 추이를 불러오는 중…')).toBeVisible();
      await expect(kpis).toHaveCount(0);
    } finally {
      release();
    }
    await expect(page.getByRole('button', { name: '다시 시도' })).toBeVisible();
    await page.getByRole('radio', { name: '30일' }).click();
    await expect(kpis).toHaveCount(5);
    await expect(scale).toBeChecked();
    await scale.uncheck();
    await expect(pair.locator('text.ac-axis-name')).toHaveText(auto);
    const daily = page.getByRole('group', { name: /^검사 장수와 판정\./ });
    await expect(daily).toBeVisible();

    // 보류 기간 대조: 기준을 바꾸지 않는다는 문장은 늘 보이고, 숫자는 서버와 같다
    const holdCard = page.locator('.card', {
      has: page.getByRole('heading', { name: '자동 합격 보류 기간의 모델 판단 대조' }),
    });
    await expect(holdCard).toContainText('자동 합격 기준을 바꾸지 않으며');
    await expect(holdCard).not.toContainText(/절감|줄일 수|열어도|권장/);
    // 새 프로젝트는 자동 합격이 보류되어 있어 모델이 합격으로 본 사진도 사람에게 간다
    expect(trends.hold).not.toBeNull();
    const hold = trends.hold!;
    expect(hold.held).toBeGreaterThan(0);
    expect(hold.confirmedPass + hold.confirmedFail + hold.open).toBe(hold.held);
    const figures = holdCard.locator('.hold-figures > div');
    await expect(figures).toHaveCount(4);
    await expect(figures.nth(0).locator('dd')).toHaveText(count(hold.confirmedFail));
    await expect(figures.nth(1).locator('dd')).toHaveText(count(hold.confirmedPass));
    await expect(figures.nth(2).locator('dd')).toHaveText(count(hold.open));
    await expect(figures.nth(3).locator('dd')).toHaveText(count(hold.held));

    // 표본 및 예전 모델이 섞이지 않도록 실제 조회의 모델과 양 끝 시각을 검증한다.
    const fold = holdCard.locator('summary', { hasText: '현재 운영 모델 기록만 보기' });
    const opened = page.waitForResponse((res) => res.url().includes('/decision-search?'));
    await fold.click();
    const res = await opened;
    expect(res.status()).toBe(200);
    const params = new URL(res.url()).searchParams;
    expect(params.get('modelId')).toBe(model);
    expect(params.get('held')).toBe('true');
    expect(params.get('verdict')).toBe(hold.confirmedFail ? '불합격' : null);
    expectStart(params.get('start'), trends.start, zone);
    expect(params.get('end')).toBe(new Date(clock.end).toISOString());
    const items = (await res.json()).items;
    const rowsShown = holdCard
      .getByRole('table', { name: '현재 운영 모델 기록만 보기' })
      .locator('tbody tr');
    await expect(rowsShown).toHaveCount(Math.min(10, hold.confirmedFail || hold.held));
    await page.locator('summary').filter({ hasText: '세는 방법' }).click();
    await expect(page.getByText(/^운영 검사만 셉니다\./)).toBeVisible();
    await expect(page.getByText(/같은 사진도 다시 검사하면 따로 셉니다\./)).toBeVisible();
    const tableHeld = holdCard.getByRole('table', { name: '현재 운영 모델 기록만 보기' });
    await expect(
      tableHeld.getByRole('columnheader', { name: '시각 (' + zone + ')' }),
    ).toBeVisible();
    await expect(tableHeld.getByRole('columnheader', { name: '판정 번호' })).toBeVisible();
    await expect(
      tableHeld.getByRole('columnheader', { name: '사진 해시 (앞 10자리)' }),
    ).toBeVisible();
    for (const [index, item] of items.entries()) {
      expect(item.photoHash).toMatch(/^[a-f0-9]{64}$/);
      const cells = rowsShown.nth(index).getByRole('cell');
      await expect(cells.first()).toHaveText(/\d{4}-\d\d-\d\d \d\d:\d\d:\d\d/);
      await expect(cells.nth(4)).toHaveText(item.decisionId);
      await expect(cells.last()).toHaveText(item.photoHash.slice(0, 10));
      expect(item.modelId).toBe(model);
      await expect(rowsShown.nth(index)).toContainText(item.name);
      await expect(rowsShown.nth(index)).toContainText(
        item.verdict === '재검' ? '확인 대기' : item.verdict,
      );
    }
    const full = holdCard.getByRole('checkbox', { name: '사진 해시 전체 보기' });
    await full.focus();
    await full.press('Space');
    await expect(full).toBeChecked();
    await expect(
      tableHeld.getByRole('columnheader', { name: '사진 해시 (SHA-256)' }),
    ).toBeVisible();
    for (const [index, item] of items.entries()) {
      await expect(rowsShown.nth(index).getByRole('cell').last()).toHaveText(item.photoHash);
    }
    expect(
      await tableHeld.evaluate(
        (el) => el.parentElement!.scrollWidth - el.parentElement!.clientWidth,
      ),
    ).toBeLessThanOrEqual(1);
    // 해시가 길어져도 짧은 파일 이름이나 판정 번호의 끝만 따로 다음 줄에 남기지 않는다.
    const dimensions = page.viewportSize()!;
    await page.setViewportSize({ width: 1366, height: 768 });
    const fit = await rowsShown.evaluateAll((rows) =>
      rows.map((row) => {
        const lines = (target: Element) => {
          const r = document.createRange();
          r.selectNodeContents(target);
          return new Set(Array.from(r.getClientRects(), (b) => Math.round(b.top))).size;
        };
        return [
          lines(row.querySelector('td:nth-child(2) bdi')!),
          lines(row.querySelector('td:nth-child(5) bdi')!),
        ];
      }),
    );
    expect(fit).toEqual(items.map(() => [1, 1]));
    expect(
      await tableHeld.evaluate(
        (el) => el.parentElement!.scrollWidth - el.parentElement!.clientWidth,
      ),
    ).toBeLessThanOrEqual(1);
    await page.setViewportSize(dimensions);
    await full.uncheck();
    await expect(rowsShown.first().getByRole('cell').last()).toHaveText(
      items[0].photoHash.slice(0, 10),
    );
    await fold.click();

    // 불량 종류: 불합격이 있으면 표의 장수 합이 불합격 수와 같다
    if (trends.totals.failed > 0) {
      expect(trends.pareto.reduce((a, p) => a + p.count, 0)).toBe(trends.totals.failed);
      const table = page.getByRole('table', { name: '불량 종류별 불합격' });
      await expect(table.locator('tbody tr')).toHaveCount(trends.pareto.length);
    }

    // 결정 기록: 사진 이름으로 찾는다 (서버 검색과 화면이 같은 한 줄)
    const found = await api<{ items: { name: string }[] }>(
      `${base}/decision-search?q=${encodeURIComponent('추이10')}&field=name`,
    );
    expect(found.items.map((i) => i.name)).toEqual(['추이10.png']);
    const searchEntry = page.getByText('부품 번호·사진 이름 검색', { exact: true });
    await expect(searchEntry).toBeVisible();
    await searchEntry.click();
    const finder = page.getByRole('search');
    await expect(finder.locator('..')).toContainText(
      '검색 중에는 위 기간과 검색 조건에 맞는 기록을 최신순으로 최대 200건씩 내려받습니다. 검색을 해제하면 조회한 기간의 결정 기록 전체를 표와 같은 순서로 최대 1,000건씩 내려받습니다.',
    );
    await finder.getByRole('searchbox', { name: '검색어' }).fill('    ');
    await expect(finder.getByRole('button', { name: '검색', exact: true })).toBeDisabled();
    await finder.getByRole('searchbox', { name: '검색어' }).fill(' 추이10 ');
    await finder.getByRole('searchbox').press('Enter');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
    const selected = new URL(page.url()).searchParams;
    expect([selected.get('q'), selected.get('from'), selected.get('to')]).toEqual([
      '추이10',
      trends.start,
      trends.end,
    ]);
    await expect(page.locator('table.decision-table tbody tr')).toHaveCount(1);
    await expect(page.locator('table.decision-table tbody tr')).toContainText('추이10.png');

    // 운영 추이에서 보낸 검색어를 바꿀 때 먼저 찾은 사진을 새 조건의 결과로 보여 주지 않는다.
    const nextSearch = '**/decision-search?*';
    let endSearchPause!: () => void;
    const searchGate = new Promise<void>((release) => (endSearchPause = release));
    await page.route(nextSearch, async (route) => {
      await searchGate;
      await route.continue();
    });
    const nextTerm = page.getByRole('searchbox', { name: '검색어' });
    const queryText = '추이9'.normalize('NFD');
    try {
      const requested = page.waitForRequest(nextSearch);
      await nextTerm.fill(queryText);
      await nextTerm.press('Enter');
      expect(new URL((await requested).url()).searchParams.get('q')).toBe(queryText);
      await expect(page.locator('p', { hasText: '검색 조건:' })).toContainText(queryText);
      await expect(page.locator('table.decision-table tbody tr')).toHaveCount(0);
      await expect(page.getByText('결정 기록을 읽는 중입니다.')).toBeVisible();
    } finally {
      endSearchPause();
    }
    await expect(page.locator('table.decision-table tbody tr')).toHaveCount(1);
    await expect(page.locator('table.decision-table tbody tr')).toContainText('추이9.png');
    await unrouteSettled(page);
    await page.goto(`/p/${id}/operate/records`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
    await page.getByText('검색 안내', { exact: true }).click();
    await expect(
      page.getByText(`현장 시간대 ${zone} · 매일 0시 기준`, { exact: false }),
    ).toBeVisible();
    const search = page.getByRole('search');
    await search.getByRole('searchbox', { name: '검색어' }).fill('추이10');
    await search.getByLabel('찾을 곳').selectOption('name');
    await search.getByRole('button', { name: '조회', exact: true }).click();
    const rows = page.locator('table.decision-table tbody tr');
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText('추이10.png');
    // 조건 없는 검색은 서버가 거절한다
    const empty = await call<{ code: string }>(`${base}/decision-search`);
    expect(empty.status).toBe(422);
    expect(empty.body.code).toBe('search_required');
    // 두 조회가 각각 늦고 실패하는 동안에 다른 경고와 대기 수를 그대로 읽을 수 있다.
    const delayed = /\/(decision-summary\?.*|operation-trends\?days=14)$/;
    let resume!: () => void;
    const delayedData = new Promise<void>((resolve) => (resume = resolve));
    await page.route(delayed, async (r) => {
      await delayedData;
      await r.abort('connectionreset');
    });
    const today = page.getByRole('region', { name: '오늘 검사' });
    const fortnight = page.getByRole('region', { name: '운영 추이' });
    const inputs = page.getByRole('region', { name: '입력' });
    try {
      await page.goto('/p/' + id + '/operate');
      await expect(today).toContainText('오늘 판정을 읽는 중입니다.');
      await expect(inputs).toContainText('판정 기록을 읽는 중입니다.');
      await expect(inputs).not.toContainText(/알 수 없습니다|요청이 없습니다/);
      await expect(fortnight).toContainText('운영 추이를 불러오는 중');
    } finally {
      resume();
    }
    await expect(today).toContainText('오늘 판정을 불러오지 못했습니다.');
    await expect(inputs).toContainText('판정 기록을 읽지 못해 마지막 시각을 알 수 없습니다.');
    await expect(fortnight.getByRole('status')).toContainText('14일');
    const retry = page.getByRole('button', { name: '다시 시도', exact: true });
    await expect(retry).toHaveCount(1);
    await unrouteSettled(page);
    await retry.click();
    await expect(today.locator('.op-stats b')).toHaveText(
      [11, trends.totals.passed, trends.totals.failed, trends.totals.pending, decided.length].map(
        count,
      ),
    );
    await expect(retry).toHaveCount(0);
    await expect(fortnight).toContainText('전체 11장 중 ' + count(review.length));
    await expect(fortnight).toContainText(
      trends.totals.yieldRate === null
        ? '확인 대기 ' + count(trends.totals.pending)
        : '판정이 정해진 ' +
            count(11 - trends.totals.pending) +
            ' 중 합격 ' +
            count(trends.totals.passed),
    );
    await expect(fortnight).toContainText('대기 ' + count(trends.totals.pending));
    await expect(fortnight.getByRole('alert')).toHaveCount(0);
    await expect(today).not.toContainText(
      '전체 기간에 빠진 기록이 있는지는 아직 확인하지 못했습니다.',
    );
    // 오늘 수량의 하한과 14일 수율에서 빠진 근거를 구분한다.
    const fortnightPath = '**/operation-trends?days=14';
    await page.route(fortnightPath, async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), uncertainRecords: 1, openLineReviews: null },
      });
    });
    await page.reload();
    await expect(today).toContainText('전체 기간의 결정 기록 1건');
    await expect(today).toContainText('오늘 확인한 최소 수량');
    await expect(today.locator('.op-stats b').first()).toHaveText('11장 이상');
    await expect(fortnight).toContainText('전체 기간의 결정 기록 1건');
    await expect(fortnight).toContainText('현장 기록과 대조');
    await expect(fortnight.locator('.op-trend-stats')).toBeHidden();
    await unrouteSettled(page);
    await page.reload();
    await expect(today.locator('.op-stats b').first()).toHaveText('11장');
    await expect(fortnight.locator('.op-trend-stats')).toBeVisible();
    // 저장 평가의 사진과 누적 현장 확인의 부품은 다른 근거다.
    const detail = await api<{
      activeModelId: string;
      validationPolicy: {
        fieldEvidence: { missed: number; approximateUnits: boolean };
        passCriterion: { facts: { defects: number; missed: number; split: string } };
      };
    }>(base);
    expect(detail.activeModelId).toBe(model);
    const { fieldEvidence, passCriterion } = detail.validationPolicy;
    expect(fieldEvidence.missed).toBeGreaterThan(0);
    expect(fieldEvidence.approximateUnits).toBe(true);
    const evidence = page.getByRole('region', { name: '상태', exact: true });
    await expect
      .soft(evidence)
      .toContainText(
        '현장 확인 누적 · 모델이 합격으로 본 불량 부품 ' + fieldEvidence.missed + '개',
      );
    await expect.soft(evidence).toContainText('실제 부품 수와 다를 수 있습니다.');
    const grouping = evidence.getByRole('link', { name: '현장 확인을 묶는 기준', exact: true });
    await expect
      .soft(grouping)
      .toHaveAttribute('href', '/help/auto-pass#' + encodeURIComponent('현장-확인을-묶는-기준'));
    const saved = passCriterion.facts;
    expect(saved.split).toBe('val');
    const criterion = page.locator('.card', { has: page.locator('#op-pass-criterion') });
    await expect(criterion).toContainText('검증 사진');
    await expect(criterion).toContainText(
      '저장 평가 · 비교한 불량 사진 ' + saved.defects + '장 · 놓친 불량 ' + saved.missed + '장',
    );
    // 누적 확인 값이 불완전하거나 다른 모델의 근거일 때 수를 추정하지 않는다.
    const projection = '**/api/v2' + base;
    // 하위 폴더 이름이나 별도 번호로 묶은 사진도 실제 부품 수와 다를 수 있다.
    const setProject = await switchableRoute(page, projection);
    setProject(async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.validationPolicy.fieldEvidence.approximateUnits = false;
      await route.fulfill({ response, json: data });
    });
    await page.goto('/p/' + id + '/operate');
    await expect
      .soft(evidence)
      .toContainText(
        '하위 폴더 이름이나 부품 번호를 여러 부품에 쓰면 실제 부품 수와 다를 수 있습니다.',
      );
    await expect.soft(grouping).toHaveCount(1);
    for (const change of [
      { missed: null },
      { missed: 1.5 },
      { missed: -1 },
      { modelId: 'another' },
    ]) {
      setProject(async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        const policy = data.validationPolicy;
        if ('modelId' in change) policy.modelId = change.modelId;
        else policy.fieldEvidence.missed = change.missed;
        await route.fulfill({ response, json: data });
      });
      await page.goto('/p/' + id + '/operate');
      await expect(evidence).toContainText('자동 합격');
      await expect(evidence).not.toContainText('현장 확인 누적');
    }
    // 서버가 허용을 표시해도 근거가 서로 맞지 않으면 검증된 허용처럼 안내하지 않는다.
    const statusUrl = projection + '/operations-status';
    let finishStatus!: () => void;
    const firstStatus = new Promise<void>((done) => (finishStatus = done));
    await page.route(statusUrl, async (route) => {
      await firstStatus;
      const response = await route.fetch();
      const data = await response.json();
      data.passCriterion = {
        ...data.passCriterion,
        rule: 'stored_evaluation',
        facts: { split: 'test', defects: 120, missed: 0 },
        certification: { met: true, cohort: 'test', reason: null, notice: null },
      };
      await route.fulfill({ response, json: data });
    });
    const field = { ...fieldEvidence, caught: 120, missed: 0 };
    const proof = '목표 범위 안에 있음을 확인했습니다.';
    for (const change of [
      null,
      { fieldEvidence: { ...field, caught: 1, missed: 1 } },
      { independentMisses: 2 },
      { missRateUpper95: 0.002 },
      { verified: false },
      { reviewAllNormal: true },
      { missRateTarget: null },
      { additionalZeroMissDefectsNeeded: 5 },
      { missRateTarget: 0.03 },
      { passCriterion: { rule: 'held' } },
      { passCriterion: { rule: 'stored_evaluation', minimumDefects: 60 } },
      {
        passCriterion: {
          rule: 'stored_evaluation',
          exceptionEnabled: true,
          exceptionReason: '다른 기준',
        },
      },
      {
        passCriterion: {
          rule: 'stored_evaluation',
          facts: { split: 'test', defects: 121, missed: 0 },
        },
      },
      {
        reason: 'miss_bound_exceeded',
        autoOkOverride: { actor: '담당자', at: 1, writtenReason: '시험' },
        verified: false,
        passCriterion: { rule: 'manager_exception', reason: '시험' },
      },
    ]) {
      setProject(async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        data.validationPolicy = {
          ...data.validationPolicy,
          independentDefects: 120,
          independentMisses: 0,
          additionalZeroMissDefectsNeeded: 0,
          missRateUpper95: 0.04042782559026982,
          fieldEvidence: field,
          reason: null,
          reviewAllNormal: false,
          verified: true,
          closedAgainReason: null,
          missRateTarget: 0.05,
          passCriterion: { rule: 'stored_evaluation' },
          ...change,
        };
        await route.fulfill({ response, json: data });
      });
      try {
        await page.goto('/p/' + id + '/operate');
        if (!change) {
          await expect(evidence).toContainText('자동 합격 근거를 확인하는 중입니다.');
          await expect(evidence).not.toContainText('근거 확인 필요');
          await expect(evidence).not.toContainText(proof);
        }
      } finally {
        finishStatus();
      }
      await expect(evidence.getByRole('link', { name: '근거 보기', exact: true })).toHaveAttribute(
        'href',
        '/p/' + id + '/result#pass-evidence',
      );
      if (change) {
        await expect(evidence).toContainText('근거 확인 필요');
        await expect(evidence).not.toContainText(proof);
        await expect(evidence).not.toContainText('담당자 허용');
        await expect(evidence).toContainText(/합격 후보[는도] 사람이 확인하십시오\./);
      } else await expect(evidence).toContainText(proof);
    }
    await unrouteSettled(page);
    // 한도를 넘는 날에는 끝 쪽을 모르므로 마지막 시각과 일부 수를 전체처럼 말하지 않는다.
    const status = await api<{ passCriterion: { rule: string } }>(base + '/operations-status');
    expect(status.passCriterion.rule).toBe('held');
    await page.route('**/projects/' + id, async (route) => {
      const response = await route.fetch();
      const project = await response.json();
      delete project.validationPolicy;
      await route.fulfill({ response, json: project });
    });
    let pages = 0;
    let confirmed = true;
    // 전체 집계 경로가 없는 이전 서버에서 쪽별로 읽을 때도 한도와 날짜 경계를 지킨다.
    await page.route(/\/decision-summary\?.*/, (r) => r.fulfill({ status: 404, json: {} }));
    const bounds: [string | null, string | null][] = [];
    await page.route(/\/decisions\?.*/, (r) => {
      const params = new URL(r.request().url()).searchParams;
      bounds.push([params.get('start'), params.get('end')]);
      const n = pages++;
      const items = Array.from({ length: 1000 }, (_, i) => ({
        decisionId: 'part-' + n + '-' + i,
        modelId: model,
        time: new Date().toISOString(),
        source: i % 2 === 0 ? 'api' : 'run',
        trial: i === 999,
        verdict: i < 300 ? '합격' : i < 700 ? '불합격' : '재검',
        overrideHistory: confirmed && i < 100 ? [{ decision: 'OK' }] : [],
      }));
      return r.fulfill({ json: { items, nextCursor: items.at(-1)?.decisionId } });
    });
    await page.reload();
    await expect(today.locator('.op-stats b')).toHaveText([
      '9,990장 이상',
      '10장 이상',
      '3,000장 이상',
      '4,000장 이상',
      '2,990장 이상',
      '1,000장 이상',
    ]);
    expect(pages).toBe(10);
    const todayBounds = [clock.start, clock.end];
    await expect(today).toContainText(`${clock.day} 00:00부터 · 현장 시간대 ${zone}`);
    expect(bounds).toEqual(Array(10).fill(todayBounds));
    await expect(page.getByRole('region', { name: '상태', exact: true })).toContainText(
      '기준 미충족 · 합격 후보 재검',
    );
    await expect(today).toContainText('처음 10,000장');
    await expect(today.locator('.op-stats > div').nth(1)).toHaveText('10장 이상비운영 검사');
    await expect(inputs).toContainText('일부 기록만 읽어 마지막 시각을 알 수 없습니다.');
    await expect(inputs).not.toContainText('오늘 마지막 요청');
    confirmed = false;
    await page.reload();
    await expect(today.locator('.op-stats b').last()).toHaveText('확인 불가');
    await expect(today).toContainText('표로 보기');

    expect(errors).toEqual([]);
  },
);

test('판정이 손상되면 누락 범위를 알리고 집계된 확정분만 펼쳐 보며 복구 뒤 수율을 다시 표시한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '집계 확인',
    task: 'classification',
  });
  const url = '/p/' + id + '/operate/trends';
  let partial = true,
    known = false;
  await page.route('**/operation-trends?days=30', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    if (known) {
      data.totals = {
        total: 1,
        passed: 1,
        failed: 0,
        pending: 0,
        routed: 0,
        yieldRate: 1,
        reviewRate: 0,
      };
      Object.assign(data.days.at(-1), data.totals);
    }
    await route.fulfill({
      response,
      json: { ...data, uncertainRecords: partial ? 2 : 0, openLineReviews: partial ? null : 0 },
    });
  });
  await page.goto(url);
  const alert = page.getByRole('alert').filter({ hasText: '전체 기간의 결정 기록 2건' });
  await expect(alert).toBeVisible();
  await expect(page.getByText('이 기간에 검사 기록이 없습니다')).toHaveCount(0);
  await expect(page.getByText('이 기간에 집계할 수 있는 기록이 없습니다')).toBeVisible();
  await expect(page.getByText('부품 번호·사진 이름 검색')).toBeVisible();
  await page.getByText('부품 번호·사진 이름 검색', { exact: true }).click();
  await expect(page.getByText('읽지 못한 기록은 검색 결과에서 빠집니다.')).toBeVisible();
  known = true;
  await page.reload();
  await expect(alert).toContainText('현장 기록');
  const metrics = page.locator('.trends-kpis');
  await expect(metrics).toBeHidden();
  await page.locator('summary').filter({ hasText: '집계할 수 있는 기록' }).click();
  await expect(metrics).toContainText('100.0%');
  partial = false;
  await page.reload();
  await expect(metrics).toBeVisible();
  await expect(alert).toHaveCount(0);
  await expect(page.locator('summary').filter({ hasText: '집계할 수 있는 기록' })).toHaveCount(0);
  await expect(page.getByText('읽지 못한 기록은 검색 결과에서 빠집니다.')).toHaveCount(0);
});

test('확인 대기와 근거 누락을 놓친 불량 0건으로 보고하지 않으며 열리지 않는 사진은 다시 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '보류 대조',
    task: 'classification',
  });
  const route = '/p/' + id + '/operate/trends';
  const card = page.locator('[aria-labelledby="trends-hold"]');
  let scenario = 'open';
  let photos = 0;
  await page.route('**/photo-check.png', async (r) => {
    if (!photos++) return r.fulfill({ status: 404, body: '' });
    await r.fulfill({ contentType: 'image/png', body: partImage(6, true) });
  });
  await page.route('**/operation-trends?days=30', async (r) => {
    const response = await r.fetch();
    const data = await response.json();
    const hold = {
      modelId: 'trained',
      held: 6,
      confirmedPass: 0,
      confirmedFail: 0,
      open: 6,
      basisUnknown: 2,
      firstHeldDay: data.start,
      lastMissDay: null,
      misses: [],
    };
    if (scenario === 'open') hold.firstHeldDay = data.end;
    if (scenario === 'unknown') Object.assign(hold, { held: 0, open: 0, firstHeldDay: null });
    if (scenario === 'partial') Object.assign(hold, { confirmedPass: 1, open: 5 });
    if (scenario === 'deleted')
      Object.assign(hold, {
        held: 2,
        confirmedFail: 1,
        open: 1,
        deletedOpen: 1,
        basisUnknown: 0,
        lastMissDay: data.end,
        misses: [
          {
            decisionId: 'removed',
            name: '삭제-근거.png',
            time: new Date().toISOString(),
            imageUrl: null,
            inspectionDeleted: true,
          },
        ],
      });
    if (scenario === 'photo')
      Object.assign(hold, {
        confirmedFail: 1,
        open: 5,
        lastMissDay: data.end,
        misses: [
          {
            decisionId: 'sample',
            name: '확인-누락.png',
            time: new Date().toISOString(),
            imageUrl: '/photo-check.png',
          },
        ],
      });
    const totals = {
      total: 8,
      passed: hold.confirmedPass,
      failed: hold.confirmedFail,
      pending: 8 - hold.confirmedFail - hold.confirmedPass,
      routed: 8,
      yieldRate: hold.confirmedFail ? 0 : hold.confirmedPass ? 1 : null,
      reviewRate: 1,
    };
    if (scenario === 'deleted') {
      Object.assign(totals, {
        passed: 6,
        pending: 1,
        routed: 2,
        yieldRate: 6 / 7,
        reviewRate: 2 / 8,
      });
      data.openDeletedReviews = data.deletedPending = 1;
    }
    Object.assign(data.days.at(-1), totals);
    return r.fulfill({
      response,
      json: {
        ...data,
        activeModelId: hold.modelId,
        hold,
        totals,
        failedPhotos: totals.failed,
        pareto: totals.failed ? [{ type: null, count: 1 }] : [],
      },
    });
  });
  for (const example of ['open', 'unknown', 'partial', 'photo']) {
    scenario = example;
    await page.goto(route);
    // 견줄 확정이 없으면 0뿐인 대조 칸을 보이지 않는다.
    if (example === 'open' || example === 'unknown') await expect(card).toHaveCount(0);
    else {
      await expect(card).toContainText('이전 재검 2장');
      await expect(card).not.toContainText(/동안 놓쳤을 불량이 없었습니다|놓쳤을 불량 0장/);
    }
    const note = page.locator('.trends-pair').getByText('확인 대기 사진을 확정하면 표시합니다.');
    const chart = page.getByRole('group', { name: /^확정분 수율\./ });
    await expect(chart).toBeVisible();
    const caution = page.getByTestId('yield-caution');
    if (example === 'open' || example === 'unknown') {
      await expect(caution).toHaveCount(0);
      await expect(page.locator('.trends-kpis > div').nth(1)).toContainText('확인 대기 8장');
      await expect(note).toBeVisible();
      await expect(page.locator('.trends-kpis b').nth(1)).toHaveText('—');
    } else {
      await expect(caution).toContainText('확인 대기가 검사의 87.5%입니다.');
      await expect(caution).toContainText('라인의 양품 비율과 다를 수 있습니다.');
      await expect(note).toHaveCount(0);
      await expect(page.locator('.trends-kpis b').nth(1)).toHaveText(
        example === 'photo' ? '0.0%' : '100.0%',
      );
    }
    if (example === 'photo') {
      await expect(card).toContainText(/마지막으로 놓쳤을 불량이 나온 날: \d{4}년.+요일/);
      await expect(card).not.toContainText('0일 전');
    }
    if (example === 'partial')
      await expect(card.locator('.hold-headline')).toHaveText('사람이 확정한 1장 중 불합격 0장');
  }
  await expect(card).toContainText('모델 판단대로였다면 놓쳤을 불량 1장');
  await card.scrollIntoViewIfNeeded();
  await expect(card).toContainText('사진을 열 수 없습니다');
  await expect(card.locator('a[href$="photo-check.png"]')).toHaveCount(0);
  await card.getByRole('button', { name: /사진 다시 읽기/ }).click();
  await expect(card.getByRole('img', { name: '놓쳤을 불량 사진 확인-누락.png' })).toBeVisible();
  await expect(card).not.toContainText('사진을 열 수 없습니다');
  await expect
    .poll(() =>
      card
        .locator('img[alt="놓쳤을 불량 사진 확인-누락.png"]')
        .evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0),
    )
    .toBe(true);

  expect(photos).toBe(2);

  // 일시 장애와 달리 삭제한 검사의 원본을 재요청하지 않는다. 20% 미만에서도 사진 누락을 밝힌다.
  scenario = 'deleted';
  await page.goto(route);
  await expect(card).toContainText('모델 판단대로였다면 놓쳤을 불량 1장');
  await expect(card).toContainText('검사 삭제됨');
  await expect(card).toContainText('삭제-근거.png');
  await expect(card.getByRole('button', { name: '사진 다시 읽기' })).toHaveCount(0);
  await expect(card.locator('.evidence img')).toHaveCount(0);
  await expect(page.getByText(/확인 대기 중 1장은 삭제한 검사의 기록입니다/)).toHaveCount(2);
  await expect(page.getByTestId('yield-caution')).toHaveCount(0);
  expect(photos).toBe(2);
});

test('끝만 다른 긴 불량 종류를 눈금에서 구별하고 표의 장수와 비율을 한 줄로 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '불량 종류별 누적 비율',
    task: 'classification',
  });
  const first = '표면'.repeat(49) + '부';
  const names = [first + '가', first + '나', '거품', '긁힘', '깨짐', '변색', '산화', '오염'];
  await page.route('**/operation-trends?days=30', async (r) => {
    const response = await r.fetch();
    const data = await response.json();
    const pareto = names.map((type) => ({ type, count: 1 }));
    const totals = {
      total: 8,
      passed: 0,
      failed: 8,
      pending: 0,
      routed: 0,
      yieldRate: 0,
      reviewRate: 0,
    };
    Object.assign(data.days.at(-1), totals);
    await r.fulfill({ response, json: { ...data, totals, failedPhotos: 8, pareto } });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/' + id + '/operate/trends');
  const card = page.locator('[aria-labelledby="trends-pareto"]');
  const chart = card.getByRole('group');
  const ticks = chart.locator('text.ac-tick[text-anchor="middle"]');
  await expect(ticks).toHaveCount(8);
  await chart.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  const table = card.getByRole('table');
  await expect(table.getByRole('rowheader')).toHaveText(names);
  const lines = await table.locator('th.num,td.num,button').evaluateAll((cells) =>
    cells.map((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return new Set(Array.from(range.getClientRects(), (rect) => rect.top)).size;
    }),
  );
  expect(lines.length).toBe(35);
  expect.soft(Math.max(...lines)).toBe(1);
  const labels = await ticks.allTextContents();
  expect.soft(labels[0]).toMatch(/^표.*….*가$/);
  expect.soft(labels[1]).toMatch(/^표.*….*나$/);
  await page.mouse.move(1, 1);
  await chart.press('Home');
  await expect(chart.locator('.chart-tip b')).toHaveText(names[0]!);
  await chart.press('ArrowRight');
  await expect(chart.locator('.chart-tip b')).toHaveText(names[1]!);
  await chart.press('Enter');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
  expect(new URL(page.url()).searchParams.get('type')).toBe(names[1]);
});

test('기타 막대와 표에서 접은 모든 불량 종류를 열고 개별 판정 기록까지 이동한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '불량 분포',
    task: 'classification',
  });
  await page.route('**/operation-trends?days=30', async (r) => {
    const response = await r.fetch();
    const data = await response.json();
    const totals = {
      total: 11,
      passed: 0,
      failed: 11,
      pending: 0,
      routed: 0,
      yieldRate: 0,
      reviewRate: 0,
    };
    Object.assign(data.days.at(-1), totals);
    const pareto = Array.from({ length: 11 }, (_, i) => ({
      type: i === 10 ? null : '종류 ' + i,
      count: 1,
    }));
    await r.fulfill({ response, json: { ...data, totals, failedPhotos: 11, pareto } });
  });
  await page.goto('/p/' + id + '/operate/trends');
  const card = page.locator('[aria-labelledby="trends-pareto"]');
  await expect(card).toContainText('9개 종류');
  await expect(card).not.toContainText('진하게 표시했습니다');
  await expect(card).toContainText('81.8%');
  const chart = card.getByRole('group');
  await chart.focus();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  const more = card.getByRole('button', { name: /기타.*접기/ });
  await expect(more).toBeFocused();
  await expect(card.getByRole('button', { name: '기록 보기' })).toHaveCount(11);
  await expect(card.getByText('종류 8', { exact: true }).last()).toBeVisible();
  // 80%는 접힌 항목 중 둘째인 9종째에서 처음 넘는다.
  const labels = card.locator('tbody th[scope=row]:not([colspan])');
  await expect(labels).toHaveCount(11);
  const weights = await labels.evaluateAll((cells) =>
    cells.map((cell) => Number(getComputedStyle(cell).fontWeight)),
  );
  expect(Math.min(...weights.slice(0, 9))).toBeGreaterThan(Math.max(...weights.slice(9)));
  await more.click();
  await expect(card.getByRole('button', { name: '기록 보기' })).toHaveCount(7);
  await card.getByRole('button', { name: /기타.*펼치기/ }).click();
  await card.getByRole('button', { name: '기록 보기' }).last().click();
  await expect(page).toHaveURL(/type=&/);
  await expect(page.getByText('종류 없는 불합격')).toBeVisible();
});

test('일부 기록을 읽지 못해도 확인된 불합격과 놓쳤을 불량은 수율을 펼치기 전에 보인다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '대조 보류',
    task: 'classification',
  });
  await page.route('**/operation-trends?days=30', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.totals = {
      total: 3,
      passed: 0,
      failed: 2,
      pending: 1,
      routed: 3,
      yieldRate: 0,
      reviewRate: 1,
    };
    Object.assign(data.days.at(-1), data.totals);
    data.hold = {
      modelId: 'active',
      held: 2,
      confirmedPass: 0,
      confirmedFail: 1,
      open: 1,
      basisUnknown: 0,
      firstHeldDay: data.start,
      lastMissDay: data.end,
      misses: [],
    };
    data.pareto = [{ type: null, count: 2 }];
    await route.fulfill({
      response,
      json: {
        ...data,
        activeModelId: 'active',
        failedPhotos: 2,
        uncertainRecords: 1,
        openLineReviews: null,
      },
    });
  });
  await page.goto('/p/' + id + '/operate/trends');
  const alert = page.getByRole('alert').filter({ hasText: '전체 기간의 결정 기록 1건' });
  await expect(alert).toContainText('불합격 2장');
  await expect(alert).toContainText('놓쳤을 불량 1장');
  await expect(page.locator('.trends-kpis')).toBeHidden();
  await page.locator('summary').filter({ hasText: '집계할 수 있는 기록' }).click();
  await expect(page.locator('.trends-kpis')).toBeVisible();
  await expect(page.getByText(/마지막으로 놓쳤을 불량이 나온 날/)).toHaveCount(0);
});
test('조회 기간 전의 놓쳤을 불량은 해당 날짜와 모델로만 조회하며 잘못된 응답은 숨긴다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이전 기록 대조',
    task: 'classification',
  });
  const day = '2020-02-29';
  const card = page.locator('[aria-labelledby="trends-hold"]');
  const fold = card.locator('summary', { hasText: '그날의 불합격 기록 보기' });
  let active = 'held-active';
  await page.route('**/operation-trends?days=7', async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    await route.fulfill({
      response,
      json: {
        ...report,
        activeModelId: active,
        hold: {
          modelId: 'held-active',
          held: 0,
          confirmedPass: 0,
          confirmedFail: 0,
          open: 0,
          basisUnknown: 0,
          firstHeldDay: day,
          lastMissDay: day,
          misses: [],
        },
      },
    });
  });
  const base = '/p/' + id + '/operate/trends?days=7';
  let ii = 0;
  const row = {
    project: id,
    modelId: 'held-active',
    decisionId: 'd',
    time: '2020-02-29T12:00:00Z',
    name: '기록.png',
    verdict: '불합격',
  };
  const variants = [
    { modelId: 'prior' },
    { decisionId: '' },
    { project: 'other' },
    { trial: true },
    { time: '2020-02-27T12:00:00Z' },
    { verdict: '합격' },
  ];
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/decision-search?*', async (route) => {
    if (!ii) await waiting;
    const step = ii++;
    if (step === variants.length)
      return route.fulfill({ status: 507, json: { error: { code: 'disk_nearly_full' } } });
    return route.fulfill({ json: { items: [{ ...row, ...variants[step] }], nextCursor: null } });
  });
  await page.goto(base);
  await expect(page.getByRole('heading', { name: '이 기간에 검사 기록이 없습니다' })).toBeVisible();
  await expect(card).toContainText('조회 기간 이전');
  await expect(card).toContainText('2020년 2월 29일');
  const request = page.waitForRequest((r) => r.url().includes('/decision-search?'));
  await fold.click();
  const params = new URL((await request).url()).searchParams;
  try {
    await expect(card).toContainText('결정 기록을 읽는 중입니다.');
    expect(params.get('modelId')).toBe('held-active');
    expect(params.get('verdict')).toBe('불합격');
    expect(params.get('held')).toBe('true');
    const clock = await api<Clock>(`/projects/${id}/operation-day`);
    expectStart(params.get('start'), day, clock.timeZone);
    expectStart(params.get('end'), '2020-03-01', clock.timeZone);
  } finally {
    release();
  }
  for (const [index] of variants.entries()) {
    await expect.poll(() => ii).toBe(index + 1);
    await expect(card.getByRole('alert')).toContainText(
      '대조 조건에 맞는 기록을 확인하지 못했습니다.',
    );
    await expect(card.getByRole('table')).toHaveCount(0);
    const retried = page.waitForResponse((r) => r.url().includes('/decision-search?'));
    await card.getByRole('button', { name: '다시 시도' }).click();
    expect((await retried).status()).toBe(index === variants.length - 1 ? 507 : 200);
  }
  await expect(card.getByRole('alert')).toContainText('서버의 저장 공간이 부족합니다.');
  await expect(card.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
    'href',
    '/admin/storage?project=' + id,
  );
  await expect(card.getByRole('table')).toHaveCount(0);
  await card.getByRole('button', { name: '다시 시도' }).click();
  await expect(card.getByRole('table')).toContainText('기록.png');
  await expect(card.getByRole('table').getByRole('cell', { name: 'd', exact: true })).toBeVisible();
  await expect(card.getByRole('table').getByRole('cell', { name: '읽지 못함' })).toBeVisible();
  await expect(card.getByRole('checkbox', { name: '사진 해시 전체 보기' })).toHaveCount(0);
  await card.getByRole('button', { name: '다른 모델 포함해 그날의 결정 기록 보기' }).click();
  const to = new URL(page.url()).searchParams;
  expect([to.get('from'), to.get('to'), to.get('held'), to.get('verdict')]).toEqual([
    day,
    day,
    '1',
    '불합격',
  ]);
  active = 'next';
  await page.goto(base);
  await expect(card.getByRole('alert')).toContainText(
    '대조 조건에 맞는 기록을 확인하지 못했습니다.',
  );
  await expect(fold).toHaveCount(0);
});
