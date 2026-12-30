import { expect, test, type Page } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { writeFolder, writeSegmentationSet } from '../e2e-http/images';
import { untilWhileMoving } from '../e2e-http/site-helpers';

/**
 * 팀 서버의 사진 맡기기: 관리자가 사진을 라벨러에게 맡기고, 라벨러는 `맡은 사람` 조건으로 자기 사진을 찾는다.
 * 라벨러에게는 맡기기 단추가 없고, 자기가 올리지 않은 사진은 제외할 수 없다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, method, body },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const status = (page: Page) => bar(page).getByRole('status');
const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const selbar = (page: Page) => page.getByRole('region', { name: '선택한 사진' });
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });

test('다른 담당자가 프로젝트를 열어도 해제한 양품 이름표를 다시 지정하지 않는다', async ({
  page,
  browser,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'team-normal-'));
  const username = 'manager-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const ctx = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const created = await send(page, '/projects', 'POST', {
      name: '양품 이름표 공유',
      task: 'classification',
      variant: 'goodbad',
    });
    expect(created.status).toBe(201);
    const path = '/projects/' + created.value.id;
    const assigned = await send(page, path + '/access/assignment', 'PUT', {
      userId: user.value.id,
      role: 'manager',
    });
    expect(assigned.status).toBe(200);
    const data = '/p/' + created.value.id + '/data';
    const normal = (scope: Page) => scope.getByRole('combobox', { name: '양품 이름표' });
    const saved = async () => (await send(page, path)).value.normalLabel;
    await page.goto(data);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 4));
    await expect(normal(page)).toBeEnabled({ timeout: 60_000 });
    await normal(page).selectOption('정상');
    await expect.poll(saved).toBe('정상');
    await normal(page).selectOption('');
    await expect.poll(saved).toBeNull();

    const other = await ctx.newPage();
    await login(other, username, temporary);
    await other.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await other.getByLabel('새 비밀번호 확인').fill(password);
    await other.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(other.getByRole('heading', { name: '오늘' })).toBeVisible();
    const writes: string[] = [];
    other.on('request', (request) => {
      if (request.method() === 'PATCH' && request.url().endsWith(path))
        writes.push(request.method());
    });
    await other.goto(data);
    await expect(thumbs(other)).toHaveCount(8);
    await expect(normal(other)).toBeEnabled();
    await expect(normal(other)).toHaveValue('');
    expect(await saved()).toBeNull();
    expect(writes).toHaveLength(0);
    await normal(other).selectOption('정상');
    await expect.poll(saved).toBe('정상');
    await page.reload();
    await expect(normal(page)).toHaveValue('정상');
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

test('분류의 첫 불량과 두 번째 양품을 첫 사람의 누락으로 세지 않고 반려 의견을 사진과 함께 연다', async ({
  page,
  browser,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'team-blind-'));
  const username = 'manager-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const ctx = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const created = await send(page, '/projects', 'POST', {
      name: '이름표 대조',
      task: 'classification',
      variant: 'goodbad',
    });
    expect(created.status).toBe(201);
    const path = '/projects/' + created.value.id;
    const assigned = await send(page, path + '/access/assignment', 'PUT', {
      userId: user.value.id,
      role: 'manager',
    });
    expect(assigned.status).toBe(200);
    const data = '/p/' + created.value.id + '/data';
    const normal = (scope: Page) => scope.getByRole('combobox', { name: '양품 이름표' });
    expect(
      (await send(page, path + '/review/settings', 'PUT', { secondCheckPercent: 100 })).status,
    ).toBe(200);
    await page.goto(data);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 6));
    // 학습할 만큼 모이면 양품은 아래 띠에서 한 번 묻는다. 오른쪽 칸은 답한 뒤에 나온다.
    const question = page.getByRole('group', { name: /^어느 이름표가 양품입니까/ });
    await expect(question).toBeVisible({ timeout: 60_000 });
    await expect(normal(page)).toHaveCount(0);
    await question.getByRole('button', { name: /^정상 · / }).click();
    await expect(normal(page)).toHaveValue('정상');
    await expect(page.getByText('양품 이름표를 저장하고 있습니다.')).toHaveCount(0);
    await page.getByRole('button', { name: 'p0-1.png', exact: true }).click();
    await selbar(page).getByRole('button', { name: '→ 불량' }).click();
    await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 1장')).toBeVisible();
    const other = await ctx.newPage();
    await login(other, username, temporary);
    await other.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await other.getByLabel('새 비밀번호 확인').fill(password);
    await other.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(other.getByRole('heading', { name: '오늘' })).toBeVisible();
    await other.getByRole('button', { name: /‘이름표 대조’ 두 사람 확인 맡고 확인 시작/ }).click();
    await other.getByRole('radio', { name: '정상', exact: true }).check();
    await other.getByRole('button', { name: '내 이름표 제출', exact: true }).click();
    await other.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
    const bar = other.locator('.claim-bar');
    await expect(other.locator('.lq-result')).toContainText('먼저 표시한 불량을 확인하십시오');
    await expect(other.locator('.lq-result')).not.toContainText('먼저 표시에 없는 불량이 1건');
    await expect(bar).toContainText('사진 점수 0%');
    // 첫 확인자는 자기 사진을 다시 맡지 않지만 학습 전에 확인 대기를 알아야 한다.
    const train = page.getByRole('button', { name: '학습', exact: true });
    await expect(train).toBeEnabled();
    await train.click();
    const warning = page.getByText('두 사람 확인이 끝나지 않은 사진 1장', { exact: true });
    await expect(warning).toBeVisible();
    await expect(page.getByText(/이 중 1장은 일치 기준에 미달합니다/)).toBeVisible();
    await expect(bar).not.toContainText('정상 0% · 먼저 표시에 없음');
    await expect(bar.getByRole('textbox', { name: '의견 (필수)' })).toBeVisible();
    await bar.getByRole('button', { name: '반려…' }).click();
    await expect(bar.getByRole('checkbox', { name: '불량 누락' })).not.toBeChecked();
    await bar.getByRole('checkbox', { name: '불량이 아닌 곳 표시' }).check();
    await bar.getByRole('textbox', { name: '의견' }).fill('왼쪽의 자국은 원래 있는 구멍입니다.');
    await bar.getByRole('button', { name: '반려 확정' }).click();
    await expect(other.getByRole('heading', { name: '오늘' })).toBeVisible();
    await page.getByRole('button', { name: '확인 상태 다시 읽기' }).click();
    await expect(page.locator('.recap')).toContainText('11장');
    await expect(warning).toHaveCount(0);
    await page.goto('/');
    const row = page
      .locator('.queue-row')
      .filter({ hasText: '이름표 대조' })
      .filter({ hasText: '반려 1건' });
    await expect(row).toContainText('불량이 아닌 곳 표시');
    await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
    const photo = page.locator('.lightbox');
    await expect(photo).toContainText('p0-1.png');
    const rejection = photo.getByRole('note');
    await expect(rejection).toContainText('반려 전 이름표: 불량');
    await expect(rejection).toContainText('왼쪽의 자국은 원래 있는 구멍입니다.');
    await expect(rejection).toBeInViewport();
    await expect(photo.locator('summary', { hasText: '전문가 확인 요청' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('.claim-bar .lq-rejection')).toContainText(
      '반려 사유: 불량이 아닌 곳 표시',
    );
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

test('같은 사진에서 첫 전문가 확인을 마쳐도 뒤에 들어온 다른 요청은 별도로 남는다', async ({
  page,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'team-review-'));
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const created = await send(page, '/projects', 'POST', {
      name: '질문 구분',
      task: 'classification',
      variant: 'goodbad',
    });
    expect(created.status).toBe(201);
    const id = created.value.id as string;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 4));
    await expect(thumbs(page)).toHaveCount(8);
    const thumb = thumbs(page).first();
    const filename = (await thumb.getAttribute('aria-label'))!;
    await thumb.dblclick();
    const lightbox = page.locator('.lightbox');
    await lightbox.locator('summary', { hasText: '전문가 확인 요청' }).click();
    const reason = lightbox.getByLabel('확인이 필요한 이유');
    await reason.fill('구멍 가장자리에 긁힘이 있습니까?');
    await lightbox.getByRole('button', { name: '전문가 확인 요청' }).click();
    await expect(lightbox).toContainText('담당자에게 확인을 요청했습니다.');
    await page.keyboard.press('Escape');
    await page.goto('/');
    const start = page.getByRole('button', { name: /‘질문 구분’ 전문가 확인 맡고 확인 시작/ });
    await start.click();
    const task = lightbox.locator('.claim-bar');
    await expect(task).toContainText(filename);
    await expect(task).toContainText('구멍 가장자리에 긁힘이 있습니까?');
    const queue = async () => (await send(page, `/projects/${id}/review?kind=expert`)).value.items;
    const [first] = await queue();
    expect(first.claimedBy).toBeTruthy();
    const another = await send(page, `/projects/${id}/review/flag`, 'POST', {
      photoId: first.photoId,
      reason: '지름을 확인하십시오.',
    });
    expect(another.status).toBe(200);
    await task.getByLabel('답 (필수)').fill('긁힘 없음');
    await task.getByRole('button', { name: '답 보내기' }).click();
    await expect(start).toBeVisible();
    const remaining = await queue();
    expect(remaining).toHaveLength(1);
    expect(remaining[0]).toMatchObject({ reason: '지름을 확인하십시오.', claimedBy: null });
    expect(remaining[0].id).not.toBe(first.id);
    await start.click();
    await expect(task).toContainText('지름을 확인하십시오.');
    await expect(task.getByLabel('답 (필수)')).toHaveValue('');
    // 앞 질문의 답은 다음 질문의 답이 아니다. 답을 적지 않으면 보내지 않는다.
    await task.getByRole('button', { name: '답 보내기' }).click();
    await expect(task.getByRole('alert')).toHaveText('답을 두 글자 이상 적으십시오.');
    expect(await queue()).toHaveLength(1);
    await task.getByLabel('답 (필수)').fill('3 mm');
    await task.getByRole('button', { name: '답 보내기' }).click();
    await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
    expect(await queue()).toEqual([]);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('관리자가 사진을 라벨러에게 맡기고, 라벨러는 맡은 사진만 찾는다', async ({
  page,
  browser,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'team-assign-'));
  const username = 'labeller-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const ctx = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const created = await send(page, '/projects', 'POST', {
      name: '사진 맡기기',
      task: 'classification',
      variant: 'goodbad',
      teamDefaultRole: 'viewer',
    });
    expect(created.status).toBe(201);
    const id = created.value.id as string;
    expect(
      (
        await send(page, `/projects/${id}/access/assignment`, 'PUT', {
          userId: user.value.id,
          role: 'labeller',
        })
      ).status,
    ).toBe(200);

    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 4));
    await expect(page.getByText(/사진 8장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });

    // 다른 창에서 한 장을 맡긴 뒤 8장 확인 창의 남은 7장에 자동으로 적용하지 않는다.
    await openFind(page);
    await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
    await pick(page, '맡은 사람').selectOption({ label: '맡은 사람 없음 (8)' });
    await bar(page).getByRole('button', { name: '맞는 사진 8장 맡기기…' }).click();
    const assigning = page.getByRole('dialog');
    await assigning.getByRole('combobox', { name: '맡을 사람' }).selectOption(username);
    const one = (await send(page, `/projects/${id}/photos`)).value.items[0].id;
    const assignOne = (person: string | null) =>
      send(page, `/projects/${id}/photo-organize/assign`, 'POST', {
        selection: { ids: [one] },
        person,
      });
    await expect(assigning).toContainText('다른 사람이 맡은 사진 0장');
    expect((await assignOne(username)).status).toBe(200);
    await assigning.getByRole('button', { name: '맡기기' }).click();
    await expect(assigning).toHaveCount(0);
    await expect(page.locator('.toast')).toContainText('선택한 사진이 달라져 변경하지 않았습니다.');
    await expect(status(page)).toHaveText('조건에 맞는 사진 7장 · 전체 8장');
    expect((await send(page, `/projects/${id}/photo-facets`)).value.unassigned).toBe(7);
    expect((await assignOne(null)).status).toBe(200);
    await page.goto(`/p/${id}/data`);
    await expect(thumbs(page)).toHaveCount(8);

    // 알림을 누르기 전에 한 장만 다시 맡겼다면 세 장 모두 현 상태로 남긴다.
    const change = (person: string | null, ids: string[]) =>
      send(page, `/projects/${id}/photo-organize/assign`, 'POST', { selection: { ids }, person });
    const openAssignment = async (changedId?: string) => {
      await thumbs(page).nth(0).click();
      await thumbs(page)
        .nth(2)
        .click({ modifiers: ['Shift'] });
      await selbar(page)
        .getByRole('button', { name: '선택한 사진 3장을 라벨러에게 맡기기' })
        .click();
      const dialog = page.getByRole('dialog');
      await dialog.getByLabel('맡을 사람').selectOption(username);
      await expect(dialog).toContainText('다른 사람이 맡은 사진 0장');
      if (changedId) {
        expect((await change('admin', [changedId])).status).toBe(200);
        await dialog.getByRole('button', { name: '맡기기' }).click();
        await expect(dialog).toContainText('다른 사람이 맡은 사진 1장');
        expect(await assigned()).toHaveLength(0);
      }
      await dialog.getByRole('button', { name: '맡기기' }).click();
      await expect(page.locator('.toast')).toContainText(`사진 3장을 ${username}에게 맡겼습니다.`);
    };
    const assigned = async () =>
      (
        await send(page, `/projects/${id}/photo-search`, 'POST', {
          filter: { assignee: username },
          withIds: true,
          limit: 0,
        })
      ).value.ids as string[];
    await openAssignment();
    const unchanged = (await assigned())[0]!;
    expect(
      (
        await send(page, `/projects/${id}/photo-organize/assign`, 'POST', {
          selection: { ids: [unchanged] },
          person: username,
        })
      ).status,
    ).toBe(200);
    await page.locator('.toast').getByRole('button', { name: '되돌리기' }).click();
    await expect(page.locator('.toast')).toContainText('맡김을 이전으로 되돌렸습니다.');
    expect(await assigned()).toHaveLength(0);
    await page.reload();
    await openAssignment(unchanged);
    const firstThree = await assigned();
    expect(firstThree).toHaveLength(3);
    expect((await change('admin', firstThree.slice(1, 2))).status).toBe(200);
    await page.locator('.toast').getByRole('button', { name: '되돌리기' }).click();
    await expect(page.locator('.toast')).toContainText('맡김이 달라져 되돌리지 않았습니다.');
    expect(await assigned()).toEqual([firstThree[0], firstThree[2]]);
    const facets = (await send(page, `/projects/${id}/photo-facets`)).value;
    expect(facets.unassigned).toBe(5);
    expect(facets.assignees.find((p: { value: string }) => p.value === 'admin')?.count).toBe(1);
    expect((await change(null, firstThree)).status).toBe(200);
    await page.reload();
    await openAssignment();
    await expect(page.locator('.toast').getByRole('button', { name: '되돌리기' })).toBeVisible();
    await page.getByRole('link', { name: /모두비전 오늘로/ }).click();
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    await expect(page.locator('.toast')).toHaveCount(0);
    expect(await assigned()).toEqual(firstThree);
    expect((await change(null, firstThree)).status).toBe(200);
    await page.goto(`/p/${id}/data`);

    // 관리자: 세 장을 라벨러에게 맡긴다
    await thumbs(page).nth(0).click();
    await thumbs(page)
      .nth(2)
      .click({ modifiers: ['Shift'] });
    await selbar(page).getByRole('button', { name: '선택한 사진 3장을 라벨러에게 맡기기' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('맡을 사람').selectOption(username);
    await dialog.getByRole('button', { name: '맡기기' }).click();
    await expect(page.locator('.toast')).toContainText(`사진 3장을 ${username}에게 맡겼습니다.`);
    await openFind(page);
    await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
    await pick(page, '맡은 사람').selectOption(username);
    await expect(status(page)).toHaveText('조건에 맞는 사진 3장 · 전체 8장');

    // 세션이 끝나면 담당자 이름과 작업 되돌리기도 로그인 화면에 남지 않는다.
    await expect(page.locator('.toast')).toBeVisible();
    await page.context().clearCookies();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    await expect(page.locator('.toast')).toHaveCount(0, { timeout: 1000 });
    await expect(page.getByText(username, { exact: false })).toHaveCount(0);

    // 라벨러: 첫 로그인에서 비밀번호를 바꾸고, 맡은 사진만 찾는다
    const person = await ctx.newPage();
    await login(person, username, temporary);
    // 방금 로그인할 때 입력한 임시 비밀번호는 다시 묻지 않는다
    await expect(person.getByLabel('임시 비밀번호')).toHaveCount(0);
    await person.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await person.getByLabel('새 비밀번호 확인').fill(password);
    await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(person.getByRole('heading', { name: '오늘' })).toBeVisible();
    await person.goto(`/p/${id}/data?assignee=${encodeURIComponent(username)}`);
    await expect(status(person)).toHaveText('조건에 맞는 사진 3장 · 전체 8장');
    await expect(thumbs(person)).toHaveCount(3);
    await expect(
      person.locator('.footbar').getByRole('button', { name: '학습 권한 필요' }),
    ).toBeDisabled();
    // 사진이 있는 화면에는 머리의 안내 문장이 없다. 화면 어디에서도 할 수 없는 학습을 권하지 않는다.
    await expect(person.locator('#main')).not.toContainText('다음: 학습');
    await expect(person.locator('.footbar')).not.toContainText('학습할 수 있습니다.');
    // 라벨러는 맡기지 못하고, 남이 올린 사진은 제외하지 못한다
    await thumbs(person).first().click();
    await expect(selbar(person).getByRole('button', { name: /맡기기/ })).toHaveCount(0);
    await expect(selbar(person).getByRole('button', { name: /제외/ })).toHaveCount(0);
    expect(
      (
        await send(person, `/projects/${id}/photo-organize/assign`, 'POST', {
          selection: { filter: {} },
          person: username,
        })
      ).status,
    ).toBe(403);
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

test('보기 전용은 담당자의 학습 중지 기록과 이름표별 첫 묶음 뒤의 사진까지 본다', async ({
  page,
  browser,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'team-gallery-'));
  const username = 'view-' + randomBytes(5).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const ctx = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const name = '사진 목록 확인 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', {
      name,
      task: 'classification',
      variant: 'goodbad',
      teamDefaultRole: 'viewer',
    });
    expect(created.status).toBe(201);
    const id = created.value.id as string;
    const data = `/p/${id}/data`;
    await page.goto(data);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 64, ['양품', '불량']));
    await expect(page.getByText(/사진 128장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const project = '/projects/' + id;
    const training = await send(page, project + '/training', 'POST', { speed: 'fast' });
    expect(training.status).toBeLessThan(300);
    const job = project + '/jobs/' + training.value.id;
    expect((await send(page, job + '/cancel', 'POST')).status).toBeLessThan(300);
    await expect
      .poll(async () => (await send(page, job)).value?.state, { timeout: 60_000 })
      .toBe('stopped');

    const reader = await ctx.newPage();
    await login(reader, username, temporary);
    await reader.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await reader.getByLabel('새 비밀번호 확인').fill(password);
    await reader.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(reader.getByRole('heading', { name: '오늘' })).toBeVisible();
    await reader
      .locator('summary')
      .filter({ hasText: '학습 실패·중지 기록' })
      .click({ timeout: 10_000 });
    const note = reader.locator('.training-note').filter({ hasText: name });
    await expect(note).toContainText('프로젝트 담당자에게 요청하십시오');
    await expect(note.getByRole('button')).toHaveCount(0);

    await reader.goto(data);
    const grid = reader.locator('.view-grid');
    await expect(reader.getByText('1–24 / 128장')).toBeVisible();
    await expect(grid.locator('li')).toHaveCount(24);
    await expect(grid.locator('img').first()).toHaveCSS('object-fit', 'contain');
    await grid.getByRole('button').last().click();
    const dialog = reader.getByRole('dialog');
    await expect(dialog.locator('.lb-pos')).toHaveText('24 / 128');
    await expect(dialog.getByText('미리 보기 · 좌표는 원본 기준')).toBeVisible();
    await expect(dialog.locator('.zs-coord')).toHaveAttribute('title', /원본 64 × 64 px/);
    await expect(dialog.locator('img.zs-photo').first()).toHaveAttribute('src', /\/preview$/);
    await expect(dialog.locator('img.zs-detail')).toHaveCount(0);
    await reader.keyboard.press('ArrowRight');
    await expect(dialog.locator('.lb-pos')).toHaveText('25 / 128');
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => {
      release = resolve;
    });
    await reader.route('**/photos?limit=24&cursor=120&order=name', async (route) => {
      await delayed;
      await route.continue();
    });
    await reader.keyboard.press('End');
    try {
      await expect(dialog.locator('.lb-pos')).toHaveText('128 / 128');
      await expect(dialog.locator('.lb-photo img')).toHaveCount(0);
      await expect(dialog.locator('.lb-caption')).toHaveCount(0);
    } finally {
      release();
    }
    await expect(dialog.locator('.lb-pos')).toHaveText('128 / 128');
    await expect(dialog.locator('.lb-caption')).toContainText(/불량|양품/);
    await reader.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(reader.getByText('121–128 / 128장')).toBeVisible();
    await expect(grid.locator('li')).toHaveCount(8);
    await expect(grid.getByRole('button').last()).toBeFocused();
    await expect(reader.getByRole('button', { name: '다음', exact: true })).toBeDisabled();
    await reader.getByRole('button', { name: '이전', exact: true }).click();
    await expect(reader.getByText('97–120 / 128장')).toBeVisible();
    await expect(grid.locator('img').first()).toBeInViewport({ ratio: 1 });
    const jump = reader.getByLabel('사진 번호', { exact: true });
    await jump.fill('129');
    await jump.press('Enter');
    await expect(reader.getByText('1부터 128 사이의 번호를 입력하십시오.')).toBeVisible();
    await expect(dialog).toHaveCount(0);
    await jump.fill('83');
    await jump.press('Enter');
    await expect(dialog.locator('.lb-pos')).toHaveText('83 / 128');
    await expect(dialog.locator('.lb-caption')).toContainText(/불량|양품/);
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

for (const task of ['detection', 'segmentation'] as const) {
  const shape = task === 'detection' ? '박스' : '마스크';
  test(`보기 전용은 미리보기 위에서 미확인 ${shape}를 보고 숨길 수 있다`, async ({
    page,
    browser,
  }) => {
    const work = mkdtempSync(join(tmpdir(), 'team-label-'));
    const username = 'reader-' + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const password = 'lantern ' + randomBytes(10).toString('hex');
    const ctx = await browser.newContext({
      baseURL: process.env.MV_TEAM_URL,
      ignoreHTTPSErrors: true,
    });
    try {
      await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
      await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
      const user = await send(page, '/api/session/users', 'POST', {
        username,
        password: temporary,
      });
      expect(user.status).toBeLessThan(300);
      const created = await send(page, '/projects', 'POST', {
        name: shape + ' 확인 ' + randomBytes(3).toString('hex'),
        task,
        teamDefaultRole: 'viewer',
      });
      expect(created.status).toBe(201);
      const data = `/p/${created.value.id}/data`;
      await page.goto(data);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택' }).click();
      await (await chooser).setFiles(writeSegmentationSet(work, 3, 1));
      await page.getByRole('button', { name: '미리보기', exact: true }).click({ timeout: 5000 });
      await page.getByRole('button', { name: '가져오기', exact: true }).click({ timeout: 5000 });
      await expect
        .poll(
          async () =>
            (await send(page, `/projects/${created.value.id}/photos`)).value?.items?.length,
        )
        .toBe(3);

      const reader = await ctx.newPage();
      await login(reader, username, temporary);
      await reader.getByLabel('새 비밀번호', { exact: true }).fill(password);
      await reader.getByLabel('새 비밀번호 확인').fill(password);
      await reader.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(reader.getByRole('heading', { name: '오늘' })).toBeVisible();
      const originals: string[] = [];
      reader.on('request', (req) => {
        if (/\/(original|full\.jpg)(\?|$)/.test(req.url())) originals.push(req.url());
      });
      await reader.goto(data);
      const row = reader.locator('.view-grid li', { hasText: 's01.png' });
      await row.getByRole('button').click();
      const dialog = reader.getByRole('dialog');
      await expect(dialog.locator('.lb-photo')).toHaveAttribute('aria-busy', 'false');
      await expect(dialog.locator('.lb-photo img').first()).toHaveAttribute('src', /\/preview/);
      await expect(dialog.locator('.lb-caption')).toContainText('미확인');
      await expect(dialog.locator('.lb-caption')).toContainText('dent');
      const overlay = dialog.locator(
        task === 'detection' ? '.photo-marks svg' : '.mask-compare canvas',
      );
      await expect(overlay).toBeVisible();
      await dialog.getByRole('button', { name: shape + ' 숨기기' }).click();
      await expect(overlay).toBeHidden();
      if (task === 'segmentation') {
        const list = await send(page, `/projects/${created.value.id}/photos`);
        const { maskUrl, revision } = list.value.items.find(
          (p: { name: string }) => p.name === 's01.png',
        );
        const changed = await send(page, maskUrl, 'PUT', {
          revision,
          base: 'current',
          reviewed: true,
          strokes: [{ kind: 'brush', cls: 'pit', points: [[80, 80]], diameter: 5 }],
        });
        expect(changed.status).toBe(200);
      }
      await reader.keyboard.press('b');
      if (task === 'segmentation') {
        await expect(dialog.getByRole('alert')).toContainText('다른 곳에서 마스크를 수정했습니다.');
        await expect(overlay).toHaveCount(0);
        await dialog.getByRole('button', { name: '마스크 다시 불러오기' }).click();
        await expect(dialog.locator('.lb-caption')).toContainText('확인함');
        await expect(dialog.locator('.lb-caption')).toContainText('pit');
        const choose = dialog.getByLabel('표시할 불량 종류');
        await choose.selectOption({ label: 'pit' });
        await expect(overlay).toBeVisible();
        await expect
          .poll(() =>
            overlay.evaluate((c: HTMLCanvasElement) => {
              const ctx = c.getContext('2d')!;
              return [
                ctx.getImageData(20, 20, 1, 1).data[3],
                ctx.getImageData(80, 80, 1, 1).data[3],
              ];
            }),
          )
          .toEqual([0, 255]);
      } else {
        const accent = await reader.evaluate(() =>
          getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
        );
        const rgb = await reader.evaluate((color) => {
          const e = document.createElement('i');
          e.style.color = color;
          document.body.append(e);
          const result = getComputedStyle(e).color;
          e.remove();
          return result;
        }, accent);
        await expect(dialog.locator('.photo-box-caption')).toHaveCSS('background-color', rgb);
      }
      await expect(overlay).toBeVisible();
      await reader.keyboard.press('Escape');
      await expect(row).toContainText('dent');
      const clean = reader.locator('.view-grid li', { hasText: 's00.png' });
      await expect(clean).toContainText('미확인');
      await expect(clean).not.toContainText('양품');
      expect(originals).toEqual([]);
    } finally {
      await ctx.close();
      rmSync(work, { recursive: true, force: true });
    }
  });
}

test('보기 전용은 분할과 실험용 모델의 평가를 다시 읽고 원본 없이 위치 후보를 확인한다', async ({
  page,
  browser,
}) => {
  const trainingMs = 170_000;
  const maxTrainingMs = 4 * trainingMs;
  test.setTimeout(2 * maxTrainingMs + 80_000);
  const work = mkdtempSync(join(tmpdir(), 'read-scores-'));
  const username = 'read-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const ctx = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    expect(
      (await send(page, '/api/session/users', 'POST', { username, password: temporary })).status,
    ).toBeLessThan(300);
    const created = await send(page, '/projects', 'POST', {
      name: '읽기 전용 평가 ' + randomBytes(3).toString('hex'),
      task: 'segmentation',
      teamDefaultRole: 'viewer',
    });
    expect(created.status).toBe(201);
    const id = created.value.id as string;
    const path = '/projects/' + id;
    await page.goto('/p/' + id + '/data');
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeSegmentationSet(work, 12, 6));
    const source = page.getByRole('dialog', { name: '이름표 가져오기' });
    await source.getByRole('radio', { name: /^확인한 이름표로/ }).check();
    await source.getByRole('button', { name: '미리보기', exact: true }).click();
    await source.getByRole('checkbox', { name: /이 사진 6장을 모두 확인/ }).check();
    await source.getByRole('button', { name: '설정을 적용해 다시 미리보기' }).click();
    await expect(source).toContainText('확인 12장 · 미확인 0장');
    await source.getByRole('button', { name: '가져오기', exact: true }).click();
    await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const train = async (extra: object = {}) => {
      // 시험 서버에는 승인된 사전 학습 파일이 없을 수 있다. 이 모델은 지정하지 않고 평가만 읽으므로
      // 사람이 시작 전 확인에서 받아들이는 제한(운영 지정 불가)을 함께 보낸다.
      const job = await send(page, path + '/training', 'POST', {
        speed: 'fast',
        confirmations: ['pretrained_required'],
        ...extra,
      });
      expect(job.status).toBeLessThan(300);
      // 두 학습의 진행 기록은 따로 센다. 예상 시간 변경과 이전 단계의 반복은 진전이 아니다.
      const stages = [
        'queued:preparing',
        'queued:starting',
        'queued:waiting',
        'running:preparing',
        'running:training',
        'running:finishing',
      ];
      let phase = -1;
      let round = 0;
      let batch = 0;
      const finished = await test.step(
        '학습 완료 확인',
        () =>
          untilWhileMoving(
            '학습',
            async () => {
              const response = await send(page, path + '/jobs/' + job.value.id);
              expect(response.status).toBe(200);
              const { state, stage, epoch, step, error } = response.value;
              if (error) throw new Error(error);
              return { state, stage, epoch, step };
            },
            ({ state }) => state !== 'queued' && state !== 'running',
            ({ state, stage, epoch, step }) => {
              phase = Math.max(phase, stages.indexOf(state + ':' + stage));
              if (epoch > round) {
                round = epoch;
                batch = step ?? 0;
              } else if (epoch === round) {
                batch = Math.max(batch, step ?? 0);
              }
              return [phase, round, batch].join('|');
            },
            trainingMs,
          ),
        { timeout: maxTrainingMs },
      );
      expect(finished.state).toBe('done');
      const model = (await send(page, path)).value.latestModelId as string;
      expect(model).toBeTruthy();
      return model;
    };
    const first = await train();
    const reader = await ctx.newPage();
    await login(reader, username, temporary);
    await reader.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await reader.getByLabel('새 비밀번호 확인').fill(password);
    await reader.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(reader.getByRole('heading', { name: '오늘' })).toBeVisible();
    expect((await send(reader, path)).value.access.actions).toEqual(['read']);
    const originals: string[] = [];
    reader.on('request', (req) => {
      if (/\/(original|full\.jpg)(\?|$)/.test(req.url())) originals.push(req.url());
    });
    const result = reader.locator('.result-page');
    const scores = result.locator('.verdict-hero');
    const url = '/p/' + id + '/result';
    const retry = async (resource: string) => {
      await reader.route(resource, (route) => route.abort());
      await reader.goto(url);
      const alert = result.getByRole('alert');
      await expect(alert).toContainText('서버에 연결하지 못했습니다');
      await expect(scores).toHaveCount(0);
      await reader.unroute(resource);
      await alert.getByRole('button', { name: '다시 시도' }).click();
      // 읽기만 하는 사람에게는 카드에 단추가 없고, 자세한 수치는 접힘 안에 있다.
      await result.locator('.result-figures > summary').click();
      await expect(scores).toBeVisible();
      await expect(reader.getByRole('heading', { level: 1 })).toHaveCount(1);
      await expect(reader.locator('.use-actions, .s4-side')).toHaveCount(0);
    };
    await retry('**/models/' + first + '/results*');
    await expect(scores).toContainText(/검증|불량 영역/);
    const second = await train({
      advanced: { model: 'patch_resnet18', epochs: 8, patchSize: 128, stride: 64, seed: 2 },
    });
    expect(second).not.toBe(first);
    await retry('**/projects/' + id + '/models*');
    const saved = (await send(reader, path + '/models/' + second + '/results')).value;
    expect(saved.family).toBe('patch');
    await expect(scores).toContainText('사진 점수 ' + saved.threshold + ' 이상');
    const rows = result
      .getByRole('table', { name: '실험용 모델이 판정한 사진' })
      .getByRole('button', { name: /크게 보기/ });
    expect(saved.photos.length).toBeGreaterThan(0);
    await expect(rows).toHaveCount(saved.photos.length);
    await rows.first().press('Enter');
    const dialog = reader.getByRole('dialog');
    await expect(dialog.locator('.lb-photo img').first()).toHaveAttribute('src', /\/preview/);
    await expect(dialog.getByTestId('patch-evidence')).toHaveAttribute('viewBox', '0 0 96 96');
    await dialog.getByRole('checkbox', { name: /점수 분포/ }).check();
    await expect(dialog.getByTestId('patch-evidence').locator('image')).toHaveAttribute(
      'href',
      /\/heatmaps\//,
    );
    await expect(dialog).toContainText('미리 보기에서는 원본의 픽셀값을 표시하지 않습니다.');
    await reader.keyboard.press('Escape');
    await expect(rows.first()).toBeFocused();
    expect(originals).toEqual([]);
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

test('같은 브라우저에서 계정을 바꾸면 자기 마스크 획만 복원하거나 버릴 수 있다', async ({
  page,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'mask-switch-'));
  const username = 'second-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const original = process.env.MV_TEAM_TEST_PASSWORD!;
  const ready = async () => {
    await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toHaveAttribute(
      'aria-busy',
      'false',
    );
    await expect(page.getByRole('button', { name: '다음 사진', exact: true })).toBeEnabled();
  };
  const signOut = async () => {
    await page.locator('.account-menu summary').click();
    await page.getByRole('button', { name: '로그아웃', exact: true }).click();
    await expect(page.getByLabel('로그인 아이디')).toBeVisible();
  };
  const recovery = page.locator('.mask-recovery');
  const paint = async (n: number) => {
    const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
    const box = (await mask.boundingBox())!;
    for (let i = 1; i <= n; i++) {
      await page.mouse.move(box.x + box.width * 0.42, box.y + box.height * (0.3 + 0.1 * i));
      await page.mouse.down();
      await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.55, { steps: 5 });
      await page.mouse.up();
    }
    await expect(page.getByText(`저장 전 ${n}획`)).toBeVisible();
    await page.waitForTimeout(500);
    await page.reload();
    await expect(recovery).toContainText(`획 ${n}개`);
    await ready();
  };
  try {
    await login(page, 'admin', original);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
    expect(user.status).toBeLessThan(300);
    const created = await send(page, '/projects', 'POST', {
      name: '마스크 교대 ' + randomBytes(3).toString('hex'),
      task: 'segmentation',
    });
    expect(created.status).toBe(201);
    const path = '/projects/' + created.value.id;
    expect(
      (
        await send(page, path + '/access/assignment', 'PUT', {
          userId: user.value.id,
          role: 'manager',
        })
      ).status,
    ).toBe(200);
    const data = '/p/' + created.value.id + '/data';
    await page.goto(data);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeSegmentationSet(work, 3, 1));
    const source = page.getByRole('dialog', { name: '이름표 가져오기' });
    await source.getByRole('button', { name: '미리보기', exact: true }).click();
    await source.getByRole('button', { name: '가져오기', exact: true }).click();
    await expect(source).toContainText('가져오기를 마쳤습니다');
    await page.keyboard.press('Escape');
    await expect(source).toBeHidden();
    await ready();
    await paint(2);
    await signOut();
    await login(page, username, temporary);
    await page.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await page.getByLabel('새 비밀번호 확인').fill(password);
    await page.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    await page.goto(data);
    await ready();
    await expect(recovery).toHaveCount(0);
    await paint(1);
    await recovery.getByRole('button', { name: '버리기' }).click();
    await expect(recovery).toHaveCount(0);
    await signOut();
    await login(page, 'admin', original);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    await page.goto(data);
    await expect(recovery).toContainText('획 2개');
    await recovery.getByRole('button', { name: '획 복원' }).click();
    await expect(page.getByText('저장 전 2획')).toBeVisible();
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
