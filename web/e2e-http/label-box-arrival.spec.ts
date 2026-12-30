import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { H, SIDE, W, blobPhoto, padPhoto, photosOf, waitForMarks } from './label-photos';

/**
 * 그린 박스가 도착하는가 (실제 서버, R132). 우연을 기다리지 않고 순서를 정해 놓고 본다.
 * 지킬 것: 사람이 그린 박스는 말없이 사라지지 않는다. 저장하거나, 넣지 않았으면 그때 말하고 볼 때까지 그 말을 둔다.
 */
const stageOf = (page: Page) => page.locator('.det-main .stage');
const boxesOf = (page: Page) => stageOf(page).locator('button.box:not(.proposal)');
const saveLine = (page: Page) => page.locator('.save-line');

function gate() {
  let open!: () => void;
  const opened = new Promise<void>((resolve) => (open = resolve));
  return { opened, open };
}

async function detection(page: Page, name: string, count = 2) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name });
  await api(`/projects/${id}/labels`, { name: '패드' });
  const files = Array.from({ length: count }, (_, i) => ({
    name: `pad-0${i}.png`,
    ...padPhoto(i),
  }));
  await upload(id, files);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  const ids = (await photosOf(id)).map((p) => p.id);
  return { id, ids, files };
}

async function drag(page: Page, [x, y]: readonly [number, number], on = stageOf(page)) {
  const a = (await on.boundingBox())!;
  const at = (px: number, py: number) =>
    [a.x + (px * a.width) / W, a.y + (py * a.height) / H] as const;
  await page.mouse.move(...at(x, y));
  await page.mouse.down();
  await page.mouse.move(...at(x + SIDE, y + SIDE), { steps: 4 });
  await page.mouse.up();
}

/** 사진 하나의 큰 그림만 늦춘다. 길목은 시험이 끝날 때까지 둔다. */
const holdPhoto = (page: Page, photoId: string, until: Promise<void>) =>
  page.route(
    (u) => u.pathname.includes(photoId) && !u.pathname.endsWith('/thumbnail'),
    async (route) => {
      if (route.request().resourceType() === 'image') await until;
      await route.fallback();
    },
  );

const saved = async (id: string, i: number) => (await photosOf(id))[i]!.boxes?.length ?? 0;

test('사진이 나온 뒤에 끈 박스는 저장되고, 나오기 전의 화면은 불러오는 중이라고 말한다', async ({
  page,
}) => {
  const { id, ids, files } = await detection(page, '박스 도착: 사진이 늦을 때');
  const photo = gate();
  await holdPhoto(page, ids[1]!, photo.opened);
  try {
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await page.keyboard.press(']');
    // 직전 사진은 남아 있지 않고, 사진 자리에 불러오는 중이라는 표시가 있다
    await expect(page.locator('.det-main img.zs-photo')).toHaveAttribute('alt', files[1]!.name);
    await expect(page.locator('.det-main').getByText('사진을 불러오는 중…')).toBeVisible();
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'true');
  } finally {
    photo.open();
  }
  await expect(page.locator('.det-main').getByText('사진을 불러오는 중…')).toHaveCount(0);
  await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
  await drag(page, files[1]!.pads[0]!);
  await expect(saveLine(page)).toContainText('저장됨');
  await expect(boxesOf(page)).toHaveCount(1);
  expect(await saved(id, 1)).toBe(1);
  expect(await saved(id, 0)).toBe(0);
});

test('사진이 다 나오기 전에 끈 박스는 넣거나, 넣지 않았다고 말하고 그 말을 볼 때까지 둔다', async ({
  page,
}) => {
  const { id, ids, files } = await detection(page, '박스 도착: 사진보다 먼저 끌 때');
  const photo = gate();
  await holdPhoto(page, ids[1]!, photo.opened);
  try {
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await page.keyboard.press(']');
    await expect(page.locator('.det-main img.zs-photo')).toHaveAttribute('alt', files[1]!.name);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'true');
    await drag(page, files[1]!.pads[0]!);
  } finally {
    photo.open();
  }
  await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
  // 지나가는 알림은 세지 않는다: 알림이 사라질 만큼 지난 뒤에도 박스가 있거나 말이 남아 있어야 한다
  await page.waitForTimeout(6_000);
  const said = page.locator('.det').getByRole('alert').filter({ hasText: '박스' });
  expect((await boxesOf(page).count()) + (await said.count())).toBeGreaterThan(0);
});

test('저장하는 동안 다시 읽은 목록이 늦게 와도 저장한 박스가 화면에 남고 다음 박스도 저장된다', async ({
  page,
}) => {
  const { id, files } = await detection(page, '박스 도착: 목록이 늦을 때');
  const save = gate();
  const list = gate();
  const delivered = gate();
  let saves = 0;
  let lists = 0;
  let late = false;
  await page.route('**/annotation', async (route) => {
    if (saves++ === 0) await save.opened;
    await route.fallback();
  });
  await page.route(
    (u) => u.pathname.endsWith(`/projects/${id}/photos`),
    async (route) => {
      if (!late) return route.fallback();
      late = false;
      const before = await route.fetch();
      lists++;
      await list.opened;
      await route.fulfill({ response: before }).catch(() => undefined);
      delivered.open();
    },
  );
  try {
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await drag(page, files[0]!.pads[0]!);
    await expect.poll(() => saves).toBe(1);
    // 저장을 보낸 뒤 연결이 끊겼다 이어지면 화면이 목록을 다시 읽는다. 서버는 저장보다 먼저 이 요청에 답한다.
    late = true;
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await expect.poll(() => lists).toBe(1);
    save.open();
    await expect(saveLine(page)).toContainText('저장됨');
    expect(await saved(id, 0)).toBe(1);
    list.open();
    await delivered.opened;
    await page.waitForTimeout(300);
    await expect(boxesOf(page)).toHaveCount(1);
    await drag(page, files[0]!.pads[1]!);
    await expect.poll(() => saves).toBe(2);
    await expect(boxesOf(page)).toHaveCount(2);
    await expect.poll(() => saved(id, 0)).toBe(2);
  } finally {
    save.open();
    list.open();
  }
});

test('앞 박스를 저장하는 동안 손으로 그린 박스는 모두 저장된다', async ({ page }) => {
  const { id, files } = await detection(page, '박스 도착: 저장 중에 그릴 때');
  const save = gate();
  let saves = 0;
  await page.route('**/annotation', async (route) => {
    if (saves++ === 0) await save.opened;
    await route.fallback();
  });
  const pads = files[0]!.pads;
  try {
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await drag(page, pads[0]!);
    await expect.poll(() => saves).toBe(1);
    await drag(page, pads[1]!);
    await drag(page, pads[2]!);
    await expect(boxesOf(page)).toHaveCount(3);
    await expect(saveLine(page)).toContainText('저장 중');
  } finally {
    save.open();
  }
  await expect.poll(() => saved(id, 0)).toBe(3);
  await expect(saveLine(page)).toContainText('저장됨');
  await expect(boxesOf(page)).toHaveCount(3);
});

/**
 * 보조 도구의 엔진을 대신한다: 끈 자리를 그대로 제안하고, 채택하면 서버의 이름표에 넣는다. 채택의 답은 opened까지 붙든다.
 * 엔진이 없는 서버에서도 화면의 순서를 볼 수 있다.
 */
async function standInAssist(page: Page, projectId: string, opened: Promise<void>) {
  type Tight = [number, number, number, number];
  const calls = { prompts: 0, accepts: 0 };
  let last: Tight = [0, 0, 1, 1];
  await page.route('**/label-drafts/engines', async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as { outline: object };
    await route.fulfill({
      response,
      json: { ...body, outline: { ...body.outline, engine: 'sam' } },
    });
  });
  await page.route(/\/photos\/[^/]+\/smart-proposal(\/[^/]+)?$/, async (route) => {
    const request = route.request();
    if (request.method() === 'GET') return route.fulfill({ json: null });
    const [, photoId, proposal] = /\/photos\/([^/]+)\/smart-proposal(?:\/([^/]+))?$/.exec(
      new URL(request.url()).pathname,
    )!;
    const photo = (await photosOf(projectId)).find((p) => p.id === photoId)!;
    if (!proposal) {
      const [x0, y0, x1, y1] = (request.postDataJSON() as { box: Tight }).box;
      last = [x0, y0, x1 - x0, y1 - y0];
      calls.prompts++;
      return route.fulfill({
        json: {
          id: 'stand-in-' + calls.prompts,
          revision: photo.revision,
          digest: '',
          maskPng: '',
          polygons: [],
          tightBox: last,
          rotatedBox: [],
          score: 1,
        },
      });
    }
    const [x, y, w, h] = last;
    const stored = await api<{ revision: number }>(
      `/projects/${projectId}/photos/${photoId}/annotation`,
      {
        revision: photo.revision,
        reviewed: false,
        boxes: [...(photo.boxes ?? []), { id: proposal, cls: '패드', x, y, w, h }],
      },
      'PUT',
    );
    calls.accepts++;
    await opened;
    await route.fulfill({ json: { revision: stored.revision } });
  });
  return calls;
}

test('보조 도구가 앞 박스를 저장하는 동안 끈 박스는 받거나, 받지 않았다고 말하고 그 말을 둔다', async ({
  page,
}) => {
  const { id, files } = await detection(page, '박스 도착: 보조 도구가 저장 중일 때');
  const answer = gate();
  const calls = await standInAssist(page, id, answer.opened);
  const pads = files[0]!.pads;
  const accept = page.getByRole('button', { name: '채택 A', exact: true });
  try {
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await page.getByRole('button', { name: '보조 도구' }).click();
    await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
    await drag(page, pads[0]!);
    await expect(accept).toBeEnabled();
    await accept.click();
    await expect.poll(() => calls.accepts).toBe(1);
    // 첫 박스는 서버에 있고, 화면은 그 답을 기다린다
    expect(await saved(id, 0)).toBe(1);
    await expect(
      page.getByRole('status').filter({ hasText: '제안을 확인하고 있습니다.' }),
    ).toBeVisible();
    await drag(page, pads[1]!);
  } finally {
    answer.open();
  }
  await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
  await page.waitForTimeout(6_000);
  const said = page.locator('.det').getByRole('alert').filter({ hasText: '박스' });
  expect(calls.prompts - 1 + (await said.count())).toBeGreaterThan(0);
});

/* ---------- 받지 않은 것을 말하는 문장 ---------- */

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const maskOf = (page: Page) => page.locator('.det-main .mask-stage');
const lineOf = (page: Page) => page.locator('.stored-dropped');
const okOf = (page: Page) => lineOf(page).getByRole('button', { name: '확인', exact: true });

/** 화면을 보고 판단할 그림. 저장소 밖의 폴더를 지정했을 때만 남긴다. */
async function look(page: Page, name: string) {
  const folder = process.env.MV_LOOK_DIR;
  if (!folder) return;
  mkdirSync(folder, { recursive: true });
  const { width } = page.viewportSize()!;
  await page.screenshot({ path: join(folder, `${name}-${width}.png`), animations: 'disabled' });
}

async function areas(page: Page, name: string) {
  const { id } = await api<{ id: string }>('/projects', { task: 'segmentation', name });
  await api(`/projects/${id}/labels`, { name: '얼룩' });
  await upload(
    id,
    [3, 4].map((seed) => ({ name: `part-${seed}.png`, buffer: blobPhoto(seed).buffer })),
  );
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  return { id, ids: (await photosOf(id)).map((p) => p.id) };
}

/** 확인을 누르면 문장은 0.5초 동안 자리를 지키며 둘째 누름을 받고, 그 뒤에 사라진다. */
async function dismiss(page: Page) {
  await expect(okOf(page)).toBeEnabled();
  const b = (await okOf(page).boundingBox())!;
  const at = [b.x + b.width / 2, b.y + b.height / 2] as const;
  await page.mouse.click(...at);
  await expect(okOf(page)).toBeDisabled();
  await page.waitForTimeout(150);
  expect(
    await page.evaluate(
      ([x, y]) => Boolean(document.elementFromPoint(x, y)?.closest('.stored-dropped')),
      at,
    ),
  ).toBe(true);
  await page.mouse.click(...at);
  await expect(lineOf(page)).toHaveCount(0);
}

/* 공용 알림은 사진을 피해 뜬다. 알림의 단추와 사진의 그리기를 모두 쓸 수 있다. */
async function besidePhoto(page: Page, pad: readonly [number, number]) {
  const notice = page.locator('.toast', { hasText: '확인 전입니다' });
  await notice.locator('.toast-action').click({ trial: true });
  const n = (await notice.boundingBox())!;
  const p = (await page.locator('.det-main .zs-viewport').boundingBox())!;
  expect(
    n.x + n.width <= p.x || n.x >= p.x + p.width || n.y + n.height <= p.y || n.y >= p.y + p.height,
  ).toBe(true);
  const before = await boxesOf(page).count();
  await drag(page, pad);
  await expect(boxesOf(page)).toHaveCount(before + 1);
}

for (const size of SIZES) {
  test(`${size.width}x${size.height} › 박스: 불러오는 사진 위에서는 십자 표시가 아니고, 끈 것을 받지 않은 이유를 확인할 때까지 다른 사진에서도 말한다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, ids, files } = await detection(page, '받지 않은 박스');
    const photo = gate();
    await holdPhoto(page, ids[1]!, photo.opened);
    const pad = files[1]!.pads[0]!;
    try {
      await page.goto(`/p/${id}/data`);
      await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
      await expect(stageOf(page)).toHaveCSS('cursor', 'crosshair');
      await page.keyboard.press(']');
      await expect(stageOf(page)).toHaveAttribute('aria-busy', 'true');
      await expect(stageOf(page)).toHaveCSS('cursor', 'not-allowed');
      // 끌지 않은 누름은 그린 것이 아니다.
      await stageOf(page).click({ position: { x: 40, y: 40 } });
      await expect(lineOf(page)).toHaveCount(0);
      await drag(page, pad);
      await expect(lineOf(page)).toContainText(
        '2번 사진을 불러오는 동안 그리거나 옮긴 박스는 반영하지 않았습니다. 다시 하십시오.',
      );
      // 같은 말은 한 번만 한다.
      await drag(page, files[1]!.pads[1]!);
    } finally {
      photo.open();
    }
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
    await expect(stageOf(page)).toHaveCSS('cursor', 'crosshair');
    await look(page, 'early-boxes');
    await drag(page, pad);
    await expect.poll(() => saved(id, 1)).toBe(1);
    await page.keyboard.press('[');
    await expect(page.getByText('1 / 2', { exact: true })).toBeVisible();
    await expect(lineOf(page)).toContainText('2번 사진을 불러오는 동안');
    await expect(okOf(page)).toBeInViewport({ ratio: 1 });
    // 떠난 사진을 알리는 지나가는 알림이 문장이나 그 단추를 가리지 않는다.
    const notice = page.locator('.toast', { hasText: '확인 전입니다' });
    await expect(notice).toBeVisible();
    const [n, l] = [(await notice.boundingBox())!, (await lineOf(page).boundingBox())!];
    expect(n.x + n.width <= l.x || n.y + n.height <= l.y || n.y >= l.y + l.height).toBe(true);
    await look(page, 'early-boxes-other');
    await besidePhoto(page, files[0]!.pads[0]!);
    await dismiss(page);
  });

  test(`${size.width}x${size.height} › 편집 칸을 접어도 알림은 사진을 가리지 않고 단추가 동작한다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, files } = await detection(page, '접은 칸의 알림');
    await page.goto(`/p/${id}/data`);
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await page.getByRole('button', { name: '편집 칸 접기' }).click();
    await drag(page, files[0]!.pads[0]!);
    await expect.poll(() => saved(id, 0)).toBe(1);
    await page.keyboard.press(']');
    await expect(page.getByText('2 / 2', { exact: true })).toBeVisible();
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
    await expect(page.locator('.toast', { hasText: '확인 전입니다' })).toBeVisible();
    await look(page, 'folded-notice');
    await besidePhoto(page, files[1]!.pads[0]!);
    // 단추는 그대로 듣는다.
    await page.locator('.toast-action').click();
    await expect(page.getByText('1 / 2', { exact: true })).toBeVisible();
  });

  test(`${size.width}x${size.height} › 영역: 사진을 불러오거나 앞 영역을 저장하는 동안 그린 것을 받지 않은 이유를 그때마다 말한다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, ids } = await areas(page, '받지 않은 영역');
    const photo = gate();
    const save = gate();
    let saves = 0;
    await holdPhoto(page, ids[1]!, photo.opened);
    await page.route('**/mask', async (route) => {
      if (route.request().method() !== 'GET' && saves++ === 0) await save.opened;
      await route.fallback();
    });
    try {
      await page.goto(`/p/${id}/data`);
      await expect(maskOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
      await page.keyboard.press(']');
      await expect(maskOf(page)).toHaveAttribute('aria-busy', 'true');
      await expect(maskOf(page)).toHaveCSS('cursor', 'not-allowed');
      await drag(page, [30, 30], maskOf(page));
      await expect(lineOf(page)).toContainText(
        '2번 사진을 불러오는 동안 그린 영역은 반영하지 않았습니다. 다시 하십시오.',
      );
      photo.open();
      await expect(maskOf(page)).toHaveAttribute('aria-busy', 'false');
      await look(page, 'early-areas');
      // 편집 칸을 접으면 사진 위의 제 줄에 있고, 도구와 사진을 가리지 않는다.
      await page.getByRole('button', { name: '편집 칸 접기' }).click();
      await expect(okOf(page)).toBeInViewport({ ratio: 1 });
      const [l, t, v] = [
        (await lineOf(page).boundingBox())!,
        (await page.locator('.mask-tools').boundingBox())!,
        (await page.locator('.det-main .zs').boundingBox())!,
      ];
      expect(l.y + l.height).toBeLessThanOrEqual(t.y);
      expect(t.y + t.height).toBeLessThanOrEqual(v.y);
      await look(page, 'early-areas-folded');
      await page.getByRole('button', { name: '편집 칸 펼치기' }).click();
      await drag(page, [30, 30], maskOf(page));
      await page.keyboard.press('Control+s');
      await expect.poll(() => saves).toBe(1);
      await drag(page, [150, 100], maskOf(page));
    } finally {
      photo.open();
      save.open();
    }
    await expect(saveLine(page)).toContainText('저장됨');
    // 확인을 누르지 않았어도 방금 버린 까닭을 말한다.
    await expect(lineOf(page)).toContainText(
      '2번 사진에서 앞 작업을 저장하는 동안 그린 영역은 반영하지 않았습니다.',
    );
    await dismiss(page);
    expect((await photosOf(id))[1]!.maskClasses).toEqual(['얼룩']);
  });

  for (const task of ['박스', '영역'] as const)
    test(`${size.width}x${size.height} › ${task} 편집기의 보조 도구: 제안을 만드는 동안 끈 박스는 그 이유로 받지 않았다고 말한다`, async ({
      page,
    }) => {
      await page.setViewportSize(size);
      const on = task === '박스' ? stageOf(page) : maskOf(page);
      const { id } =
        task === '박스'
          ? await detection(page, '제안을 만드는 동안')
          : await areas(page, '제안을 만드는 동안의 영역');
      const calls = await standInAssist(page, id, Promise.resolve());
      const prompt = gate();
      await page.route(/\/smart-proposal$/, async (route) => {
        if (route.request().method() === 'POST') await prompt.opened;
        await route.fallback();
      });
      const pads = padPhoto(0).pads;
      try {
        await page.goto(`/p/${id}/data`);
        await expect(on).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
        await page.getByRole('button', { name: '보조 도구' }).click();
        await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
        await drag(page, pads[0]!);
        await expect(stageOf(page)).toHaveCSS('cursor', 'not-allowed');
        await expect(lineOf(page)).toHaveCount(0);
        await drag(page, pads[1]!);
        await expect(lineOf(page)).toContainText(
          '1번 사진에서 제안을 만드는 동안 그리거나 옮긴 박스는 반영하지 않았습니다.',
        );
        await look(page, task === '박스' ? 'early-assist' : 'early-assist-areas');
      } finally {
        prompt.open();
      }
      await expect(page.getByRole('button', { name: '채택 A', exact: true })).toBeEnabled();
      expect(calls.prompts).toBe(1);
      await expect(stageOf(page)).toHaveCSS('cursor', 'crosshair');
      await dismiss(page);
    });
}

for (const size of SIZES)
  test(`${size.width}x${size.height} › 확인을 누르지 않은 문장이 있어도 방금 버린 박스의 사진을 곧바로 말하고, 읽지 못한 문장은 확인하지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, ids, files } = await detection(page, '이어서 버린 박스', 9);
    const photo = gate();
    for (const held of ids.slice(1)) await holdPhoto(page, held, photo.opened);
    const pad = files[0]!.pads[0]!;
    /** 다음 사진으로 가서, 사진이 나오기 전에 끈다 */
    const drop = async (number: number) => {
      await page.keyboard.press(']');
      await expect(page.getByText(`${number} / 9`, { exact: true })).toBeVisible();
      await expect(stageOf(page)).toHaveAttribute('aria-busy', 'true');
      await drag(page, pad);
    };
    const newest = (number: number) =>
      `${number}번 사진을 불러오는 동안 그리거나 옮긴 박스는 반영하지 않았습니다. 다시 하십시오.`;
    const earlier = (photos: string) => ` 앞서 ${photos}에 표시한 것도 반영하지 않았습니다.`;
    const text = lineOf(page).locator('span');
    const center = async () => {
      const b = (await okOf(page).boundingBox())!;
      return [b.x + b.width / 2, b.y + b.height / 2] as const;
    };
    try {
      await page.goto(`/p/${id}/data`);
      await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
      await drop(2);
      await expect(text).toHaveText(newest(2));
      await expect(okOf(page)).toBeEnabled();
      await drop(3);
      await expect(text).toHaveText(newest(3) + earlier('2번 사진'));
      // 문장이 방금 바뀌었다: 이어지는 누름은 아무것도 확인하지 않는다.
      await expect(lineOf(page)).toHaveAttribute('data-fresh', 'true');
      await page.mouse.click(...(await center()));
      await expect(okOf(page)).toBeEnabled();
      await expect(text).toHaveText(newest(3) + earlier('2번 사진'));
      await drop(4);
      await expect(text).toHaveText(newest(4) + earlier('사진 2장(2, 3번)'));
      for (const n of [5, 6, 7, 8, 9]) await drop(n);
      await expect(text).toHaveText(newest(9) + earlier('사진 7장(4, 5, 6, 7, 8번 외 2장)'));
      await look(page, 'dropped-many-fresh');
      await expect(okOf(page)).toBeEnabled();
      await page.waitForTimeout(1100);
      await look(page, 'dropped-many');
      // 문장은 사진과, 이 사진을 다루는 단추를 가리지 않는다.
      const free = async () => {
        const l = (await lineOf(page).boundingBox())!;
        await expect(okOf(page)).toBeInViewport({ ratio: 1 });
        for (const target of [
          page.locator('.det-main .zs'),
          page.getByRole('button', { name: '+ 박스 추가' }),
          page.getByRole('button', { name: /^불량 없음/ }),
        ]) {
          if (!(await target.count())) continue;
          const t = (await target.boundingBox())!;
          expect(
            t.x + t.width <= l.x ||
              l.x + l.width <= t.x ||
              t.y + t.height <= l.y ||
              l.y + l.height <= t.y,
          ).toBe(true);
        }
      };
      await free();
      await page.getByRole('button', { name: '편집 칸 접기' }).click();
      await free();
      await look(page, 'dropped-many-folded');
      await page.getByRole('button', { name: '편집 칸 펼치기' }).click();
      // 장수로만 적은 사진은 확인을 누른 뒤에 번호로 말한다. 그 뒤에는 남은 것이 없다.
      await okOf(page).click();
      await expect(text).toHaveText(newest(3) + earlier('2번 사진'));
      await dismiss(page);
    } finally {
      photo.open();
    }
    await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
    await page.waitForTimeout(700);
    await expect(lineOf(page)).toHaveCount(0);
  });

test('다른 사람이 바꾼 사진의 문장이 있어도 방금 버린 박스를 곧바로 말하고, 한 번의 확인으로 둘 다 물린다', async ({
  page,
}) => {
  const { id, ids, files } = await detection(page, '문장 두 개');
  const { revision } = (await photosOf(id))[1]!;
  await page.goto(`/p/${id}/data`);
  await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
  await page.evaluate(
    ([key, value]) => localStorage.setItem(key!, value!),
    [
      `mv-box-keep:${id}/${ids[1]}`,
      JSON.stringify({ boxes: [], stored: [], reviewed: false, revision, lost: true }),
    ],
  );
  const photo = gate();
  await holdPhoto(page, ids[1]!, photo.opened);
  const other =
    '그 사이 다른 사람이 이 사진을 바꿔, 저장된 박스를 고친 내용은 반영하지 않았습니다.';
  const early = '2번 사진을 불러오는 동안 그리거나 옮긴 박스는 반영하지 않았습니다. 다시 하십시오.';
  const text = lineOf(page).locator('span');
  try {
    await page.reload();
    await expect(page.locator('.det-main .stage')).toBeVisible({ timeout: 30_000 });
    if (await page.getByText('1 / 2', { exact: true }).isVisible()) await page.keyboard.press(']');
    await expect(page.getByText('2 / 2', { exact: true })).toBeVisible();
    await expect(text).toHaveText(other);
    await drag(page, files[1]!.pads[0]!);
    await expect(text).toHaveText(`${early} ${other}`);
    await dismiss(page);
  } finally {
    photo.open();
  }
  expect(
    await page.evaluate(() =>
      Object.keys(localStorage).filter((k) => k.startsWith('mv-box-keep:')),
    ),
  ).toEqual([]);
});

test('영역: 저장하는 동안 다시 읽은 목록이 늦게 와도 저장한 영역은 그대로이고 다음 저장도 받는다', async ({
  page,
}) => {
  const { id } = await areas(page, '영역 도착: 목록이 늦을 때');
  const save = gate();
  const list = gate();
  const delivered = gate();
  let saves = 0;
  let lists = 0;
  let late = false;
  await page.route('**/mask', async (route) => {
    if (route.request().method() !== 'GET' && saves++ === 0) await save.opened;
    await route.fallback();
  });
  await page.route(
    (u) => u.pathname.endsWith(`/projects/${id}/photos`),
    async (route) => {
      if (!late) return route.fallback();
      late = false;
      const before = await route.fetch();
      lists++;
      await list.opened;
      await route.fulfill({ response: before }).catch(() => undefined);
      delivered.open();
    },
  );
  const revision = async () => (await photosOf(id))[0]!.revision;
  const first = await revision();
  try {
    await page.goto(`/p/${id}/data`);
    await expect(maskOf(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await drag(page, [30, 30], maskOf(page));
    await page.keyboard.press('Control+s');
    await expect.poll(() => saves).toBe(1);
    late = true;
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await expect.poll(() => lists).toBe(1);
    save.open();
    await expect(saveLine(page)).toContainText('저장됨');
    list.open();
    await delivered.opened;
    await page.waitForTimeout(300);
    await expect(maskOf(page)).toHaveAttribute('aria-busy', 'false');
    await drag(page, [150, 100], maskOf(page));
    await page.keyboard.press('Control+s');
    await expect.poll(() => saves).toBe(2);
    await expect(saveLine(page)).toContainText('저장됨');
    await expect(page.locator('.save-line.error')).toHaveCount(0);
    expect(await revision()).toBe(first + 2);
  } finally {
    save.open();
    list.open();
  }
});

test('다시 읽은 보조 도구 제안은 보자마자 누른 A로 채택하지 않는다', async ({ page }) => {
  const { id, files } = await detection(page, '바뀐 제안');
  const calls = await standInAssist(page, id, Promise.resolve());
  await page.goto(`/p/${id}/data`);
  await expect(stageOf(page)).toHaveAttribute('aria-busy', 'false');
  await page.getByRole('button', { name: '보조 도구' }).click();
  await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
  await drag(page, files[0]!.pads[0]!);
  const box = stageOf(page).locator('.box.proposal');
  await expect(box).toBeVisible();
  const photo = (await photosOf(id))[0]!;
  await page.route(/\/smart-proposal$/, (route) =>
    route.fulfill({
      json: {
        id: 'changed',
        revision: photo.revision,
        digest: '',
        maskPng: '',
        polygons: [],
        tightBox: [0, 0, SIDE, SIDE],
        rotatedBox: [],
        score: 1,
      },
    }),
  );
  await stageOf(page).focus();
  await page.evaluate(() => {
    window.dispatchEvent(new Event('offline'));
    window.dispatchEvent(new Event('online'));
  });
  await expect(box).toHaveCSS('left', '0px');
  await page.keyboard.press('a');
  await expect(page.getByText(/제안이 방금 바뀌어/)).toBeVisible();
  expect(calls.accepts).toBe(0);
  await waitForMarks(page);
  await page.keyboard.press('a');
  await expect.poll(() => calls.accepts).toBe(1);
});
