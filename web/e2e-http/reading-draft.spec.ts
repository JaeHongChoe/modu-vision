import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { png } from './images';

// 문자 읽기 영역 초안 (r3-editor, 실제 서버): 영역과 규칙은 서버에 저장되어 다시 불러오거나 다른 기기(다른 브라우저)에서
// 열어도 보인다. 여러 창이 함께 읽는 초안은 서버의 것 하나이고, 보내지 않은 내용은 그 창만 가진다. 서버의 초안이 그 사이
// 바뀌었으면 어느 쪽도 버리지 않고 사람이 고른다 (docs/rebuild/reading-drafts-2026-12-30.md).
// 읽기 모델이 설치된(또는 설치된 것으로 알리는) 서버에서만 돈다. 영역 그리기에는 모델을 쓰지 않는다.

const stage = (page: Page) => page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
const line = (page: Page) => page.locator('.reading-bar .save-line');

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const box = (await stage(page).boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 5 });
  await page.mouse.up();
}

/** MV_CAPTURE_DIR에 폴더를 주면 두 화면 크기로 그림을 남긴다 */
async function capture(page: Page, name: string) {
  const folder = process.env.MV_CAPTURE_DIR;
  if (!folder) return;
  const before = page.viewportSize()!;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${folder}/${name}-${width}.png` });
  }
  await page.setViewportSize(before);
}

test.use({ viewport: { width: 1600, height: 900 } });

const DRAFT = /\/ocr\/region-draft$/;
const pattern = (page: Page) => page.getByLabel('형식', { exact: true });
const regions = (page: Page) =>
  page.locator('.reading-main').getByRole('button', { name: /^영역 \d+ 왼쪽/ });
const use = (page: Page, name: string) => line(page).getByRole('button', { name }).click();

type Saved = {
  revision: string | null;
  expiresAt: string | null;
  draft: { regions: { rule: { pattern?: string } }[] } | null;
};

/** 사진 한 장이 있는 문자 읽기 프로젝트. region이면 서버에 저장된 영역 하나(KA)까지 둔다 */
async function started(page: Page, name: string, { region = true } = {}) {
  test.setTimeout(120_000);
  const caps = await api<{ unavailableTasks: Record<string, string> }>('/capabilities');
  test.skip(Boolean(caps.unavailableTasks.text_reading), '문자 읽기 모델이 없는 서버');
  const { id } = await api<{ id: string }>('/projects', { task: 'text_reading', name });
  await upload(id, [{ name: 'plate.png', buffer: png(320, () => [230, 228, 220], 120) }]);
  const read = () => api<Saved>(`/projects/${id}/ocr/region-draft`);
  const saved = async () => (await read()).draft?.regions.map((r) => r.rule.pattern ?? '') ?? null;
  await prepare(page);
  await page.goto(`/p/${id}/data`);
  await expect(stage(page)).toBeVisible({ timeout: 20_000 });
  if (region) {
    await drag(page, [0.05, 0.05], [0.3, 0.3]);
    await pattern(page).fill('KA-######');
    await expect.poll(saved).toEqual(['KA-######']);
    await expect(line(page)).toContainText('서버에 저장됨');
  }
  return { id, read, saved };
}
const prepare = (page: Page) =>
  page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));

async function visit(page: Page, url: string) {
  await prepare(page);
  await page.goto(url);
  await expect(regions(page)).toHaveCount(1, { timeout: 20_000 });
}
/** 규칙 칸은 고른 영역의 것이다 */
async function setPattern(page: Page, value: string) {
  if (!(await pattern(page).isVisible())) await regions(page).first().click();
  await pattern(page).fill(value);
}

/** 문서를 떠나려 할 때 브라우저가 묻는지 보고 머무른다 */
async function staysWhenAsked(page: Page) {
  const asked = page.waitForEvent('dialog');
  const reload = page.evaluate(() => location.reload()).catch(() => {});
  const dialog = await asked;
  expect(dialog.type()).toBe('beforeunload');
  await dialog.dismiss();
  await reload;
}
/** 묻는 말에 떠나기로 답하며 다시 불러온다 */
async function reloadAnyway(page: Page) {
  page.once('dialog', (dialog) => void dialog.accept());
  await page.reload();
}

test('영역 초안은 다시 불러와도 다른 브라우저에서도 이어지고, 바꾸면 보관 기한이 늘어난다', async ({
  page,
  browser,
}) => {
  const { read } = await started(page, '초안 이어 쓰기');
  const before = await read();
  // 서버 초안이 사진 목록보다 늦게 와도(부하가 걸린 서버) 첫 사진을 참조 사진으로 정한 변경이 서버 초안을 덮지 않는다
  await page.route(DRAFT, async (route) => {
    if (route.request().method() === 'GET') await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.reload();
  await expect(line(page)).toContainText('저장된 초안을 서버에서 읽는 중입니다');
  await expect(regions(page)).toHaveCount(1, { timeout: 20_000 });
  await page.unrouteAll({ behavior: 'wait' });
  expect((await read()).revision).toBe(before.revision);
  expect(await page.evaluate(() => Object.keys(localStorage).join())).not.toContain(
    'mv-reading-draft',
  );

  const other = await browser.newContext({ viewport: { width: 1600, height: 900 } });
  const second = await other.newPage();
  await visit(second, page.url());
  await setPattern(second, 'KB-######');
  await expect.poll(async () => (await read()).revision).not.toBe(before.revision);
  const after = await read();
  expect(Date.parse(after.expiresAt!)).toBeGreaterThan(Date.parse(before.expiresAt!));
  await other.close();
});

for (const where of ['같은 브라우저의 두 창', '다른 PC'] as const)
  test(`${where}에서 함께 고치면 늦은 쪽의 저장은 거절되고, 두 초안을 보고 고른다`, async ({
    page,
    context,
    browser,
  }) => {
    const { saved } = await started(page, '함께 고치기');
    const other =
      where === '다른 PC'
        ? await browser.newContext({ viewport: { width: 1600, height: 900 } })
        : context;
    const second = await other.newPage();
    await second.setViewportSize({ width: 1600, height: 900 });
    await visit(second, page.url());
    await setPattern(second, 'KB-######');
    await expect.poll(saved).toEqual(['KB-######']);

    // 먼저 열어 둔 창은 낡은 판에서 시작했다
    await page.bringToFront();
    await setPattern(page, 'KC-######');
    await expect(line(page)).toContainText('이 창의 초안과 서버의 초안이 다릅니다');
    await expect(line(page)).toContainText('다른 부분: 규칙.');
    await expect(line(page)).toContainText('이 창의 초안 (영역 1개)');
    expect(await saved()).toEqual(['KB-######']);
    await capture(page, `question-${where === '다른 PC' ? 'device' : 'window'}`);

    // 고르는 동안에는 고칠 수 없다
    const box = (await stage(page).boundingBox())!;
    await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.6);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 0.9, box.y + box.height * 0.9, { steps: 4 });
    await page.mouse.up();
    await expect(regions(page)).toHaveCount(1);

    // 양쪽을 볼 수 있고, 문서를 떠나려 하면 묻고, 다시 불러와도 다시 묻는다
    await line(page).getByText('서버의 초안 (영역 1개)').click();
    await expect(pattern(page)).toHaveValue('KB-######');
    await staysWhenAsked(page);
    await reloadAnyway(page);
    await expect(line(page)).toContainText(
      '이 창이나 다른 창에서 저장하지 못한 초안이 남아 있으며',
      { timeout: 20_000 },
    );

    // 고르는 사이 서버가 또 바뀌면 바뀐 것을 보이고 다시 묻는다
    await setPattern(second, 'KD-######');
    await expect.poll(saved).toEqual(['KD-######']);
    await use(page, '서버의 초안 사용');
    await expect(line(page)).toContainText('그 사이 서버의 초안이 바뀌었습니다');
    await capture(page, `changed-${where === '다른 PC' ? 'device' : 'window'}`);
    await use(page, '남아 있던 초안 사용');
    await expect.poll(saved).toEqual(['KC-######']);
    await expect(line(page)).toContainText('서버에 저장됨');
    await second.close();
    if (other !== context) await other.close();
  });

test('보내지 못한 내용은 그 창에만 남고, 다시 불러오면 묻고, 떠나지 않았으면 스스로 저장한다', async ({
  page,
  context,
}) => {
  const { id, saved } = await started(page, '초안 끊김');
  await context.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KB-######');
  await expect(line(page)).toContainText('바꾼 내용은 이 창에만 있으며 창을 닫으면 사라집니다');
  await expect(line(page).getByRole('button', { name: '다시 저장' })).toBeVisible();
  await capture(page, 'failed');
  await staysWhenAsked(page);

  // 다른 창에는 이 내용이 없고, 서버를 읽지 못했으므로 빈 초안이라고도 하지 않는다
  const second = await context.newPage();
  await second.setViewportSize({ width: 1600, height: 900 });
  await prepare(second);
  await second.goto(page.url());
  await expect(line(second)).toContainText('저장된 초안을 서버에서 읽지 못했습니다');
  await expect(second.locator('#main')).not.toContainText('KB-######');
  await capture(second, 'unread');
  await second.close();

  // 다시 불러온 창은 서버를 읽지 못해도 그대로 보이고, 읽은 뒤에 묻는다
  await page.bringToFront();
  await reloadAnyway(page);
  await expect(regions(page)).toHaveCount(1, { timeout: 20_000 });
  await expect(line(page)).toContainText('서버의 초안을 읽은 뒤 사용할지 묻습니다');
  await capture(page, 'found-offline');
  await context.unroute(DRAFT);
  await use(page, '남아 있던 초안 사용');
  await expect.poll(saved).toEqual(['KB-######']);
  await expect(line(page)).toContainText('서버에 저장됨');
  await context.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KC-######');

  // 제품 안에서 학습으로 옮겨도 남고, 같은 줄이 보인다
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await expect(page).toHaveURL(/\/train$/);
  await expect(page.locator('.save-line')).toContainText('바꾼 내용은 이 창에만 있으며');
  await expect(page.locator('.save-line').getByRole('button', { name: '다시 저장' })).toBeVisible();
  await capture(page, 'train-failed');
  await context.unroute(DRAFT);
  await expect.poll(saved, { timeout: 40_000 }).toEqual(['KC-######']);
  await expect(page.locator('.save-line')).toContainText('서버에 저장됨');
  expect(await page.evaluate(() => Object.keys(sessionStorage).join())).not.toContain(
    'mv-reading-unsent',
  );
  expect(id).toBeTruthy();
});

// 2026-12-30의 결정: 찾은 초안은 어디서 왔든 보내기 전에 묻는다 (docs/rebuild/reading-drafts-2026-12-30.md, 규칙 1)
test('다시 불러온 뒤에는 어느 화면에서도 스스로 보내지 않고, 편집기에서 한 번 묻는다', async ({
  page,
}) => {
  const { read, saved } = await started(page, '첫 화면으로 떠나기');
  const url = page.url();
  const before = await read();
  await page.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KB-######');
  await expect(line(page)).toContainText('바꾼 내용은 이 창에만 있으며');
  page.once('dialog', (dialog) => void dialog.accept());
  await page.goto('/');
  await page.unroute(DRAFT);
  // 스스로 다시 읽는 첫 간격(2초)보다 길게 본다
  await page.waitForTimeout(5000);
  expect((await read()).revision).toBe(before.revision);
  await visit(page, url);
  await expect(line(page)).toContainText('이 창이나 다른 창에서 저장하지 못한 초안이 남아 있으며');
  expect((await read()).revision).toBe(before.revision);
  await use(page, '남아 있던 초안 사용');
  await expect.poll(saved).toEqual(['KB-######']);
});

test('브라우저가 넣어 두었다가 되살린 창은 보내지 않고 다시 불러와 묻는다', async ({ page }) => {
  const { read, saved } = await started(page, '되살린 창');
  const before = await read();
  await page.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KB-######');
  await expect(line(page)).toContainText('바꾼 내용은 이 창에만 있으며');
  await page.unroute(DRAFT);
  const writes: string[] = [];
  const dialogs: string[] = [];
  page.on('request', (r) => r.method() === 'PUT' && DRAFT.test(r.url()) && writes.push(r.url()));
  page.on('dialog', (dialog) => {
    dialogs.push(dialog.type());
    void dialog.accept();
  });
  // 시험 브라우저는 되살리기(뒤로-앞으로 캐시)를 끄고 돌므로 브라우저가 보내는 두 사건을 그대로 보낸다
  const loaded = page.waitForEvent('load');
  await page.evaluate(() => {
    window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }));
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }));
  });
  await loaded;
  await expect(line(page)).toContainText('이 창이나 다른 창에서 저장하지 못한 초안이 남아 있으며', {
    timeout: 20_000,
  });
  expect([writes, dialogs, (await read()).revision]).toEqual([[], [], before.revision]);
  await use(page, '남아 있던 초안 사용');
  await expect.poll(saved).toEqual(['KB-######']);
});

test('복제한 창은 따라온 변경을 보내지 않고 묻는다. 그린 창은 스스로 저장한다', async ({
  page,
  context,
}) => {
  const { read, saved } = await started(page, '복제한 창');
  const url = page.url();
  const before = await read();
  await page.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KB-######');
  await expect(line(page)).toContainText('바꾼 내용은 이 창에만 있으며');
  // 브라우저가 sessionStorage를 복사하는 방법으로 연다
  const [copy] = await Promise.all([
    page.waitForEvent('popup'),
    page.evaluate(() => void window.open('/')),
  ]);
  const writes: string[] = [];
  copy.on('request', (r) => {
    if (r.method() === 'PUT' && DRAFT.test(r.url())) writes.push(r.url());
  });
  await copy.setViewportSize({ width: 1600, height: 900 });
  await copy.waitForLoadState('networkidle');
  expect(await copy.evaluate(() => Object.keys(sessionStorage).join())).toContain(
    'mv-reading-unsent',
  );
  await visit(copy, url);
  await expect(line(copy)).toContainText('이 창이나 다른 창에서 저장하지 못한 초안이 남아 있으며');
  await capture(copy, 'found');
  await copy.reload();
  await expect(line(copy)).toContainText('이 창이나 다른 창에서 저장하지 못한 초안이 남아 있으며');
  expect(writes).toEqual([]);
  expect((await read()).revision).toBe(before.revision);
  await use(copy, '서버의 초안 사용');
  await expect(line(copy)).toContainText('같은 계정으로 다른 PC에서');
  await copy.getByRole('button', { name: /^영역 1 왼쪽/ }).click();
  await expect(pattern(copy)).toHaveValue('KA-######');
  expect(writes).toEqual([]);
  expect(context.pages()).toHaveLength(2);

  await page.unroute(DRAFT);
  await expect.poll(saved, { timeout: 40_000 }).toEqual(['KB-######']);
});

test('창의 저장소를 쓸 수 없으면 다시 불러와도 사라진다고 알린다', async ({ page }) => {
  await started(page, '가득 찬 저장 공간');
  // 저장 공간을 실제로 채우지 않고 쓰기만 거절한다
  await page.evaluate(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException('full', 'QuotaExceededError');
    };
  });
  await page.route(DRAFT, (route) => route.abort());
  await setPattern(page, 'KB-######');
  await expect(line(page)).toContainText('이 창을 다시 불러와도 바꾼 내용이 사라집니다');
  await capture(page, 'not-held');
  await staysWhenAsked(page);
});

test('이전 버전이 이 브라우저에 남긴 초안은 서버를 읽은 뒤 한 번 묻고, 저장한 뒤에 지운다', async ({
  page,
  context,
}) => {
  const { id, saved } = await started(page, '이전 초안', { region: false });
  const key = `mv-reading-draft:${id}`;
  const photo = (await api<{ items: { id: string }[] }>(`/projects/${id}/photos`)).items[0]!.id;
  const copy = (value: string) =>
    JSON.stringify({
      referencePhotoId: photo,
      regions: [{ id: 'old', box: [10, 10, 100, 60], rule: { pattern: value } }],
      calibration: [],
      detector: 'mobile',
      recognizer: 'mobile',
      enhanced: true,
      automatic: false,
    });
  const put = (value: string) =>
    page.evaluate(([k, v]) => localStorage.setItem(k!, v!), [key, copy(value)]);
  const left = () => page.evaluate((k) => localStorage.getItem(k), key);

  // 서버에 초안이 없다: 사용하거나 버린다
  await put('KO-######');
  await page.reload();
  await expect(line(page)).toContainText('서버에는 저장된 초안이 없습니다', { timeout: 20_000 });
  await expect(regions(page)).toHaveCount(1);
  await capture(page, 'old-only');
  await use(page, '버리기');
  await expect(regions(page)).toHaveCount(0);
  expect([await saved(), await left()]).toEqual([null, null]);
  await put('KP-######');
  await page.reload();
  await use(page, '이전 버전의 초안 사용');
  await expect.poll(saved).toEqual(['KP-######']);
  await expect.poll(left).toBeNull();

  // 서버에 초안이 있다: 둘을 보고 고른다
  await put('KQ-######');
  const second = await context.newPage();
  await second.setViewportSize({ width: 1600, height: 900 });
  await visit(second, page.url());
  await expect(line(second)).toContainText('이전 버전이 이 브라우저에 남긴 초안이 있으며');
  await capture(second, 'old-and-server');
  // 이미 연 창은 옛 자리가 바뀌어도 그대로다
  await expect(line(page)).toContainText('서버에 저장됨');
  await expect(pattern(page).or(regions(page)).first()).toBeVisible();
  await use(second, '서버의 초안 사용');
  await expect(line(second)).toContainText('같은 계정으로 다른 PC에서');
  expect([await saved(), await left()]).toEqual([['KP-######'], null]);
});
