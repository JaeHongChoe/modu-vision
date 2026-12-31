import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { partImage } from './images';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';
import { api, unrouteSettled, upload } from './site-helpers';

/** 화면이 읽기를 기다리는 시간(domain/within.ts의 REREAD_LIMIT_MS)과 그리는 시간 */
const LIMIT_MS = 8_000;
const DRAWN_MS = 2_000;
/** 읽기를 붙잡아 두는 가장 긴 시간 */
const HELD_MS = 60_000;

/** 쓰기 한 번의 답을 잃게 하고, 그 뒤의 사진 읽기를 모두 붙잡는다. arrives: 그 쓰기가 서버에 닿았다. */
async function hold(page: Page, write: string | RegExp, arrives: boolean) {
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let timer: ReturnType<typeof setTimeout> | undefined;
  let lost = false;
  const reads = { waiting: 0, answered: 0 };
  // 끊긴 쓰기 뒤의 읽기는 요청한 때의 답을 받아 두고 늦게 돌려준다.
  await page.route(/\/photos(\/counts)?(\?|$)/, async (route) => {
    if (!lost || route.request().method() !== 'GET') return route.fallback();
    reads.waiting++;
    const response = await route.fetch();
    await held;
    await route.fulfill({ response }).catch(() => undefined);
    reads.answered++;
  });
  await page.route(write, async (route) => {
    // 마스크는 저장과 읽기의 주소가 같다.
    if (lost || route.request().method() === 'GET') return route.fallback();
    lost = true;
    timer = setTimeout(release, HELD_MS);
    if (arrives) expect((await route.fetch()).ok()).toBe(true);
    await route.abort('connectionreset');
  });
  const done = async () => {
    clearTimeout(timer);
    release();
    await unrouteSettled(page);
  };
  return { reads, release, done };
}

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
  await waitForSeen(page);

  const current = page.locator('.strip [aria-current="true"]');
  const first = (await current.getAttribute('title'))!;
  const before = await photosOf(id);
  const line = page.locator('.save-line');
  const revisions: number[] = [];
  page.on('request', (r) => {
    if (r.method() === 'PUT' && r.url().endsWith('/annotation'))
      revisions.push(r.postDataJSON().revision);
  });
  const { reads, release, done } = await hold(page, '**/annotation', arrives);
  await page.keyboard.press('Shift+N');
  await expect.poll(() => reads.waiting).toBeGreaterThan(0);
  await expect(line).toContainText('저장 중');
  return { id, first, before, current, line, revisions, reads, release, done };
}

/** 넘겨 보지 않아도 단추 전체가 보이고, 다른 것에 가리지 않는다. */
async function inSight(button: Locator) {
  await expect(button).toBeInViewport({ ratio: 1 });
  const onTop = await button.evaluate((el) => {
    const { x, y, width, height } = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(x + width / 2, y + height / 2));
  });
  expect(onTop).toBe(true);
}

/** 단추가 정한 시간 안에 나온다. 그때의 화면을 두 크기로 남기고, 작은 화면에서도 바로 보이는지 본다. */
async function offered(
  page: Page,
  name: string,
  info: TestInfo,
  within: Locator = page.locator('.save-line'),
) {
  const from = Date.now();
  const button = within.getByRole('button', { name });
  await expect(button).toBeEnabled({ timeout: LIMIT_MS + DRAWN_MS });
  console.info(name, Date.now() - from, 'ms');
  for (const [width, height] of [
    [1920, 1080],
    [1366, 768],
  ] as const) {
    await page.setViewportSize({ width, height });
    await inSight(button);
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
    await expect(current).toHaveAttribute('title', first);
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
    await expect.poll(() => reads.waiting - reads.answered).toBe(0);
    await page.waitForTimeout(SETTLED_MS);
    expect(await line.innerText()).toBe(text);
    await expect(current).toHaveAttribute('title', first);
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
    const reload = await offered(page, '다시 불러오기', info);
    await expect(line).not.toContainText('저장됨');
    // 다시 불러오기도 답이 없으면 같은 시간 안에 다시 누를 수 있고, 문장은 남는다.
    const said = await line.innerText();
    await reload.click();
    await expect(reload).toBeDisabled();
    await expect(reload).toBeEnabled({ timeout: LIMIT_MS + DRAWN_MS });
    expect(await line.innerText()).toBe(said);
    await expect(current).toHaveAttribute('title', first);
    expect(reads.answered).toBe(0);

    at.release();
    await expect(line).toContainText('저장됨');
    await expect(line.getByRole('button')).toHaveCount(0);
    await page.waitForTimeout(SETTLED_MS);
    await expect(line).toContainText('저장됨');
    await expect(current).toHaveAttribute('title', first);
    const was = before.find((p) => p.name === first)!;
    const after = await photosOf(id);
    expect(after.filter((p) => p.reviewed).map((p) => p.name)).toEqual([first]);
    expect(after.find((p) => p.name === first)!.revision).toBe(was.revision + 1);
    expect(revisions).toEqual([was.revision, was.revision]);
  } finally {
    await at.done();
  }
});

/** 마스크 한 획을 그려 저장했고, 그 답을 잃은 뒤의 읽기가 붙잡혀 있다. */
async function loseMask(page: Page, arrives: boolean) {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '마스크 읽기 지연',
  });
  await api(`/projects/${id}/labels`, { name: '흠' });
  await upload(id, [{ name: 'part.png', buffer: blobPhoto(31).buffer }]);
  await page.goto(`/p/${id}/data`);
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(area).toHaveAttribute('aria-busy', 'false');
  const box = (await area.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.35, box.y + box.height * 0.35);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.47, box.y + box.height * 0.53, { steps: 7 });
  await page.mouse.up();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  const revision = (await photosOf(id))[0]!.revision;
  const at = await hold(page, '**/mask', arrives);
  const line = page.locator('.save-line');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect.poll(() => at.reads.waiting).toBeGreaterThan(0);
  await expect(line).toContainText('저장 중');
  return { ...at, id, line, revision };
}

for (const arrives of [false, true])
  test(`마스크 저장의 답을 잃고 다시 읽기도 답이 없으면 정한 시간 안에 다시 저장할 수 있다 (${
    arrives ? '늦은 답에 내 획이 있으면 저장됨으로 끝난다' : '다시 저장하면 한 번 저장된다'
  })`, async ({ page }, info) => {
    const at = await loseMask(page, arrives);
    const { id, line, reads } = at;
    try {
      const retry = await offered(page, '다시 저장', info);
      await expect(line).toContainText('마스크 저장 여부를 확인하지 못했습니다.');
      await expect(page.getByText('저장 전 1획')).toBeVisible();
      expect(reads.answered).toBe(0);
      if (arrives) at.release();
      else await retry.click();
      await expect(line).toContainText('저장됨');
      await expect(line.getByRole('button')).toHaveCount(0);
      await expect(page.getByText('저장 전 1획')).toHaveCount(0);
      at.release();
      await expect.poll(() => reads.waiting - reads.answered).toBe(0);
      await page.waitForTimeout(SETTLED_MS);
      await expect(line).toContainText('저장됨');
      const [saved] = await photosOf(id);
      expect(saved).toMatchObject({ maskClasses: ['흠'], revision: at.revision + 1 });
    } finally {
      await at.done();
    }
  });

test('사진 이동의 답도 목록도 오지 않으면 정한 시간 안에 끝나고, 목록을 다시 읽어 확인할 수 있다', async ({
  page,
}, info) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이동 읽기 지연',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(id, [
    { name: 'a.png', path: '양품/a.png', buffer: partImage(12, false) },
    { name: 'b.png', path: '흠/b.png', buffer: partImage(13, true) },
  ]);
  await page.goto(`/p/${id}/data`);
  await page.locator('[id="bin-l:양품"] button.thumb').click();
  const at = await hold(page, /\/photos\/move$/, true);
  try {
    await page.getByRole('button', { name: '→ 흠' }).click();
    await expect(page.getByText(/^이동 중…/)).toBeVisible();
    const notice = page.getByRole('alert').filter({ hasText: '확인하지 못했습니다' });
    const read = await offered(page, '사진 목록 다시 읽기', info, notice);
    await expect(notice).toContainText('사진의 이름표가 바뀌었는지 확인하지 못했습니다.');
    await expect(page.getByText(/^이동 중…/)).toHaveCount(0);
    await expect(page.getByText(/이동하지 못했습니다|이름표 변경 완료/)).toHaveCount(0);
    expect(at.reads.answered).toBe(0);

    // 이 읽기도 답이 없으면 같은 시간 안에 다시 누를 수 있다.
    await read.click();
    await expect(notice.getByRole('button')).toBeDisabled();
    await expect(notice.getByRole('button')).toBeEnabled({ timeout: LIMIT_MS + DRAWN_MS });

    at.release();
    await notice.getByRole('button').click();
    await expect(notice).toHaveCount(0);
    await expect(page.locator('[id="bin-l:흠"] button.thumb')).toHaveCount(2);
    await expect(page.locator('[id="bin-l:양품"] button.thumb')).toHaveCount(0);
  } finally {
    await at.done();
  }
});
