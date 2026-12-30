import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { importPhotos, jobDone, login, send } from './two-people';
import { blobPhoto } from '../e2e-http/label-photos';
import { partImage } from '../e2e-http/images';

const btn = (p: Page, name: string) => p.getByRole('button', { name, exact: true });
test.beforeEach(async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
});

// 저장을 누른 뒤 요청이 서버에 닿기 전 같은 계정의 로그인을 끝낸다.
for (const task of ['detection', 'segmentation']) {
  const mask = task === 'segmentation';
  test(
    mask
      ? '로그인이 끝나도 본인이 돌아오면 저장하던 획을 복원할 수 있다'
      : 'N12 저장 중 로그인이 끝나도 본인이 돌아오면 그리던 박스를 이어서 저장할 수 있다',
    async ({ page }) => {
      const made = await send(page, '/projects', 'POST', { name: '저장 중 ' + Date.now(), task });
      expect(made.status).toBe(201);
      const id = made.value.id;
      const root = '/projects/' + id;
      await send(page, root + '/labels', 'POST', { name: '흠' });
      await importPhotos(page, id, [{ name: 'a.png', data: blobPhoto(25).buffer }]);
      const url = '/p/' + id + '/data';
      await page.goto(url);
      const area = mask
        ? page.getByRole('application', { name: /마스크 편집 영역/ })
        : page.locator('.stage');
      await expect(area).toHaveAttribute('aria-busy', 'false');
      await area.scrollIntoViewIfNeeded();
      const b = (await area.boundingBox())!;
      let release!: () => void;
      const held = new Promise<void>((resolve) => (release = resolve));
      const writes: number[] = [];
      let started = false;
      await page.route(mask ? /\/mask$/ : /\/annotation$/, async (route) => {
        if (route.request().method() === 'GET') return route.continue();
        started = true;
        await held;
        const response = await route.fetch();
        writes.push(response.status());
        await route.fulfill({ response }).catch(() => {});
      });
      const boxes = page.locator('.stage button.box');
      try {
        await page.mouse.move(b.x + b.width * 0.35, b.y + b.height * 0.31);
        await page.mouse.down();
        await page.mouse.move(b.x + b.width * 0.56, b.y + b.height * 0.52, { steps: 7 });
        await page.mouse.up();
        if (mask) await btn(page, '저장').click();
        else await expect(boxes).toHaveCount(1);
        await expect.poll(() => started).toBe(true);
        expect((await send(page, '/api/session/logout', 'POST')).status).toBeLessThan(300);
      } finally {
        release();
      }
      await expect.poll(() => writes[0]).toBe(401);
      await page.getByLabel('로그인 아이디').fill('admin');
      await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
      await btn(page, '로그인').click();
      await expect(page).toHaveURL(new RegExp(url + '$'));
      await expect(area).toHaveAttribute('aria-busy', 'false');
      if (mask) {
        await btn(page, '획 복원').click();
        await btn(page, '저장').click();
        await expect
          .poll(async () => (await send(page, root + '/photos')).value.items[0].revision)
          .toBe(1);
        return;
      }
      await expect(page.getByRole('alert').filter({ hasText: '이름표·박스 변경' })).toHaveCount(0);
      const stored = await send(page, root + '/photos');
      expect(stored.status).toBe(200);
      expect(stored.value.items).toHaveLength(1);
      await btn(page, '그리던 박스 복원').click();
      await expect(boxes).toHaveCount(1);
      expect((await send(page, root + '/photos')).value.items[0].revision).toBe(0);
      await btn(page, '복원한 박스 저장').click();
      await expect
        .poll(async () => (await send(page, root + '/photos')).value.items[0].revision)
        .toBe(1);
      await page.reload();
      await expect(boxes).toHaveCount(1);
      await expect(btn(page, '그리던 박스 복원')).toHaveCount(0);
    },
  );
}

test('다음 사람이 로그인한 뒤 앞사람의 이름표 저장 응답이 도착해도 앞선 자료가 보이지 않는다', async ({
  page: p,
}) => {
  const name = '먼저 연 자료 ' + Date.now();
  const made = await send(p, '/projects', 'POST', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  const id = made.value.id;
  for (const bad of [true, false])
    await importPhotos(
      p,
      id,
      [{ name: (bad ? 'b' : 'a') + '.png', data: partImage(77, bad) }],
      bad ? '흠' : '양품',
    );
  const username = 'u-' + randomBytes(6).toString('hex'),
    password = randomBytes(24).toString('hex');
  expect((await send(p, '/api/session/users', 'POST', { username, password })).status).toBe(200);
  const q = await p.context().newPage();
  await q.goto('/');
  await q.getByLabel(/계정 메뉴/).click();
  await p.goto('/p/' + id + '/data');
  await p.locator('[id="bin-l:양품"] button.thumb').click();
  let code = 0,
    delivered = false;
  await p.route('**/photos/move', async (r) => {
    const response = await r.fetch();
    code = response.status();
    await p.waitForTimeout(10000);
    await r.fulfill({ response });
    delivered = true;
  });
  await btn(p, '→ 흠').click();
  await expect.poll(() => code).toBe(200);
  await btn(q, '로그아웃').click();
  await p.getByLabel('로그인 아이디').fill(username);
  await p.getByLabel('비밀번호', { exact: true }).fill(password);
  await btn(p, '로그인').click();
  await expect(p.locator('.password-form')).toBeVisible();
  await expect.poll(() => delivered, { timeout: 13000 }).toBe(true);
  await expect(p.locator('body')).not.toContainText(name);
  await expect(p.locator('body')).not.toContainText('이름표 변경 완료');
  const next = randomBytes(24).toString('hex');
  await p.getByLabel('새 비밀번호', { exact: true }).fill(next);
  await p.getByLabel('새 비밀번호 확인').fill(next);
  await btn(p, '비밀번호 바꾸기').click();
  await expect(p.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
  await expect(p.locator('body')).not.toContainText('이름표 변경 완료');
});

test('세 장의 확정이 서버에 도착하기 전 옆 탭에서 로그아웃하면 세 장 모두 미확정으로 남는다', async ({
  page,
}) => {
  const made = await send(page, '/projects', 'POST', {
    name: '연속 판정 ' + Date.now(),
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  expect(made.status).toBe(201);
  const id = made.value.id;
  const root = '/projects/' + id;
  for (const bad of [true, false]) {
    const photos = Array.from({ length: 10 }, (_, i) => ({
      name: (bad ? 'b' : 'a') + i + '.png',
      data: partImage((bad ? 420 : 440) + i, bad),
    }));
    await importPhotos(page, id, photos, bad ? '흠' : '양품');
  }
  const start = await send(page, root + '/training', 'POST', {
    speed: 'fast',
    confirmations: ['pretrained_required'],
  });
  expect(start.status).toBe(202);
  const job = start.value.id;
  try {
    await jobDone(page, id, job, 43000);
  } catch (error) {
    await send(page, root + '/jobs/' + job + '/cancel', 'POST');
    throw error;
  }
  expect(
    (await send(page, root + '/models/' + job + '/active', 'PUT', { reason: '연속 판정 확인' }))
      .status,
  ).toBe(200);
  expect((await send(page, root, 'PATCH', { reviewThreshold: 1 })).status).toBe(200);
  const other = await page.context().newPage();
  await other.goto('/');
  await other.getByLabel(/계정 메뉴/).click();
  await page.goto('/p/' + id + '/operate/inspect');
  const pick = page.waitForEvent('filechooser');
  await btn(page, '사진 선택').click();
  await (
    await pick
  ).setFiles(
    Array.from({ length: 4 }, (_, i) => ({
      name: i + '.png',
      mimeType: 'image/png',
      buffer: partImage(i + 111, false),
    })),
  );
  const sent = page.waitForResponse('**/inspections/upload');
  await btn(page, '검사 시작').click();
  const accepted = await sent;
  expect(accepted.status()).toBe(202);
  const run = (await accepted.json()).id;
  const path = root + '/inspections/' + run;
  await expect
    .poll(async () => (await send(page, path)).value.state)
    .toMatch(/^(completed|needs_review)$/);
  await page.goto('/p/' + id + '/operate/inspect/' + run);
  await btn(page, '확인 시작').first().click();
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  const codes: number[] = [];
  const requested = new Set<string>();
  await page.route('**/decision', async (route) => {
    requested.add(route.request().url());
    await held;
    const response = await route.fetch();
    codes.push(response.status());
    await route.fulfill({ response }).catch(() => {});
  });
  try {
    // 확인 순서는 모델 결과에 따라 달라진다. 사진 번호 대신 서로 다른 세 요청을 센다.
    const heading = page.locator('.review h2 .mono');
    for (let i = 1; i <= 3; i++) {
      const before = await heading.innerText({ timeout: 8000 });
      const reject = btn(page, '불합격으로 확정');
      await expect(reject).toBeEnabled();
      await reject.click();
      await expect.poll(() => requested.size).toBe(i);
      await expect(heading).not.toHaveText(before);
    }
    await btn(other, '로그아웃').click();
    await expect(page.getByLabel('로그인 아이디')).toBeVisible();
  } finally {
    release();
  }
  await expect.poll(() => codes.length).toBe(3);
  expect(codes.every((status) => status === 401 || status === 403)).toBe(true);
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await btn(page, '로그인').click();
  await expect(page.getByLabel('로그인 아이디')).toHaveCount(0);
  const photos = await send(page, path + '/photos');
  expect(photos.status).toBe(200);
  expect(
    photos.value.items.map((photo: { decisionRevision: number }) => photo.decisionRevision),
  ).toEqual([0, 0, 0, 0]);
});
