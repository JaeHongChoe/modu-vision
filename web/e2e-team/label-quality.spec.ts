import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { png } from '../e2e-http/images';

/**
 * 팀 서버에서 두 사람이 같은 사진을 따로 표시한다: 라벨러가 확인한 박스를 담당자가 가린 채 다시 그리고,
 * 종류별 IoU 점수를 본 뒤 사유와 함께 반려한다. 라벨러는 반려 사유를 보고 다시 확인한다.
 * 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
// 사진 판 전체가 화면 안에 들어오게 한다 (마우스로 그린다)
test.use({ viewport: { width: 1366, height: 900 } });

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

/** 320×200 회색 판에 어두운 긁힘 하나 */
const photo = png(
  320,
  (x, y) => (x >= 40 && x < 120 && y >= 40 && y < 70 ? [60, 50, 48] : [200, 202, 205]),
  200,
);

async function drawBox(page: Page, from: [number, number], to: [number, number]) {
  await page.getByTestId('label-canvas').scrollIntoViewIfNeeded();
  const box = (await page.getByTestId('label-canvas').boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 6 });
  await page.mouse.up();
}

test('두 사람 확인: 먼저 박스를 가린 채 다시 그리고, 종류별 점수를 보고 사유와 함께 반려한다', async ({
  page,
  browser,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();

  // 라벨러 계정
  const username = 'labeller-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.status).toBeLessThan(300);
  const ctx = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  const labeller = await ctx.newPage();
  await login(labeller, username, temporary);
  await labeller.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await labeller.getByLabel('새 비밀번호 확인').fill(password);
  await labeller.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(labeller.getByRole('heading', { name: '오늘' })).toBeVisible();

  try {
    // 담당자: 검출 프로젝트, 라벨러 지정, 두 사람 확인 100%, 사진 한 장
    const created = await send(page, '/projects', 'POST', {
      name: '두 사람 확인 시험',
      task: 'detection',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    expect(
      (
        await send(page, project + '/access/assignment', 'PUT', {
          userId: user.value.id,
          role: 'labeller',
        })
      ).status,
    ).toBe(200);
    expect(
      (await send(page, project + '/review/settings', 'PUT', { secondCheckPercent: 100 })).status,
    ).toBe(200);
    for (const name of ['긁힘', '찍힘'])
      expect((await send(page, project + '/labels', 'POST', { name })).status).toBeLessThan(300);
    const job = await page.evaluate(
      async ({ id, data }) => {
        const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
        const form = new FormData();
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), 'plate.png');
        const response = await fetch(`/api/v2/projects/${id}/imports`, {
          method: 'POST',
          headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
          body: form,
        });
        return { status: response.status, value: await response.json() };
      },
      { id, data: photo.toString('base64') },
    );
    expect([200, 202]).toContain(job.status);
    if (job.status === 202)
      await expect
        .poll(async () => (await send(page, `${project}/jobs/${job.value.id}`)).value?.state, {
          timeout: 60_000,
        })
        .toBe('done');

    // 이름표 등록 권한으로는 서버 작업을 중지할 수 없다. 시작하기 전에 알린다.
    await labeller.goto(`/p/${id}/data`);
    await labeller.getByRole('button', { name: '도구', exact: true }).click();
    await labeller.getByRole('menuitem', { name: '이름표 가져오기' }).click();
    await expect(
      labeller.getByText(/현재 역할로는 가져오기를 시작한 뒤 취소할 수 없습니다/),
    ).toBeVisible();
    await labeller.keyboard.press('Escape');

    // 라벨러가 긁힘 박스 하나로 확인한다
    const photos = await send(labeller, project + '/photos');
    const [first] = photos.value.items;
    expect(
      (
        await send(labeller, `${project}/photos/${first.id}/annotation`, 'PUT', {
          revision: first.revision,
          reviewed: true,
          boxes: [{ id: 'a', cls: '긁힘', x: 40, y: 40, w: 80, h: 30 }],
        })
      ).status,
    ).toBe(200);

    await page.goto(`/p/${id}/label-quality?view=agreement`);
    await expect(page.getByText(/첫 확인자와 다른 사람이.*오늘.*독립 표시/)).toBeVisible();
    // 담당자: 두 사람 확인을 맡으면 먼저 박스는 가려져 있다
    await page.goto('/');
    // 확인할 일이 한 종류뿐이면 종류 고르기가 나오지 않는다
    const kinds = page.getByRole('radio', { name: /^두 사람 확인/ });
    if (await kinds.count()) await kinds.check({ force: true });
    const row = page.locator('.queue-row', { hasText: '두 사람 확인 시험' });
    await expect(row.locator('.st')).toContainText('독립 표시');
    await expect(row.locator('.st')).not.toContainText('확인 완료');
    const checkLabel = /\/review\/label-check\?/;
    await page.route(checkLabel, (route) => route.abort());
    await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
    await expect(page.getByText('확인할 사진을 불러오지 못했습니다.')).toBeVisible();
    await expect(page.locator('.claim-bar')).not.toContainText('먼저 확인한 판정');
    await expect(page.getByRole('button', { name: '판정에 동의' })).toHaveCount(0);
    await expect(page.locator('.claim-bar').getByRole('button', { name: '동의' })).toBeDisabled();
    const photoSource = /\/photos\/[^/]+\/original(?:\?.*)?$/;
    await page.route(photoSource, (route) => route.abort());
    await page.unroute(checkLabel);
    await page.getByRole('button', { name: '다시 시도', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '먼저 표시를 가리고 직접 표시',
    );
    await expect(page.locator('.lq-mark.first')).toHaveCount(0);
    await expect(page.locator('.claim-bar').getByRole('button', { name: '동의' })).toBeDisabled();
    // 사진을 못 받은 채로 표시하거나 불량 없음으로 제출할 수 없다.
    const retryPhoto = page.getByRole('button', { name: '사진 다시 불러오기' });
    await expect(retryPhoto).toBeVisible();
    await expect(page.getByRole('button', { name: '내 표시 제출' })).toBeDisabled();
    await expect(page.locator('.lq-classes input').first()).toBeDisabled();
    await expect(page.getByTestId('label-canvas')).toHaveClass(/view/);
    await page.unroute(photoSource);
    await retryPhoto.click();
    await expect(page.getByTestId('label-canvas')).toHaveClass(/draw/);
    await page.getByRole('button', { name: '100%', exact: true }).click();
    await expect(page.getByTestId('label-canvas')).toHaveCSS('width', '320px');
    await page.getByRole('button', { name: '맞춤', exact: true }).click();
    // 같은 긁힘을 그리고, 먼저 사람이 놓친 찍힘을 하나 더 그린다
    await expect(
      page.getByRole('status').filter({ hasText: '아직 표시가 없습니다' }),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: /불량 정의서/ })).toBeVisible();
    await drawBox(page, [0.125, 0.2], [0.375, 0.35]);
    await expect(page.getByText('내 표시 1개')).toBeVisible();
    await page.keyboard.press('Escape');
    await page.keyboard.press('2');
    await drawBox(page, [0.7, 0.6], [0.8, 0.75]);
    await expect(page.getByText('내 표시 2개')).toBeVisible();
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.getByRole('button', { name: '내 표시 제출' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();

    // 서버가 계산한 종류별 점수
    const table = page.locator('.lq-table');
    await expect(table.getByRole('row', { name: /긁힘/ })).toBeVisible();
    await expect(table.getByRole('row', { name: /찍힘/ })).toContainText('먼저 표시에 없음 1');
    expect(
      await page
        .locator('.lq-result .table-scroll')
        .evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBe(0);
    await expect(page.locator('.lq-result')).toContainText('놓친 불량일 수 있습니다');
    await expect(page.locator('.lq-mark.first')).toHaveCount(1);
    const bar = page.locator('.claim-bar');
    await expect(bar.locator('.lq-chips')).toContainText('찍힘 0% · 먼저 표시에 없음 1');
    await expect(bar.getByText(/사진 점수 .*기준/)).toBeFocused();
    await expect
      .poll(() =>
        bar.evaluate(
          (el) =>
            el.getBoundingClientRect().top >=
            document.querySelector('header')!.getBoundingClientRect().bottom,
        ),
      )
      .toBe(true);
    // 제출한 뒤에도 사진을 다시 볼 수 있어야 동의·반려할 수 있다.
    await page.route(photoSource, (route) => route.abort());
    await page.reload();
    await expect(retryPhoto).toBeVisible();
    await expect(bar.locator('.lq-chips')).toContainText('찍힘 0% · 먼저 표시에 없음 1');
    await expect(bar.getByRole('button', { name: '동의' })).toBeDisabled();
    await expect(bar.getByRole('button', { name: '반려…' })).toBeDisabled();
    await expect(bar.getByRole('button', { name: '맡기 해제' })).toBeEnabled();
    await page.unroute(photoSource);
    await retryPhoto.click();
    await bar.getByRole('button', { name: '반려…' }).click();
    await expect(bar.getByRole('checkbox', { name: '불량 누락' })).toBeChecked();
    await bar.getByLabel(/^의견/).fill('오른쪽 아래 찍힘이 빠졌습니다.');
    await bar.getByRole('button', { name: '반려 확정' }).click();
    await expect(page.locator('#main h1')).toHaveText('오늘');

    // 사진은 확인 전 상태로 돌아갔다
    const after = await send(page, project + '/photos');
    expect(after.value.items[0].reviewed).toBe(false);

    // 라벨러: 반려 사유와 함께 다시 확인할 목록에 있다
    await labeller.goto('/');
    const back = labeller.locator('.queue-row', { hasText: '두 사람 확인 시험' });
    await expect(back).toContainText('반려 1건');
    await expect(back).toContainText('불량 누락');
    await back.getByRole('button', { name: /맡고 확인 시작/ }).click();
    await expect(labeller.locator('.lq-rejection')).toContainText('오른쪽 아래 찍힘이 빠졌습니다.');
    const release = labeller.locator('.claim-bar').getByRole('button', { name: '맡기 해제' });
    await expect(release).toBeVisible();
    await labeller.route('**/annotation', (route) => route.abort('connectionreset'), { times: 1 });
    await labeller.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
    await labeller.keyboard.press('Enter');
    await expect(labeller.getByRole('button', { name: '다시 저장' })).toBeVisible();
    await expect(release).toBeVisible();
    await labeller.getByRole('button', { name: '다시 저장' }).click();
    await expect(labeller.locator('.save-line')).toContainText('저장됨');
    // 박스를 저장해도 맡은 확인은 끝나지 않는다. C로 확인하면 끝난다.
    await expect(release).toBeVisible();
    await labeller.keyboard.press('c');
    await expect(labeller.locator('.claim-bar')).toContainText(
      '확인이 끝났거나 맡은 사람이 바뀌었습니다.',
    );
    await expect(release).toHaveCount(0);
    await expect(labeller.locator('.claim-bar')).toContainText('plate.png');
    expect((await send(page, project + '/review?claimedOnly=true')).value.items).toHaveLength(0);

    // 담당자: 일치 점수와 사람별 작업량
    await page.goto(`/p/${id}/label-quality?view=agreement`);
    await expect(page.getByText('독립 표시 1건 · 결정 1건 · 반려 1건')).toBeVisible();
    await page.getByLabel('일치 기준').fill('70');
    await page.getByRole('button', { name: '기준 적용' }).click();
    await expect(page.getByText(/현재 기준 70%로 계산합니다/)).toBeVisible();
    const recent = page.getByRole('region', { name: '최근 독립 표시' });
    await expect(recent.getByRole('columnheader', { name: '제출 당시 기준' })).toBeVisible();
    await expect(recent.getByRole('cell', { name: '50%', exact: true })).toBeVisible();
    await expect(page.getByRole('row', { name: /^찍힘/ })).toBeVisible();
    await page.goto(`/p/${id}/label-quality?view=people`);
    await expect(page.getByRole('columnheader', { name: '박스 수' })).toBeVisible();
    await expect(page.getByText(/독립 표시를 제출한 횟수/)).toBeVisible();
    const worker = page.getByRole('row', { name: new RegExp(username) });
    await expect(worker).toBeVisible();
    // 반려받은 라벨러도 표시를 그리고 확인한 일이 있으므로 마지막 작업 시각이 비지 않는다
    await expect(worker.locator('td').last()).not.toHaveText('—');
    await expect(worker.locator('td').last()).toHaveText(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}/);
    // 라벨러는 정의서를 읽기만 하고 점수 화면은 볼 수 없다
    await labeller.goto(`/p/${id}/label-quality?view=people`);
    await expect(
      labeller.getByText('일치 점수와 작업량은 프로젝트 담당자와 관리자가 봅니다.'),
    ).toBeVisible();
    await expect(labeller.getByRole('button', { name: '정의 고치기' })).toHaveCount(0);
    expect((await send(labeller, project + '/label-quality')).status).toBe(403);
    expect(errors).toEqual([]);
  } finally {
    await ctx.close();
  }
});
