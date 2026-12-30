import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';
import { operationStamp } from '../src/domain/operationTime';

test.use({ timezoneId: 'America/New_York' });

test('라인 재검은 오늘과 운영에서 원본을 열고, 기다림·맡기·판정 충돌과 되돌리기를 구분한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'line-review-'));
  try {
    await page.goto('/');
    await page.getByLabel('로그인 아이디').fill('admin');
    await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    await page.getByLabel(/계정 메뉴/).waitFor();
    const csrf = await page.evaluate(
      () =>
        document.cookie
          .split('; ')
          .find((part) => part.startsWith('__Host-mv-csrf='))!
          .split('=')[1]!,
    );
    const request = async (path: string, method = 'GET', data?: object) => {
      const result = await page.request.fetch('/api/v2' + path, {
        method,
        headers: { 'X-CSRF-Token': csrf, Origin: new URL(page.url()).origin },
        ...(data ? { data } : {}),
      });
      expect(result.ok(), `${method} ${path} (${result.status()})`).toBe(true);
      return result.json();
    };
    const name = '표면 현장 검사';
    const { id } = await request('/projects', 'POST', {
      name,
      task: 'classification',
      variant: 'goodbad',
      normalLabel: '정상',
    });
    const base = '/projects/' + id;
    await page.goto('/p/' + id + '/data');
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 12));
    await expect(page.getByText(/사진 24장을 가져왔습니다/)).toBeVisible({ timeout: 60000 });
    const job = await request(base + '/training', 'POST', { speed: 'fast' });
    await expect
      .poll(async () => (await request(base + '/jobs/' + job.id)).state, {
        timeout: 280000,
        intervals: [2000],
      })
      .toBe('done');
    await request(base + '/models/' + job.id + '/active', 'PUT', { reason: '라인 재검 확인' });
    await request(base + '/review/field-settings', 'PUT', {
      fieldAuditPercent: 100,
      goodOnlyStartingMode: 'hold_until_verified',
    });
    // 작은 학습 자료의 확신도에 따라 재검 수가 달라지지 않도록 모든 사진을 확인한다.
    await request(base, 'PATCH', { reviewThreshold: 1 });
    const key = await request(base + '/inference-keys', 'POST', { name: '표면 검사' });
    const infer = async (seed: number, bad: boolean, fileName = `표면-${seed}.png`) => {
      const response = await page.request.post(
        '/api/v2' + base + '/models/operating/infer?timeoutSeconds=24&partId=' + seed,
        {
          headers: { Authorization: 'Bearer ' + key.key },
          multipart: {
            file: { name: fileName, mimeType: 'image/png', buffer: partImage(seed, bad) },
          },
        },
      );
      expect(response.status()).toBe(200);
      const result = await response.json();
      expect(result.verdict).toBe('재검');
      return result.decisionId as string;
    };
    const first = await infer(2981, true);
    const second = await infer(2982, false);
    const { timeZone } = await request(base + '/operation-day');
    const lines = async () =>
      (await request(base + '/review')).items.filter((i: { kind: string }) => i.kind === 'line');
    expect(await lines()).toHaveLength(2);
    const received = (await lines()).find((item: { id: string }) => item.id === 'line/' + first);
    const stamp = operationStamp(received.at, timeZone, true);
    expect(stamp).toBeTruthy();
    page.setDefaultTimeout(15_000);
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/');
    const list = page.getByRole('region', { name: '재검 확인' });
    const row = list.locator('.queue-row', { hasText: name }).filter({ hasText: '라인 재검' });
    await expect(row).toContainText('2장');
    const photoUrl = '**/line-decisions/' + first + '/photo*';
    await page.route(photoUrl, (route) => route.abort('connectionfailed'));
    await row.getByRole('button', { name: /라인 재검 맡고 확인 시작/ }).click();
    await expect(page).toHaveURL(new RegExp('/operate/inspect/line/' + first + '$'));
    const review = page.locator('.review');
    const fail = review.getByRole('button', { name: '불합격으로 확정', exact: true });
    const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
    await expect(review.getByRole('alert')).toContainText('사진');
    await expect.soft(review).toContainText('현장 시간대 ' + timeZone);
    await expect.soft(review).toContainText(stamp!);
    await expect(fail).toBeDisabled();
    await expect(pass).toBeDisabled();
    await page.keyboard.press('f');
    expect(await lines()).toHaveLength(2);
    await review.getByRole('button', { name: '대기 목록 보기' }).click();
    const pending = page.getByRole('dialog', { name: '라인 확인 대기 목록' });
    await expect(pending).toContainText('부품 번호 2981');
    await expect.soft(pending).toContainText('현장 시간대 ' + timeZone);
    await expect
      .soft(pending.getByRole('row').filter({ hasText: '부품 번호 2981' }))
      .toContainText(stamp!);
    await expect(pending).toContainText('부품 번호 2982');
    await pending.getByRole('button', { name: /표면-2982.png/ }).click();
    await expect(page).toHaveURL(new RegExp('/operate/inspect/line/' + second + '$'));
    await expect(fail).toBeEnabled();
    await expect(review).toContainText('부품 번호 2982');
    await expect(review).toContainText(second.slice(0, 6));
    expect(await lines()).toHaveLength(2);
    await review.getByRole('button', { name: '맡기 해제' }).click();
    await row.getByRole('button', { name: /라인 재검 계속 확인/ }).click();
    await expect(review.getByRole('alert')).toContainText('사진');
    await page.unroute(photoUrl);
    await review.getByRole('button', { name: '다시 시도' }).click();
    await expect(fail).toBeEnabled();
    await expect(review.getByRole('img', { name: '표면-2981.png' })).toBeVisible();
    await expect(review.locator('.zs-viewport')).toBeInViewport({ ratio: 1 });
    await expect(pass).toBeInViewport({ ratio: 1 });
    await expect(fail).toBeInViewport({ ratio: 1 });
    // 낮은 창에서도 사진 칸과 확정 단추가 함께 보이고, 확정한 뒤에도 단추가 제자리에 있다
    await page.setViewportSize({ width: 911, height: 412 });
    await expect(review.locator('.review-image')).toBeInViewport({ ratio: 1 });
    await expect(pass).toBeInViewport({ ratio: 1 });
    await expect(fail).toBeInViewport({ ratio: 1 });
    await expect(pass).toBeEnabled();
    const places = async () => [await pass.boundingBox(), await fail.boundingBox()];
    const before = await places();
    await page.keyboard.press('f');
    await expect(review).toContainText('불합격으로 확정했습니다.');
    expect(await places()).toEqual(before);
    await page.setViewportSize({ width: 1366, height: 768 });
    expect(await lines()).toHaveLength(1);
    await page.keyboard.press('z');
    await expect(fail).toBeEnabled();
    expect(await lines()).toHaveLength(2);
    await review.getByRole('button', { name: '맡기 해제' }).click();
    await expect(row).toContainText('맡은 사람 없음');
    await page.goto('/p/' + id + '/operate/records');
    await page
      .getByRole('button', { name: /^표면-2981\.png · .* · 수정 1회 · 이력 보기$/ })
      .click();
    const changes = page.getByRole('dialog', { name: '판정 이력' });
    await expect(changes).toContainText(first);
    await expect(changes).toContainText('현재 결과 · 재검');
    await expect(changes.getByRole('listitem').locator('b')).toHaveText([
      '불합격 확정',
      '확정 되돌림',
    ]);
    await page.keyboard.press('Escape');
    await page.goto('/p/' + id + '/operate');
    await page.getByRole('button', { name: /라인 재검 2장 확인 시작/ }).click();
    await expect(fail).toBeEnabled();
    // 사진의 윗부분이 머리글 뒤에 있으면 합격은 받지 않고 불합격은 받는다
    await page.setViewportSize({ width: 820, height: 700 });
    await review.locator('.review-image').evaluate((node) => {
      const bar = document.querySelector('.top')!.getBoundingClientRect().bottom;
      window.scrollBy(0, node.getBoundingClientRect().top - bar + 20);
    });
    await expect(review).toContainText('사진 전체가 화면에 보이지 않아 합격을 받지 않습니다.');
    await expect(pass).toBeDisabled();
    await page.waitForTimeout(600);
    await page.keyboard.press('p');
    await expect(review).not.toContainText('한 번 더');
    expect(await lines()).toHaveLength(2);
    await expect(fail).toBeEnabled();
    const at = (await fail.boundingBox())!;
    const spot = [at.x + at.width / 2, at.y + at.height / 2] as const;
    await page.mouse.click(...spot);
    await expect(review).toContainText('불합격으로 확정했습니다.');
    expect(await lines()).toHaveLength(1);
    // 방금 확정한 자리에 되돌리기 단추가 놓여도 포인터를 옮기기 전의 누름은 받지 않는다
    const undo = review.getByRole('button', { name: /^확정 되돌리기/ });
    const style = await page.addStyleTag({
      content: '.review button[aria-keyshortcuts="Z"] { position: fixed; z-index: 99 }',
    });
    await undo.evaluate((node, [x, y]) => {
      node.style.left = `${x - 40}px`;
      node.style.top = `${y - 16}px`;
    }, spot);
    await expect(undo).toBeEnabled();
    // 되돌리기와 같은 줄에 있는 단추: 안내가 나와도 그 줄이 움직이지 않는다 (위아래로 쌓은 배치)
    const nextPhoto = review.getByRole('button', { name: '다음 사진 확인' });
    const row820 = await nextPhoto.boundingBox();
    await page.mouse.click(...spot);
    await expect(review.locator('.decide-status')).toContainText(
      '방금 기록한 단추와 다른 단추가 같은 자리에 있어 누름을 받지 않았습니다.',
    );
    expect(await nextPhoto.boundingBox()).toEqual(row820);
    expect(await lines()).toHaveLength(1);
    await style.evaluate((node) => (node as Element).remove());
    await page.setViewportSize({ width: 1366, height: 768 });
    await review.getByRole('button', { name: '다음 사진 확인' }).click();
    await expect(review.getByRole('img', { name: '표면-2982.png' })).toBeVisible();
    await expect(pass).toBeEnabled();
    await page.keyboard.press('p');
    await expect(review).toContainText('한 번 더');
    expect(await lines()).toHaveLength(1);
    await request(base + '/line-decisions/' + second + '/confirmation', 'PUT', {
      revision: 0,
      verdict: 'NG',
    });
    await expect(pass).toBeEnabled();
    await page.keyboard.press('Enter');
    await expect(review.getByRole('alert')).toContainText('다시 확인');
    await expect(pass).toBeDisabled();
    await expect(fail).toBeDisabled();
    expect(await lines()).toHaveLength(0);
    await review.getByRole('button', { name: '오늘로 돌아가기' }).click();
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    await expect(row).toHaveCount(0);

    const repeatedName = '촬영'.repeat(32) + '.png';
    for (let i = 0; i < 9; i++) await infer(3000 + i, i % 2 === 0, repeatedName);
    await page.reload();
    await row.getByRole('button', { name: /라인 재검 맡고 확인 시작/ }).click();
    await review.getByRole('button', { name: '대기 목록 보기' }).click();
    await expect(pending.getByRole('row')).toHaveCount(9);
    await expect(pending.getByText('부품 번호 3007')).toBeInViewport({ ratio: 1 });
    await expect(pending.getByRole('button', { name: '다음 쪽' })).toBeInViewport({ ratio: 1 });
    await pending.getByRole('button', { name: '다음 쪽' }).click();
    await expect(pending.getByText('부품 번호 3008')).toBeVisible();
    await pending.getByRole('button', { name: /촬영/ }).click();
    await expect(review).toContainText('부품 번호 3008');
    await expect(pass).toBeEnabled();
    await pass.dblclick();
    await expect(review).toContainText('한 번 더');
    expect(await lines()).toHaveLength(9);
    await review.getByRole('button', { name: '대기 목록 보기' }).click();
    await expect(pending).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(pending).toBeHidden();
    await expect(review).not.toContainText('한 번 더');
    await expect(fail).toBeEnabled();
    expect(await lines()).toHaveLength(9);
    const username = 'manager-' + randomBytes(4).toString('hex');
    const initial = 'temporary ' + randomBytes(14).toString('hex');
    const replacement = 'updated ' + randomBytes(14).toString('hex');
    const created = await page.request.post('/api/session/users', {
      headers: { 'X-CSRF-Token': csrf, Origin: new URL(page.url()).origin },
      data: { username, password: initial },
    });
    expect(created.ok()).toBe(true);
    await request(base + '/access/assignment', 'PUT', {
      userId: (await created.json()).id,
      role: 'manager',
    });
    const ctx = await browser.newContext({
      baseURL: process.env.MV_TEAM_URL,
      ignoreHTTPSErrors: true,
    });
    try {
      const manager = await ctx.newPage();
      manager.setDefaultTimeout(15_000);
      await manager.goto('/');
      await manager.getByLabel('로그인 아이디').fill(username);
      await manager.getByLabel('비밀번호', { exact: true }).fill(initial);
      await manager.getByRole('button', { name: '로그인', exact: true }).click();
      await manager.getByLabel('새 비밀번호', { exact: true }).fill(replacement);
      await manager.getByLabel('새 비밀번호 확인').fill(replacement);
      await manager.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(manager.getByRole('heading', { name: '오늘' })).toBeVisible();
      await manager.goto('/p/' + id + '/settings');
      const claims = manager.locator('details.adv').filter({ hasText: '맡은 확인' });
      const interrupted = '**/review?*includeClaimed=true*';
      await manager.route(interrupted, (r) => r.abort('failed'));
      await claims.locator('summary').click();
      await expect(claims.getByRole('alert')).toContainText('맡은 확인을 불러오지 못했습니다');
      await manager.unroute(interrupted);
      await claims.getByRole('button', { name: '다시 시도' }).click();
      const firstEntry = claims.getByRole('row').filter({ hasText: '부품 번호 3000' });
      const lastEntry = claims.getByRole('row').filter({ hasText: '부품 번호 3008' });
      await expect(firstEntry).toContainText(repeatedName);
      await expect(lastEntry).toContainText('결정 번호');
      await firstEntry.getByRole('button', { name: /넘겨받기.*3000/ }).click();
      await claims.getByLabel('메모', { exact: true }).fill('첫 번째 검토만');
      await lastEntry.getByRole('button', { name: /넘겨받기.*3008/ }).click();
      await expect(claims.getByLabel('메모', { exact: true })).toHaveValue('');
      await claims.getByRole('button', { name: '취소' }).click();
      const held = (await lines()).find((r: { partId: string }) => r.partId === '3000');
      await request(base + '/review/actions', 'POST', { item: held.id, action: 'release' });
      await request(base + '/review/actions', 'POST', { item: held.id, action: 'claim' });
      await firstEntry.getByRole('button', { name: /맡기 해제.*3000/ }).click();
      await expect(claims.getByRole('alert')).toContainText('다시 확인');
      expect((await lines()).find((r: { id: string }) => r.id === held.id).claimedBy).toBe('admin');
      await lastEntry.getByRole('button', { name: /넘겨받기.*3008/ }).click();
      await claims.getByLabel('메모', { exact: true }).fill('마지막 부품 확인');
      await claims.getByRole('button', { name: '넘겨받기', exact: true }).click();
      await expect(claims.getByRole('status')).toContainText('넘겨받았습니다');
      const open = claims.getByRole('button', { name: '확인 시작', exact: true });
      await expect(open).toBeVisible();
      expect(
        await open.evaluate((button) => {
          const text = document.createRange();
          text.selectNodeContents(button);
          return text.getClientRects().length;
        }),
      ).toBe(1);
      await open.click();
      await expect(manager.locator('.review-side')).toContainText('부품 번호 3008');
      await page.keyboard.press('f');
      await expect(review.getByRole('alert')).toContainText(/다른 사람|다시 확인/);
      expect(await lines()).toHaveLength(8);
      await expect(
        manager.getByRole('button', { name: '불합격으로 확정', exact: true }),
      ).toBeEnabled();

      // 맡기는 확정과 함께 끝난다: 되돌리기(Z)는 맡기 없이 보내고, 되돌린 기록은 다시 맡아 이어서 확인한다.
      await request(base + '/review/settings', 'PUT', { secondCheckPercent: 100 });
      const record = (await lines()).find((r: { partId: string }) => r.partId === '3001').id;
      const holder = async () =>
        (await request(base + '/review?kind=line&includeClaimed=true')).items.find(
          (r: { id: string }) => r.id === record,
        )?.claimedBy;
      const asManager = async (action: string) =>
        manager.request.post('/api/v2' + base + '/review/actions', {
          headers: {
            'X-CSRF-Token': await manager.evaluate(
              () =>
                document.cookie
                  .split('; ')
                  .find((part) => part.startsWith('__Host-mv-csrf='))!
                  .split('=')[1]!,
            ),
            Origin: new URL(manager.url()).origin,
          },
          data: { item: record, action },
        });
      await request(base + '/review/actions', 'POST', { item: record, action: 'claim' });
      let revision = 0;
      for (const size of [
        { width: 1366, height: 768 },
        { width: 1920, height: 1080 },
      ]) {
        await page.setViewportSize(size);
        await page.goto('/p/' + id + '/operate/inspect/' + record);
        await expect(fail).toBeEnabled();
        await page.keyboard.press('f');
        await expect(review).toContainText('불합격으로 확정했습니다.');
        const undo = page.waitForRequest(
          (r) => r.method() === 'PUT' && r.url().endsWith('/confirmation'),
        );
        await page.keyboard.press('z');
        revision += 1;
        expect((await undo).postDataJSON()).toEqual({ revision, verdict: null });
        revision += 1;
        await expect(fail).toBeEnabled();
        expect(await holder()).toBe('admin');
        await expect(review.getByRole('button', { name: '맡기 해제' })).toBeVisible();
      }
      // 합격을 저장하면 다른 사람이 바로 맡을 수 있고, 맡은 동안에는 되돌릴 수 없다.
      await expect(pass).toBeEnabled();
      await page.keyboard.press('p');
      await expect(review).toContainText('한 번 더');
      await expect(pass).toBeEnabled();
      await page.keyboard.press('Enter');
      await expect(review).toContainText('다른 사람이 확인할 때까지 재검으로 남습니다');
      expect((await asManager('claim')).status()).toBe(200);
      await page.keyboard.press('z');
      await expect(review.getByRole('alert')).toContainText('다른 사람이 검토 중입니다');
      expect((await asManager('release')).status()).toBe(200);
      await request(
        base + '/line-decisions/' + record.slice('line/'.length) + '/confirmation',
        'PUT',
        { revision: revision + 1, verdict: null },
      );
      expect(await holder()).toBeNull();
    } finally {
      await ctx.close();
    }
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
