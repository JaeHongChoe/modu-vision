import { expect, test } from '@playwright/test';
import type { TodayReview } from '../src/api/projectAccess';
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
  test(`모델 조치가 있어도 검사자가 두 번째 확인을 맡을 수 있다 ${viewport.width}`, async ({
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
            return {
              items: [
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
              ],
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
