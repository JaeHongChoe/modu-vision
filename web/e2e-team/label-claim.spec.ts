import { expect, test, type Page } from '@playwright/test';
import { blobPhoto } from '../e2e-http/label-photos';

/**
 * 오늘에서 맡은 사진: 첫 박스를 그려도 맡은 일이 끝나지 않고 `사진 확인 완료`(C)에서 끝난다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch('/api/v2' + path, {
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

async function upload(page: Page, id: string, files: { name: string; data: string }[]) {
  const reserved = await send(page, `/projects/${id}/imports/reserve`, 'POST', {});
  const status = await page.evaluate(
    async ({ id, job, files }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      for (const f of files) {
        const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes]), f.name);
      }
      for (const f of files) form.append('relativePaths', f.name);
      const response = await fetch(`/api/v2/projects/${id}/imports?jobId=${job}`, {
        method: 'POST',
        headers: csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {},
        body: form,
      });
      return response.status;
    },
    { id, job: reserved.value.id as string, files },
  );
  expect(status).toBeLessThan(300);
  await expect
    .poll(async () => (await send(page, `/projects/${id}/photos`)).value.items.length, {
      timeout: 60_000,
    })
    .toBe(files.length);
}

test('오늘에서 맡은 사진은 첫 박스가 아니라 사진 확인 완료에서 끝난다', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const created = await send(page, '/projects', 'POST', { name: '맡은 박스', task: 'detection' });
  expect(created.status).toBe(201);
  const id = created.value.id as string;
  expect(
    (await send(page, `/projects/${id}/labels`, 'POST', { name: '긁힘' })).status,
  ).toBeLessThan(300);
  await upload(
    page,
    id,
    [0, 1, 2].map((i) => ({
      name: `part-${i}.png`,
      data: blobPhoto(i + 3).buffer.toString('base64'),
    })),
  );
  await page.goto('/');
  await page
    .getByRole('button', { name: /‘맡은 박스’ .*맡고 확인 시작/ })
    .first()
    .click();
  const bar = page.locator('.claim-bar');
  await expect(bar).toContainText('내가 맡은 확인');
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  await expect(stage).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  const file = (await stage.getAttribute('aria-label'))!.split('. ')[0]!;
  await expect(bar).toContainText(file);
  const mine = async () => {
    const { value } = await send(page, `/projects/${id}/photos`);
    const row = value.items.find((p: { name: string }) => p.name === file);
    return { reviewed: row.reviewed, boxes: row.boxes.length };
  };
  const draw = async (from: number, to: number) => {
    const r = (await stage.boundingBox())!;
    await page.mouse.move(r.x + r.width * from, r.y + r.height * from);
    await page.mouse.down();
    await page.mouse.move(r.x + r.width * to, r.y + r.height * to, { steps: 5 });
    await page.mouse.up();
  };
  for (const [n, from] of [0.1, 0.45, 0.7].entries()) {
    await draw(from, from + 0.15);
    await expect.poll(mine).toEqual({ reviewed: false, boxes: n + 1 });
    await expect(page.locator('.save-line')).toContainText('저장됨');
    // 맡은 일의 상태를 서버에서 다시 읽어도 끝나지 않았다.
    const queue = await send(page, `/projects/${id}/review?kind=photo`);
    expect(
      queue.value.items.filter((row: { claimedBy: string | null }) => row.claimedBy),
    ).toHaveLength(1);
    await expect(bar).toContainText('내가 맡은 확인');
  }
  await page.keyboard.press('c');
  await expect(page.locator('.toast')).toContainText('박스 3개로 확인했습니다.');
  expect(await mine()).toEqual({ reviewed: true, boxes: 3 });
  // 다음 사진이 열렸다. 끝난 사진의 막대는 따라오지 않는다.
  await expect(bar).toHaveCount(0);
});

test('맡은 확인이 끝난 막대는 까닭 하나와 다음 대기 사진을 보이고, 다른 사진에서는 사라진다', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const id = (await send(page, '/projects', 'POST', { name: '이어서 확인', task: 'detection' }))
    .value.id as string;
  await send(page, `/projects/${id}/labels`, 'POST', { name: '긁힘' });
  await upload(
    page,
    id,
    [0, 1, 2].map((i) => ({
      name: `step-${i}.png`,
      data: blobPhoto(i + 3).buffer.toString('base64'),
    })),
  );
  await page.goto('/');
  await page
    .getByRole('button', { name: /‘이어서 확인’ .*맡고 확인 시작/ })
    .first()
    .click();
  const bar = page.locator('.claim-bar');
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  const opened = async () => {
    await expect(stage).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
    return (await stage.getAttribute('aria-label'))!.split('. ')[0]!;
  };
  const claimed = async (): Promise<string[]> =>
    (await send(page, `/projects/${id}/review?kind=photo`)).value.items
      .filter((row: { claimedBy: string | null }) => row.claimedBy)
      .map((row: { id: string }) => row.id);
  await expect(bar).toContainText('내가 맡은 확인');
  const first = await opened();

  // 배정이 풀렸다: 목록에 그대로 남아 있다.
  const [item] = await claimed();
  expect(
    (
      await send(page, `/projects/${id}/review/actions`, 'POST', {
        item,
        action: 'release',
      })
    ).status,
  ).toBeLessThan(300);
  await page.reload();
  await expect(bar).toContainText('이 사진의 배정이 풀렸습니다.');
  await expect(bar).not.toContainText('확인이 끝났습니다');
  await expect(bar.getByRole('link', { name: '오늘로' })).toBeVisible();

  // 다른 사진을 열면 막대가 사라지고, 그 사진으로 돌아오면 다시 있다.
  await opened();
  const strip = page.locator('.strip button');
  const other = strip.and(page.locator('[aria-pressed="false"]')).first();
  await other.click();
  await expect(bar).toHaveCount(0);
  await strip.and(page.getByRole('button', { name: new RegExp(first) })).click();
  await expect(bar).toContainText('이 사진의 배정이 풀렸습니다.');

  // 다음 대기 사진: 맡고 바로 연다.
  await bar.getByRole('button', { name: '다음 대기 사진 열기' }).click();
  await expect(bar).toContainText('내가 맡은 확인');
  await expect(stage).not.toHaveAttribute('aria-label', new RegExp(`^${first}`));
  const second = await opened();
  await expect(bar).toContainText(second);
  await expect.poll(async () => (await claimed()).length).toBe(1);

  // 확인을 마쳤다: 까닭이 다르고, 남은 사진을 이어서 연다.
  const r = (await stage.boundingBox())!;
  await page.mouse.move(r.x + r.width * 0.3, r.y + r.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(r.x + r.width * 0.5, r.y + r.height * 0.5, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await page.keyboard.press('c');
  // C는 다음 사진을 연다. 확인한 사진으로 돌아오면 막대가 까닭을 적는다.
  await expect(stage).not.toHaveAttribute('aria-label', new RegExp(`^${second}`));
  await expect(bar).toHaveCount(0);
  await strip.and(page.getByRole('button', { name: new RegExp(second) })).click();
  await expect(bar).toContainText('이 사진의 확인이 끝났습니다.');
  await expect(bar).not.toContainText('배정이 풀렸습니다');
  await bar.getByRole('button', { name: '다음 대기 사진 열기' }).click();
  await expect(bar).toContainText('내가 맡은 확인');
  await expect(stage).not.toHaveAttribute('aria-label', new RegExp(`^${second}`));
});
