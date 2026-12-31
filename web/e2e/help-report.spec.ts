import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import { dialogHelp } from './dialog-help';

// 화면 안의 사용 설명서(도움말)와 보고서 첫 쪽의 인쇄. 가짜 어댑터 위에서 돈다.

/** 설명서는 이 서버의 정적 파일만 읽는다. 바깥 주소로 나가는 요청을 모은다. */
function outsideRequests(context: BrowserContext, origin: string) {
  const outside: string[] = [];
  context.on('request', (r) => {
    const url = r.url();
    if (!url.startsWith(origin) && !url.startsWith('blob:') && !url.startsWith('data:'))
      outside.push(url);
  });
  return outside;
}

async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    page.viewportSize()!.width,
  );
}

/** 그림은 늦게 읽으므로(lazy) 화면에 들어온 것은 그려졌는지, 모든 그림은 이 서버에서 열리는지 본다. */
async function imagesLoaded(page: Page) {
  const broken = await page.evaluate(async () => {
    const images = Array.from(document.querySelectorAll<HTMLImageElement>('.help-doc img'));
    const bad: string[] = [];
    for (const img of images) {
      if (img.complete && img.naturalWidth === 0) bad.push(`not drawn: ${img.src}`);
      const res = await fetch(img.src);
      if (!res.ok || !(res.headers.get('content-type') ?? '').startsWith('image/'))
        bad.push(`${res.status}: ${img.src}`);
    }
    return bad;
  });
  expect(broken).toEqual([]);
}

test('잘못 복사한 절 주소도 목차로 복구하고 다른 화면의 요소로 이동하지 않는다', async ({
  page,
}) => {
  for (const fragment of ['%E0%A4%A', 'main']) {
    await page.goto(`/help/administrator#${fragment}`);
    const manual = page.locator('.help-doc');
    await expect(manual.getByRole('heading', { level: 1 })).toBeFocused();
    await expect(manual.getByRole('status')).toContainText('요청한 절을 찾지 못해');
    await page.getByRole('link', { name: '6. 관리 요약', exact: true }).click();
    await expect(manual.getByRole('heading', { name: '6. 관리 요약' })).toBeInViewport();
    await expect(manual.getByRole('status')).toHaveCount(0);
  }
  await page.goto('/help/administrator#' + encodeURIComponent('운영-영역'));
  const tab = page
    .locator('.help-table td:first-child code')
    .filter({ hasText: /^현황$/ })
    .first();
  await expect(tab).toBeVisible();
  expect(await tab.evaluate((el) => el.getClientRects().length)).toBe(1);
});

test('머리글의 도움말이 지금 화면을 설명하는 설명서 절을 새 탭으로 연다 (F1 포함)', async ({
  page,
  context,
  baseURL,
}) => {
  const outside = outsideRequests(context, baseURL!);
  await page.goto('/p/recent-screw/result?fake=fast');
  const help = page.getByRole('link', { name: /^도움말: 품질 담당자 안내 설명서/ });
  await expect(help).toBeVisible();
  await expect(help).toHaveAttribute('aria-keyshortcuts', 'F1');
  const opened = context.waitForEvent('page');
  await help.click();
  const manual = await opened;
  await expect(manual.getByRole('heading', { level: 1, name: '품질 담당자 안내' })).toBeVisible();
  expect(decodeURIComponent(new URL(manual.url()).hash)).toBe('#5-결과를-읽고-개선');
  const section = manual.getByRole('heading', { level: 2, name: '5. 결과를 읽고 개선' });
  await expect(section).toBeInViewport();
  await expect(section).toBeFocused();
  await imagesLoaded(manual);
  // 설명서 화면에는 도움말 단추를 다시 두지 않는다
  await expect(manual.getByRole('link', { name: /^도움말:/ })).toHaveCount(0);
  await manual.close();

  // F1: 사진과 이름표 화면은 품질 담당자 안내의 3절을 연다
  await page.goto('/p/recent-screw/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '사진과 이름표' })).toBeVisible();
  const byKey = context.waitForEvent('page');
  await page.keyboard.press('F1');
  const keyed = await byKey;
  await expect(
    keyed.getByRole('heading', { level: 2, name: '3. 사진과 이름표 등록' }),
  ).toBeInViewport();
  expect(outside).toEqual([]);
});

test('검사 작업자 안내에 처리 불가·원본 크기·확정 되돌리기의 조건이 나온다', async ({ page }) => {
  await page.goto('/help/inspector-details');
  const manual = page.locator('.help-doc');
  await expect(manual).toContainText('처리하지 못한 사진은 합격으로 확정할 수 없습니다.');
  await expect(manual).not.toContainText('판정하지 못한 사진을 합격으로 확정');
  await expect(manual).toContainText('원래 자동 불합격으로 돌아갑니다.');
  await expect(manual).toContainText('되돌려도 모델의 자동 합격으로 돌아가지 않습니다.');
  await expect(manual).toContainText('되돌리기는 자신이 내린 확정만 취소합니다.');
  await expect(manual).toContainText('긴 변이 최대 2,560픽셀');
  await expect(manual).toContainText('처리 불가 사유');
});

test('설명서에서 설치와 현장 검증 참고 자료의 해당 절을 인터넷 없이 연다', async ({
  context,
  page,
  baseURL,
}) => {
  const outside = outsideRequests(context, baseURL!);
  for (const [slug, label, heading] of [
    ['administrator', '백업 타이머', '예약 백업 타이머'],
    ['administrator', '등록 방법', '사내 웹훅 수신처 등록'],
    ['line-connection', 'PLC 연결과 시운전', 'PLC 연결과 시운전'],
    ['capture-guide', '분할 입력 선택', '영역 분할의 입력 선택'],
    ['capture-guide', '실사진 품질', '같은 사진으로 비교한 분류와 검출'],
  ] as const) {
    await page.goto('/help/' + slug);
    const doc = page.locator('article.help-doc');
    const link = doc.getByRole('link', { name: label, exact: true }).first();
    await expect(link).toBeVisible();
    await link.click();
    const title = doc.getByRole('heading', { name: heading, exact: true });
    await expect(page).toHaveURL(/\/help\/references#/);
    await expect(title).toBeFocused();
    await expect(title).toBeInViewport({ ratio: 1 });
    await expect(doc.locator('.help-repo')).toHaveCount(0);
    await noSideScroll(page);
    await page.goBack();
    await expect(page).toHaveURL('/help/' + slug);
    await expect(link).toBeVisible();
  }
  expect(outside).toEqual([]);
});

test('처리 시간 표에서 모델 입력 크기의 마지막 자릿수가 다음 줄로 떨어지지 않는다', async ({
  page,
}) => {
  await page.goto('/help/limits#4-처리-시간');
  const table = page
    .getByRole('table')
    .filter({ has: page.getByRole('columnheader', { name: '모델 입력', exact: true }) });
  const sizes = table.locator('tbody tr td:nth-child(3)');
  await expect(sizes).toHaveText(['256×256', '224×224', '416×416', '256×256', '256×256']);
  for (const width of [820, 1366, 1920, 2560]) {
    await page.setViewportSize({ width, height: 900 });
    await noSideScroll(page);
    const lines = await sizes.evaluateAll((cells) =>
      cells.map((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        return range.getClientRects().length;
      }),
    );
    expect(lines).toEqual([1, 1, 1, 1, 1]);
    if (width >= 1366) {
      expect(
        await table.evaluate((el) => el.scrollWidth - el.parentElement!.clientWidth),
      ).toBeLessThanOrEqual(1);
    }
  }
});

test('설명서 화면: 목차와 절 이동, 쪽 사이 링크, 없는 쪽, 두 테마와 1366·1920 폭', async ({
  page,
}) => {
  await page.goto('/help');
  await expect(page.getByRole('heading', { level: 1, name: '사용 설명서' })).toBeVisible();
  const contents = page.getByRole('navigation', { name: '설명서 목차' });
  // 첫 화면과 목차의 22쪽 모두 확인한다. 다른 쪽이 새 항목으로 바뀐 경우도 감지한다.
  const links = contents.locator('.help-pages a');
  await expect(links).toHaveCount(22);
  await expect(links).toHaveText([
    '설명서 처음',
    '처음 10분',
    '품질 담당자 안내',
    '자료 정리: 사진 찾기, 태그, 촬영 정보, 자료 시점 저장',
    '검사 작업자 안내',
    '검사 작업자: 자세한 설명',
    '자동 합격과 사람 확인',
    '변화 감지와 자동 합격 보류',
    '보고서와 서명',
    '관리자 안내',
    '가능한 범위와 한계',
    '시범 운영 안내',
    '촬영 안내',
    '이름표 기준 안내',
    '용어집',
    '라인 연결',
    '라인 시운전 기록',
    '라인 응답 시간',
    '설치와 평가 참고 자료',
    '모델이 본 곳',
    'Windows PC에서 접속하기',
    '품목 평가표',
  ]);
  await contents.getByRole('link', { name: '라인 시운전 기록', exact: true }).click();
  await page
    .locator('article.help-doc')
    .getByRole('link', { name: '설치할 때 사용한 경로', exact: true })
    .click();
  const install = page.getByRole('heading', { name: '2. 설치', exact: true });
  expect(decodeURIComponent(new URL(page.url()).hash)).toBe('#2-설치');
  await expect(install).toBeFocused();
  await expect(install).toBeInViewport({ ratio: 1 });
  await expect(page.locator('article.help-doc')).toContainText('--require-hashes');
  await noSideScroll(page);
  const line = contents.getByRole('link', { name: '라인 연결', exact: true });
  await expect(line).toHaveAttribute('href', '/help/line-connection');
  await line.click();
  await expect(page.getByRole('heading', { level: 1, name: '라인 연결' })).toBeFocused();
  await expect(line).toHaveAttribute('aria-current', 'page');
  await contents.getByRole('link', { name: '보고서와 서명', exact: true }).click();
  await expect(page).toHaveURL(/\/help\/reports$/);
  await expect(page.getByRole('heading', { level: 1, name: '보고서와 서명' })).toBeFocused();
  await expect(contents.getByRole('link', { name: '보고서와 서명', exact: true })).toHaveAttribute(
    'aria-current',
    'page',
  );
  const article = page.locator('article.help-doc');
  await expect(
    article.getByRole('row').filter({ hasText: '불량 사진 집계 CSV 내려받기' }),
  ).toContainText('놓친 불량 사진');
  const evaluation = article.getByRole('row').filter({ hasText: '모델 평가 집계 CSV 내려받기' });
  await expect(evaluation).toContainText('종류 분류, 문자 읽기, 사진 복원');
  await expect(evaluation).toContainText('0.95는 95%');
  await expect(evaluation).toContainText('복원 전후의 값');
  await expect(article).toContainText(
    '화면을 다시 열면 모델 결과 보고서 또는 현장 검사 보고서를 누릅니다.',
  );
  await contents.getByRole('link', { name: '3. 서명과 보관' }).click();
  await expect(page.getByRole('heading', { level: 2, name: '3. 서명과 보관' })).toBeInViewport();
  await imagesLoaded(page);

  // 본문 안의 다른 쪽 링크는 같은 화면 안에서 연다
  await page.goto('/help/reports');
  await page
    .locator('.help-doc')
    .getByRole('link', { name: '자동 합격과 사람 확인', exact: true })
    .first()
    .click();
  await expect(
    page.getByRole('heading', { level: 1, name: '자동 합격과 사람 확인' }),
  ).toBeVisible();

  for (const width of [1366, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      for (const slug of ['reports', 'quality', 'glossary']) {
        await page.goto(`/help/${slug}`);
        await expect(page.locator('.help-doc h1')).toBeVisible();
        await noSideScroll(page);
      }
    }
  }

  await page.goto('/help/no-such-page');
  await expect(
    page.getByRole('heading', { level: 1, name: '이 설명서 쪽을 찾을 수 없습니다.' }),
  ).toBeVisible();
});

/** 보고서를 만들고 「인쇄·PDF로 저장」으로 연 새 창을 돌려준다. 인쇄 창은 시험에서 열지 않고 불렸는지만 본다. */
async function printReport(context: BrowserContext, card: ReturnType<Page['locator']>) {
  await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 15_000 });
  await expect(card.getByText(/첫 쪽은 서명용 요약입니다/)).toBeVisible();
  const opened = context.waitForEvent('page');
  await card.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
  const popup = await opened;
  await popup.waitForURL(/^blob:/);
  await expect(card.getByText(/새 창에서 보고서와 인쇄 창을 열었습니다/)).toBeVisible();
  await expect
    .poll(() => popup.evaluate(() => (window as { printed?: number }).printed ?? 0))
    .toBe(1);
  return popup;
}

/** 인쇄 매체에서 첫 쪽이 A4 한 쪽(여백을 뺀 186 × 271 mm)에 들어가는지 잰다. */
async function coverFitsA4(popup: Page) {
  await popup.setViewportSize({ width: 1920, height: 1080 });
  expect((await popup.locator('section.cover').boundingBox())!.width).toBeGreaterThan(1000);
  await popup.setViewportSize({ width: 703, height: 1024 });
  await popup.emulateMedia({ media: 'print', colorScheme: 'light' });
  const box = await popup.locator('section.cover').boundingBox();
  expect(box!.height).toBeLessThanOrEqual(1024);
  expect(await popup.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(703);
  await popup.emulateMedia({ media: 'screen' });
}

async function stubPrint(context: BrowserContext) {
  await context.addInitScript(() => {
    window.print = () => {
      const w = window as { printed?: number };
      w.printed = (w.printed ?? 0) + 1;
    };
  });
}

test('모델 보고서 인쇄: 첫 쪽에 요약, 그래프 두 개, 서명란이 있고 A4 한 쪽에 들어간다', async ({
  page,
  context,
}) => {
  await stubPrint(context);
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  const card = page.locator('.report-box').first();
  const popup = await printReport(context, card);
  await expect(card.getByRole('link', { name: '보고서 안내를 새 탭에서 엽니다' })).toHaveAttribute(
    'href',
    '/help/reports',
  );

  const cover = popup.locator('section.cover');
  await expect(cover.getByRole('heading', { level: 1 })).toContainText('모델 결과 보고서');
  for (const label of ['놓친 불량', '사람이 확인할 사진', '과검출', '평가 사진'])
    await expect(cover.locator('.kpis')).toContainText(label);
  await expect(cover).toContainText('자동 합격 근거');
  const charts = cover.locator('svg.chart');
  await expect(charts).toHaveCount(2);
  // 막대는 키보드로 닿고 읽기 프로그램이 값을 읽는다
  const bar = charts.first().locator('g.bar').first();
  await expect(bar).toHaveAttribute('tabindex', '0');
  await expect(bar).toHaveAttribute('aria-label', /\d/);
  const sign = cover.getByRole('region', { name: '확인 및 승인' }).getByRole('table');
  for (const row of ['작성', '검토', '승인']) await expect(sign).toContainText(row);
  // 첫 쪽 다음에 상세 기록이 이어진다
  await expect(popup.getByRole('heading', { level: 2, name: /^상세 기록/ })).toBeVisible();
  await coverFitsA4(popup);
  // 어두운 화면에서도 글자와 배경이 구분된다
  await popup.emulateMedia({ colorScheme: 'dark' });
  const [fg, bg] = await popup.evaluate(() => {
    const s = getComputedStyle(document.body);
    return [s.color, s.backgroundColor];
  });
  expect(fg).not.toBe(bg);
});

test('현장 검사 보고서 인쇄: 첫 쪽에 자동 합격이 없고 합격은 사람이 확정했다고 나온다', async ({
  page,
  context,
}) => {
  await stubPrint(context);
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  const card = page.getByRole('group', { name: '보고서와 CSV' });
  await card.getByRole('button', { name: '현장 검사 보고서' }).click();
  const popup = await printReport(context, card);
  const cover = popup.locator('section.cover');
  for (const label of [
    '놓친 불량 정정',
    '재검률',
    '모델 판단과 다르게 합격',
    '확인 없이 자동 합격',
  ])
    await expect(cover.locator('.kpis')).toContainText(label);
  await expect(cover.locator('.kpis')).toContainText('자동 합격 없음');
  await expect(cover).toContainText('이번 버전은 자동 합격을 열지 않습니다.');
  await expect(cover).toContainText('사진 번호 3, 4');
  await expect(cover).toContainText('모델 판단대로였다면 놓쳤을 불량 3장');
  await expect(cover.locator('svg.chart')).toHaveCount(2);
  await expect(
    cover.getByRole('region', { name: '확인 및 승인' }).getByRole('table'),
  ).toBeVisible();
  await coverFitsA4(popup);
});

test('아래 단계 절도 목차에 표시하고, 위로 움직인 뒤 같은 절을 한 번 더 열 수 있다', async ({
  page,
}) => {
  await page.goto('/help/administrator#' + encodeURIComponent('운영-추이'));
  const selected = page.locator('.help-outline a[aria-current="location"]');
  const heading = page.locator('article.help-doc h3').filter({ hasText: /^운영 추이$/ });
  await expect(selected).toHaveText('운영 추이');
  await expect(heading).toBeFocused();
  await expect(selected).toBeInViewport({ ratio: 1 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(heading).not.toBeInViewport();
  await selected.click();
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport({ ratio: 1 });
  await expect
    .poll(() => heading.evaluate((node) => node.getBoundingClientRect().top))
    .toBeGreaterThan(60);
});
test('품질 담당자 안내의 목차에서 초안 검토와 기존 이름표 가져오기를 바로 연다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/help');
  const nav = page.getByRole('navigation', { name: '설명서 목차' });
  await nav.getByRole('link', { name: '품질 담당자 안내', exact: true }).click();
  for (const name of ['라벨링 보조: 초안', '기존 이름표 가져오기']) {
    const link = nav.locator('.help-outline').getByRole('link', { name, exact: true });
    await link.click();
    const heading = page.locator('article.help-doc').getByRole('heading', { name, exact: true });
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
    await expect(link).toHaveAttribute('aria-current', 'location');
    await expect(link).toBeInViewport({ ratio: 1 });
  }
});

test('설명서 처음에서는 쪽 이름으로 이동하고 절이 있는 쪽에서만 쪽 목록 단추를 안내한다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/help');
  await expect(page.locator('.help-doc')).toContainText('절이 있는 쪽에서는');
  await expect(page.getByRole('button', { name: '쪽 목록', exact: true })).toHaveCount(0);
  await page.locator('.help-pages').getByRole('link', { name: '관리자 안내' }).click();
  await expect(page.locator('.help-doc h1')).toHaveText('관리자 안내');
  await expect(page.getByRole('button', { name: '쪽 목록', exact: true })).toBeVisible();
});

test('도움말에서 선택한 제목 바로 위를 조금 보더라도 목차는 그 제목에 머문다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/help/administrator#' + encodeURIComponent('운영-추이'));
  const selected = page.locator('.help-outline a[aria-current="location"]');
  const heading = page
    .locator('article.help-doc')
    .getByRole('heading', { name: '운영 추이', exact: true });
  await expect(heading).toBeFocused();
  await expect(selected).toHaveText('운영 추이');
  await heading.evaluate((node) => node.scrollIntoView({ block: 'center' }));
  await page.evaluate(() => window.scrollBy(0, 120));
  await expect(heading).toBeInViewport({ ratio: 1 });
  await expect(heading).toBeFocused();
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
  await expect(selected).toHaveText('운영 추이');
  await page.evaluate(() => window.scrollBy(0, -640));
  await expect(heading).not.toBeInViewport();
  await expect(selected).toHaveCount(1);
  await expect(selected).not.toHaveText('운영 추이');
  // 줄바꿈에 따라 같은 거리에서 보이는 문단이 다르므로 앞의 세 절을 차례로 맨 위에 놓는다.
  for (const title of ['확인 대기와 오늘 판정 확인', '미처리 내역 대조', '운영 영역']) {
    const earlier = page
      .locator('article.help-doc')
      .getByRole('heading', { name: title, exact: true });
    await earlier.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await expect(earlier).toBeInViewport({ ratio: 1 });
    await expect(selected).toHaveText(title);
    await expect(selected).toBeInViewport({ ratio: 1 });
  }
  await expect(heading).not.toBeInViewport();
  await expect(selected).toHaveText('운영 영역');
});

test('설명서를 스크롤하면 읽는 절이 목차에 보이고 쪽 목록으로 돌아갈 수 있다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/help/administrator');
  const first = page.locator('article.help-doc h1');
  await expect(first).toBeFocused();
  const current = page.locator('.help-outline a[aria-current="location"]');
  const heading = (name: string) =>
    page.locator('article.help-doc').getByRole('heading', { name, exact: true });
  for (const name of ['백업 기록', '계정', '사용량 확인하기']) {
    await heading(name).evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await expect(current).toHaveText(name);
    await expect(current).toBeInViewport({ ratio: 1 });
    await expect(first).toBeFocused();
    await expect(page).toHaveURL(/\/help\/administrator$/);
    expect(
      await current.evaluate((link) => {
        const rect = link.getBoundingClientRect();
        return link.contains(document.elementFromPoint(rect.left + 5, rect.top + 5));
      }),
    ).toBe(true);
  }
  const y = await page.evaluate(() => window.scrollY);
  const list = page.getByRole('button', { name: '쪽 목록', exact: true });
  await expect(list).toBeInViewport({ ratio: 1 });
  expect(
    await list.evaluate(
      (button) =>
        button.getBoundingClientRect().top -
        (document.querySelector('header.top')?.getBoundingClientRect().bottom ?? 0),
    ),
  ).toBeGreaterThanOrEqual(0);
  await list.click();
  const selected = page.locator('.help-pages a[aria-current="page"]');
  await expect(selected).toBeInViewport({ ratio: 1 });
  await expect(selected).toBeFocused();
  expect(await page.evaluate(() => window.scrollY)).toBe(y);
  await page.locator('.help-pages').getByRole('link', { name: '검사 작업자 안내' }).click();
  await expect(first).toHaveText('검사 작업자 안내');
  await expect(first).toBeInViewport({ ratio: 1 });
});

test('설명서 그림을 키보드로 크게 보고 원본 배율과 맞춤을 바꾼 뒤 읽던 곳으로 돌아간다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/help/administrator');
  const figure = page.locator('.help-figure').last();
  const open = figure.getByRole('button', { name: /그림 크게 보기/ });
  await expect(open).toBeVisible();
  await figure.evaluate((n) => n.scrollIntoView({ block: 'center' }));
  await open.evaluate((n) => n.focus({ preventScroll: true }));
  const position = await page.evaluate(() => window.scrollY);
  const source = figure.locator('img');
  const alt = await source.getAttribute('alt');
  expect(alt).toBeTruthy();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: alt! });
  await expect(dialog).toBeVisible();
  await expect(dialog).toBeInViewport({ ratio: 1 });
  const image = dialog.getByRole('img', { name: alt! });
  const region = dialog.getByRole('region', { name: '그림 보기' });
  expect(await region.evaluate((n) => n.clientWidth)).toBeGreaterThanOrEqual(1300);
  expect(await region.evaluate((n) => n.clientHeight)).toBeGreaterThanOrEqual(600);
  const fit = dialog.getByRole('button', { name: '화면에 맞춤' });
  await expect(fit).toHaveAttribute('aria-pressed', 'true');
  await expect(image).toBeInViewport({ ratio: 1 });
  const w = await source.evaluate(async (n) => {
    const image = n as HTMLImageElement;
    await image.decode();
    return image.naturalWidth;
  });
  for (const level of [100, 200]) {
    const scale = dialog.getByRole('button', { name: level + '%', exact: true });
    await scale.click();
    await expect(scale).toHaveAttribute('aria-pressed', 'true');
    await expect
      .poll(() => image.evaluate((n) => n.getBoundingClientRect().width))
      .toBe((w * level) / 100);
    if (level === 100 && w <= 1300) {
      expect(await region.evaluate((n) => n.scrollWidth - n.clientWidth)).toBe(0);
    }
  }
  await region.focus();
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => region.evaluate((n) => n.scrollLeft)).toBeGreaterThan(0);
  await fit.click();
  await expect(image).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(open).toBeFocused();
  expect(await page.evaluate(() => window.scrollY)).toBe(position);
  await noSideScroll(page);
});

test('보고서 쪽의 그림도 원본 크기를 확보하고 좁은 화면과 인쇄에서 조작 단추가 본문을 가리지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 640, height: 768 });
  await page.goto('/help/reports');
  const figure = page.locator('.help-figure').first();
  const chart = figure.locator('img');
  await chart.scrollIntoViewIfNeeded();
  const [width, height, naturalWidth, naturalHeight] = await chart.evaluate(async (n) => {
    const image = n as HTMLImageElement;
    await image.decode();
    return [
      Number(image.getAttribute('width')),
      Number(image.getAttribute('height')),
      image.naturalWidth,
      image.naturalHeight,
    ];
  });
  expect([width, height]).toEqual([naturalWidth, naturalHeight]);
  expect(naturalWidth).toBeGreaterThan(640); // 창보다 넓은 그림이다
  await chart.click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeInViewport({ ratio: 1 });
  await dialog.getByRole('button', { name: '200%', exact: true }).click();
  await expect(dialog.getByRole('button', { name: '닫기', exact: true })).toBeInViewport({
    ratio: 1,
  });
  await noSideScroll(page);
  await dialog.getByRole('button', { name: '닫기', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await page.emulateMedia({ media: 'print' });
  await expect(figure.getByText('그림 크게 보기', { exact: true })).toBeHidden();
  await expect(chart).toBeVisible();
  await expect(figure.locator('figcaption')).toBeVisible();
});

test('설명서 인쇄는 보지 않은 그림까지 준비하며 취소하거나 다른 쪽으로 가면 인쇄하지 않는다', async ({
  page,
  context,
}) => {
  await stubPrint(context);
  let resume = () => {};
  const pending = new Promise<void>((done) => (resume = done));
  await page.route(/\.png(\?|$)/, async (route) => {
    await pending;
    return route.continue();
  });
  const count = () => page.evaluate(() => (window as { printed?: number }).printed ?? 0);
  try {
    await page.goto('/help/quality', { waitUntil: 'domcontentloaded' });
    const print = page.getByRole('button', { name: '이 쪽 인쇄', exact: true });
    await print.click();
    expect(await count()).toBe(0);
    await expect(
      page.getByRole('status').filter({ hasText: '인쇄할 그림을 준비하고 있습니다.' }),
    ).toBeVisible();
    await page.getByRole('button', { name: '인쇄 준비 취소' }).click();
    await expect(print).toBeEnabled();
    await print.click();
    await expect(print).toBeDisabled();
    await page.locator('.help-pages a[href="/help/administrator"]').click();
    await expect(page.locator('.help-doc h1')).toHaveText('관리자 안내');
    resume();
    await page.waitForLoadState('networkidle');
    expect(await count()).toBe(0);
    await print.click();
    await expect.poll(count).toBe(1);
    const ready = await page.locator('.help-doc img').evaluateAll((images) =>
      images.map((node) => {
        const image = node as HTMLImageElement;
        return image.complete && image.naturalWidth > 0;
      }),
    );
    expect(ready.length).toBeGreaterThan(1);
    expect(ready.every(Boolean)).toBe(true);
    await expect(print).toBeEnabled();
  } finally {
    resume();
  }
});

test('설명서 인쇄 전 빠진 그림을 알리고 다시 읽거나 누락을 표시한 채 인쇄할 수 있다', async ({
  page,
  context,
}) => {
  await stubPrint(context);
  const failed = /\.png(\?|$)/;
  await page.route(failed, (route) => route.abort('connectionreset'));
  await page.goto('/help/administrator');
  const print = page.getByRole('button', { name: '이 쪽 인쇄', exact: true });
  const count = () => page.evaluate(() => (window as { printed?: number }).printed ?? 0);
  await print.click();
  await expect(page.getByRole('alert')).toContainText('그림을 모두 읽지 못했습니다.');
  expect(await count()).toBe(0);
  await page.getByRole('button', { name: '읽은 내용만 인쇄' }).click();
  await expect.poll(count).toBe(1);
  await page.emulateMedia({ media: 'print' });
  await expect(page.getByText(/그림을 표시할 수 없습니다/).first()).toBeVisible();
  await expect(page.getByText('그림 다시 읽기').first()).toBeHidden();
  await page.emulateMedia({ media: 'screen' });
  await print.click();
  await page.getByRole('button', { name: '빠진 그림으로 이동' }).click();
  const retry = page.getByRole('button', { name: '그림 다시 읽기' });
  await expect(retry.first()).toBeFocused();
  await expect(retry.first()).toBeInViewport();
  await page.unroute(failed);
  const failures = await retry.count();
  expect(failures).toBeGreaterThan(0);
  for (let i = 0; i < failures; i++) await retry.first().click();
  await print.click();
  await expect.poll(count).toBe(2);
  await expect(retry).toHaveCount(0);
  await expect(page.getByRole('button', { name: '읽은 내용만 인쇄' })).toHaveCount(0);
});

test('어두운 화면에서 설명서를 인쇄할 때 흰 용지에 안내만 담고 도우미의 대화와 초안은 남기지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/help/administrator?fake=fast&assistant-provider=local');
  const toggle = page.locator('.assistant-toggle');
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const text = page.getByLabel('도우미에게 요청');
  await text.fill('인쇄에서 제외할 요청 내용');
  await page.emulateMedia({ media: 'print', colorScheme: 'dark' });
  await page.setViewportSize({ width: 703, height: 1024 });
  await expect(page.locator('.assistant-panel')).toBeHidden();
  await expect(page.locator('.ap-scrim')).toBeHidden();
  await expect(page.locator('.help-tools')).toBeHidden();
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  await expect(page.locator('.help-doc')).toHaveCSS('color', 'rgb(0, 0, 0)');
  await expect(page.locator('.help-figure').first()).toHaveCSS('break-inside', 'avoid');
  await noSideScroll(page);
  await page.emulateMedia({ media: 'screen', colorScheme: 'dark' });
  await page.setViewportSize({ width: 1366, height: 768 });
  await expect(text).toBeVisible();
  await expect(text).toHaveValue('인쇄에서 제외할 요청 내용');
});

test('중단된 그림만 한꺼번에 다시 읽고 모든 그림이 준비되면 한 번 인쇄한다', async ({
  page,
  context,
}) => {
  await stubPrint(context);
  let failures = 0;
  let recovered = 0;
  let first: string | undefined;
  let healthy = 0;
  let broken = true;
  await page.route(/\.png(\?|$)/, (route) => {
    const url = route.request().url();
    first ??= url;
    if (url.split('?')[0] === first.split('?')[0]) {
      healthy++;
      return route.continue();
    }
    if (broken) {
      failures++;
      return route.abort('connectionreset');
    }
    recovered++;
    return route.continue();
  });
  await page.goto('/help/quality');
  await page.getByRole('button', { name: '이 쪽 인쇄', exact: true }).click();
  const all = page.getByRole('button', { name: '빠진 그림 다시 읽고 인쇄' });
  await expect(all).toBeVisible();
  const missing = await page.getByRole('button', { name: '그림 다시 읽기', exact: true }).count();
  expect(missing).toBeGreaterThan(1);
  expect(failures).toBe(missing);
  expect(healthy).toBe(1);
  broken = false;
  await all.click();
  await expect
    .poll(() => page.evaluate(() => (window as { printed?: number }).printed ?? 0))
    .toBe(1);
  await expect(page.locator('[data-missing-image]')).toHaveCount(0);
  expect(recovered).toBe(missing);
  expect(healthy).toBe(1);
  await expect(page.locator('.help-doc img')).toHaveCount(missing + 1);
  await expect(page.getByRole('button', { name: '이 쪽 인쇄', exact: true })).toBeFocused();
});

test('설명서 그림의 읽기·실패·재시도와 확대 창의 대기를 구별한다', async ({ page }) => {
  const figure = page.locator('.help-figure').first();
  const open = figure.getByRole('button', { name: /그림 크게 보기/ });
  const pending = figure.getByRole('progressbar', { name: '그림을 읽는 중입니다.' });
  const chart = /\/report-cover-inspection[-.][^/]*png(?:\?.*)?$/;
  let release = () => {};
  let blocked = new Promise<void>((resolve) => (release = resolve));
  let fail = true;
  await page.route(chart, async (route) => {
    await blocked;
    return fail ? route.abort('connectionreset') : route.continue();
  });
  try {
    await page.goto('/help/reports', { waitUntil: 'domcontentloaded' });
    await figure.scrollIntoViewIfNeeded();
    await expect(open).toHaveAttribute('aria-busy', 'true');
    await expect(pending).toBeInViewport({ ratio: 1 });
    await expect(pending).toHaveCSS('opacity', '1');
    const before = await figure.locator('img').boundingBox();
    expect(before?.height).toBeGreaterThan(100);
    release();
    const retry = figure.getByRole('button', { name: '그림 다시 읽기' });
    await expect(retry).toBeVisible();
    await expect(pending).toHaveCount(0);
    fail = false;
    blocked = new Promise<void>((resolve) => (release = resolve));
    await retry.click();
    await expect(pending).toHaveCSS('opacity', '1');
    await open.click();
    const dialog = page.getByRole('dialog');
    const region = dialog.getByRole('region', { name: '그림 보기' });
    await expect(region).toHaveAttribute('aria-busy', 'true');
    await expect(dialog.getByRole('progressbar')).toHaveText('그림을 읽는 중입니다.');
    await expect(dialog.getByRole('progressbar')).toHaveCSS('opacity', '1');
    release();
    await expect(region).toHaveAttribute('aria-busy', 'false');
    await expect(dialog.getByRole('progressbar')).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(open).toBeFocused();
    await expect(open).toHaveAttribute('aria-busy', 'false');
    await expect(pending).toHaveCount(0);
    const after = await figure.locator('img').boundingBox();
    expect(after?.height).toBe(before?.height);
    await noSideScroll(page);
  } finally {
    release();
  }
});

test('손상된 그림에는 대체 문구와 다시 읽기가 있고 다른 절로도 이동할 수 있다', async ({
  page,
}) => {
  const image = /\.png(\?|$)/;
  await page.route(image, (r) => r.abort('connectionreset'));
  await page.goto('/help/inspector-details');
  const figure = page.locator('.help-figure').first();
  await figure.scrollIntoViewIfNeeded();
  await expect(figure).toContainText('그림을 표시할 수 없습니다');
  await page.unroute(image);
  await figure.getByRole('button', { name: '그림 다시 읽기' }).click();
  await expect
    .poll(() => figure.locator('img').evaluate((el) => (el as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
  await expect(figure).not.toContainText('그림을 표시할 수 없습니다');
  await page.locator('.help-outline a').last().click();
  await expect(page.locator('.help-doc h2').last()).toBeFocused();
});

test('설명서 본문을 못 읽어도 같은 쪽에서 다시 시도해 요청한 절을 연다', async ({
  page,
  context,
  baseURL,
}) => {
  const outside = outsideRequests(context, baseURL!);
  const source = /\/assets\/administrator[-.][^/]+\.(?:js|md)(?:\?.*)?$/;
  let attempts = 0;
  await page.route(source, (route) => {
    attempts++;
    return attempts === 1 ? route.abort('connectionreset') : route.continue();
  });
  await page.goto('/help/administrator#' + encodeURIComponent('계정'));
  const document = page.locator('.help-doc');
  const retry = document.getByRole('button', { name: '다시 시도', exact: true });
  await expect(retry).toBeEnabled();
  await retry.click();
  const heading = document.getByRole('heading', { name: '계정', exact: true });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport({ ratio: 1 });
  await expect(retry).toHaveCount(0);
  expect(attempts).toBe(2);
  expect(outside).toEqual([]);
});

test('다른 쪽이나 첫 화면이 본문 대신 도착하면 안내를 뒤섞지 않고 다시 시도한다', async ({
  page,
}) => {
  const source = /\/assets\/administrator[-.][^/]+\.md(?:\?.*)?$/;
  await page.route(source, (r) =>
    r.fulfill({ status: 200, contentType: 'text/html', body: '<html><body>Index</body></html>' }),
  );
  await page.goto('/help/administrator#' + encodeURIComponent('백업-기록'));
  const article = page.locator('.help-doc');
  const retry = article.getByRole('button', { name: '다시 시도' });
  await expect(retry).toBeVisible();
  await expect(article).not.toContainText('Index');
  await page.unroute(source);
  await page.route(source, (r) =>
    r.fulfill({ status: 200, contentType: 'text/plain', body: '# 용어집\n\n## 백업 기록' }),
  );
  await retry.click();
  await expect(retry).toBeEnabled();
  await expect(article).not.toContainText('용어집');
  await page.unroute(source);
  await retry.click();
  await expect(article.getByRole('heading', { name: '백업 기록', exact: true })).toBeFocused();
  await expect(retry).toHaveCount(0);
});

test('늦게 읽힌 그림 위아래에서 제목이 밀려나지 않고 스크롤한 위치도 유지된다', async ({
  page,
}) => {
  let resume = () => {};
  const pending = new Promise<void>((done) => (resume = done));
  let waiting = 0;
  await page.route(/\.png(\?|$)/, async (route) => {
    waiting++;
    await pending;
    return route.continue();
  });
  try {
    await page.goto('/help/quality#' + encodeURIComponent('5-결과를-읽고-개선'), {
      waitUntil: 'domcontentloaded',
    });
    const title = page.getByRole('heading', { name: '5. 결과를 읽고 개선', level: 2 });
    await expect(title).toBeFocused();
    const images = page.locator('article.help-doc figure img');
    expect(await images.count()).toBeGreaterThan(0);
    await images.evaluateAll((els) =>
      els.forEach((el) => ((el as HTMLImageElement).loading = 'eager')),
    );
    await expect.poll(() => waiting).toBeGreaterThan(0);
    await expect(title).toBeInViewport({ ratio: 1 });
    const before = await title.evaluate((el) => el.getBoundingClientRect().top);
    await page.evaluate(() => window.scrollBy(0, 150));
    const scrolled = await title.evaluate((el) => el.getBoundingClientRect().top);
    expect(scrolled).toBeCloseTo(before - 150, 0);
    resume();
    const sizes = await images.evaluateAll(async (els) =>
      Promise.all(
        els.map(async (el) => {
          const img = el as HTMLImageElement;
          await img.decode();
          return [
            Number(img.getAttribute('width')),
            Number(img.getAttribute('height')),
            img.naturalWidth,
            img.naturalHeight,
          ];
        }),
      ),
    );
    for (const [width, height, w, h] of sizes) {
      expect(width).toBe(w);
      expect(height).toBe(h);
    }
    await expect
      .poll(() => title.evaluate((el) => el.getBoundingClientRect().top))
      .toBeCloseTo(scrolled, 0);
  } finally {
    resume();
  }
});

test('열람·접근 제한 화면과 이름표 품질 탭에서 지금 할 수 있는 일의 도움말이 열린다', async ({
  page,
  context,
}) => {
  for (const [sub, role, anchor] of [
    ['data', 'viewer', '사진과-이름표-보기'],
    ['result', 'viewer', '학습-결과-보기'],
    ['operate/inspect', 'inspector', '검사-기록-열기'],
    ['train', 'inspector', '권한-요청'],
    ['settings', 'viewer', '권한-요청'],
    ['label-quality', 'manager&view=people', '사람별-작업량'],
    ['label-quality', 'manager&view=agreement', '일치-점수'],
    ['label-quality', 'viewer&view=people', '1-불량-정의서에-적을-항목'],
  ] as const) {
    await page.goto('/p/recent-screw/' + sub + '?fake=fast&role=' + role);
    await expect(page.locator('main h1').first()).toBeVisible();
    const help = page.getByRole('link', { name: /^도움말:/ });
    await expect(help).toHaveAttribute('href', new RegExp('#' + encodeURIComponent(anchor) + '$'));
    const opening = context.waitForEvent('page');
    await page.keyboard.press('F1');
    const opened = await opening;
    const section = opened.locator('article.help-doc [id="' + anchor + '"]');
    await expect(section).toBeFocused();
    await expect(section).toBeInViewport({ ratio: 1 });
    await opened.close();
  }
});

test('담당자의 프로젝트 설정에서 연동 바로가기에 맞는 설명서가 열린다', async ({
  page,
  context,
}) => {
  for (const [hash, anchor] of [
    ['line-key-title', '4-라인-키와-장비-연결'],
    ['issued-keys-title', '4-라인-키와-장비-연결'],
    ['alert-mail-title', '통보메일'],
    ['webhook-title', '통보웹훅'],
  ]) {
    // 라인 키 카드는 라인 연동을 여는 버전에만 있다
    const fake = anchor === '4-라인-키와-장비-연결' ? 'fast,opened' : 'fast';
    await page.goto(`/p/recent-screw/settings?fake=${fake}&role=manager#${hash}`);
    await expect(page.locator('#' + hash)).toBeFocused();
    const opening = context.waitForEvent('page');
    await page.getByRole('link', { name: /^도움말:/ }).click();
    const guide = await opening;
    const title = guide.locator('article.help-doc [id="' + anchor + '"]');
    await expect(title).toBeFocused();
    await expect(title).toBeInViewport({ ratio: 1 });
    await guide.close();
  }
});

test('백업에서 옮겨 간 사진 원본과 모델 자동 정리에서 각 카드와 확인 창의 절을 연다', async ({
  page,
  context,
}) => {
  await page.goto('/admin/storage?fake=fast&project=recent-screw#backup-title');
  await expect(page.locator('#backup-title')).toBeFocused();
  await page.getByRole('link', { name: '용량과 보관', exact: true }).click();
  const originals = page.locator('[aria-labelledby="originals-title"]');
  await originals.getByRole('button', { name: '재색인', exact: true }).click();
  await dialogHelp(page, '취소', '사진-원본과-재색인');
  await page.getByRole('alertdialog').getByRole('button', { name: '취소', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  for (const [id, name, control] of [
    ['originals-title', '사진 원본과 재색인', 'button'],
    ['retention-title', '모델 자동 정리', 'input'],
  ] as const) {
    const card = page.locator('[aria-labelledby="' + id + '"]');
    const link = card.getByRole('link', { name: /절을 새 탭/ });
    const anchor = name.replaceAll(' ', '-');
    await expect(link).toHaveAttribute('href', '/help/administrator#' + encodeURIComponent(anchor));
    await card.locator(control).first().focus();
    const opening = context.waitForEvent('page');
    await page.keyboard.press('F1');
    const guide = await opening;
    const title = guide.locator('article.help-doc [id="' + anchor + '"]');
    await expect(title).toBeFocused();
    await expect(title).toBeInViewport({ ratio: 1 });
    await guide.close();
  }
});

test('주소가 같은 화질 개선의 두 탭을 바꾸면 F1도 선택한 탭을 설명한다', async ({
  page,
  context,
}) => {
  await page.goto('/p/recent-screw/train/enhancement?fake=fast&role=manager');
  const help = page.getByRole('link', { name: /^도움말:/ });
  for (const [tab, anchor] of [
    ['recipe', '화질-개선'],
    ['pairs', '사진-쌍-복원-학습'],
    ['recipe', '화질-개선'],
  ] as const) {
    const selected = page.locator('#enh-tab-' + tab);
    await selected.click();
    await expect(selected).toHaveAttribute('aria-selected', 'true');
    await expect(help).toHaveAttribute('href', new RegExp('#' + encodeURIComponent(anchor) + '$'));
    const opening = context.waitForEvent('page');
    await page.keyboard.press('F1');
    const opened = await opening;
    const section = opened.locator('article.help-doc [id="' + anchor + '"]');
    await expect(section).toBeFocused();
    await expect(section).toBeInViewport({ ratio: 1 });
    await opened.close();
  }
});
