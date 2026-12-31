import { expect, test } from '@playwright/test';
import type { QueueItem, TodayReview } from '../src/api/projectAccess';
import { openFaultApp } from './fault-app';

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test(`오늘에서 준비 중인 프로젝트만 기다리고 다시 읽은 뒤에도 거르기를 유지한다 ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => {
      let faults: Window['runFaults'];
      Object.defineProperty(window, 'runFaults', {
        get: () => faults,
        set: (value: Window['runFaults']) => {
          faults = value;
          const { api } = value;
          const list = api.listProjects.bind(api);
          api.listProjects = async () => {
            const base = (await list()).find((p) => p.id === 'recent-screw')!;
            return [base, { ...base, id: 'preparing', name: '기록 정리 시험' }];
          };
          let calls = 0;
          api.projectAccess!.today = async (): Promise<TodayReview> => {
            const photo = {
              id: 'inspection/r-1',
              kind: 'inspection' as const,
              run: 'r',
              photoId: '1',
              claimedBy: null,
            };
            const groups = {
              'recent-screw': [
                photo,
                { ...photo, id: 'blocked/r-2', kind: 'blocked' as const, photoId: '2' },
              ],
            };
            if (++calls === 1)
              return {
                groups,
                unavailable: { preparing: 'records_preparing' as const },
                modelWarnings: { 'recent-screw': 'model_files_unconfirmed' as const },
              };
            return {
              groups: {
                ...groups,
                preparing: [
                  { ...photo, kind: 'blocked' as const, id: 'blocked/r-3', photoId: '3' },
                ],
              },
              unavailable: {},
            };
          };
        },
      });
    });
    await openFaultApp(page, '/?fake=fast');
    const heading = page.getByText(/이전 결정 기록을 정리하는 중입니다/);
    await expect(heading).toContainText('기록 정리 시험');
    await expect(page.getByText(/운영 모델 파일이 판정 당시와 같은지/)).toHaveCount(1);
    const button = page.getByRole('radio', { name: '다시 확인 1장' });
    await button.check({ force: true });
    await expect(page.locator('.queue-row')).toHaveCount(1);
    const dir = process.env.MV_REVIEW_CAPTURES;
    if (dir) await page.screenshot({ path: `${dir}/${viewport.width}-filling.png` });
    await expect(heading).toHaveCount(0, { timeout: 10000 });
    await expect(page.getByRole('radio', { name: '다시 확인 2장' })).toBeChecked();
    await expect(page.locator('.queue-row')).toHaveCount(2);
    await expect(page.getByText(/운영 모델 파일이 판정 당시와 같은지/)).toHaveCount(0);
  });
}

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test(`모델 조치가 있어도 검사자에게 두 번째 확인의 단추가 있고 그 사진의 맡기를 요청한다 ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => {
      let faults: Window['runFaults'];
      Object.defineProperty(window, 'runFaults', {
        get: () => faults,
        set: (value: Window['runFaults']) => {
          faults = value;
          const access = value.api.projectAccess!;
          access.queue = async (projectId, options) => {
            if (options?.kind === 'line') return { items: [] };
            // 서버처럼 물은 종류만 준다. 맡은 사진이 열리는 것은 팀 서버 시험(e2e-team/second-check)이 확인한다.
            const all: QueueItem[] = [
              {
                id: 'inspection/r-1',
                kind: 'inspection',
                run: 'r',
                photoId: '1',
                claimedBy: null,
              },
              {
                id: 'second/inspection/r-7/1',
                kind: 'second',
                source: 'inspection',
                decision: 'OK',
                claimedBy: null,
                run: 'r',
                photoId: '7',
                group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
              },
            ];
            return {
              items: all.filter((item) => !options?.kind || item.kind === options.kind),
              modelStops: [{ projectId, reason: 'pass_rule_changed', page: 'settings', count: 3 }],
            };
          };
          access.act = async (_, request) => {
            document.body.dataset.claim = request.action + '/' + request.item;
            throw new Error('확인 요청을 기록했습니다.');
          };
        },
      });
    });
    await openFaultApp(page, '/p/recent-screw/operate?fake=fast&role=inspector');
    const todo = page.getByRole('region', { name: '지금 할 일' });
    const check = todo.getByRole('button', { name: '두 사람 확인 4장 시작' });
    await expect(check).toBeVisible();
    await expect(todo).toContainText('재검 1장');
    await todo.scrollIntoViewIfNeeded();
    const dir = process.env.MV_REVIEW_CAPTURES;
    if (dir) await page.screenshot({ path: `${dir}/${viewport.width}-second.png` });
    await check.click();
    await expect(page.locator('body')).toHaveAttribute(
      'data-claim',
      'claim/second/inspection/r-7/1',
    );
  });
}

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test.describe(`읽는 동안과 실패한 뒤 ${viewport.width}`, () => {
    test.use({ viewport });

    test('두 번째 확인을 읽는 동안에는 확인할 사진이 없다고 하지 않고, 둘 다 비었을 때만 그렇게 말한다', async ({
      page,
    }) => {
      await page.addInitScript(() => {
        let faults: Window['runFaults'];
        Object.defineProperty(window, 'runFaults', {
          get: () => faults,
          set: (value: Window['runFaults']) => {
            faults = value;
            const gate = new Promise<void>((done) => Object.assign(window, { letThrough: done }));
            value.api.projectAccess!.queue = async (_, options) => {
              if (options?.kind !== 'line') await gate;
              return { items: [] };
            };
          },
        });
      });
      await openFaultApp(page, '/p/recent-screw/operate?fake=fast&role=inspector');
      const todo = page.getByRole('region', { name: '지금 할 일' });
      const none = '검사 목록에 확인할 사진이 없습니다.';
      await expect(todo).toContainText('불러오는 중');
      await page.waitForTimeout(1_000);
      await expect(todo).not.toContainText(none);
      await page.evaluate(() => (window as unknown as { letThrough: () => void }).letThrough());
      await expect(todo).toContainText(none);
    });

    test('모두 보기로 펼친 목록은 읽기 실패와 다시 시도 뒤에도 펼쳐 있다', async ({ page }) => {
      await page.addInitScript(() => {
        let faults: Window['runFaults'];
        Object.defineProperty(window, 'runFaults', {
          get: () => faults,
          set: (value: Window['runFaults']) => {
            faults = value;
            const { api } = value;
            const list = api.listProjects.bind(api);
            api.listProjects = async () => {
              const base = (await list()).find((p) => p.id === 'recent-screw')!;
              return Array.from({ length: 8 }, (_, i) => ({
                ...base,
                id: i ? `many-${i}` : base.id,
                name: `펼침 시험 ${i + 1}`,
              }));
            };
            api.projectAccess!.today = async (ids): Promise<TodayReview> => {
              if ((window as unknown as { broken?: boolean }).broken) throw new Error('연결 끊김');
              return {
                groups: Object.fromEntries(
                  ids.map((id) => [
                    id,
                    [
                      {
                        id: 'inspection/r-1',
                        kind: 'inspection' as const,
                        run: 'r',
                        photoId: '1',
                        claimedBy: null,
                      },
                    ],
                  ]),
                ),
                unavailable: {},
              };
            };
          },
        });
      });
      await openFaultApp(page, '/?fake=fast');
      const block = page.locator('section[aria-labelledby="home-review"]');
      await expect(block.locator('.queue-row')).toHaveCount(5);
      await block.getByRole('button', { name: /모두 보기/ }).click();
      await expect(block.locator('.queue-row')).toHaveCount(8);
      const broken = (value: boolean) =>
        page.evaluate((now) => Object.assign(window, { broken: now }), value);
      await broken(true);
      // 목록은 30초마다 다시 읽는다
      const retry = page.getByRole('button', { name: '다시 시도' }).first();
      await expect(retry).toBeVisible({ timeout: 40_000 });
      await expect(page.locator('.queue-row')).toHaveCount(0);
      await broken(false);
      await retry.click();
      await expect(block.locator('.queue-row')).toHaveCount(8);
    });
  });
}
