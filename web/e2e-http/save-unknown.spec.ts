import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { blobPhoto, photosOf, waitForMarks } from './label-photos';
import { api, unrouteSettled, upload } from './site-helpers';

/** 화면이 읽기를 기다리는 시간(api/hooks.ts의 REREAD_LIMIT_MS)과 그리는 시간 */
const LIMIT_MS = 8_000;
const DRAWN_MS = 2_000;
/** 읽기를 붙잡아 두는 가장 긴 시간 */
const HELD_MS = 60_000;

/** 불량 없음을 저장한 답을 잃었고, 그 뒤의 읽기가 모두 붙잡혀 있다. arrives: 그 저장이 서버에 닿았다. */
async function lose(page: Page, arrives: boolean) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '읽기 지연' });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  await upload(
    id,
    [0, 1].map((i) => ({ name: `part-${i}.png`, buffer: blobPhoto(i + 3).buffer })),
  );
  await page.goto(`/p/${id}/data`);
  await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeEnabled();
  await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
  await waitForMarks(page);

  const current = page.locator('.strip [aria-current="true"]');
  const first = (await current.getAttribute('aria-label'))!;
  const before = await photosOf(id);
  const line = page.locator('.save-line');
  const revisions: number[] = [];
  page.on('request', (r) => {
    if (r.method() === 'PUT' && r.url().endsWith('/annotation'))
      revisions.push(r.postDataJSON().revision);
  });
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let timer: ReturnType<typeof setTimeout> | undefined;
  let lost = false;
  const reads = { waiting: 0, answered: 0 };
  // 끊긴 저장 뒤의 읽기는 요청한 때의 답을 받아 두고 늦게 돌려준다.
  await page.route(/\/photos(\/counts)?(\?|$)/, async (route) => {
    if (!lost || route.request().method() !== 'GET') return route.fallback();
    reads.waiting++;
    const response = await route.fetch();
    await held;
    await route.fulfill({ response }).catch(() => undefined);
    reads.answered++;
  });
  await page.route(
    '**/annotation',
    async (route) => {
      if (arrives) expect((await route.fetch()).ok()).toBe(true);
      lost = true;
      timer = setTimeout(release, HELD_MS);
      await route.abort('connectionreset');
    },
    { times: 1 },
  );
  await page.keyboard.press('Shift+N');
  await expect.poll(() => reads.waiting).toBeGreaterThan(0);
  await expect(line).toContainText('저장 중');
  const done = async () => {
    clearTimeout(timer);
    release();
    await unrouteSettled(page);
  };
  return { id, first, before, current, line, revisions, reads, release, done };
}

/** 단추가 정한 시간 안에 나온다. 그때의 화면을 두 크기로 남긴다. */
async function offered(page: Page, name: string, info: TestInfo) {
  const from = Date.now();
  const button = page.locator('.save-line').getByRole('button', { name });
  await expect(button).toBeVisible({ timeout: LIMIT_MS + DRAWN_MS });
  console.info(name, Date.now() - from, 'ms');
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: info.outputPath(`${name}-${width}.png`) });
  }
  return button;
}

/** 늦은 답이 무엇을 바꾼다면 그려질 시간 */
const SETTLED_MS = 1000;

test('저장의 답을 잃고 다시 읽기도 답이 없으면 정한 시간 안에 다시 저장할 수 있다', async ({
  page,
}, info) => {
  const at = await lose(page, false);
  const { id, first, before, current, line, revisions, reads } = at;
  try {
    const retry = await offered(page, '다시 저장', info);
    await expect(line).toContainText('변경 사항이 저장되었는지 확인하지 못했습니다.');
    await expect(current).toHaveAttribute('aria-label', first);
    expect(await photosOf(id)).toEqual(before);
    expect(revisions).toHaveLength(1);
    expect(reads.answered).toBe(0);

    await retry.click();
    await expect(line).toContainText('저장됨');
    const saved = await photosOf(id);
    const was = before.find((p) => p.name === first)!;
    expect(saved.filter((p) => p.reviewed).map((p) => p.name)).toEqual([first]);
    expect(saved.find((p) => p.name === first)!.revision).toBe(was.revision + 1);
    expect(revisions).toEqual([was.revision, was.revision]);
    expect(reads.answered).toBe(0);
    const text = await line.innerText();

    at.release();
    await expect.poll(() => reads.answered).toBe(reads.waiting);
    await page.waitForTimeout(SETTLED_MS);
    expect(await line.innerText()).toBe(text);
    await expect(current).toHaveAttribute('aria-label', first);
    expect(await photosOf(id)).toEqual(saved);
    expect(revisions).toHaveLength(2);
  } finally {
    await at.done();
  }
});

test('첫 저장이 닿았고 다시 저장이 거절된 뒤의 읽기도 답이 없으면 정한 시간 안에 다시 불러올 수 있다', async ({
  page,
}, info) => {
  const at = await lose(page, true);
  const { id, first, before, current, line, revisions, reads } = at;
  try {
    await (await offered(page, '다시 저장', info)).click();
    await expect(line).toContainText('저장 중');
    await offered(page, '다시 불러오기', info);
    await expect(line).not.toContainText('저장됨');
    await expect(current).toHaveAttribute('aria-label', first);
    expect(reads.answered).toBe(0);

    at.release();
    await expect(line).toContainText('저장됨');
    await expect(line.getByRole('button')).toHaveCount(0);
    await page.waitForTimeout(SETTLED_MS);
    await expect(line).toContainText('저장됨');
    await expect(current).toHaveAttribute('aria-label', first);
    const was = before.find((p) => p.name === first)!;
    const after = await photosOf(id);
    expect(after.filter((p) => p.reviewed).map((p) => p.name)).toEqual([first]);
    expect(after.find((p) => p.name === first)!.revision).toBe(was.revision + 1);
    expect(revisions).toEqual([was.revision, was.revision]);
  } finally {
    await at.done();
  }
});
