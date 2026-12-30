import { expect, test, type Locator, type Page } from '@playwright/test';
import { openFaultApp } from './fault-app';

/** 확인 목록 화면의 두 번째 교차 검토(LG). 서버의 답은 시험이 정한다. */
const LONG = '차세대 시험용 부품 상단 표면 미세 균열 및 이물 외관 검사 장기 운영 프로젝트';
const capture = async (page: Page, name: string) => {
  const dir = process.env.MV_REVIEW_CAPTURES;
  if (dir) await page.screenshot({ path: `${dir}/${page.viewportSize()!.width}-${name}.png` });
};
const link = (page: Page, name: string | RegExp) => page.getByRole('link', { name }).first();
const home = async (page: Page) => {
  await link(page, /^모두비전 오늘로/).click();
  await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
};

/** 끝난 검사 한 건에 재검이 `count`장 남았다. */
async function setRuns(page: Page, count: number) {
  await page.evaluate(async (reviewCount) => {
    const { api, change } = window.runFaults;
    const w = window as unknown as { base?: object };
    if (!w.base) {
      const run = await api.startInspection('recent-screw', {
        kind: 'folder',
        folder: '2라인 입고',
      });
      let now = run;
      while (now.state !== 'completed') {
        await new Promise((done) => setTimeout(done, 100));
        now = await api.getInspection('recent-screw', run.id);
      }
      w.base = now;
    }
    const item = { ...w.base, reviewCount, needsReviewCount: 0, processed: 99_999, total: 99_999 };
    change.listInspections = ((_: unknown, __: string, archive: string) =>
      archive === 'deleted' ? [] : [item]) as never;
  }, count);
}

const todo = (page: Page) => page.getByRole('region', { name: '지금 할 일' });
const NONE = '검사 목록에 확인할 사진이 없습니다.';

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test.describe(`확인 목록 ${viewport.width}`, () => {
    test.use({ viewport });

    test('LG1 운영 현황에 다시 들어와 검사 목록을 읽는 동안 이전의 0장으로 할 일이 없다고 하지 않는다', async ({
      page,
    }) => {
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast');
      await expect(todo(page)).toBeVisible();
      await setRuns(page, 0);
      await home(page);
      await page.goBack();
      await expect(todo(page)).toContainText(NONE);
      await home(page);
      // 그사이 일곱 장이 재검이 되었고, 검사 목록의 답은 늦는다.
      await setRuns(page, 7);
      await page.evaluate(() => {
        const { change } = window.runFaults;
        const answer = change.listInspections as unknown as (...args: unknown[]) => unknown;
        const gate = new Promise<void>((done) => Object.assign(window, { letThrough: done }));
        change.listInspections = (async (...args: unknown[]) => {
          await gate;
          return answer(...args);
        }) as never;
      });
      await page.goBack();
      await expect(todo(page)).toBeVisible();
      await page.waitForTimeout(1_500);
      await capture(page, 'stale-none');
      const said = await todo(page).innerText();
      await page.evaluate(() => (window as unknown as { letThrough: () => void }).letThrough());
      await expect(todo(page)).toContainText('재검 7장');
      test.fail(true, 'LG1');
      expect(said).not.toContain(NONE);
    });

    test('LG2 브라우저가 오프라인이라고 알려도 응답하는 서버의 재검을 운영 현황에 보인다', async ({
      page,
      context,
    }) => {
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast');
      await setRuns(page, 7);
      await home(page);
      await page.goBack();
      await expect(todo(page)).toContainText('재검 7장');
      await home(page);
      await setRuns(page, 12);
      await context.setOffline(true);
      await page.goBack();
      await expect(todo(page)).toBeVisible();
      await page.waitForTimeout(5_000);
      await capture(page, 'offline');
      const said = await todo(page).innerText();
      await context.setOffline(false);
      await expect(todo(page)).toContainText('재검 12장');
      test.fail(true, 'LG2');
      expect(said).toContain('재검 12장');
    });

    test('LG2 열어 둔 운영 현황은 브라우저가 오프라인이라고 알려도 재검 장수를 다시 읽는다', async ({
      page,
      context,
    }) => {
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast');
      await setRuns(page, 7);
      await home(page);
      await page.goBack();
      await expect(todo(page)).toContainText('재검 7장');
      await setRuns(page, 12);
      await context.setOffline(true);
      // 검사 목록은 30초마다 다시 읽는다.
      await page.waitForTimeout(33_000);
      await capture(page, 'offline-open');
      const said = await todo(page).innerText();
      await context.setOffline(false);
      await expect(todo(page)).toContainText('재검 12장');
      test.fail(true, 'LG2');
      expect(said).toContain('재검 12장');
    });

    test('긴 이름, 다섯 자리 장수, 프로젝트 30개에서 시작 단추를 가리지 않고 장수에 단위가 있다', async ({
      page,
    }) => {
      await page.addInitScript((name) => {
        let held: Window['runFaults'];
        Object.defineProperty(window, 'runFaults', {
          get: () => held,
          set: (value: Window['runFaults']) => {
            held = value;
            const { api } = value;
            const list = api.listProjects.bind(api);
            api.listProjects = async () => {
              const base = (await list()).find((p) => p.id === 'recent-screw')!;
              return Array.from({ length: 30 }, (_, i) => ({
                ...base,
                id: i ? `long-${i}` : base.id,
                name: `${name} ${i + 1}`,
              }));
            };
            const item = (id: string, total: number, more: object = {}) => ({
              id: 'inspection/' + id,
              kind: 'inspection' as const,
              run: id.split('-')[0]!,
              photoId: id.split('-')[1]!,
              claimedBy: null,
              group: { total, mine: 0, rejected: 0, runCount: total },
              ...more,
            });
            api.projectAccess!.today = async (ids) => ({
              groups: Object.fromEntries(
                ids.slice(0, 28).map((id, i) => [
                  id,
                  [
                    item('r-1', 12_345 + i, {
                      group: { total: 12_345 + i, mine: 0, rejected: 0, runCount: 10_001 },
                    }),
                    item('r-2', 23_456, { earlierPass: true }),
                    item('r-3', 34_567, { id: 'blocked/r-3', kind: 'blocked' }),
                  ],
                ]),
              ),
              unavailable: Object.fromEntries(ids.slice(28).map((id) => [id, 'unavailable'])),
            });
          },
        });
      }, LONG);
      await openFaultApp(page, '/?fake=fast');
      const block = page.locator('section[aria-labelledby="home-review"]');
      await expect(block.locator('.queue-row')).toHaveCount(5);
      await expect(block.locator('.queue-row .st').first()).toContainText('35,828장');
      await expect(block).toContainText('일부 프로젝트의 할 일을 불러오지 못했습니다.');
      await capture(page, 'today-many');
      await block.getByRole('button', { name: /모두 보기/ }).click();
      await expect(block.locator('.queue-row')).toHaveCount(56);
      await free(block.locator('.queue-row .acts button'));
      for (const line of await block.locator('.queue-row .st').allInnerTexts())
        expect(line).toMatch(/^[\d,]+장/);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        ),
      ).toBeLessThanOrEqual(0);
      await block.scrollIntoViewIfNeeded();
      await capture(page, 'today-many-open');
    });

    test('운영 현황의 다섯 자리 재검은 단위가 있고 시작 단추를 가리지 않는다', async ({ page }) => {
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast');
      await setRuns(page, 54_321);
      await home(page);
      await page.goBack();
      await expect(todo(page).locator('.op-big').first()).toHaveText('재검 54,321장');
      await free(todo(page).getByRole('button', { name: /확인 시작/ }));
      await capture(page, 'todo-large');
    });
  });

/** 단추의 가운데와 네 귀퉁이를 다른 요소가 덮지 않는다. */
async function free(buttons: Locator) {
  const count = await buttons.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) {
    const covered = await buttons.nth(i).evaluate((button) => {
      button.scrollIntoView({ block: 'center' });
      const { left, right, top, bottom } = button.getBoundingClientRect();
      return [
        [(left + right) / 2, (top + bottom) / 2],
        [left + 4, top + 4],
        [right - 4, top + 4],
        [left + 4, bottom - 4],
        [right - 4, bottom - 4],
      ].filter(([x, y]) => !button.contains(document.elementFromPoint(x!, y!))).length;
    });
    expect(covered, `단추 ${i + 1}`).toBe(0);
  }
}
