import { expect, test, type Page } from '@playwright/test';
import { api, detectionImage, upload } from './site-helpers';
import type { SmartProposal } from '../src/api/generated';

/**
 * 보조 도구의 순서: 제안을 만든 뒤 사진의 표시가 바뀐 때, 제안이 늦는 때, 엔진이 답하지 않는 때.
 * 제안과 '이 서버에 어떤 엔진이 있는가'의 답을 시험이 정하므로 전용 엔진이 없어도 돈다. 이름표는 실제 서버의 것이다.
 */
type Task = 'detection' | 'segmentation';
interface Item {
  id: string;
  name: string;
  revision: number;
  boxes?: { id: string }[];
}
const photos = async (project: string) =>
  (await api<{ items: Item[] }>(`/projects/${project}/photos`)).items;

async function open(name: string, task: Task = 'detection') {
  const { id } = await api<{ id: string }>('/projects', { task, name });
  for (const label of ['긁힘', '찍힘']) await api(`/projects/${id}/labels`, { name: label });
  await upload(id, [
    { name: 'a.png', ...detectionImage(1, true) },
    { name: 'b.png', ...detectionImage(2, true) },
  ]);
  const items = await photos(id);
  const first = items.find((p) => p.name === 'a.png')!;
  const now = async () => (await photos(id)).find((p) => p.id === first.id)!;
  /** 다른 창에서 이 사진의 표시를 저장한다 */
  const save = async () =>
    task === 'detection'
      ? api(
          `/projects/${id}/photos/${first.id}/annotation`,
          {
            revision: (await now()).revision,
            reviewed: false,
            boxes: [{ id: 'hand', cls: '긁힘', x: 100, y: 60, w: 30, h: 20 }],
          },
          'PUT',
        )
      : api(
          `/projects/${id}/photos/${first.id}/mask`,
          {
            revision: (await now()).revision,
            reviewed: false,
            base: 'current',
            strokes: [
              {
                kind: 'rectangle',
                cls: '긁힘',
                points: [
                  [100, 60],
                  [130, 80],
                ],
              },
            ],
          },
          'PUT',
        );
  return { id, first, now, save };
}

const proposalOf = (revision: number, over: Partial<SmartProposal> = {}): SmartProposal => ({
  id: 'p' + revision,
  revision,
  digest: '',
  maskPng: '',
  polygons: [
    [
      [46, 34],
      [86, 34],
      [86, 48],
      [46, 48],
    ],
  ],
  tightBox: [46, 34, 40, 14],
  rotatedBox: [],
  score: 0.9,
  replaces: [],
  ...over,
});

/** 엔진이 있는 서버처럼 답한다. 제안은 사진마다 하나이고, 지금 표시로 만들지 않은 제안의 채택은 서버처럼 거절한다. */
async function engine(page: Page, project: string, device: 'cpu' | 'cuda' = 'cpu') {
  const stored = new Map<string, SmartProposal>();
  const seen: string[] = [];
  const state = {
    stored,
    seen,
    /** 제안을 만드는 데 걸리는 시간. 시험이 끝낸다. */
    wait: Promise.resolve(),
    replaces: [] as string[],
    /** 서버가 채택을 받기 바로 전에 일어나는 일 */
    beforeAccept: async () => {},
  };
  await page.route('**/label-drafts/engines', async (route) => {
    const response = await route.fetch();
    const engines = await response.json();
    await route.fulfill({
      response,
      json: { ...engines, outline: { ...engines.outline, engine: 'sam', device } },
    });
  });
  await page.route('**/smart-proposal**', async (route) => {
    const [, photo, id] = /photos\/([^/]+)\/smart-proposal(?:\/([^/?]+))?/.exec(
      route.request().url(),
    )!;
    const item = async () => (await photos(project)).find((p) => p.id === photo)!;
    const refuse = (status: number, code: string) =>
      route.fulfill({ status, json: { code, message: code } });
    if (route.request().method() === 'GET')
      return route.fulfill({ json: stored.get(photo!) ?? null });
    if (!id) {
      const { revision } = await item();
      seen.push('prompt');
      await state.wait;
      if ((await item()).revision !== revision) return refuse(409, 'revision_conflict');
      stored.set(photo!, proposalOf(revision, { replaces: state.replaces }));
      return route.fulfill({ json: stored.get(photo!) }).catch(() => undefined);
    }
    const { action } = route.request().postDataJSON() as { action: string };
    const proposal = stored.get(photo!);
    if (proposal?.id !== id) return refuse(404, 'not_found');
    if (action === 'accept') await state.beforeAccept();
    const { revision } = await item();
    if (action === 'accept' && proposal!.revision !== revision)
      return refuse(409, 'revision_conflict');
    seen.push(action);
    stored.delete(photo!);
    // 이 파일의 시험은 채택을 기대하지 않는다. 채택이 오면 seen에 남는다.
    return route.fulfill({ json: { revision } });
  });
  return state;
}

const toggleOf = (page: Page) => page.getByRole('button', { name: '보조 도구' });
/** 표시가 있는 사진의 단추 이름에는 표시의 수가 이어진다 */
const thumb = (page: Page, name: string) =>
  page.getByRole('button', { name: new RegExp('^' + name.replace('.', '\\.')) });
const assistStage = (page: Page) => page.getByRole('group', { name: '불량 제안 영역' });
const gone = (page: Page) => page.getByText(/이 사진의 표시가 바뀌어 앞서 만든 제안은/);
const acceptOf = (page: Page) => page.getByRole('button', { name: '채택 A', exact: true });

// 시험이 끝날 때 화면이 묻고 있던 것은 답하지 않아도 된다.
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }));

async function on(page: Page, name: string) {
  await expect(thumb(page, name)).toHaveAttribute('aria-pressed', 'true');
}

/** 앞서 남긴 제안: 사진을 연 뒤 보조 도구를 켜면 먼저 읽힌다 */
for (const task of ['detection', 'segmentation'] as const) {
  test(`제안을 남기고 손으로 그린 뒤에도 보조 도구를 켠 채 다음 사진으로 갈 수 있다 (${task})`, async ({
    page,
  }) => {
    const { id, first, save } = await open('지난 제안 ' + task, task);
    const state = await engine(page, id);
    state.stored.set(first.id, proposalOf(first.revision));
    await save();
    await page.goto(`/p/${id}/data`);
    if (task === 'detection') await expect(page.locator('.stage button.box')).toHaveCount(1);
    await expect(toggleOf(page)).toBeEnabled();
    await toggleOf(page).click();
    // 한 번 알리고, 채택할 것으로 내놓지 않으며, 서버에서도 거둔다.
    await expect(gone(page)).toBeVisible();
    await expect(acceptOf(page)).toBeDisabled();
    await expect.poll(() => state.seen).toEqual(['reject']);
    await thumb(page, 'b.png').click();
    await on(page, 'b.png');
    // 도착한 사진에서 떠난 사진의 이름과 함께 알리고, 시간이 지나도 다음 동작까지 남는다.
    const told = page.getByText(/^a\.png: 사진의 표시가 바뀌어/);
    await expect(told).toBeVisible();
    await expect(gone(page)).toHaveCount(0);
    await page.waitForTimeout(4000);
    await expect(told).toBeVisible();
    await page.keyboard.press('[');
    await on(page, 'a.png');
    await expect(told).toHaveCount(0);
    await expect(page.getByText(/첫 제안은/)).toBeVisible();
    await expect(gone(page)).toHaveCount(0);
    expect(state.seen).toEqual(['reject']);
  });

  test(`제안을 보는 동안 다른 사람이 저장하면 채택하지 않고 다음 사진으로 간다 (${task})`, async ({
    page,
  }) => {
    const { id, first, now, save } = await open('다른 사람의 저장 ' + task, task);
    const state = await engine(page, id);
    state.stored.set(first.id, proposalOf(first.revision));
    await page.goto(`/p/${id}/data`);
    await expect(toggleOf(page)).toBeEnabled();
    await toggleOf(page).click();
    await expect(acceptOf(page)).toBeEnabled();
    // 이 화면이 알기 전에 저장된다. 서버가 채택을 거절해야 안다.
    state.beforeAccept = async () => void (await save());
    await thumb(page, 'b.png').click();
    await on(page, 'b.png');
    await expect(page.getByText(/^a\.png: 사진의 표시가 바뀌어/)).toBeVisible();
    await expect.poll(() => state.seen).toEqual(['reject']);
    expect((await now()).revision).toBe(first.revision + 1);
  });
}

test('제안을 보는 동안 다른 사람이 저장한 뒤 채택을 누르면 그 사람의 표시를 보이고 제안을 거둔다', async ({
  page,
}) => {
  const { id, first, now, save } = await open('저장 뒤 채택');
  const state = await engine(page, id);
  state.stored.set(first.id, proposalOf(first.revision));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(assistStage(page).locator('.proposal')).toBeVisible();
  state.beforeAccept = async () => void (await save());
  await acceptOf(page).click();
  await expect(gone(page)).toBeVisible();
  await expect(assistStage(page).locator('.proposal')).toHaveCount(0);
  // 새 위치를 바로 그릴 수 있다.
  await expect.poll(() => state.seen).toEqual(['reject']);
  await assistStage(page).click();
  await expect(assistStage(page).locator('.proposal')).toBeVisible();
  await expect(gone(page)).toHaveCount(0);
  await assistStage(page).press('r');
  await expect(assistStage(page).locator('.proposal')).toHaveCount(0);
  await toggleOf(page).click();
  await expect(page.locator('.stage button.box')).toHaveCount(1);
  expect((await now()).boxes?.map((b) => b.id)).toEqual(['hand']);
  expect(state.seen).toEqual(['reject', 'prompt', 'reject']);
});

test('다른 사람의 저장으로 거둔 뒤 새로 온 제안은 바뀔 종류를 말하고, 사진을 옮기면 채택한다', async ({
  page,
}) => {
  const { id, first, save } = await open('거둔 뒤의 새 제안', 'segmentation');
  const state = await engine(page, id);
  state.stored.set(first.id, proposalOf(first.revision));
  await page.goto(`/p/${id}/data`);
  await expect(toggleOf(page)).toBeEnabled();
  await toggleOf(page).click();
  await expect(acceptOf(page)).toBeEnabled();
  await page.keyboard.press('2');
  // 다음 자리를 끌면 앞 제안을 채택하려다 거절되고, 새 제안은 다른 사람이 칠한 긁힘과 겹친다.
  let saved = false;
  state.beforeAccept = async () => {
    if (!saved) await save();
    saved = true;
  };
  state.replaces = ['긁힘'];
  const s = (await assistStage(page).boundingBox())!;
  await page.mouse.move(s.x + s.width * 0.3, s.y + s.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(s.x + s.width * 0.6, s.y + s.height * 0.6, { steps: 4 });
  await page.mouse.up();
  await expect.poll(() => state.seen).toEqual(['reject', 'prompt']);
  await expect(acceptOf(page)).toBeEnabled();
  await expect(gone(page)).toHaveCount(0);
  await expect(
    page.getByText('채택하거나 사진을 옮기면 ‘긁힘’ 영역과 겹친 부분이 ‘찍힘’ 영역으로 바뀝니다.', {
      exact: true,
    }),
  ).toBeVisible();
  await thumb(page, 'b.png').click();
  await on(page, 'b.png');
  await expect.poll(() => state.seen).toEqual(['reject', 'prompt', 'accept']);
});

test('제안을 보다가 도구를 끄고 직접 그린 뒤 다시 켜면 앞 제안을 거두었다고 말한다', async ({
  page,
}) => {
  const { id, first, now } = await open('끈 사이에 거둔 제안');
  const state = await engine(page, id);
  state.stored.set(first.id, proposalOf(first.revision));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(acceptOf(page)).toBeEnabled();
  await toggleOf(page).click();
  const stage = page.locator('.det-main .stage');
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  await stage.scrollIntoViewIfNeeded();
  const area = (await stage.boundingBox())!;
  await page.mouse.move(area.x + area.width * 0.6, area.y + area.height * 0.6);
  await page.mouse.down();
  await page.mouse.move(area.x + area.width * 0.8, area.y + area.height * 0.8, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => (await now()).boxes?.length).toBe(1);
  await expect.poll(() => state.seen).toEqual(['reject']);
  await toggleOf(page).click();
  await expect(gone(page)).toBeVisible();
  await expect(acceptOf(page)).toBeDisabled();
  // 읽고 도구를 껐다 켜면 끝난 말이다.
  await toggleOf(page).click();
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await expect(gone(page)).toHaveCount(0);
});

test('제안을 기다리는 동안 보조 도구를 끄고 직접 표시할 수 있다', async ({ page }) => {
  const { id, now } = await open('늦은 엔진');
  const state = await engine(page, id);
  let release = () => {};
  state.wait = new Promise<void>((resolve) => (release = resolve));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await assistStage(page).click();
  await expect(page.getByText('제안을 확인하고 있습니다.')).toBeVisible();
  await expect(toggleOf(page)).toBeEnabled();
  await toggleOf(page).click();
  const stage = page.locator('.det-main .stage');
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  await stage.scrollIntoViewIfNeeded();
  const area = (await stage.boundingBox())!;
  await page.mouse.move(area.x + area.width * 0.6, area.y + area.height * 0.6);
  await page.mouse.down();
  await page.mouse.move(area.x + area.width * 0.8, area.y + area.height * 0.8, { steps: 4 });
  await page.mouse.up();
  await expect(page.locator('.stage button.box')).toHaveCount(1);
  await expect.poll(async () => (await now()).boxes?.length).toBe(1);
  // 늦은 답은 손으로 그린 표시를 바꾸지 않고, 도구를 다시 켜도 채택할 제안이 없다.
  const answer = page.waitForResponse((r) => r.url().endsWith('/smart-proposal'));
  release();
  expect((await answer).status()).toBe(409);
  await expect(page.locator('.stage button.box')).toHaveCount(1);
  await expect(toggleOf(page)).toBeEnabled();
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await expect(acceptOf(page)).toBeDisabled();
});

test('도구를 끈 뒤 늦게 온 제안은 보이지 않고, 도구를 다시 켜면 보인다', async ({ page }) => {
  const { id, first, now } = await open('끈 뒤의 답');
  const state = await engine(page, id);
  let release = () => {};
  state.wait = new Promise<void>((resolve) => (release = resolve));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await assistStage(page).click();
  await expect(page.getByText('제안을 확인하고 있습니다.')).toBeVisible();
  await toggleOf(page).click();
  const answer = page.waitForResponse((r) => r.url().endsWith('/smart-proposal'));
  release();
  await (await answer).finished();
  await expect(toggleOf(page)).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('.stage .proposal')).toHaveCount(0);
  expect(await now()).toMatchObject({ revision: first.revision });
  await toggleOf(page).click();
  await expect(assistStage(page).locator('.proposal')).toBeVisible();
  await expect(acceptOf(page)).toBeEnabled();
  expect(state.seen).toEqual(['prompt']);
});

test('제안이 오기 전에 사진을 옮기면 채택하지 않았다고 알리고, 돌아오면 그 제안이 보인다', async ({
  page,
}) => {
  const { id } = await open('떠난 뒤의 답');
  const state = await engine(page, id);
  let release = () => {};
  state.wait = new Promise<void>((resolve) => (release = resolve));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await assistStage(page).click();
  await expect(page.getByText('제안을 확인하고 있습니다.')).toBeVisible();
  await thumb(page, 'b.png').click();
  await on(page, 'b.png');
  await expect(page.getByText(/^a\.png: 제안을 채택하지 않고/)).toBeVisible();
  const answer = page.waitForResponse((r) => r.url().endsWith('/smart-proposal'));
  release();
  await (await answer).finished();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await expect(assistStage(page).locator('.proposal')).toHaveCount(0);
  await expect(acceptOf(page)).toBeDisabled();
  await thumb(page, 'a.png').click();
  await on(page, 'a.png');
  await expect(assistStage(page).locator('.proposal')).toBeVisible();
  await expect(acceptOf(page)).toBeEnabled();
  expect(state.seen).toEqual(['prompt']);
});

test('제안이 5초 안에 오지 않으면 도구를 끄고 직접 표시할 수 있다고 알린다', async ({ page }) => {
  const { id } = await open('5초 뒤');
  const state = await engine(page, id);
  let release = () => {};
  state.wait = new Promise<void>((resolve) => (release = resolve));
  await page.goto(`/p/${id}/data`);
  await toggleOf(page).click();
  await expect(page.getByText(/첫 제안은/)).toBeVisible();
  await assistStage(page).click();
  const asked = Date.now();
  await expect(page.getByText('제안을 확인하고 있습니다.')).toBeVisible();
  const late = page.getByText(/^제안이 늦어지고 있습니다\./);
  await expect(late).toBeVisible({ timeout: 8000 });
  expect(Date.now() - asked).toBeGreaterThan(4500);
  release();
  await expect(assistStage(page).locator('.proposal')).toBeVisible();
  await expect(late).toHaveCount(0);
});

test('영역 제안이 다른 종류의 영역과 겹치면 채택하기 전에 알린다', async ({ page }) => {
  const { id, first, now, save } = await open('겹친 영역', 'segmentation');
  await save();
  const state = await engine(page, id);
  const { revision } = await now();
  state.stored.set(first.id, proposalOf(revision, { replaces: ['긁힘'] }));
  await page.goto(`/p/${id}/data`);
  await expect(toggleOf(page)).toBeEnabled();
  await toggleOf(page).click();
  // 같은 종류의 영역에 더하는 것은 바꾸는 것이 아니다.
  await expect(page.getByText(/점을 눌러 영역을 더합니다/)).toBeVisible();
  await page.keyboard.press('2');
  await expect(
    page.getByText('채택하거나 사진을 옮기면 ‘긁힘’ 영역과 겹친 부분이 ‘찍힘’ 영역으로 바뀝니다.', {
      exact: true,
    }),
  ).toBeVisible();
});

for (const device of ['cpu', 'cuda'] as const)
  test(`CPU라서 느리다는 문장은 엔진이 CPU를 쓸 때만 보인다 (${device})`, async ({ page }) => {
    const { id } = await open('장치 ' + device);
    await engine(page, id, device);
    await page.goto(`/p/${id}/data`);
    const known = page.waitForResponse((r) => r.url().endsWith('/label-drafts/engines'));
    await toggleOf(page).click();
    await (await known).finished();
    await expect(page.getByText(/첫 제안은/)).toBeVisible();
    await expect(page.getByText(/대략 그린 박스로/)).toBeVisible();
    await expect(page.getByText(/CPU(를 사용해|로 추론하면) 제안을 만드는 데/)).toHaveCount(
      device === 'cpu' ? 1 : 0,
    );
  });
