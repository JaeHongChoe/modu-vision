import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { png } from '../e2e-http/images';
import {
  DEFECT,
  SIZES,
  capture,
  claim,
  onScreen,
  plateProject,
  stored,
  twoPeople,
  zoom,
  zoomToDefect,
  type Plate,
} from './small-defect';
import { importPhotos, login, secondPerson, send } from './two-people';

/**
 * 담당자에게 물은 사람에게 답이 돌아오고, 답을 기다리는 사진은 묻지 않고 확인되지 않는다 (팀 서버의 두 사람).
 * 가져온 이름표는 가져온 사람의 확인으로 세지 않고, 두 사람 확인을 켜기 전에 기다릴 이름표 수를 알린다.
 * MV_SECONDLABEL_SHOTS에 폴더를 주면 화면을 남긴다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

const QUESTION = '오른쪽 아래 점이 긁힘입니까?';
const ANSWER = '긁힘이 아니라 먼지입니다.';

/** 편집기의 옆 칸에서 담당자에게 묻는다 */
async function ask(page: Page, text: string) {
  await page.locator('summary', { hasText: '전문가 확인 요청' }).click();
  await page.getByLabel('확인이 필요한 이유').fill(text);
  await page.getByRole('button', { name: '전문가 확인 요청', exact: true }).click();
  await expect(page.getByText('담당자에게 확인을 요청했습니다.')).toBeVisible();
}
const notice = (page: Page) => page.getByRole('list', { name: '이 사진에 관한 질문과 답' });
const dialog = (page: Page) => page.getByRole('alertdialog');
const open = async (page: Page, plate: Plate) =>
  (await send(page, `${plate.project}/review/questions`)).value.items as { reason: string }[];

// 이 사진은 전체를 보느라 원본보다 작게 보인다. 축소 안내를 읽은 다음 따로 한 번 더 누른다.
async function noDefect(page: Page) {
  await expect(page.locator('.stage, .mask-stage').first()).toHaveAttribute('aria-busy', 'false', {
    timeout: 60_000,
  });
  const none = page.getByRole('button', { name: /^불량 없음/ });
  const reduced = page.locator('.reduced-photo');
  await page.waitForTimeout(500);
  if (!(await reduced.isVisible())) await none.click();
  await expect(reduced).toBeVisible();
  await page.waitForTimeout(1100);
  await none.click();
}

test('영역에서 답을 기다리면 빈 마스크도 불량 없음으로 안내하지 않는다', async ({
  page,
  browser,
}) => {
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  try {
    const plate = await plateProject(page, userId, 'segmentation', [], 0, { confirmed: false });
    await second.goto(`/p/${plate.id}/data`);
    await ask(second, QUESTION);
    await expect(notice(second)).toContainText(QUESTION);
    const before = await stored(page, plate);
    await noDefect(second);
    await expect(dialog(second)).toContainText(QUESTION);
    await dialog(second).getByRole('button', { name: '답을 기다리기' }).click();
    await expect
      .poll(async () => (await stored(page, plate)).revision)
      .toBeGreaterThan(before.revision);
    expect((await stored(page, plate)).reviewed).toBeFalsy();
    await expect(second.locator('.toast', { hasText: '불량 없음으로 표시했습니다' })).toHaveCount(
      0,
    );
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});

for (const size of SIZES) {
  const at = `${size.width}×${size.height}`;

  test(`질문과 답 ${at}: 답을 기다리는 사진은 묻고 확인하며, 답은 물은 사람의 오늘과 사진에 보인다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(240_000);
    const errors: string[] = [];
    const { context, second, username, userId } = await twoPeople(page, browser, size, errors);
    try {
      const plate = await plateProject(page, userId, 'detection', [], 0, { confirmed: false });
      await second.goto(`/p/${plate.id}/data`);
      await ask(second, QUESTION);
      await expect(notice(second)).toContainText('담당자의 답을 기다리는 사진입니다.');
      await expect(notice(second)).toContainText(QUESTION);
      await expect(notice(second)).toContainText(username);
      await expect(notice(second)).toBeInViewport({ ratio: 1 });
      await capture(second, 'question-open');

      // 답 없이 확인할지 묻는다. 기다리기로 하면 사진은 확인 전으로 남는다
      await noDefect(second);
      await expect(dialog(second)).toContainText('답을 기다리는 사진을 확인하시겠습니까?');
      await expect(dialog(second)).toContainText(QUESTION);
      await capture(second, 'question-confirm-asks');
      await dialog(second).getByRole('button', { name: '답을 기다리기' }).click();
      await expect(dialog(second)).toHaveCount(0);
      await second.waitForTimeout(1_000);
      expect((await stored(page, plate)).reviewed).toBeFalsy();
      await expect(second.locator('.toast', { hasText: '불량 없음으로 표시했습니다' })).toHaveCount(
        0,
      );

      // 열린 질문을 읽지 못하면 묻지 않고 확인하지 않는다. 까닭을 알리고 사진은 확인 전으로 남는다
      const questions = /\/review\/questions$/;
      await second.reload();
      await expect(notice(second)).toContainText(QUESTION);
      await second.route(questions, (route) => route.abort());
      await noDefect(second);
      await expect(
        second
          .getByText('담당자에게 물은 내용이 있는지 확인하지 못해 이름표를 확정하지 않았습니다.')
          .first(),
      ).toBeVisible();
      await expect(dialog(second)).toHaveCount(0);
      expect((await stored(page, plate)).reviewed).toBeFalsy();
      await capture(second, 'question-unread');
      await second.unroute(questions);
      await noDefect(second);
      await expect(dialog(second)).toContainText(QUESTION);
      await dialog(second).getByRole('button', { name: '답을 기다리기' }).click();
      expect((await stored(page, plate)).reviewed).toBeFalsy();

      // 담당자: 물은 사람이 보이고, 표시가 없는 사진은 전체가 보이게 열린다. 줄여 본 채로는, 그리고
      // 원본이 오기 전에는 한 번에 답하지 못한다
      let pass = () => {};
      const held = new Promise<void>((resolve) => (pass = resolve));
      await page.route(/\/full\.jpg/, async (route) => {
        await held;
        await route.continue().catch(() => undefined);
      });
      await claim(page, plate.name, /^전문가 확인/);
      const bar = page.locator('.claim-bar');
      await expect(bar).toContainText(username);
      await expect(bar).toContainText(QUESTION);
      const reply = bar.getByRole('button', { name: '답 보내기' });
      await expect(reply).toBeEnabled();
      await expect.poll(() => zoom(page)).toBeGreaterThan(0);
      expect(await zoom(page)).toBeLessThan(0.5);
      /** 물은 점이 사진 칸 안에 보이는지 */
      const dotShown = async () => {
        const from = await onScreen(page, DEFECT.x, DEFECT.y);
        const to = await onScreen(page, DEFECT.x + DEFECT.w, DEFECT.y + DEFECT.h);
        const port = (await page.locator('.zs-viewport').boundingBox())!;
        return (
          from.x >= port.x &&
          from.y >= port.y &&
          to.x <= port.x + port.width &&
          to.y <= port.y + port.height
        );
      };
      expect(await dotShown()).toBe(true);
      await reply.click();
      await expect(bar.getByRole('alert')).toHaveText('답을 두 글자 이상 적으십시오.');
      await bar.getByLabel('답 (필수)').fill(ANSWER);
      await reply.click();
      await expect(bar.getByRole('alert')).toContainText(
        /사진을 \d+%로 줄여 보고 있습니다\. 작은 불량은 보이지 않을 수 있습니다\./,
      );
      expect(await open(page, plate)).toHaveLength(1);
      await capture(page, 'answering-reduced', true);
      await zoomToDefect(page, 1);
      expect(await zoom(page)).toBeGreaterThanOrEqual(1);
      expect(await dotShown()).toBe(true);
      await expect(bar.getByRole('alert')).toContainText(
        '원본 해상도의 사진을 아직 불러오지 못했습니다.',
      );
      expect(await open(page, plate)).toHaveLength(1);
      // 물은 점을 원본 해상도로 본 뒤에는 한 번에 답한다
      pass();
      await expect(page.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
      await expect(bar.getByRole('alert')).toHaveCount(0);
      await capture(page, 'answering');
      await reply.click();
      await expect(page.locator('.toast')).toContainText('답을 보냈습니다.');
      await expect(page.locator('.toast')).toContainText(username);
      expect(await open(page, plate)).toHaveLength(0);

      // 물은 사람: 오늘에서 답을 읽고 사진을 연다
      await second.goto('/');
      const today = second.getByRole('region', { name: '내가 물은 내용의 답' });
      await expect(today).toContainText(ANSWER);
      await expect(today).toContainText('admin');
      await expect(today).toContainText(QUESTION);
      await expect(today).toContainText('plate.png');
      await today.scrollIntoViewIfNeeded();
      await capture(second, 'answer-today');
      await today.getByRole('link', { name: '사진 열기' }).click();
      await expect(notice(second)).toContainText(ANSWER);
      await expect(notice(second)).not.toContainText('담당자의 답을 기다리는 사진입니다.');
      await expect(notice(second)).toBeInViewport({ ratio: 1 });
      await capture(second, 'answer-photo');
      await notice(second).getByRole('button', { name: '확인했습니다' }).click();
      await expect(notice(second)).toHaveCount(0);
      await expect(second.getByText('이 사진에 관한 답 1건')).toBeVisible();

      // 답이 온 사진은 묻지 않고 확인한다
      await noDefect(second);
      await expect.poll(async () => (await stored(page, plate)).reviewed).toBe(true);
      await expect(dialog(second)).toHaveCount(0);
      await second.goto('/');
      await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
      await expect(today).toHaveCount(0);
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  test(`질문과 답 ${at} 영역: 저장하면서 묻고, 담당자는 표시한 자리를 알아볼 크기로 본다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(240_000);
    const errors: string[] = [];
    const { context, second, username, userId } = await twoPeople(page, browser, size, errors);
    try {
      const plate = await plateProject(page, userId, 'segmentation', [], 0, { confirmed: false });
      await second.goto(`/p/${plate.id}/data`);
      const area = second.locator('.mask-stage');
      await expect(area).toHaveAttribute('aria-busy', 'false', { timeout: 60_000 });
      await ask(second, QUESTION);
      await expect(notice(second)).toContainText(QUESTION);
      await area.focus();
      await second.keyboard.press('p');
      for (const [x, y] of [
        [3200, 2300],
        [3440, 2300],
        [3440, 2520],
        [3200, 2520],
      ] as const) {
        const point = await onScreen(second, x, y);
        await second.mouse.click(point.x, point.y);
      }
      await second.keyboard.press('Enter');
      await expect(second.getByText('저장 전 1획')).toBeVisible();
      // 저장과 확인은 다르다. 확인을 직접 눌러야 대기 중인 질문에 답할 수 있다.
      await second.getByRole('button', { name: '사진 확인 완료' }).click();
      await expect(dialog(second)).toContainText(QUESTION);
      await dialog(second).getByRole('button', { name: '답을 기다리기' }).click();
      // 그린 영역은 남고 확인만 기다린다
      await expect(second.locator('.toast')).toContainText('확인 전으로 둡니다');
      const kept = await stored(page, plate);
      expect(kept.reviewed).toBeFalsy();
      expect(kept.revision).toBeGreaterThan(0);

      // 답 없이 확인하기로 하면 확인된다
      await second.getByRole('button', { name: '사진 확인 완료' }).click();
      await expect(dialog(second)).toContainText(QUESTION);
      await dialog(second).getByRole('button', { name: '답 없이 확인' }).click();
      await expect.poll(async () => (await stored(page, plate)).reviewed).toBe(true);

      // 확인한 뒤에도 질문은 남아 담당자가 답한다
      await claim(page, plate.name, /^전문가 확인/);
      const bar = page.locator('.claim-bar');
      await expect(bar).toContainText(username);
      await expect(bar.getByRole('button', { name: '답 보내기' })).toBeEnabled();
      const from = await onScreen(page, 3200, 2300);
      const to = await onScreen(page, 3440, 2520);
      const port = (await page.locator('.zs-viewport').boundingBox())!;
      expect(to.x - from.x).toBeGreaterThan(48);
      expect(from.x).toBeGreaterThan(port.x);
      expect(to.x).toBeLessThan(port.x + port.width);
      expect(from.y).toBeGreaterThan(port.y);
      expect(to.y).toBeLessThan(port.y + port.height);
      await expect(page.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
      await capture(page, 'answering-marked');
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  test(`가져온 이름표 ${at}: 확인한 사진과 따로 세고, 두 사람 확인을 켜기 전에 기다릴 수를 알린다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(180_000);
    await page.setViewportSize(size);
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const name = '가져온 이름표 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const images = [0, 1, 2, 3].map((i) => ({
      path: `data/${i % 2 ? '불량' : '정상'}/p${i}.png`,
      data: png(64, (x, y) => [40 * i + 20, (x * 3) % 255, (y * 5) % 255]).toString('base64'),
    }));
    const imported = await page.evaluate(
      async ({ id, images }) => {
        const token = document.cookie.split('; ').find((c) => c.startsWith('__Host-mv-csrf='))!;
        const headers = { 'X-CSRF-Token': token.split('=')[1]! };
        const options = { format: 'folders', reviewed: true, duplicatePolicy: 'add' };
        const form = new FormData();
        for (const { path, data } of images) {
          const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
          form.append('files', new Blob([bytes], { type: 'image/png' }), path.split('/').pop());
          form.append('relativePaths', path);
        }
        const at = `/api/v2/projects/${id}/label-imports`;
        const seen = await fetch(`${at}?options=${encodeURIComponent(JSON.stringify(options))}`, {
          method: 'POST',
          headers,
          body: form,
        });
        const { preview } = await seen.json();
        const done = await fetch(`${at}/apply`, {
          method: 'POST',
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...options, previewToken: preview.previewToken }),
        });
        return [seen.status, done.status];
      },
      { id, images },
    );
    expect(Math.max(...imported)).toBeLessThan(300);
    await expect
      .poll(async () => (await send(page, `/projects/${id}/photos`)).value.items.length)
      .toBe(4);

    await page.goto(`/p/${id}/label-quality?view=people`);
    const row = page.getByRole('row').filter({ hasText: 'admin' });
    await expect(row).toContainText('가져온 이름표 4');
    await capture(page, 'imported-people');

    await page.goto(`/p/${id}/settings`);
    const settings = page.locator('details', {
      has: page.locator('summary', { hasText: '두 사람 확인' }),
    });
    await settings.locator('summary').first().click();
    const told = page.getByTestId('label-checks-waiting');
    await expect(told).toHaveText(
      '켜면 이름표도 확인한 사람과 다른 사람이 한 번 더 확인합니다. 켜면 이름표 4개가 바로 다른 사람의 확인을 기다립니다 (가져온 이름표 4개 포함).',
    );
    await told.scrollIntoViewIfNeeded();
    await capture(page, 'checks-waiting');
    await settings.getByLabel('모든 합격을 두 사람이 확인').check({ force: true });
    await capture(page, 'checks-waiting-chosen');

    // 다른 사람이 가져온 이름표를 확인한다: 먼저 확인한 사람은 없고, 반려도 가져온 사람의 기록이 아니다
    const project = '/projects/' + id;
    const { context, second, username, userId } = await secondPerson(page, browser);
    try {
      await second.setViewportSize(size);
      const role = { userId, role: 'labeller' };
      expect((await send(page, project + '/access/assignment', 'PUT', role)).status).toBe(200);
      const percent = { secondCheckPercent: 100 };
      expect((await send(page, project + '/review/settings', 'PUT', percent)).status).toBe(200);
      const brought = '가져온 이름표 (가져온 사람 admin)';
      await second.goto('/');
      const waiting = second.locator('.queue-row', { hasText: name });
      await expect(waiting).toContainText(brought);
      await expect(waiting).not.toContainText('먼저 확인함');
      await capture(second, 'imported-today');
      await claim(second, name, /^두 사람 확인/);
      const photo = (await second.locator('p.lq-file').textContent()) ?? '';
      const other = /p[13]\.png/.test(photo) ? '정상' : '불량';
      await second.getByRole('radio', { name: other, exact: true }).check();
      await second.getByRole('button', { name: '내 이름표 제출' }).click();
      await second.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
      await expect(second.locator('.lq-result')).toBeVisible();
      await expect(second.getByText(brought)).toBeVisible();
      await expect(second.getByText('첫 확인자')).toHaveCount(0);
      await capture(second, 'imported-result');
      await second.getByRole('button', { name: '반려…' }).click();
      await second.locator('.claim-bar').getByRole('checkbox').first().check({ force: true });
      await second.getByRole('button', { name: '반려 확정' }).click();
      await expect(second.locator('.toast')).toContainText('가져온 이름표를 반려했습니다.');

      await page.goto(`/p/${id}/label-quality?view=agreement`);
      const recent = page.getByRole('row').filter({ hasText: username });
      await expect(recent).toContainText(brought);
      await recent.scrollIntoViewIfNeeded();
      await capture(page, 'imported-recent');
      await page.goto(`/p/${id}/label-quality?view=people`);
      await expect(row).toContainText('가져온 이름표 3');
      // 확인받음, 반려받음, 받은 평균 점수
      const cells = row.getByRole('cell');
      await expect(cells.nth(5)).toHaveText('0');
      await expect(cells.nth(6)).toHaveText('0');
      await expect(cells.nth(7)).toHaveText('—');
      await expect(page.getByText('화면에서 마지막으로 확인한 사람별로 셉니다.')).toBeVisible();
      await capture(page, 'imported-people-checked');
    } finally {
      await context.close();
    }
  });
}

test('이름표 옮기기: 답을 기다리는 사진이 있으면 묻고, 기다리면 한 장도 옮기지 않는다', async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  try {
    const created = await send(page, '/projects', 'POST', {
      name: '분류 질문 ' + randomBytes(3).toString('hex'),
      task: 'classification',
    });
    const id: string = created.value.id;
    const project = '/projects/' + id;
    for (const label of ['정상', '불량'])
      expect((await send(page, project + '/labels', 'POST', { name: label })).status).toBeLessThan(
        300,
      );
    expect(
      (await send(page, project + '/access/assignment', 'PUT', { userId, role: 'labeller' }))
        .status,
    ).toBe(200);
    await importPhotos(page, id, [
      { name: 'one.png', data: png(64, (x, y) => [x * 3, y * 3, 90]) },
    ]);
    const [photo] = (await send(page, project + '/photos')).value.items;
    const plate: Plate = { name: '', id, project, photo: photo.id };
    await second.goto(`/p/${id}/data?photo=${photo.id}`);
    const lightbox = second.locator('.lightbox');
    await lightbox.locator('summary', { hasText: '전문가 확인 요청' }).click();
    await lightbox.getByLabel('확인이 필요한 이유').fill(QUESTION);
    await lightbox.getByRole('button', { name: '전문가 확인 요청', exact: true }).click();
    await expect(notice(second)).toContainText(QUESTION);
    await capture(second, 'question-viewer');
    await lightbox.getByRole('button', { name: /^불량/ }).click();
    await expect(dialog(second)).toContainText(QUESTION);
    await capture(second, 'question-viewer-asks');
    await dialog(second).getByRole('button', { name: '답을 기다리기' }).click();
    await expect(
      second.getByText('담당자의 답을 기다립니다. 이름표를 확정하지 않았습니다.'),
    ).toBeVisible();
    expect((await stored(page, plate)).label ?? null).toBe(photo.label ?? null);
    await lightbox.getByRole('button', { name: /^불량/ }).click();
    await dialog(second).getByRole('button', { name: '답 없이 확인' }).click();
    await expect.poll(async () => (await stored(page, plate)).label).toBe('불량');
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});
