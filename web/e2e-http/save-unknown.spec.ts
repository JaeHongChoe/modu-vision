import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { partImage } from './images';
import { blobPhoto, photosOf, waitForMarks, waitForSeen, type ApiPhoto } from './label-photos';
import {
  api,
  backend,
  token,
  call,
  confirmScratchStart,
  pickStrength,
  unrouteSettled,
  upload,
} from './site-helpers';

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
  await expect(button).toBeVisible({ timeout: LIMIT_MS + DRAWN_MS });
  await expect(button).toBeEnabled({
    timeout: Math.max(1, from + LIMIT_MS + DRAWN_MS - Date.now()),
  });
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

/* ---------- 다시 보낸 요청에도 끝이 있다 ---------- */

test('답을 잃은 학습 시작을 다시 눌러도 답이 없으면 정한 시간 안에 끝나고, 학습은 하나만 만든다', async ({
  page,
}, info) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '다시 누른 시작',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 16 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 8 ? '양품' : '흠'}/${i}.png`,
      buffer: partImage(i + 400, i >= 8),
    })),
  );
  await page.goto(`/p/${id}/train`);
  await pickStrength(page, '빠르게');
  await confirmScratchStart(page);
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const keys: (string | undefined)[] = [];
  const jobs = new Set<string>();
  // 처음 요청은 곧바로 끊기고, 그 뒤의 요청은 서버가 받았으나 답이 붙잡힌다.
  await page.route(/\/training$/, async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    keys.push(route.request().headers()['idempotency-key']);
    if (keys.length === 1) return route.abort('connectionreset');
    const response = await route.fetch();
    if (response.status() === 202) jobs.add((await response.json()).id);
    await held;
    await route.fulfill({ response }).catch(() => undefined);
  });
  const start = page.getByRole('button', { name: '학습 시작', exact: true });
  const unknown = page.getByRole('alert').filter({ hasText: '확인하지 못했습니다' });
  try {
    await start.click();
    await expect(unknown).toBeVisible({ timeout: LIMIT_MS + 1000 + DRAWN_MS });
    await expect(start).toBeEnabled();
    const before = keys.length;
    await start.click();
    await expect(unknown).toHaveCount(0);
    await expect.poll(() => keys.length).toBe(before + 1);
    await expect(unknown).toBeVisible({ timeout: LIMIT_MS + DRAWN_MS });
    await expect(start).toBeEnabled();
    await page.screenshot({ path: info.outputPath('다시 누른 시작.png') });
    // 사람이 누른 것도 다시 보낸 것이다. 화면이 스스로 또 보내지 않는다.
    expect(keys).toHaveLength(before + 1);
    expect(new Set(keys).size).toBe(1);
    expect(jobs.size).toBe(1);
  } finally {
    release();
    for (const job of jobs)
      await call(`/projects/${id}/jobs/${job}/cancel`, { method: 'POST', json: {} });
    await unrouteSettled(page);
  }
});

const part = { name: 'part.png', mimeType: 'image/png', buffer: blobPhoto(7).buffer };

/** 검출의 사진 화면에서 파일을 고른다. */
async function pickPart(page: Page) {
  const chooser = page.waitForEvent('filechooser');
  // 사진이 이미 목록에 나왔으면 단추의 이름이 다르다.
  await page
    .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
    .first()
    .click();
  await (await chooser).setFiles(part);
}

/** 분류의 양품 칸에 파일을 놓는다. */
async function dropPart(page: Page) {
  await page.locator('[id="bin-l:양품"]').evaluate(
    (el, { name, data }) => {
      const dataTransfer = new DataTransfer();
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      dataTransfer.items.add(new File([bytes], name, { type: 'image/png' }));
      el.dispatchEvent(new DragEvent('drop', { dataTransfer, bubbles: true, cancelable: true }));
    },
    { name: part.name, data: part.buffer.toString('base64') },
  );
}

/** 사진 하나를 골랐고, 서버가 저장했으나 그 답도 접수 내역도 오지 않는다. */
async function unheardUpload(page: Page, task: 'detection' | 'classification' = 'detection') {
  // 시험이 주는 파일은 고를 때마다 수정 시각이 달라 다른 파일이 된다. 같은 파일처럼 하나로 둔다.
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1_700_000_000_000 }),
  );
  const { id } = await api<{ id: string }>('/projects', {
    task,
    name: '묶음 기억',
    ...(task === 'classification' && { variant: 'goodbad', normalLabel: '양품' }),
  });
  // 분류의 칸은 사진이 있어야 나온다.
  if (task === 'classification')
    await upload(id, [
      { name: 'a.png', path: '양품/a.png', buffer: partImage(12, false) },
      { name: 'b.png', path: '불량/b.png', buffer: partImage(13, true) },
    ]);
  const before = (await photosOf(id)).length;
  await page.goto(`/p/${id}/data`);
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let holding = true;
  await page.route(/\/(jobs\/[^/?]+|imports)(\?|$)/, async (route) => {
    if (!holding) return route.fallback();
    const response = await route.fetch();
    await held;
    await route.fulfill({ response }).catch(() => undefined);
  });
  const choose = () => (task === 'classification' ? dropPart(page) : pickPart(page));
  await choose();
  await expect.poll(async () => (await photosOf(id)).length).toBe(before + 1);
  return {
    id,
    choose,
    /** 그 뒤의 요청은 답한다 */
    answering: () => {
      holding = false;
    },
    done: async () => {
      release();
      await unrouteSettled(page);
    },
  };
}
const warning = (page: Page) => page.getByText(/중복될 수 있습니다/);

for (const leave of ['안내를 닫은', '다른 화면에 다녀온'] as const)
  test(`저장되었는지 모르는 묶음은 ${leave} 뒤에도 기억하고, 이어서 보내면 한 장이다`, async ({
    page,
  }, info) => {
    const at = await unheardUpload(page);
    try {
      if (leave === '안내를 닫은') {
        await page.getByRole('button', { name: '업로드 취소' }).click();
        await page.locator('.upload').getByRole('button', { name: '닫기' }).click();
      } else {
        await page.evaluate(() => {
          (window as unknown as { same: boolean }).same = true;
        });
        await page.locator('a[href="/"]').first().click();
        await expect(page).toHaveURL(/\/$/);
        // 주소가 먼저 바뀐다. 사진 화면이 실제로 닫힌 뒤에 돌아온다.
        await expect(page.getByRole('region', { name: '사진 업로드' })).toHaveCount(0);
        await page.goBack();
        await expect(page).toHaveURL(new RegExp(`/p/${at.id}/data`));
        expect(await page.evaluate(() => 'same' in window)).toBe(true);
      }
      await at.choose();
      await expect(page.getByText('취소한 업로드의 사진을 다시 선택하셨습니다.')).toBeVisible();
      await expect(warning(page)).toBeVisible();
      expect(await photosOf(at.id)).toHaveLength(1);
      at.answering();
      const resume = page.getByRole('button', { name: /이어서 보내기/ });
      await expect(resume).toBeEnabled({ timeout: LIMIT_MS + DRAWN_MS });
      await expect(page.getByRole('button', { name: /앞선 전송을 그만두고/ })).toBeEnabled();
      for (const [width, height] of [
        [1920, 1080],
        [1366, 768],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.screenshot({ path: info.outputPath(`묶음-${width}.png`) });
      }
      await resume.click();
      await expect(warning(page)).toHaveCount(0);
      await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
      expect(await photosOf(at.id)).toHaveLength(1);
    } finally {
      await at.done();
    }
  });

test('이어서 보낸 묶음도 답이 없으면 정한 시간 안에 끝난다', async ({ page }, info) => {
  const at = await unheardUpload(page);
  try {
    await page.getByRole('button', { name: '업로드 취소' }).click();
    await at.choose();
    const resume = page.getByRole('button', { name: /이어서 보내기/ });
    await expect(resume).toBeEnabled({ timeout: LIMIT_MS + DRAWN_MS });
    await resume.click();
    await expect(page.getByRole('button', { name: '업로드 취소' })).toBeVisible();
    await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0, {
      timeout: LIMIT_MS + DRAWN_MS,
    });
    const panel = page.locator('.upload');
    await expect(panel).toContainText('확인하지 못했습니다');
    await expect(panel).not.toContainText(/추가된 사진은 없습니다|0장/);
    await page.screenshot({ path: info.outputPath('이어서 보낸 묶음.png') });
    expect(await photosOf(at.id)).toHaveLength(1);
  } finally {
    await at.done();
  }
});

/* ---------- 새로 고치면 묶음을 잊는다. 같은 사진이 두 장이 되고, 그 뒤는 중복 표시가 맡는다 ---------- */

type Marked = ApiPhoto & { label: string | null; duplicateOf?: string | null };
const listed = (id: string) =>
  api<{ duplicateCount: number; items: Marked[] }>(`/projects/${id}/photos`);

test('새로 고친 뒤 같은 사진을 다시 넣으면 묻지 않고 두 장이 되며, 중복으로 표시되어 한 장을 지울 수 있다', async ({
  page,
}, info) => {
  const at = await unheardUpload(page, 'classification');
  try {
    const parts = async () => (await listed(at.id)).items.filter((p) => /^part/.test(p.name));
    const [first] = await parts();
    expect(first!.label).toBe('양품');
    at.answering();
    await page.reload();
    await expect(page.locator('[id="bin-l:양품"] button.thumb')).toHaveCount(2);
    await at.choose();
    await expect.poll(async () => (await parts()).length).toBe(2);
    await expect(warning(page)).toHaveCount(0);
    const stored = await listed(at.id);
    expect(stored.duplicateCount).toBe(1);
    expect(stored.items.filter((p) => p.duplicateOf).map((p) => p.duplicateOf)).toEqual([
      first!.id,
    ]);

    // 아무것도 누르지 않아도 표시가 나온다.
    await expect(page.getByRole('button', { name: /중복 의심/ })).toHaveCount(1);
    await expect(page.getByText('중복 사진 1쌍')).toBeVisible();
    const dock = page.locator('.footdock');
    await expect(dock).toContainText('중복 1쌍');
    for (const [width, height] of [
      [1920, 1080],
      [1366, 768],
    ] as const) {
      await page.setViewportSize({ width, height });
      await inSight(dock.getByRole('button', { name: '중복 확인' }));
      await page.screenshot({ path: info.outputPath(`중복 표시-${width}.png`) });
    }
    await dock.getByRole('button', { name: '중복 확인' }).click();
    await page.getByRole('button', { name: '사본 1장 삭제' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
    await expect(page.getByText('중복 사진 1장을 삭제했습니다.')).toBeVisible();
    await expect(page.locator('[id="bin-l:양품"] button.thumb')).toHaveCount(2);
    await expect(page.getByRole('button', { name: /중복 의심/ })).toHaveCount(0);

    // 먼저 넣은 사진이 이름표와 함께 남는다.
    expect((await parts()).map((p) => [p.id, p.label])).toEqual([[first!.id, '양품']]);
    expect((await listed(at.id)).duplicateCount).toBe(0);
  } finally {
    await at.done();
  }
});

/** 두 장이 있는 사진 화면과 학습 화면 가운데 중복을 말하는 곳 */
async function screensSayingDuplicate(page: Page, id: string) {
  const said: string[] = [];
  for (const [where, ready] of [
    ['data', page.locator('.strip button.thumb').nth(1)],
    ['train', page.getByRole('button', { name: '학습 시작', exact: true })],
  ] as const) {
    await page.goto(`/p/${id}/${where}`);
    await expect(ready).toBeVisible();
    await page.waitForTimeout(SETTLED_MS);
    const text = await page.locator('body').ariaSnapshot();
    if (text.includes('중복')) said.push(where);
  }
  return said;
}

for (const task of ['detection', 'segmentation'] as const)
  test(`R816: ${task === 'detection' ? '검출' : '분할'}에서도 두 번 들어간 사진을 화면이 중복이라고 말한다`, async ({
    page,
  }) => {
    let id: string;
    if (task === 'detection') {
      const at = await unheardUpload(page);
      id = at.id;
      try {
        at.answering();
        await page.reload();
        await at.choose();
        await expect.poll(async () => (await photosOf(id)).length).toBe(2);
      } finally {
        await at.done();
      }
    } else {
      // 분할의 단추는 폴더를 고르게 하므로 API로 같은 파일을 두 번 넣는다.
      id = (await api<{ id: string }>('/projects', { task, name: '두 번 넣은 사진' })).id;
      for (let i = 0; i < 2; i++) await upload(id, [{ name: part.name, buffer: part.buffer }]);
    }
    const { duplicateCount, items } = await listed(id);
    expect(items).toHaveLength(2);
    expect(duplicateCount).toBe(1);
    const copy = items.find((p) => p.duplicateOf)!;
    expect(copy.duplicateOf).toBe(items.find((p) => p !== copy)!.id);

    const said = await screensSayingDuplicate(page, id);
    expect(said).toEqual(['data', 'train']);
  });

for (const task of ['detection', 'segmentation'] as const)
  test(`중복 확인 · ${task}에서 한 장만 제외하고 되돌려도 남긴 사진의 저장 내용은 그대로다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', { task, name: '같은 사진 대조' });
    const base = `/projects/${id}`;
    await api(base + '/labels', { name: '흠' });
    for (let i = 0; i < 2; i++) await upload(id, [{ name: part.name, buffer: part.buffer }]);
    const [first, copy] = (await listed(id)).items;
    expect(copy!.duplicateOf).toBe(first!.id);
    expect(copy!.name).toBe('part-2.png');
    const keep = task === 'detection' ? copy! : first!;
    const drop = task === 'detection' ? first! : copy!;
    const path = `${base}/photos/${keep.id}`;
    const change = { reviewed: true, revision: keep.revision };
    if (task === 'detection')
      await api(
        path + '/annotation',
        { ...change, boxes: [{ id: 'mark', cls: '흠', x: 60, y: 55, w: 40, h: 30 }] },
        'PUT',
      );
    else
      await api(
        path + '/mask',
        {
          ...change,
          base: 'empty',
          strokes: [{ kind: 'brush', cls: '흠', points: [[100, 80]], diameter: 20 }],
        },
        'PUT',
      );
    const saved = (await listed(id)).items.find((p) => p.id === keep.id)!;
    const mask = async () => {
      if (task === 'detection') return;
      const r = await page.request.get(backend() + '/api/v2' + path + '/mask', {
        headers: { 'X-Vision-Token': token() },
      });
      expect(r.ok()).toBe(true);
      return r.body();
    };
    await page.goto(`/p/${id}/train`);
    await expect(page.getByText('중복 사진 1쌍', { exact: true })).toBeVisible();
    await page.goto(`/p/${id}/data`);
    const mark = page.locator('.strip button').filter({ hasText: '중복' });
    const check = page.getByRole('button', { name: /중복 확인.*1쌍/ });
    await expect(check).toBeVisible();
    // 제목 줄에 단추가 하나 더 생겨도 편집 칸이 접히도록 편집기 폭을 줄이지 않는다.
    await expect
      .poll(() =>
        page.locator('.data-screen').evaluate((screen) => {
          const editor = screen.querySelector('.det');
          return editor && screen.clientWidth - editor.clientWidth;
        }),
      )
      .toBe(0);
    await expect(mark).toHaveCount(1);
    await expect(mark).toHaveAccessibleName(
      task === 'detection' ? 'part-2.png, 박스 1개, 확인됨, 중복 의심' : 'part-2.png, 중복 의심',
    );
    if (task === 'detection') await expect(mark.locator('.flag svg')).toHaveCount(1);
    const before = await mask();
    await mark.click();
    await page.getByRole('button', { name: '이 쌍 확인' }).click();
    const dialog = page.getByRole('dialog', { name: '중복 확인' });
    await expect(dialog.getByText(new RegExp(keep.name + ' · 확인됨'))).toContainText(
      task === 'detection' ? '박스 1개' : '마스크에 칠한 영역 있음',
    );
    await expect(dialog).toContainText('옮겨지지 않습니다');
    await dialog.getByRole('button', { name: `‘${drop.name}’ 제외` }).click();
    await expect(page.getByText(/2장 중 1장이 남았습니다/)).toBeVisible();
    await expect(mark).toHaveCount(0);
    await expect(check).toHaveCount(0);
    const left = await listed(id);
    expect(left.duplicateCount).toBe(0);
    expect(left.items.map((p) => p.id)).toEqual([keep.id]);
    expect(left.items[0]).toMatchObject({
      revision: saved.revision,
      reviewed: true,
      ...(task === 'detection' ? { boxes: saved.boxes } : { maskClasses: saved.maskClasses }),
    });
    expect(await mask()).toEqual(before);
    const out = await api<{ items: ApiPhoto[] }>(base + '/photos/excluded');
    expect(out.items).toMatchObject([{ name: drop.name, id: drop.id }]);
    await page.locator('.toast').getByRole('button', { name: '되돌리기' }).click();
    await expect(mark).toHaveCount(1);
    await expect(check).toBeVisible();
    expect((await listed(id)).duplicateCount).toBe(1);
  });

test('중복 확인을 연 사이 다른 사람이 반대쪽을 제외하면 남은 사진 0장과 되돌리기를 알린다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '동시에 제외' });
  for (let i = 0; i < 2; i++) await upload(id, [{ name: part.name, buffer: part.buffer }]);
  const [first, copy] = (await listed(id)).items;
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: /중복 확인.*1쌍/ }).click();
  const exclude = page.getByRole('button', { name: `‘${copy!.name}’ 제외` });
  await expect(exclude).toBeEnabled();
  await api(`/projects/${id}/photos/exclude`, {
    ids: [first!.id],
    revisions: { [first!.id]: first!.revision },
  });
  await exclude.click();
  await expect(page.getByText(/남은 사진이 0장입니다.*되돌리기/)).toBeVisible();
  expect((await listed(id)).items).toHaveLength(0);
  await page.locator('.toast').getByRole('button', { name: '되돌리기' }).click();
  await expect.poll(async () => (await listed(id)).items.map((p) => p.id)).toEqual([copy!.id]);
});
