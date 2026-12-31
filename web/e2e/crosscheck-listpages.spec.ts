import { expect, test, type Locator, type Page } from '@playwright/test';
import type { TodayReview } from '../src/api/projectAccess';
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

    // -------------------------------------------------------------- 세 번째 읽기(LG9부터)

    test('LG9 불합격 두 번째 확인이 기다리는 검사자에게 운영 현황이 확인할 사진이 없다고 하지 않는다', async ({
      page,
    }) => {
      await page.addInitScript(() => {
        let faults: Window['runFaults'];
        Object.defineProperty(window, 'runFaults', {
          get: () => faults,
          set: (value: Window['runFaults']) => {
            faults = value;
            value.api.projectAccess!.queue = async (_, options) => ({
              items:
                options?.kind === 'line'
                  ? []
                  : [
                      {
                        id: 'second/inspection/r-7/1',
                        kind: 'second',
                        source: 'inspection',
                        decision: 'NG',
                        confirmsReject: true,
                        claimedBy: null,
                        run: 'r',
                        photoId: '7',
                        group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
                      },
                    ],
            });
          },
        });
      });
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast&role=inspector');
      await setRuns(page, 0);
      await home(page);
      await page.goBack();
      await expect(todo(page)).toBeVisible();
      await page.waitForTimeout(1_500);
      await capture(page, 'reject-checks');
      const said = await todo(page).innerText();
      expect(said).not.toContain('불러오지 못했습니다');
      expect(said).not.toContain(NONE);
    });

    test('확인 목록의 다시 읽기가 12초 걸려도 목록, 거르기, 준비 안내가 남고 요청이 겹치지 않는다', async ({
      page,
    }) => {
      await today(page, ['preparing', 'hold', 'ready']);
      const again = page.getByRole('radio', { name: '다시 확인 1장' });
      await again.check({ force: true });
      await expect.poll(() => calls(page), { timeout: 10_000 }).toBe(2);
      await page.waitForTimeout(12_000);
      expect(await calls(page)).toBe(2);
      await expect(again).toBeChecked();
      await expect(page.locator('.queue-row')).toHaveCount(1);
      await expect(page.getByText(/이전 결정 기록을 정리하는 중입니다/)).toBeVisible();
      await page.evaluate(() => (window as unknown as { letThrough: () => void }).letThrough());
      await expect(page.getByRole('radio', { name: '다시 확인 2장' })).toBeChecked();
    });

    test('LG10 다시 읽기에 한 번 실패한 뒤 다시 시도하면 고른 종류가 그대로다', async ({
      page,
    }) => {
      await today(page, ['preparing', 'fail', 'ready']);
      await page.getByRole('radio', { name: '다시 확인 1장' }).check({ force: true });
      const retry = page.getByRole('button', { name: '다시 시도' }).first();
      await expect(retry).toBeVisible({ timeout: 10_000 });
      await capture(page, 'read-failed');
      await retry.click();
      const again = page.getByRole('radio', { name: '다시 확인 2장' });
      await expect(again).toBeVisible();
      await capture(page, 'after-retry');
      const kept = await again.isChecked();
      expect(kept).toBe(true);
    });

    test('LG11 준비 중인 프로젝트를 오늘에서 확인하지 못한 프로젝트라고도 하지 않는다', async ({
      page,
    }) => {
      await today(page, ['preparing', 'preparing', 'preparing'], true);
      const preparing = page.getByText(/이전 결정 기록을 정리하는 중입니다/);
      await expect(preparing).toContainText('기록 정리 시험');
      const failed = page
        .locator('.held-note')
        .filter({ hasText: '기록 정리 시험' })
        .filter({ hasText: '확인하지 못했습니다' });
      await page.waitForTimeout(1_500);
      await capture(page, 'two-states');
      const count = await failed.count();
      expect(count).toBe(0);
    });

    // -------------------------------------------------------------- 네 번째 읽기: 이웃 사례

    test('LG9 이웃: 두 번째 확인을 읽지 못한 검사자에게 없다고 하지 않고, 다시 시도하면 확인이 나온다', async ({
      page,
    }) => {
      await page.addInitScript(() => {
        let faults: Window['runFaults'];
        Object.assign(window, { broken: true });
        Object.defineProperty(window, 'runFaults', {
          get: () => faults,
          set: (value: Window['runFaults']) => {
            faults = value;
            value.api.projectAccess!.queue = async (_, options) => {
              if (options?.kind === 'line') return { items: [] };
              if ((window as unknown as { broken: boolean }).broken) throw new Error('연결 끊김');
              return {
                items: [
                  {
                    id: 'second/inspection/r-7/1',
                    kind: 'second',
                    source: 'inspection',
                    decision: 'NG',
                    confirmsReject: true,
                    claimedBy: null,
                    run: 'r',
                    photoId: '7',
                    group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
                  },
                ],
              };
            };
          },
        });
      });
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast&role=inspector');
      await expect(todo(page)).toContainText('두 사람 확인 목록을 불러오지 못했습니다.');
      await page.waitForTimeout(1_000);
      await expect(todo(page)).not.toContainText(NONE);
      await capture(page, 'second-failed');
      await page.evaluate(() => Object.assign(window, { broken: false }));
      await todo(page).getByRole('button', { name: '다시 시도' }).click();
      await expect(
        todo(page).getByRole('button', { name: '불합격 두 번째 확인 4장 시작' }),
      ).toBeVisible();
      await expect(todo(page)).not.toContainText(NONE);
    });

    test('LG9 이웃: 기록을 정리하는 동안 검사자에게 없다고도, 앞서 받은 장수도 말하지 않는다', async ({
      page,
    }) => {
      await page.addInitScript(() => {
        let faults: Window['runFaults'];
        Object.assign(window, { filling: true });
        Object.defineProperty(window, 'runFaults', {
          get: () => faults,
          set: (value: Window['runFaults']) => {
            faults = value;
            const { api } = value;
            // 화면이 쓰는 오류의 형식을 가짜 서버의 거절에서 얻는다.
            const refusal = api.getProject('no-such-project').then(
              () => null,
              (error: Error) => error.constructor as new (code: string, said: string) => Error,
            );
            api.projectAccess!.queue = async (_, options) => {
              if (options?.kind === 'line') return { items: [] };
              const Refusal = (await refusal)!;
              if ((window as unknown as { filling: boolean }).filling)
                throw new Refusal('records_preparing', '준비 중');
              return {
                items: [
                  {
                    id: 'second/inspection/r-7/1',
                    kind: 'second',
                    source: 'inspection',
                    decision: 'NG',
                    confirmsReject: true,
                    claimedBy: null,
                    run: 'r',
                    photoId: '7',
                    group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
                  },
                ],
              };
            };
          },
        });
      });
      const filling = (value: boolean) =>
        page.evaluate((now) => Object.assign(window, { filling: now }), value);
      const preparing = todo(page).getByText(/이전 결정 기록을 정리하는 중입니다/);
      const row = todo(page).getByRole('button', { name: '불합격 두 번째 확인 4장 시작' });
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast&role=inspector');
      await expect(preparing).toBeVisible();
      await expect(todo(page)).not.toContainText(NONE);
      await filling(false);
      await expect(row).toBeVisible({ timeout: 10_000 });
      await filling(true);
      // 두 번째 확인은 30초마다 다시 읽는다.
      await expect(preparing).toBeVisible({ timeout: 35_000 });
      await expect(row).toHaveCount(0);
      await expect(todo(page)).not.toContainText(NONE);
      await capture(page, 'second-preparing');
    });

    test('LG10 이웃: 두 번 잇달아 실패하고 그사이 전체로 바꾸지 않았으면 고른 종류가 그대로다', async ({
      page,
    }) => {
      await today(page, ['preparing', 'fail', 'fail', 'ready']);
      await page.getByRole('radio', { name: '다시 확인 1장' }).check({ force: true });
      const retry = page.getByRole('button', { name: '다시 시도' }).first();
      await expect(retry).toBeVisible({ timeout: 10_000 });
      await retry.click();
      await expect.poll(() => calls(page)).toBe(3);
      await expect(retry).toBeVisible();
      await retry.click();
      await expect(page.getByRole('radio', { name: '다시 확인 2장' })).toBeChecked();
      await expect(page.locator('.queue-row')).toHaveCount(2);
      await page.getByRole('radio', { name: '전체 3장' }).check({ force: true });
      await expect(page.locator('.queue-row')).toHaveCount(3);
    });

    test('LG11 이웃: 목록을 읽지 못하게 되면 확인하지 못했다는 안내가 돌아온다', async ({
      page,
    }) => {
      await today(page, ['preparing', 'fail'], true);
      const note = page
        .locator('.held-note')
        .filter({ hasText: '기록 정리 시험' })
        .filter({ hasText: '확인하지 못했습니다' });
      await expect(page.getByText(/이전 결정 기록을 정리하는 중입니다/)).toBeVisible();
      await expect(note).toHaveCount(0);
      await expect(note).toHaveCount(1, { timeout: 10_000 });
      await expect(page.getByText(/이전 결정 기록을 정리하는 중입니다/)).toHaveCount(0);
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

const calls = (page: Page) =>
  page.evaluate(() => (window as unknown as { todayCalls: number }).todayCalls);

type Answer = 'preparing' | 'hold' | 'fail' | 'ready';

/**
 * 오늘을 연다. 두 번째 프로젝트는 기록을 정리하는 중이고, 확인 목록의 답은 `answers`의 순서대로 온다.
 * `summary`이면 실제 서버처럼 홈 요약이 같은 프로젝트를 미집계로 보낸다(`home_summary.py`의 `records_preparing`).
 */
async function today(page: Page, answers: Answer[], summary = false) {
  await page.addInitScript(
    ({ order, withSummary }) => {
      let faults: Window['runFaults'];
      const w = window as unknown as { todayCalls: number; letThrough: () => void };
      w.todayCalls = 0;
      Object.defineProperty(window, 'runFaults', {
        get: () => faults,
        set: (value: Window['runFaults']) => {
          faults = value;
          const { api } = value;
          const list = api.listProjects.bind(api);
          const name = '기록 정리 시험';
          api.listProjects = async () => {
            const base = (await list()).find((p) => p.id === 'recent-screw')!;
            return [base, { ...base, id: 'preparing', name }];
          };
          if (withSummary)
            api.site!.getHome = async () => {
              const [base] = await api.listProjects();
              return {
                places: 2,
                items: [
                  {
                    projectId: base!.id,
                    name: base!.name,
                    access: base!.access,
                    stage: 'inspection',
                    nextAction: 'start_inspection',
                    latestRun: null,
                    reviewRunId: null,
                    reviewRun: null,
                    coverUrl: null,
                    reviewCount: 0,
                    needsReviewCount: 0,
                    awaitingReviewCount: 0,
                  },
                ],
                uncounted: [{ projectId: 'preparing', name }],
                trainingDevice: null,
                stoppedProjects: [],
              } as never;
            };
          const photo = (kind: 'inspection' | 'blocked', id: string) => ({
            id: `${kind}/r-${id}`,
            kind,
            run: 'r',
            photoId: id,
            claimedBy: null,
          });
          const own = [photo('inspection', '1'), photo('blocked', '2')];
          api.projectAccess!.today = async (): Promise<TodayReview> => {
            const answer = order[Math.min(w.todayCalls++, order.length - 1)];
            if (answer === 'fail') throw new Error('연결 끊김');
            if (answer === 'hold') await new Promise<void>((done) => (w.letThrough = done));
            return answer === 'preparing'
              ? {
                  groups: { 'recent-screw': own },
                  unavailable: { preparing: 'records_preparing' as const },
                  leftOut: {},
                }
              : {
                  groups: { 'recent-screw': own, preparing: [photo('blocked', '3')] },
                  unavailable: {},
                  leftOut: {},
                };
          };
        },
      });
    },
    { order: answers, withSummary: summary },
  );
  await openFaultApp(page, '/?fake=fast');
}
