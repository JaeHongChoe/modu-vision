import { expect, test, type Page } from '@playwright/test';
import {
  openFaultApp,
  openLinkedPhoto,
  openRunList,
  setConnection,
  setRefused,
  startFolderRun,
  UNREACHABLE,
} from './fault-app';

// 시험마다 자기 화면과 가짜 서버를 쓴다.
test.describe.configure({ mode: 'parallel' });
test.use({ actionTimeout: 20_000 });

test('검사를 읽지 못하는 동안 5초, 10초로 간격을 늘려 다시 읽는다', async ({ page }) => {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
  const from = await page.evaluate((refused) => {
    window.runFaults.refuse = { getInspection: refused };
    return performance.now();
  }, UNREACHABLE);
  const refusals = () =>
    page.evaluate((t) => window.runFaults.asked.getInspection.filter((at) => at > t), from);
  // 끝난 검사는 10초마다 읽는다. 첫 거절에서 5초 뒤, 그다음 10초 뒤에 읽는다.
  await expect.poll(async () => (await refusals()).length, { timeout: 35_000 }).toBe(3);
  const [first, second, third] = (await refusals()) as [number, number, number];
  expect(second - first).toBeGreaterThan(4_800);
  expect(second - first).toBeLessThan(7_000);
  expect(third - second).toBeGreaterThan(9_800);
  expect(third - second).toBeLessThan(12_000);
  await setRefused(page, {});
});

for (const arrived of [false, true])
  test(`사진 번호가 건너뛴 감시의 마지막 구간: 사진 ${arrived ? '있음' : '없음'}`, async ({
    page,
  }) => {
    await startFolderRun(page);
    await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
      timeout: 20_000,
    });
    await page.evaluate((withPhoto) => {
      // 서버를 복원하면 다음 사진의 번호가 10,000,000 뒤로 건너뛴다. 접수한 장수는 36장 그대로다.
      const model = { previousModelId: 'job_abcdef123', modelId: 'job_abcdef123' };
      window.runFaults.change = {
        getInspection: (run: object) => ({
          ...run,
          watch: { folder: '2라인 입고' },
          modelSwitches: [
            { ...model, at: '2026-12-24T01:00:00+00:00', lastPhotoNumber: 10 },
            { ...model, at: '2026-12-24T02:00:00+00:00', lastPhotoNumber: 10_000_036 },
          ],
        }),
        listInspectionRows: (rows: { items: object[] }, ...args: { after?: number }[]) =>
          withPhoto && args[2]?.after === 10_000_036
            ? { ...rows, items: [{ id: 10_000_037, name: '37.png' }] }
            : rows,
      };
    }, arrived);
    await page.getByText('운영 모델 및 검사 기준 변경 기록').click({ timeout: 20_000 });
    const periods = page
      .locator('details', { hasText: '운영 모델 및 검사 기준 변경 기록' })
      .locator('li');
    await expect(periods).toHaveCount(3);
    await expect(periods.nth(1)).toContainText('사진 11번부터');
    await expect(periods.nth(2)).toContainText(arrived ? '이 시각부터 접수한 사진' : '접수 없음');
    await expect(periods.nth(2)).not.toContainText('10,000,037번');
  });

test('검사 목록: 이름을 눌러도 ‘열기’와 같은 검사가 열린다', async ({ page }) => {
  const id = await openRunList(page, 'inspector');
  const row = page.locator('.inspector-runs tbody tr');
  await expect(row).toHaveCount(1);
  await row
    .getByRole('rowheader')
    .getByRole('link', { name: /검사 번호/ })
    .click();
  await expect(page).toHaveURL(new RegExp(`/operate/inspect/${id}$`));
  await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
});

test('검사 삭제 확인은 남은 재검 장수를 말한다', async ({ page }) => {
  await startFolderRun(page);
  // 진행 중에는 장수가 바뀐다. 끝난 뒤의 장수를 읽는다.
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
    timeout: 20_000,
  });
  const left = await page.locator('.run-counts > div').last().locator('b').innerText();
  await page.locator('details.run-fold > summary').last().click();
  await page.getByRole('button', { name: '보관', exact: true }).click();
  await page.getByRole('button', { name: '검사 삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(`남은 재검 ${left}장이 있습니다.`);
  await expect(dialog).toContainText('이 사진의 판정을 확정할 수 없습니다.');
  await dialog.getByRole('button', { name: '삭제하지 않음' }).click();
  await expect(page.getByRole('button', { name: '검사 삭제' })).toBeVisible();
});

const KEPT = '화면에는 마지막으로 읽은 내용을 표시합니다.';
const heading = (page: Page) => page.locator('.review h2').first();

/** 확인을 연 채 연결이 끊겼다가 돌아온다. 보던 사진과 단추의 자리가 그대로여야 한다. */
async function dropDuringReview(page: Page) {
  const photo = await heading(page).innerText();
  const reject = page.getByRole('button', { name: /^불합격으로 (확정|마감)/ });
  const place = await reject.boundingBox();
  await setConnection(page, false);
  const notice = page.getByRole('alert').filter({ hasText: KEPT });
  await expect(notice).toBeVisible({ timeout: 20_000 });
  await expect(notice).toContainText(UNREACHABLE.message);
  await expect(heading(page)).toHaveText(photo);
  expect(await reject.boundingBox()).toEqual(place);
  // 끊긴 동안 확정을 눌러도 확인을 닫지 않는다. 확정 뒤 다시 읽는 프로젝트도 이 화면을 바꾸지 않는다.
  if (await reject.isEnabled()) {
    await reject.click();
    await page.waitForTimeout(4_000);
  }
  await expect(notice).toBeVisible();
  await expect(page.locator('.review')).toBeVisible();
  await expect(page.getByText('불러오지 못했습니다', { exact: true })).toHaveCount(0);
  await setConnection(page, true);
  await notice.getByRole('button', { name: '다시 시도' }).click();
  await expect(notice).toHaveCount(0);
  await expect(page.locator('.review')).toBeVisible();
}

test('연결이 끊겨도 열어 둔 확인을 닫지 않는다: 관리자', async ({ page }) => {
  await startFolderRun(page);
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await page.getByRole('button', { name: /^다음/ }).click();
  await dropDuringReview(page);
});

test('연결이 끊겨도 열어 둔 확인을 닫지 않는다: 검사자', async ({ page }) => {
  await openRunList(page, 'inspector');
  await page.getByRole('link', { name: /열기/ }).click();
  await page.getByRole('button', { name: '라인1/IMG_0005.jpg 확인' }).click();
  await dropDuringReview(page);
});

test('연결이 끊겨도 링크로 연 사진을 닫지 않는다', async ({ page }) => {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
  await openLinkedPhoto(page, '5');
  await expect(heading(page)).toContainText('No. 5');
  await dropDuringReview(page);
});

test('없는 검사는 두 역할이 같은 문장과 목록으로 가는 단추를 본다', async ({ page }) => {
  for (const role of ['admin', 'inspector']) {
    await openFaultApp(page, `/p/recent-screw/operate/inspect/run-none?fake=fast&role=${role}`);
    const block = page.getByRole('alert').filter({ hasText: '불러오지 못했습니다' });
    await expect(block).toContainText('이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오.');
    await expect(block.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
    await block.getByRole('link', { name: '검사 목록', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect$/);
  }
});

test('한 번도 읽지 못한 검사는 관리자에게도 서버의 문장을 보인다', async ({ page }) => {
  const reason = '검사 파일을 확인하는 중입니다.';
  await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast');
  await page.evaluate((message) => {
    window.runFaults.refuse.getInspection = { code: 'integrity_pending', message };
    history.pushState({ key: 'other', idx: 9 }, '', location.pathname + '/run-other');
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  }, reason);
  const block = page.getByRole('alert').filter({ hasText: reason });
  await expect(block).toBeVisible();
  await expect(block.getByRole('button', { name: '다시 시도' })).toBeVisible();
  await expect(page.getByText('이 검사를 불러오지 못했습니다.')).toHaveCount(0);
});

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`검사가 끝나도 ‘확인 시작’이 움직이지 않는다: ${viewport.width}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await startFolderRun(page, '?fake=fast', (run) => ({
      ...run,
      state: 'running',
      processed: Math.min(run.processed, run.total - 1),
      pace: { basis: 'measured', photosPerMinute: 60, remainingSeconds: 5 },
    }));
    const start = page.getByRole('button', { name: '확인 시작' }).first();
    await expect(start).toBeEnabled({ timeout: 20_000 });
    await expect(page.getByText('36장 중 35장 처리')).toBeVisible();
    await expect(page.getByTestId('inspection-pace')).toBeVisible();
    const before = await start.boundingBox();
    await page.evaluate(() => {
      window.runFaults.change = {};
    });
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    );
    expect(await start.boundingBox()).toEqual(before);
    // 같은 카드가 끝난 상태를 말한다. 중지 단추는 없다.
    await expect(page.getByText('36장 중 36장 처리')).toBeVisible();
    await expect(page.getByText('사진을 모두 처리했습니다.')).toBeVisible();
    await expect(page.getByRole('progressbar', { name: '검사 진행' })).toHaveAttribute(
      'aria-valuenow',
      '100',
    );
    await expect(page.getByRole('button', { name: '검사 중지' })).toHaveCount(0);
    // 끝난 뒤에 연 검사에는 진행 카드를 두지 않는다.
    await page.getByRole('button', { name: '← 검사 목록' }).click();
    // 주소가 먼저 바뀐다. 목록이 그려져 검사 화면이 닫힌 뒤에 돌아온다.
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeVisible();
    await page.goBack();
    await expect(start).toBeEnabled();
    await expect(page.getByText('사진을 모두 처리했습니다.')).toHaveCount(0);
  });

for (const role of ['admin', 'inspector', 'viewer'] as const)
  test(`검사한 사진 목록은 작은 사진과 재검 이유를 보이고 표본 확인 사진의 이유는 감춘다: ${role}`, async ({
    page,
  }) => {
    const hideReason = () =>
      page.evaluate(() => {
        // 5번을 표본 확인 사진으로 받는다.
        window.runFaults.change.listInspectionRows = (rows: { items: { id: number }[] }) => ({
          ...rows,
          items: rows.items.map((row) =>
            row.id === 5 ? { ...row, fieldAssignment: { stream: 'audit', percent: 5 } } : row,
          ),
        });
      });
    if (role === 'admin') {
      await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast');
      await hideReason();
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    } else {
      await openRunList(page, role);
      await hideReason();
      await page.getByRole('link', { name: /열기/ }).click();
    }
    const row = (id: number) => page.locator(`tr[data-inspection-row="${id}"]`);
    const reason = '모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.';
    await expect(row(10)).toContainText(reason, { timeout: 20_000 });
    await expect(row(10).locator('img.run-thumb')).toBeVisible();
    await expect(row(13).getByRole('img')).toHaveAccessibleName(/./);
    await expect(row(5)).toBeVisible();
    await expect(row(5)).not.toContainText('모델의 확신도');
    await expect(row(5).locator('img.run-thumb')).toBeVisible();
  });
