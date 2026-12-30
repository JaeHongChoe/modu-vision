import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { InspectionStatus, OperationsStatus, WatchProgress } from '../src/api/generated';
import { watchProgress as M } from '../src/messages.watchProgress';
import { partImage } from './images';
import { api, releaseFolder, switchableRoute, trainFast, until, upload } from './site-helpers';

/**
 * 폴더 감시가 뒤처졌을 때의 화면. 앞의 시험은 진짜 서버에서 감시가 정말로 뒤처지게 하고(파일이 안정될 때까지 5분을 기다리는
 * 감시에 1분의 기준) 화면의 수가 서버가 답한 수인지 본다. 시간 안에 만들 수 없는 답(속도의 갈래, 잃은 사진, 모르는 값)은
 * 서버의 답에서 그 값만 바꿔 보인다. MV_CAPTURE_DIR을 주면 화면을 그 폴더(저장소 밖)에 남긴다.
 */
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const NAME = '1라인 입고';

let id = '';
let folder = '';
let input = '';
let run = '';
const status = () => api<OperationsStatus>(`/projects/${id}/operations-status`);
const inspection = () => api<InspectionStatus>(run);
const progressOf = async () => {
  const found = (await status()).watches.find((w) => run.endsWith(w.id))?.watchProgress;
  if (!found) throw new Error('운영 현황에 이 감시가 없습니다.');
  return found;
};

test.beforeAll(async () => {
  test.setTimeout(900_000);
  id = (
    await api<{ id: string }>('/projects', {
      name: 'e2e 감시 지연',
      task: 'classification',
      normalLabel: '양품',
    })
  ).id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  await api(`/projects/${id}/models/${model}/active`, { reason: '감시 지연' }, 'PUT');
  input = mkdtempSync(join(dirname(process.env.MV_E2E_INSPECT_IN!), 'watch-late-'));
  folder = (await api<{ id: string }>('/server/inspection-folders', { name: NAME, input })).id;
  const { id: watch } = await api<{ id: string }>(
    `/projects/${id}/models/${model}/inspections/watch`,
    { folder: NAME, quietSeconds: 300 },
  );
  run = `/projects/${id}/inspections/${watch}`;
  await until('실시간 검사', inspection, (r) => r.state === 'running');
});

test.afterAll(async () => {
  if (folder) await releaseFolder(folder, run);
  if (input) rmSync(input, { recursive: true, force: true });
});

async function look(page: Page, name: string, at?: Locator) {
  const dir = process.env.MV_CAPTURE_DIR;
  for (const size of SIZES) {
    await page.setViewportSize(size);
    // 옆으로 잘리거나 넘치지 않는다
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
    ).toBeLessThanOrEqual(0);
    if (at) {
      await at.scrollIntoViewIfNeeded();
      expect(await at.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    }
    if (dir) {
      mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: join(dir, `${name}-${size.width}.png`) });
    }
  }
  await page.setViewportSize(SIZES[0]!);
}

const notice = (page: Page) => page.locator('[data-watch-behind]');
const lost = (page: Page) => page.locator('[data-watch-lost]');
const figure = (scope: Locator, label: string) =>
  scope.locator('dt', { hasText: label }).locator('xpath=following-sibling::dd');

test('기준을 저장하면 서버에 남고, 그사이 바뀐 기준은 지금 값을 보이며, 뒤처진 감시의 수는 서버의 답과 같다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  await page.setViewportSize(SIZES[0]!);
  const card = page.getByRole('region', { name: M.figures });
  const box = card.getByRole('textbox', { name: M.limitInput });
  const save = card.getByRole('button', { name: M.limitSave });
  await page.goto(`/p/${id}/operate`);
  await expect(notice(page)).toHaveCount(0);
  await card.getByText(M.summary(0, 0)).click();
  await expect(card).toContainText(M.limitValue(300));

  // 받을 수 없는 값은 보내지 않고 범위를 말한다
  await box.fill('0.5');
  await save.click();
  await expect(box).toHaveAttribute('aria-invalid', 'true');
  expect((await status()).watchBehindLimitSeconds).toBe(300);

  // 화면이 읽은 뒤에 다른 사람이 바꾸었다: 아무것도 덮어쓰지 않고 지금 값을 보인다
  const path = `/projects/${id}/operations-status`;
  await page.route(
    `**${path}/watch-limit`,
    async (route) => {
      await api(`${path}/watch-limit`, { seconds: 1200 }, 'PUT');
      await route.continue();
    },
    { times: 1 },
  );
  await box.fill('1');
  await save.click();
  await expect(card.getByRole('alert')).toHaveText(M.limitChanged(1200));
  await expect(card).toContainText(M.limitValue(1200));
  expect((await status()).watchBehindLimitSeconds).toBe(1200);
  await expect(box).toHaveValue('1');
  await look(page, 'limit-changed', card);

  // 확인한 뒤 다시 저장하면 저장된다
  await save.click();
  await expect(card.getByRole('status')).toHaveText(M.limitSaved);
  await expect(card).toContainText(M.limitValue(60));
  expect((await status()).watchBehindLimitSeconds).toBe(60);
  await page.reload();
  await card.getByText(M.summary(0, 0)).click();
  await expect(card).toContainText(M.limitValue(60));

  for (let i = 0; i < 3; i++) writeFileSync(join(input, i + '.png'), partImage(90 + i, false));
  const late = await until('감시의 지연', progressOf, (p) => p.behind, 150_000);
  expect(late.unsecured + late.unjudged).toBe(3);
  expect((await inspection()).watchProgress).toMatchObject({ behind: true, lost: 0 });
  for (const where of ['', `/inspect/${run.split('/').at(-1)}`]) {
    await page.goto(`/p/${id}/operate${where}`);
    await expect(notice(page)).toHaveCount(1);
    await expect(notice(page).getByRole('alert')).toContainText(M.behindTitle);
    await expect(notice(page)).toContainText(M.waiting(3));
    await expect(notice(page)).toContainText('판정을 받지 못했습니다.');
    await expect(notice(page)).toContainText(M.hold);
    await expect(notice(page)).not.toContainText('합격');
    const now = await progressOf();
    const line = page.getByText(M.summary(now.unsecured, now.unjudged));
    await expect(line).toBeVisible();
    // 운영 현황에서는 '지금 할 일'이 밀려나지 않게 접어 두고, 검사 화면에서는 뒤처지면 펴 둔다
    if (!where) {
      await expect(page.getByRole('region', { name: '지금 할 일' })).toBeInViewport();
      await line.click();
    }
    const facts = page.locator(`dl[aria-label="${M.figures}"]`);
    await expect(figure(facts, M.unsecured)).toHaveText(M.photos(now.unsecured));
    await expect(figure(facts, M.unjudged)).toHaveText(M.photos(now.unjudged));
    await expect(figure(facts, M.lostLabel)).toHaveText(M.photos(now.lost));
    await expect(figure(facts, M.seen)).toHaveText(
      now.seen == null ? M.seenUnknown : M.photos(now.seen),
    );
    await look(page, where ? 'run-behind' : 'status-behind', notice(page));
  }
  // 오늘은 요약이 준 같은 수를 말한다
  await page.goto('/');
  const mine = notice(page).filter({ hasText: 'e2e 감시 지연' });
  await expect(mine).toContainText(M.waiting(3));
  await expect(mine).toContainText(M.homeWhich(1, NAME));
  await expect(mine.getByRole('link', { name: M.open })).toHaveAttribute(
    'href',
    `/p/${id}/operate/inspect/${run.split('/').at(-1)}`,
  );
});

test('답의 갈래: 속도, 잃은 사진과 그 이름, 모르는 값을 아는 만큼만 말한다', async ({ page }) => {
  test.setTimeout(180_000);
  const at = new Date(Date.now() - 25 * 60_000).toISOString();
  const base: WatchProgress = {
    seen: 500,
    unsecured: 12,
    unjudged: 30,
    oldestWaitingAt: at,
    lastLookAt: new Date().toISOString(),
    receivedPerMinute: 60,
    finishedPerMinute: 20,
    lost: 0,
    behindLimitSeconds: 600,
    behind: true,
  };
  const setStatus = await switchableRoute(page, `**/projects/${id}/operations-status`);
  const setRun = await switchableRoute(page, `**${run}`);
  const answer = (watchProgress: WatchProgress, more: object = {}, watch: object = {}) => {
    setStatus(async (route) => {
      const response = await route.fetch();
      const body = (await response.json()) as OperationsStatus;
      body.watches = body.watches.map((w) => ({ ...w, ...watch, watchProgress }));
      await route.fulfill({ response, json: body });
    });
    setRun(async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), watchProgress, ...more },
      });
    });
  };
  const both = [`/p/${id}/operate`, `/p/${id}/operate/inspect/${run.split('/').at(-1)}`];

  for (const [progress, said, unsaid] of [
    [base, [M.waiting(42), M.pace(60, 20), M.grows], ['지금 속도가 이어지면']],
    [
      { ...base, receivedPerMinute: 20, finishedPerMinute: 41 },
      [M.pace(20, 41), M.rest(120)],
      [M.grows],
    ],
    [{ ...base, finishedPerMinute: null }, [M.waiting(42)], ['1분당', '속도', M.grows]],
  ] as [WatchProgress, string[], string[]][]) {
    answer(progress);
    for (const url of both) {
      await page.goto(url);
      for (const text of said) await expect(notice(page)).toContainText(text);
      for (const text of unsaid) await expect(notice(page)).not.toContainText(text);
      await expect(notice(page)).toContainText('25분째');
    }
    await look(page, `run-pace-${progress.finishedPerMinute}`, notice(page));
  }

  // 잃은 사진은 뒤처지지 않은 감시에서도 말하고, 검사 화면에는 그 이름이 있다
  answer(
    {
      ...base,
      behind: false,
      unsecured: 0,
      unjudged: 0,
      oldestWaitingAt: null,
      seen: null,
      receivedPerMinute: null,
      finishedPerMinute: null,
      lost: 2,
    },
    {
      replacedPhotos: {
        count: 2,
        recent: ['앞면 1.png', '앞면 2.png'].map((name) => ({
          name,
          receivedAt: at,
          replacedAt: at,
          removed: true,
        })),
      },
    },
  );
  await page.goto(both[0]!);
  await expect(notice(page)).toHaveCount(0);
  await expect(lost(page)).toContainText(M.lost(2));
  await page.getByText(M.summary(0, 0)).click();
  const facts = page.locator(`dl[aria-label="${M.figures}"]`);
  await expect(figure(facts, M.seen)).toHaveText(M.seenUnknown);
  await expect(figure(facts, M.paceLabel)).toHaveText(M.paceValue(null, null));
  await expect(figure(facts, M.oldestLabel)).toHaveText(M.none);
  await look(page, 'status-lost', lost(page));
  await lost(page).getByRole('link', { name: M.lostLink }).click();
  await expect(page).toHaveURL(both[1]!);
  await lost(page).getByText(M.lostNames(2)).click();
  await expect(lost(page)).toContainText('앞면 1.png');
  await expect(lost(page)).toContainText('앞면 2.png');
  await look(page, 'run-lost', lost(page));

  // 기본 방식에서 완성된 사진이었는지 알 수 없는 파일은 0장으로 말하지 않고, 셀 수 있는 두 방식을 알린다
  answer({
    ...base,
    behind: false,
    unsecured: 0,
    unjudged: 0,
    oldestWaitingAt: null,
    lostUnknown: 3,
    keptCopies: 2,
  });
  for (const url of both) {
    await page.goto(url);
    await expect(lost(page)).toHaveText(M.lostUnknown(3));
    await expect(page.locator('[data-watch-kept]')).toHaveText(M.keptCopies(2));
    await page.getByText(M.summary(0, 0)).click();
    await expect(figure(page.locator(`dl[aria-label="${M.figures}"]`), M.lostLabel)).toHaveText(
      M.lostValue(0, 3),
    );
    await look(page, url === both[0] ? 'status-unknown' : 'run-unknown', lost(page));
  }

  // 오류로 멈춘 감시가 가진 사진은 두 화면에서 세고, 멈췄다고 말한다
  answer(
    { ...base, behind: false },
    { state: 'failed', stopReason: '입력 폴더를 읽을 수 없습니다.' },
    { state: 'stopped' },
  );
  const held = page.locator('[data-watch-stopped]');
  for (const url of both) {
    await page.goto(url);
    await expect(held).toHaveCount(1);
    await expect(held.getByRole('alert')).toContainText(M.stoppedTitle);
    await expect(held).toContainText(M.stoppedWaiting(42));
    await expect(page.getByText(M.summary(12, 30, 42))).toBeVisible();
    await expect(page.getByText(M.summary(0, 0))).toHaveCount(0);
    await look(page, url === both[0] ? 'status-stopped' : 'run-stopped', held);
  }
});

test('오늘: 뒤처진 감시가 있는 프로젝트를 알리고 그 검사를 연다', async ({ page }) => {
  // 여러 감시가 뒤처진 답은 시험의 시간 안에 만들 수 없어 요약의 그 값만 바꿔 보인다. 한 건은 위에서 진짜 답으로 본다.
  const inputId = run.split('/').at(-1)!;
  await page.route('**/api/v2/home*', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.items = body.items.map((item: { projectId: string }) => ({
      ...item,
      watchBehind:
        item.projectId === id
          ? {
              count: 2,
              inputId,
              inputName: NAME,
              waiting: 42,
              oldestWaitingAt: new Date(Date.now() - 25 * 60_000).toISOString(),
              receivedPerMinute: 60,
              finishedPerMinute: 20,
            }
          : null,
    }));
    await route.fulfill({ response, json: body });
  });
  await page.setViewportSize(SIZES[0]!);
  await page.goto('/');
  await expect(notice(page)).toHaveCount(1);
  await expect(notice(page)).toBeInViewport();
  await expect(notice(page).getByRole('alert')).toHaveText(`${M.behindTitle} · e2e 감시 지연`);
  for (const text of [M.homeWhich(2, NAME), M.waiting(42), M.grows, M.hold])
    await expect(notice(page)).toContainText(text);
  await look(page, 'today-behind', notice(page));
  await notice(page).getByRole('link', { name: M.open }).click();
  await expect(page).toHaveURL(`/p/${id}/operate/inspect/${inputId}`);
});
