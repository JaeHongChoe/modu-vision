import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { waitForMarks } from './label-photos';
import { api, backend, detectionImage, token, upload } from './site-helpers';

/**
 * 사진을 종류로 나누는 일: 숫자 키 하나는 한 종류만 뜻하고, 가져온 이름표는 보이며 바꾸기 전에 묻고,
 * 많은 사진을 옮기기 전에 묻고 되돌릴 수 있다. 저장된 것은 언제나 서버에서 읽어 확인한다.
 */
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

type Row = {
  id: string;
  name: string;
  label: string | null;
  split: string | null;
  reviewed?: boolean;
  pendingLabel?: string | null;
  revision: number;
};

const rows = async (id: string) =>
  (await api<{ items: Row[] }>(`/projects/${id}/photos?limit=100`)).items;
const facts = async (id: string) =>
  Object.fromEntries(
    (await rows(id)).map((p) => [p.name, [p.label, p.split, p.reviewed, p.pendingLabel ?? null]]),
  );
const labels = async (id: string) =>
  Object.fromEntries((await rows(id)).map((p) => [p.name, p.label]));

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_BOARD_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}-${page.viewportSize()!.width}.png` });
};

const addKind = (id: string, name: string) => api(`/projects/${id}/labels`, { name });
const title = (n: number) => `p-${String(n).padStart(2, '0')}.png`;
const lightbox = (page: Page) => page.locator('.lightbox');
const opened = (page: Page) => lightbox(page).locator('.lb-title');
const kind = (page: Page, name: string) =>
  lightbox(page).locator('.lb-acts button', { hasText: new RegExp(`^${name}(으로|로) 이동`) });

async function project(name: string, kinds: string[], count: number) {
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    variant: 'kinds',
  });
  for (const k of kinds) await addKind(id, k);
  if (count)
    await upload(
      id,
      Array.from({ length: count }, (_, i) => ({
        name: title(i),
        buffer: detectionImage(i, i % 3 === 0).buffer,
      })),
    );
  return id;
}

async function open(page: Page, id: string, n: number) {
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: `${title(n)} 크게 보기` }).click();
  await expect(opened(page)).toHaveText(title(n));
  await expect(lightbox(page).locator('.lb-acts button').first()).toBeEnabled();
}

/** 폴더 이름을 확인하지 않은 이름표로 가져온다. */
async function importLabels(id: string, files: { path: string; buffer: Buffer }[]) {
  const send = async (options: object) => {
    const form = new FormData();
    for (const f of files) {
      form.append('files', new Blob([new Uint8Array(f.buffer)]), f.path.split('/').at(-1)!);
      form.append('relativePaths', f.path);
    }
    const res = await fetch(
      `${backend()}/api/v2/projects/${id}/label-imports?options=${encodeURIComponent(JSON.stringify(options))}`,
      { method: 'POST', headers: { 'X-Vision-Token': token() }, body: form },
    );
    expect(res.status, await res.clone().text()).toBe(200);
    return (await res.json()) as { preview: { previewToken: string }; job?: { state: string } };
  };
  const names = [...new Set(files.map((f) => f.path.split('/')[0]!))];
  const options = {
    format: 'folders',
    reviewed: false,
    mapping: Object.fromEntries(names.map((n) => [n, n])),
  };
  const { preview } = await send(options);
  const done = await send({ ...options, previewToken: preview.previewToken });
  expect(done.job?.state).toBe('done');
}

/** 다음 이동 요청 하나를 풀어 줄 때까지 붙든다. */
async function holdNextMove(page: Page) {
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    '**/photos/move',
    async (route) => {
      await pending;
      await route.continue();
    },
    { times: 1 },
  );
  return release;
}

/** 화면이 보낸 이동 요청의 수. 거절한 키는 요청도 보내지 않는다. */
function countMoves(page: Page) {
  const sent = { moves: 0 };
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/photos/move')) sent.moves += 1;
  });
  return sent;
}

/** 12장을 모두 골라 '양품'으로 옮기고, 되돌리기 단추가 있는 알림을 돌려준다. */
async function moveAllToGood(page: Page, id: string) {
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: "'이름표 없음' 칸 사진 전체 선택" }).click();
  await page
    .getByRole('region', { name: '선택한 사진' })
    .getByRole('button', { name: '→ 양품' })
    .click();
  await page.getByRole('button', { name: '옮기기', exact: true }).click();
  await expect(page.getByRole('button', { name: '되돌리기' })).toBeVisible();
}

/** 화면 안에 있고, 위에 붙어 있는 머리글이나 아래 막대에 가리지 않는다. */
const uncovered = (panel: Locator) =>
  expect
    .poll(() =>
      panel.evaluate((node) => {
        const box = node.getBoundingClientRect();
        return [box.top + 4, box.bottom - 4].every((y) =>
          node.contains(document.elementFromPoint(box.left + box.width / 2, y)),
        );
      }),
    )
    .toBe(true);

const STAYED = (name: string) =>
  `이 목록의 마지막 사진입니다. 이 사진에는 방금 ${name} 붙였습니다. ` +
  '바꾸려면 Z로 되돌린 뒤 다시 붙이거나 아래 이름표 단추를 누르십시오.';

for (const viewport of SIZES)
  test.describe(`${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });

    test('다음 쪽 읽기가 실패해도 다시 요청하지 않고 지금 사진의 이름표를 받는다', async ({
      page,
    }) => {
      const id = await project('다음 사진 읽기', ['긁힘', '양품'], 61);
      const sent = countMoves(page);
      await open(page, id, 0);
      let failed = 0;
      let down = true;
      await page.route(
        (u) => u.pathname.endsWith(`/projects/${id}/photos`),
        (route) => {
          if (!down) return route.continue();
          failed++;
          return route.fulfill({ status: 500, json: { message: '사진을 읽지 못했습니다.' } });
        },
      );
      await page.keyboard.press('End');
      await expect(opened(page)).toHaveText(title(59));
      const notice = lightbox(page).getByRole('alert');
      await expect(notice).toContainText('다음 사진을 읽지 못했습니다.');
      const start = await page.evaluate(() => performance.now());
      await page.waitForFunction((at) => performance.now() - at >= 2000, start);
      expect(failed).toBe(1);
      await expect(notice).toHaveCount(1);
      await shot(page, 'next-failed');
      down = false;
      await page.keyboard.press('1');
      const line = lightbox(page).locator('.lb-stayed span');
      await expect(line).toHaveText(/^다음 사진은 → 키로 여십시오[.]/);
      await expect(notice).toHaveCount(0);
      expect((await labels(id))[title(59)]).toBe('긁힘');
      await shot(page, 'next-ready');
      await page.keyboard.press('2');
      await expect(line).toContainText('누른 키는 적용하지 않았습니다.');
      expect(sent.moves).toBe(1);
      await page.keyboard.press('ArrowRight');
      await expect(opened(page)).toHaveText(title(60));
      expect((await labels(id))[title(60)]).toBeNull();
    });

    test('여러 장을 옮기는 중 양품 이름이 바뀌면 이전 이름을 다시 만들지 않는다', async ({
      page,
    }) => {
      const id = await project('이름표 이동', ['양품', '긁힘'], 3);
      await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
      await page.goto(`/p/${id}/data`);
      for (const n of [0, 1])
        await page.getByRole('button', { name: title(n), exact: true }).click();
      const release = await holdNextMove(page);
      const sent = page.waitForRequest('**/photos/move');
      await page.getByRole('button', { name: "선택한 2장을 '양품'으로 이동", exact: true }).click();
      await sent;
      try {
        await api(
          `/projects/${id}/labels?label=${encodeURIComponent('양품')}`,
          { name: '정상' },
          'PATCH',
        );
      } finally {
        release();
      }
      const message = '‘양품’은 다른 이름표가 쓰던 이름이므로 다른 이름을 입력하십시오.';
      await expect(page.getByText(message, { exact: false }).first()).toBeInViewport();
      await expect(page.locator('#normal-label')).toHaveValue('정상');
      await shot(page, 'refused-move');
      expect(Object.values(await labels(id))).toEqual([null, null, null]);
    });

    test('크게 보기를 연 채 종류가 생겨도 숫자 키 3은 같은 종류이고 새 키를 알린다', async ({
      page,
    }) => {
      const id = await project('키의 순서', ['긁힘', '양품', '이물'], 4);
      await open(page, id, 0);
      for (const [name, key] of [
        ['긁힘', '1'],
        ['양품', '2'],
        ['이물', '3'],
      ] as const)
        await expect(kind(page, name).locator('kbd')).toHaveText(key);

      await addKind(id, '기포'); // 이름 순서로는 맨 앞이다
      await page.keyboard.press('1');
      await expect(opened(page)).toHaveText(title(1));
      await expect(lightbox(page)).toContainText(
        "새 종류 '기포'가 추가되었습니다. 단축키는 4입니다.",
      );
      await expect(kind(page, '기포').locator('kbd')).toHaveText('4');
      await expect(kind(page, '이물').locator('kbd')).toHaveText('3');
      await shot(page, 'a-new-kind');
      await expect(kind(page, '이물')).toBeEnabled();
      await page.keyboard.press('3');
      await expect(opened(page)).toHaveText(title(2));
      expect(await labels(id)).toMatchObject({ [title(0)]: '긁힘', [title(1)]: '이물' });

      // 보드도 만든 순서다.
      await page.keyboard.press('Escape');
      const heads = page.locator('.bin:not(.unl) .bin-head .tag');
      await expect(heads).toHaveText(['긁힘', '양품', '이물', '기포']);
    });

    test('가져온 이름표는 보이고, 다른 이름표로 바꾸기 전에 한 번 묻는다', async ({ page }) => {
      const id = await project('가져온 이름표', ['긁힘', '양품'], 0);
      await importLabels(
        id,
        [0, 1].map((n) => ({ path: `긁힘/${title(n)}`, buffer: detectionImage(n, true).buffer })),
      );
      const before = await facts(id);
      expect(before[title(0)]).toEqual([null, null, false, '긁힘']);

      await page.goto(`/p/${id}/data`);
      await expect(page.getByRole('note').filter({ hasText: '가져온 이름표가' })).toContainText(
        '가져온 이름표가 있는 사진 2장 · 미확인 (긁힘 2장)',
      );
      await expect(page.locator('.bin.unl').getByText('가져온 이름표: 긁힘 · 미확인')).toHaveCount(
        2,
      );
      await shot(page, 'b-board');
      await open(page, id, 0);
      await expect(lightbox(page).locator('.lb-caption')).toContainText(
        '가져온 이름표: 긁힘 · 미확인',
      );
      const good = await kind(page, '양품').locator('kbd').innerText();
      const scratch = await kind(page, '긁힘').locator('kbd').innerText();
      await page.keyboard.press(good);
      const question = page.getByRole('alertdialog');
      await expect(question).toContainText(
        "가져온 이름표는 '긁힘'입니다. '양품'으로 바꾸시겠습니까?",
      );
      await shot(page, 'b-question');
      // 물음이 열려 있는 동안의 키는 뒤의 사진에 쓰이지 않는다.
      await page.keyboard.press(scratch);
      expect(await facts(id)).toEqual(before);
      await question.getByRole('button', { name: '취소' }).click();
      await expect(question).toHaveCount(0);
      expect(await facts(id)).toEqual(before);
      await expect(opened(page)).toHaveText(title(0));

      await page.keyboard.press(scratch);
      await expect(opened(page)).toHaveText(title(1));
      const [label, , reviewed, pending] = (await facts(id))[title(0)]!;
      expect([label, reviewed, pending]).toEqual(['긁힘', true, null]);

      await expect(kind(page, '양품')).toBeEnabled();
      await page.keyboard.press(good);
      await question.getByRole('button', { name: '바꾸기' }).click();
      await expect.poll(async () => (await labels(id))[title(1)]).toBe('양품');
    });

    test('76장을 옮기기 전에 표시하지 않은 16장을 말하고, 되돌리면 모두 그대로다', async ({
      page,
    }) => {
      const id = await project('많은 사진', ['긁힘', '양품'], 76);
      const before = await facts(id);
      await page.goto(`/p/${id}/data`);
      await page.getByRole('button', { name: '16장 더 보기' }).waitFor();
      await page.getByRole('button', { name: "'이름표 없음' 칸 사진 전체 선택" }).click();
      const bar = page.getByRole('region', { name: '선택한 사진' });
      await expect(bar).toContainText('76장 선택');
      await bar.getByRole('button', { name: '→ 양품' }).click();
      const question = page.getByRole('alertdialog');
      await expect(question).toContainText("사진 76장을 '양품'으로 옮깁니다.");
      await expect(question).toContainText('이 가운데 16장은 화면에 표시된 적이 없습니다.');
      await shot(page, 'c-question');
      await question.getByRole('button', { name: '취소' }).click();
      expect(await facts(id)).toEqual(before);

      await bar.getByRole('button', { name: '→ 양품' }).click();
      await question.getByRole('button', { name: '옮기기' }).click();
      const undo = page.getByRole('button', { name: '되돌리기' });
      await expect(undo).toBeVisible();
      expect(new Set(Object.values(await labels(id)))).toEqual(new Set(['양품']));
      await shot(page, 'c-moved');
      await undo.click();
      await expect(page.getByText('사진 76장의 이름표를 되돌렸습니다.')).toBeVisible();
      expect(await facts(id)).toEqual(before);
      await shot(page, 'c-undone');
    });

    test('이름표를 되돌리면 사진 목록을 다시 읽는 중에도 바로 알린다', async ({ page }) => {
      const id = await project('이름표 되돌리기 알림', ['긁힘', '양품'], 12);
      await moveAllToGood(page, id);
      let release!: () => void;
      const released = new Promise<void>((resolve) => {
        release = resolve;
      });
      const photos = `**/projects/${id}/photos?*`;
      await page.route(photos, async (route) => {
        await released;
        await route.fallback();
      });
      try {
        const reading = page.waitForRequest(photos);
        await page.getByRole('button', { name: '되돌리기' }).click();
        await reading;
        await expect(page.getByText('사진 12장의 이름표를 되돌렸습니다.')).toBeVisible();
        await shot(page, 'undo-while-reading');
      } finally {
        release();
      }
      expect(new Set(Object.values(await labels(id)))).toEqual(new Set([null]));
    });

    test('옮긴 뒤에 다른 사람이 바꾼 사진은 되돌리지 않고 수를 말한다', async ({ page }) => {
      const id = await project('일부만 되돌리기', ['긁힘', '양품'], 12);
      await page.goto(`/p/${id}/data`);
      await page.getByRole('button', { name: "'이름표 없음' 칸 사진 전체 선택" }).click();
      await page
        .getByRole('region', { name: '선택한 사진' })
        .getByRole('button', { name: '→ 양품' })
        .click();
      await expect(page.getByRole('alertdialog')).toContainText(
        '모두 이 화면에 표시되었던 사진입니다.',
      );
      await page.getByRole('button', { name: '옮기기', exact: true }).click();
      const undo = page.getByRole('button', { name: '되돌리기' });
      await expect(undo).toBeVisible();
      const other = (await rows(id)).find((p) => p.name === title(5))!;
      await api(`/projects/${id}/photos/move`, {
        ids: [other.id],
        label: '긁힘',
        revisions: { [other.id]: other.revision },
      });
      await undo.click();
      await expect(
        page.getByRole('alert').filter({
          hasText:
            '사진 12장 가운데 11장의 이름표를 되돌렸습니다. 1장은 옮긴 뒤에 바뀌어 지금 이름표를 유지했습니다.',
        }),
      ).toBeVisible();
      const after = await labels(id);
      expect(after[title(5)]).toBe('긁힘');
      expect(Object.values(after).filter((label) => label === null)).toHaveLength(11);
      await shot(page, 'c-partial');
    });

    test('저장하는 동안 누른 키는 그때 보던 사진에 쓰거나 쓰지 않았다고 말한다', async ({
      page,
    }) => {
      const id = await project('빠른 키', ['긁힘', '양품', '이물'], 5);
      await open(page, id, 0);

      // 넘기지 않고 이어서 누른 키: 어느 사진에도 쓰지 않고 말한다.
      let release = await holdNextMove(page);
      await page.keyboard.press('1');
      await page.keyboard.press('2');
      await expect(lightbox(page).getByRole('alert')).toContainText(
        `${title(0)} · 저장 중입니다. 누른 키는 적용하지 않았습니다.`,
      );
      await shot(page, 'd-refused');
      release();
      await expect(opened(page)).toHaveText(title(1));
      expect(await labels(id)).toEqual({
        [title(0)]: '긁힘',
        [title(1)]: null,
        [title(2)]: null,
        [title(3)]: null,
        [title(4)]: null,
      });

      // 다음 사진으로 넘긴 뒤 누른 키 하나는 그 사진에 쓴다. 그다음 키는 쓰지 않고 말한다.
      await expect(kind(page, '긁힘')).toBeEnabled();
      release = await holdNextMove(page);
      await page.keyboard.press('1');
      await page.keyboard.press('ArrowRight');
      await expect(opened(page)).toHaveText(title(2));
      await expect(kind(page, '이물')).toBeEnabled();
      await page.keyboard.press('3');
      await expect(lightbox(page)).toContainText("앞 사진을 저장한 뒤 '이물'로 저장합니다.");
      await shot(page, 'd-kept');
      await page.keyboard.press('ArrowRight');
      await expect(opened(page)).toHaveText(title(3));
      await expect(lightbox(page).locator('.lb-photo')).toHaveAttribute('aria-busy', 'false');
      await page.keyboard.press('2');
      await expect(lightbox(page).getByRole('alert')).toContainText(`${title(3)} · 저장 중입니다.`);
      release();
      await expect
        .poll(() => labels(id))
        .toEqual({
          [title(0)]: '긁힘',
          [title(1)]: '긁힘',
          [title(2)]: '이물',
          [title(3)]: null,
          [title(4)]: null,
        });
      await expect(opened(page)).toHaveText(title(3));
    });

    test('앞 저장이 실패하면 받아 둔 키도 저장하지 않았다고 말한다', async ({ page }) => {
      const id = await project('실패한 저장', ['긁힘', '양품'], 3);
      await open(page, id, 0);
      let release!: () => void;
      const pending = new Promise<void>((resolve) => {
        release = resolve;
      });
      await page.route(
        '**/photos/move',
        async (route) => {
          await pending;
          await route.fulfill({
            status: 500,
            json: { code: 'internal', message: '저장하지 못했습니다.' },
          });
        },
        { times: 1 },
      );
      await page.keyboard.press('1');
      await page.keyboard.press('ArrowRight');
      await expect(kind(page, '양품')).toBeEnabled();
      await page.keyboard.press('2');
      await expect(lightbox(page)).toContainText('앞 사진을 저장한 뒤');
      release();
      await expect(
        lightbox(page).getByRole('alert').filter({ hasText: "'양품'을 저장하지 않았습니다." }),
      ).toContainText(title(1));
      await shot(page, 'g-kept-not-stored');
      expect(new Set(Object.values(await labels(id)))).toEqual(new Set([null]));
    });

    test("'이전'은 방금 이름표를 붙인 사진을 열고 Z는 그 이름표를 되돌린다", async ({ page }) => {
      const id = await project('이전과 되돌리기', ['긁힘', '양품'], 4);
      const before = await facts(id);
      await open(page, id, 0);
      for (const n of [0, 1]) {
        await expect(opened(page)).toHaveText(title(n));
        await expect(kind(page, '양품')).toBeEnabled();
        await page.keyboard.press(String(n + 1));
      }
      await expect(opened(page)).toHaveText(title(2));
      await page.getByRole('button', { name: '이전 사진' }).click();
      await expect(opened(page)).toHaveText(title(1));
      await expect(lightbox(page).locator('.lb-caption')).toHaveText('양품');
      await expect(lightbox(page)).toContainText(
        `Z 키를 누르면 마지막에 붙인 이름표(${title(1)})를 되돌립니다.`,
      );
      await shot(page, 'e-previous');
      await page.keyboard.press('ArrowLeft');
      await expect(opened(page)).toHaveText(title(0));
      await expect(lightbox(page).locator('.lb-caption')).toHaveText('긁힘');
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('ArrowRight');
      await expect(opened(page)).toHaveText(title(2));

      await page.keyboard.press('z');
      await expect(opened(page)).toHaveText(title(1));
      await expect(lightbox(page).locator('.lb-caption')).toHaveText('이름표 없음');
      await expect(lightbox(page)).toContainText('이름표를 되돌렸습니다');
      expect((await facts(id))[title(1)]).toEqual(before[title(1)]);
      expect((await labels(id))[title(0)]).toBe('긁힘');
      await shot(page, 'e-undone');
      await page.keyboard.press('z');
      await expect(opened(page)).toHaveText(title(0));
      await expect.poll(() => facts(id)).toEqual(before);
    });

    test('되돌렸다고 말한 뒤에는 목록을 다시 읽는 중에도 다음 Z와 숫자 키를 받는다', async ({
      page,
    }) => {
      const id = await project('잇단 되돌리기', ['긁힘', '양품'], 4);
      const before = await facts(id);
      await open(page, id, 0);
      for (const n of [0, 1]) {
        await expect(opened(page)).toHaveText(title(n));
        await expect(kind(page, '양품')).toBeEnabled();
        await page.keyboard.press(String(n + 1));
      }
      await expect(opened(page)).toHaveText(title(2));
      await expect(kind(page, '양품')).toBeEnabled();
      let release!: () => void;
      const released = new Promise<void>((resolve) => {
        release = resolve;
      });
      const photos = `**/projects/${id}/photos?*`;
      await page.route(photos, async (route) => {
        await released;
        await route.fallback();
      });
      try {
        const reading = page.waitForRequest(photos);
        await page.keyboard.press('z');
        await reading;
        await expect(opened(page)).toHaveText(title(1));
        await expect(lightbox(page)).toContainText('이름표를 되돌렸습니다');
        await page.keyboard.press('z');
        await expect(opened(page)).toHaveText(title(0));
        await expect(lightbox(page).locator('.lb-caption')).toHaveText('이름표 없음');
        await expect.poll(() => facts(id)).toEqual(before);
        await expect(lightbox(page)).not.toContainText('누른 키는 적용하지 않았습니다');
        // 되돌린 자리에서 맞는 종류를 바로 고른다
        await expect(kind(page, '양품')).toBeEnabled();
        await page.keyboard.press('2');
        await expect.poll(async () => (await labels(id))[title(0)]).toBe('양품');
      } finally {
        release();
      }
      await expect(opened(page)).toHaveText(title(1));
      expect(await labels(id)).toEqual({
        [title(0)]: '양품',
        [title(1)]: null,
        [title(2)]: null,
        [title(3)]: null,
      });
    });

    test('이어 갈 사진이 없어 머문 마지막 사진의 이름표는 다른 숫자 키로 바뀌지 않는다', async ({
      page,
    }) => {
      const id = await project('마지막 사진', ['긁힘', '양품', '이물'], 2);
      const sent = countMoves(page);
      const line = lightbox(page).locator('.lb-stayed');
      await open(page, id, 0);
      await page.keyboard.press('3');
      await expect(opened(page)).toHaveText(title(1));
      await expect(line).toHaveCount(0);
      await expect(kind(page, '긁힘')).toBeEnabled();
      await page.keyboard.press('1');
      // 머문 순간부터 무엇이 붙어 있고 어떻게 바꾸는지 말한다.
      await expect(line).toHaveText(`${title(1)} · ${STAYED("'긁힘'을")}`);
      await expect(line).toHaveAttribute('role', 'status');
      await expect(kind(page, '양품')).toBeEnabled();
      const stored = await rows(id);
      expect(await labels(id)).toEqual({ [title(0)]: '이물', [title(1)]: '긁힘' });
      expect(sent.moves).toBe(2);
      await shot(page, 'g-stayed');

      // 같은 박자로 누른 다른 키와 같은 키는 아무것도 저장하지 않는다.
      for (const key of ['2', '1', '3']) await page.keyboard.press(key);
      await expect(line).toHaveText(
        `${title(1)} · 누른 키는 적용하지 않았습니다. ${STAYED("'긁힘'을")}`,
      );
      await expect(line).toHaveAttribute('role', 'alert');
      await expect(opened(page)).toHaveText(title(1));
      await shot(page, 'g-stayed-refused');
      expect(await rows(id)).toEqual(stored);
      expect(sent.moves).toBe(2);

      // 이미 열려 있는 끝 사진에서 누른 End는 사진을 떠나는 것이 아니다.
      await page.keyboard.press('End');
      await expect(opened(page)).toHaveText(title(1));
      await page.keyboard.press('2');
      await expect(line).toHaveText(
        `${title(1)} · 누른 키는 적용하지 않았습니다. ${STAYED("'긁힘'을")}`,
      );
      await expect(line).toHaveAttribute('role', 'alert');
      expect(await rows(id)).toEqual(stored);
      expect(sent.moves).toBe(2);

      // Z로 되돌린 뒤의 키는 저장하고, 그 자리에서 다시 같은 규칙이 선다.
      await page.keyboard.press('z');
      await expect(lightbox(page).locator('.lb-caption')).toHaveText('이름표 없음');
      await expect(line).toHaveCount(0);
      await expect(kind(page, '양품')).toBeEnabled();
      await page.keyboard.press('2');
      await expect(line).toHaveText(`${title(1)} · ${STAYED("'양품'을")}`);
      await expect(kind(page, '긁힘')).toBeEnabled();
      await page.keyboard.press('1');
      await expect(line).toHaveAttribute('role', 'alert');
      expect((await labels(id))[title(1)]).toBe('양품');
      expect(sent.moves).toBe(3);

      // 이름을 보고 누른 단추는 이 사진을 향한 것이다.
      await kind(page, '이물').click();
      await expect(line).toHaveText(`${title(1)} · ${STAYED("'이물'을")}`);
      expect((await labels(id))[title(1)]).toBe('이물');

      // 사진을 떠나면 끝난다: '이전'으로 다시 연 사진과 돌아온 마지막 사진은 새 이름표를 받는다.
      await page.keyboard.press('ArrowLeft');
      await expect(opened(page)).toHaveText(title(0));
      await expect(line).toHaveCount(0);
      await expect(kind(page, '양품')).toBeEnabled();
      await page.keyboard.press('2');
      await expect.poll(async () => (await labels(id))[title(0)]).toBe('양품');
      // 서버에 먼저 반영된다. 저장을 마치고 다시 연 사진이므로 화면에서도 저장 완료를 기다린다.
      await expect(lightbox(page)).toContainText(`${title(0)} · 이름표 변경 완료 · 양품`);
      await page.keyboard.press('ArrowRight');
      await expect(opened(page)).toHaveText(title(1));
      await expect(kind(page, '긁힘')).toBeEnabled();
      await page.keyboard.press('1');
      await expect.poll(async () => (await labels(id))[title(1)]).toBe('긁힘');
    });

    test('한 장뿐인 목록에서도 다른 숫자 키는 방금 붙인 이름표를 바꾸지 않는다', async ({
      page,
    }) => {
      const id = await project('한 장뿐인 목록', ['긁힘', '양품'], 1);
      const sent = countMoves(page);
      const line = lightbox(page).locator('.lb-stayed');
      await open(page, id, 0);
      await page.keyboard.press('1');
      await expect(line).toHaveText(`${title(0)} · ${STAYED("'긁힘'을")}`);
      await expect(kind(page, '양품')).toBeEnabled();
      const stored = await rows(id);
      await page.keyboard.press('2');
      await expect(line).toHaveAttribute('role', 'alert');
      await expect(line).toContainText(STAYED("'긁힘'을"));
      expect(await rows(id)).toEqual(stored);
      expect(await labels(id)).toEqual({ [title(0)]: '긁힘' });
      expect(sent.moves).toBe(1);
      await shot(page, 'g-single');
    });

    test('단추를 두 번 눌러도 둘째 누르기는 다음 사진에 이름표를 붙이지 않는다', async ({
      page,
    }) => {
      const id = await project('두 번 누른 단추', ['긁힘', '양품'], 4);
      const sent = countMoves(page);
      await open(page, id, 0);
      const box = (await kind(page, '양품').boundingBox())!;
      const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
      const press = async (clickCount: number) => {
        await page.mouse.down({ clickCount });
        await page.mouse.up({ clickCount });
      };
      // 저장과 다음 사진이 두 누르기 사이에 끝난 때: 둘째 누르기는 사진 2의 같은 단추에 닿는다.
      await page.mouse.move(x, y);
      await press(1);
      await expect(opened(page)).toHaveText(title(1));
      await expect(kind(page, '양품')).toBeEnabled();
      await press(2);
      await expect(lightbox(page).getByRole('alert')).toHaveText(
        `${title(1)} · 앞 사진에서 이어 누른 것이어서 이 사진에는 이름표를 저장하지 않았습니다. 붙이려면 단추를 다시 누르십시오.`,
      );
      await shot(page, 'h-double-click');
      await expect(opened(page)).toHaveText(title(1));
      expect(await labels(id)).toMatchObject({ [title(0)]: '양품', [title(1)]: null });
      expect(sent.moves).toBe(1);

      // 새로 누른 단추는 이 사진의 것이다.
      await press(1);
      await expect(opened(page)).toHaveText(title(2));
      expect((await labels(id))[title(1)]).toBe('양품');

      // 브라우저가 이어서 보낸 두 번 누르기도 사진 하나에만 쓴다.
      await expect(kind(page, '긁힘')).toBeEnabled();
      await kind(page, '긁힘').dblclick();
      await expect(opened(page)).toHaveText(title(3));
      await expect(kind(page, '긁힘')).toBeEnabled();
      expect(await labels(id)).toMatchObject({ [title(2)]: '긁힘', [title(3)]: null });
      expect(sent.moves).toBe(3);
    });

    test('되돌리기를 두 번 눌러도 이름표 하나만 되돌린다', async ({ page }) => {
      const id = await project('두 번 누른 되돌리기', ['긁힘', '양품'], 3);
      await open(page, id, 0);
      for (const n of [0, 1, 2]) {
        await expect(opened(page)).toHaveText(title(n));
        await expect(kind(page, '긁힘')).toBeEnabled();
        await page.keyboard.press('1');
      }
      await expect(lightbox(page).locator('.lb-stayed')).toBeVisible();
      const undo = lightbox(page).getByRole('button', { name: /^되돌리기/ });
      const press = async (clickCount: number) => {
        await expect(undo).toBeEnabled();
        const box = (await undo.boundingBox())!;
        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
        await page.mouse.down({ clickCount });
        await page.mouse.up({ clickCount });
      };
      const said = lightbox(page).getByRole('alert');
      // 보고 있던 마지막 사진의 이름표를 되돌리면 사진은 그대로다. 그래도 둘째 누르기는 앞 사진의 이름표를 향한 것이 아니다.
      // 그다음 한 번은 앞 사진을 연다. 둘째 누르기는 그 앞의 이름표를 되돌리지 않는다.
      for (const n of [2, 1]) {
        await press(1);
        await expect(opened(page)).toHaveText(title(n));
        await expect(lightbox(page).locator('.lb-caption')).toHaveText('이름표 없음');
        await press(2);
        await expect(said).toHaveText(
          `${title(n)} · 이어 누른 것이어서 이름표를 더 되돌리지 않았습니다. 하나 더 되돌리려면 단추를 다시 누르십시오.`,
        );
        await shot(page, 'double-undo');
        const now = await labels(id);
        expect([0, 1, 2].map((i) => now[title(i)])).toEqual(
          [0, 1, 2].map((i) => (i < n ? '긁힘' : null)),
        );
      }
    });

    test('되돌리기를 서버가 거절하면 까닭을 말하고, 한 장도 바뀌지 않은 채 다시 되돌릴 수 있다', async ({
      page,
    }) => {
      const id = await project('거절된 되돌리기', ['긁힘', '양품'], 12);
      const before = await facts(id);
      await moveAllToGood(page, id);
      const moved = await facts(id);
      const reason =
        '사진 가져오기가 진행 중이어서 지금은 변경할 수 없습니다. 가져오기가 끝난 뒤 다시 시도하십시오.';
      await page.route(
        '**/photos/move/undo',
        (route) => route.fulfill({ status: 409, json: { code: 'import_running', message: '' } }),
        { times: 1 },
      );
      await page.getByRole('button', { name: '되돌리기' }).click();
      await expect(page.locator('.undobar[role="alert"]')).toContainText(
        `사진 12장의 이름표를 되돌리지 못했습니다. 한 장도 바뀌지 않았습니다. ${reason}`,
      );
      await shot(page, 'i-undo-refused');
      expect(await facts(id)).toEqual(moved);
      await page.getByRole('button', { name: '되돌리기' }).click();
      await expect(page.getByText('사진 12장의 이름표를 되돌렸습니다.')).toBeVisible();
      expect(await facts(id)).toEqual(before);
    });

    test('되돌리기의 답을 받지 못하면 되돌렸다고도 못 했다고도 하지 않는다', async ({ page }) => {
      const id = await project('답이 없는 되돌리기', ['긁힘', '양품'], 12);
      const before = await facts(id);
      await moveAllToGood(page, id);
      // 서버는 되돌렸지만 답은 오지 않는다.
      await page.route(
        '**/photos/move/undo',
        async (route) => {
          await route.fetch();
          await route.abort();
        },
        { times: 1 },
      );
      await page.getByRole('button', { name: '되돌리기' }).click();
      const bar = page.locator('.undobar[role="alert"]');
      await expect(bar).toContainText(
        '되돌리기의 결과를 받지 못했습니다. 사진의 이름표를 확인하십시오.',
      );
      await expect(bar.getByRole('button', { name: '되돌리기' })).toHaveCount(0);
      await expect(page.getByRole('region', { name: /^이름표 없음/ })).toContainText('12장');
      await shot(page, 'i-undo-unknown');
      expect(await facts(id)).toEqual(before);
    });

    test('여러 장을 옮기기 전에 가져온 이름표가 다른 사진의 수와 아직 없는 이름표를 말한다', async ({
      page,
    }) => {
      const id = await project('섞인 이름표', ['긁힘', '양품'], 9);
      await importLabels(
        id,
        ['긁힘', '긁힘', '이물'].map((name, n) => ({
          path: `${name}/${title(20 + n)}`,
          buffer: detectionImage(20 + n, true).buffer,
        })),
      );
      const before = await facts(id);
      await page.goto(`/p/${id}/data`);
      await expect(page.getByRole('note').filter({ hasText: '가져온 이름표가' })).toContainText(
        '이 화면에 아직 없는 이름표: 이물. 이름표를 추가한 뒤 옮기십시오.',
      );
      await shot(page, 'i-missing-kind');
      await page.getByRole('button', { name: "'이름표 없음' 칸 사진 전체 선택" }).click();
      await page
        .getByRole('region', { name: '선택한 사진' })
        .getByRole('button', { name: '→ 긁힘' })
        .click();
      const question = page.getByRole('alertdialog');
      await expect(question).toContainText("사진 12장을 '긁힘'으로 옮깁니다.");
      await expect(question).toContainText('1장은 가져온 이름표가 다릅니다. 옮기면 지워집니다.');
      await shot(page, 'i-differing');
      await question.getByRole('button', { name: '취소' }).click();
      expect(await facts(id)).toEqual(before);
    });

    test('열째 종류에는 숫자 키가 없다고 말한다', async ({ page }) => {
      const id = await project(
        '종류 아홉 개',
        Array.from({ length: 9 }, (_, i) => `종류${i + 1}`),
        3,
      );
      await open(page, id, 0);
      await addKind(id, '열째');
      await page.keyboard.press('9');
      await expect(opened(page)).toHaveText(title(1));
      await expect(lightbox(page)).toContainText(
        "새 종류 '열째'가 추가되었습니다. 단축키는 9개까지이므로 이 종류에는 없습니다.",
      );
      await shot(page, 'i-tenth-kind');
      expect((await labels(id))[title(0)]).toBe('종류9');
    });

    test('다른 사람과 엇갈리면 어느 사진이 무슨 이름표로 바뀌었는지 말한다', async ({ page }) => {
      const id = await project('엇갈린 저장', ['긁힘', '양품', '이물'], 70);
      const listed = await rows(id);
      const other = (n: number, label: string) => {
        const photo = listed.find((p) => p.name === title(n))!;
        return api(`/projects/${id}/photos/move`, {
          ids: [photo.id],
          label,
          revisions: { [photo.id]: photo.revision },
        });
      };
      await open(page, id, 40);
      await other(40, '양품');
      await page.keyboard.press('1');
      const panel = page.getByRole('alert').filter({ hasText: '보관한 변경 사항' });
      await expect(panel).toContainText(
        `${title(40)} · 그사이 '양품'으로 바뀌었습니다. 전에는 이름표가 없었습니다.`,
      );
      await expect(panel).toBeFocused();
      await uncovered(panel);
      expect((await labels(id))[title(40)]).toBe('양품');
      await shot(page, 'j-conflict');
      await panel.getByRole('button', { name: '변경 취소' }).click();

      // 여러 장을 옮길 때는 바뀐 사진만 말한다.
      for (const n of [4, 5, 6])
        await page.getByRole('button', { name: title(n), exact: true }).click();
      await other(5, '이물');
      await page
        .getByRole('region', { name: '선택한 사진' })
        .getByRole('button', { name: '→ 긁힘' })
        .click();
      await expect(panel).toContainText(
        `${title(5)} · 그사이 '이물'로 바뀌었습니다. 전에는 이름표가 없었습니다.`,
      );
      await expect(panel).not.toContainText(title(4));
      await expect(panel).not.toContainText(title(6));
      await uncovered(panel);
      await shot(page, 'j-conflict-several');
      expect(await labels(id)).toMatchObject({ [title(4)]: null, [title(5)]: '이물' });
    });

    test('다른 사람이 옮긴 사진이 칸의 첫 쪽에 없어도 그 이름표를 말한다', async ({ page }) => {
      const id = await project('첫 쪽 밖의 사진', ['긁힘', '양품'], 70);
      const listed = await rows(id);
      const move = (some: Row[]) =>
        api(`/projects/${id}/photos/move`, {
          ids: some.map((p) => p.id),
          label: '양품',
          revisions: Object.fromEntries(some.map((p) => [p.id, p.revision])),
        });
      const late = listed.at(-1)!;
      await move(listed.slice(0, 65));
      await page.goto(`/p/${id}/data`);
      await page.getByRole('button', { name: `${late.name} 크게 보기` }).click();
      await expect(kind(page, '긁힘')).toBeEnabled();
      await move([late]);
      await page.keyboard.press('1');
      await expect(page.getByRole('alert').filter({ hasText: '보관한 변경 사항' })).toContainText(
        `${late.name} · 그사이 '양품'으로 바뀌었습니다. 전에는 이름표가 없었습니다.`,
      );
      expect((await labels(id))[late.name]).toBe('양품');
    });

    test('엇갈린 뒤 지금 이름표를 읽지 못한 사진은 그 수를 말한다', async ({ page }) => {
      const id = await project('읽지 못한 사진', ['긁힘', '양품'], 70);
      const listed = await rows(id);
      const move = (some: Row[]) =>
        api(`/projects/${id}/photos/move`, {
          ids: some.map((p) => p.id),
          label: '양품',
          revisions: Object.fromEntries(some.map((p) => [p.id, p.revision])),
        });
      const late = listed.slice(65);
      await move(listed.slice(0, 65));
      await page.goto(`/p/${id}/data`);
      const conflict = async (some: Row[]) => {
        for (const p of some)
          await page.getByRole('button', { name: new RegExp(`^${p.name}(,|$)`) }).click();
        await move(some);
        await page
          .getByRole('region', { name: '선택한 사진' })
          .getByRole('button', { name: '→ 긁힘' })
          .click();
      };
      const panel = page.getByRole('alert').filter({ hasText: '보관한 변경 사항' });
      // 넷이 모두 첫 쪽 밖으로 갔다: 셋은 이름을, 하나는 수를 말한다.
      await conflict(late.slice(0, 4));
      await expect(panel).toContainText('지금 이름표를 확인하지 못한 사진이 1장 더 있습니다.');
      for (const p of late.slice(0, 3))
        await expect(panel).toContainText(`${p.name} · 그사이 '양품'으로 바뀌었습니다.`);
      await expect(panel).not.toContainText(late[3]!.name);
      await uncovered(panel);
      await shot(page, 'j-conflict-unknown');
      await panel.getByRole('button', { name: '변경 취소' }).click();
      await expect(panel).toHaveCount(0);

      // 따로 읽는 일이 실패하면 이름을 말하지 못한 까닭을 말한다.
      await page.route('**/photos?photoId=*', (route) =>
        route.fulfill({ status: 500, json: { code: 'internal', message: '' } }),
      );
      await conflict(late.slice(4));
      await expect(panel).toContainText('지금 이름표를 확인하지 못한 사진이 1장 있습니다.');
      await expect(panel).not.toContainText('그사이');
      expect((await labels(id))[late[4]!.name]).toBe('양품');
    });

    test("'선택한 N장 이동' 단추의 이름은 칸마다 다르다", async ({ page }) => {
      const id = await project('칸마다의 단추', ['긁힘', '양품', '이물'], 4);
      await page.goto(`/p/${id}/data`);
      for (const n of [0, 1, 2])
        await page.getByRole('button', { name: title(n), exact: true }).click();
      const buttons = page.locator('.bin-head button').filter({ hasText: '선택한 3장 이동' });
      await expect(buttons).toHaveCount(3);
      for (const name of ["'긁힘'으로", "'양품'으로", "'이물'로"])
        await expect(
          page.getByRole('button', { name: `선택한 3장을 ${name} 이동`, exact: true }),
        ).toHaveCount(1);
      await shot(page, 'k-move-selected');
      await page.getByRole('button', { name: "선택한 3장을 '이물'로 이동", exact: true }).click();
      await expect
        .poll(() => labels(id))
        .toEqual({ [title(0)]: '이물', [title(1)]: '이물', [title(2)]: '이물', [title(3)]: null });
    });

    test('사진이 없는 첫 화면은 서버의 폴더에서도 가져올 수 있다고 말한다', async ({ page }) => {
      const id = await project('서버의 폴더', ['긁힘', '양품'], 0);
      const root = join(process.env.MV_E2E_INSPECT_IN!, '..', '..', 'folders-e2e');
      mkdirSync(root, { recursive: true });
      const name = `분류 사진 ${viewport.width}`;
      const input = mkdtempSync(join(root, 'board-'));
      let registered: string | undefined;
      try {
        const folder = join(input, '긁힘');
        mkdirSync(folder);
        writeFileSync(join(folder, title(0)), detectionImage(0, true).buffer);
        const added = await api<{ id: string }>('/server/inspection-folders', { name, input });
        registered = added.id;
        await page.goto(`/p/${id}/data`);
        await expect(page.locator('#dropzone')).toContainText(
          '사진이 서버에 등록된 폴더에 있으면 올리지 않고 그 폴더를 고를 수 있습니다.',
        );
        await shot(page, 'l-empty');
        await page.getByRole('button', { name: '이름표가 있는 폴더 가져오기' }).click();
        const drawer = page.getByRole('dialog');
        await drawer.getByLabel('서버에 등록된 폴더').selectOption(name);
        await shot(page, 'l-server-folder');
        await drawer.getByRole('button', { name: /미리보기/ }).click();
        await drawer
          .getByRole('button', { name: /가져오기/ })
          .last()
          .click();
        await expect
          .poll(async () => (await rows(id)).map((p) => p.pendingLabel))
          .toEqual(['긁힘']);
      } finally {
        try {
          if (registered)
            await api(`/server/inspection-folders/${registered}`, undefined, 'DELETE');
        } finally {
          rmSync(input, { recursive: true, force: true });
        }
      }
    });
  });

test('열린 사진에서 다른 사람이 바꾼 이름표를 본 뒤에만 다시 붙인다', async ({ page }) => {
  const id = await project('열린 이름표', ['긁힘', '양품', '점'], 1);
  await open(page, id, 0);
  await page.keyboard.press('1');
  await expect(lightbox(page).locator('.lb-stayed')).toBeVisible();
  const p = (await rows(id))[0]!;
  await api(`/projects/${id}/photos/move`, {
    ids: [p.id],
    label: '양품',
    revisions: { [p.id]: p.revision },
  });
  await page.evaluate(() => {
    window.dispatchEvent(new Event('offline'));
    window.dispatchEvent(new Event('online'));
  });
  await expect(lightbox(page).locator('.lb-caption')).toHaveText('양품');
  await page.keyboard.press('3');
  await expect(lightbox(page)).toContainText('이름표가 방금 바뀌어');
  expect((await labels(id))[title(0)]).toBe('양품');
  await waitForMarks(page);
  await page.keyboard.press('3');
  await expect.poll(async () => (await labels(id))[title(0)]).toBe('점');
});
