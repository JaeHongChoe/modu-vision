import { expect, test, type Page } from '@playwright/test';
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

for (const viewport of SIZES)
  test.describe(`${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });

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
  });
