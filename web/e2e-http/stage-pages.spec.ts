import { expect, test, type Page } from '@playwright/test';
import { png } from './images';
import { OPENED, OPENED_PREFIX } from './opened';
import {
  api,
  backend,
  fixture,
  seedDetection,
  token,
  SHORT_DETECTOR,
  trainFast,
  until,
} from './site-helpers';

/**
 * 진짜 백엔드의 검토 화면이 사진 보기의 값을 쓰는 방식 (여는 안내, 합격 앞의 안내, 확정 기록의 seen).
 * 이름표 기준 가장 작은 불량은 학습 뒤에 박스 크기를 바꿔 정한다. 사진은 모두 시험이 만든 합성 PNG다.
 */

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const PART = '사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오.';
const ORIGINAL = '원본을 보지 못했습니다. ‘다시 받기’를 누르면 원본을 다시 받습니다.';
const AGAIN =
  '그래도 양품이 확실할 때만 Enter 키를 누르거나 ‘합격으로 확정’ 단추를 한 번 더 누르십시오.';
const UNSEEN = '가장 작은 불량이 보이지 않는 크기';
const REDUCED = /^\d+(\.\d)?%로 줄여 표시$/;

type Seen = Record<string, unknown> & {
  scale: number;
  fittedScale: number;
  largestScale: number;
  shareSeenAtNeededScale: number | null;
  shareSeenAtScale: number;
  betweenPressesMs: number | null;
};

let project = '';
let model = '';
let seed = 0;

/** 밝은 배경의 부품 한 개. 불량은 없고, 사진마다 바이트가 다르다 (같은 사진은 앞 판정을 이어받는다). */
function photo(width: number, height: number): Buffer {
  const n = ++seed;
  const mark = { x: 40 + n * 24, y: 40 };
  return png(
    width,
    (x, y) => {
      if (x >= mark.x && x < mark.x + 12 && y >= mark.y && y < mark.y + 12) return [200, 202, 204];
      if (x % 256 === 0 || y % 256 === 0) return [216, 218, 216];
      return [226, 227, 225];
    },
    height,
  );
}

/** 사진들을 검사해 {이름: 번호}를 돌려준다 */
async function inspect(files: Record<string, Buffer>) {
  const form = new FormData();
  for (const [name, data] of Object.entries(files))
    form.append('files', new Blob([new Uint8Array(data)]), name);
  const res = await fetch(
    `${backend()}/api/v2/projects/${project}/models/${model}/inspections/upload`,
    { method: 'POST', headers: { 'X-Vision-Token': token() }, body: form },
  );
  expect(res.ok).toBeTruthy();
  const { id: run } = (await res.json()) as { id: string };
  await until(
    '검사',
    () => api<{ state: string }>(`/projects/${project}/inspections/${run}`),
    (r) => ['completed', 'aborted', 'failed', 'needs_review'].includes(r.state),
    300_000,
  );
  const { items } = await api<{ items: { id: number; name: string }[] }>(
    `/projects/${project}/inspections/${run}/photos?limit=100`,
  );
  return { run, ids: new Map(items.map((row) => [row.name, row.id])) };
}

type Run = Awaited<ReturnType<typeof inspect>>;

async function open(page: Page, run: Run, name: string) {
  await page.goto(`/p/${project}/operate/inspect/${run.run}`);
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page
    .locator('table.run-table tbody tr')
    .filter({ hasText: name })
    .getByRole('button')
    .first()
    .click();
  await expect(page.locator('.review .review-side .name')).toHaveText(name);
  await ready(page);
}

const ready = (page: Page) => page.locator('.review[data-confirm-photo]').waitFor();
const armed = (page: Page) => page.locator('.review .decide-armed');
/** 도구 막대의 한 줄 (사진마다 지금 배율로 셈한다) */
const note = (page: Page) => page.locator('.zs-toolbar .sight-note');
const said = (page: Page) => note(page).locator('[role="status"]');
const mark = (page: Page) => page.locator('.sight-mark');
const zoom = async (page: Page) =>
  Number(await page.locator('.review .zs-viewport').getAttribute('data-zoom'));
const stage = (page: Page) => page.locator('.review .zs');

async function last(run: Run, name: string) {
  const { items } = await api<{
    items: { decisionId: string; overrideHistory: { decision: string; seen?: Seen }[] }[];
  }>(`/projects/${project}/decisions?limit=500`);
  return items
    .find((row) => row.decisionId === `${run.run}-${run.ids.get(name)}`)
    ?.overrideHistory.at(-1);
}
/** 화면이 저장했다고 말한 뒤 서버의 기록을 읽는다 */
async function recorded(run: Run, name: string, decision: 'OK' | 'NG') {
  await expect.poll(async () => (await last(run, name))?.decision).toBe(decision);
  const { seen } = (await last(run, name))!;
  expect(seen).toBeDefined();
  return seen!;
}
/** 0.4초 뒤까지 아무것도 기록되지 않았다 */
async function nothing(page: Page, run: Run, name: string) {
  await expect(page.locator('.review .review-side .name')).toHaveText(name);
  expect(await last(run, name)).toBeUndefined();
}

/** 원본 조각을 받지 못하게 한다. 돌려준 함수로 다시 받게 한다. */
async function blockTiles(page: Page) {
  let blocked = true;
  await page.route(/\/view\/\d+\/\d+\/\d+\.jpg/, (route) =>
    blocked ? route.abort() : route.continue(),
  );
  return () => {
    blocked = false;
  };
}
const enlarge = async (page: Page) => {
  await page.keyboard.press('Shift+0');
  await expect.poll(() => zoom(page)).toBeCloseTo(1, 2);
  await page.waitForTimeout(600);
};

/**
 * 이름표 기준 가장 작은 불량을 짧은 변이 pixels인 박스로 바꾼다 (null: 이름표로는 크기를 모른다).
 * 모델이 놓친 불량 사진은 혼자서 양품으로 바꾸거나 위치를 옮길 수 없다. 그래서 불량 사진은 확인을 풀어 재는 대상에서
 * 빼고, 불량이 없는 사진 한 장(마지막 사진)에만 박스를 그리거나 지운다.
 */
async function label(pixels: number | null) {
  type Row = { id: string; name: string; revision: number; reviewed: boolean; boxes: object[] };
  const { items } = await api<{ items: Row[] }>(`/projects/${project}/photos?limit=500`);
  const save = (row: Row, reviewed: boolean, boxes: object[]) =>
    api(
      `/projects/${project}/photos/${row.id}/annotation`,
      { revision: row.revision, reviewed, boxes },
      'PUT',
    );
  const drawn = items.find((row) => row.name === 'part-039.png')!;
  for (const row of items) if (row !== drawn && row.boxes.length) await save(row, false, row.boxes);
  await save(
    drawn,
    true,
    pixels ? [{ id: 'size', cls: '긁힘', x: 20, y: 20, w: 60, h: pixels }] : [],
  );
}
const state = (pixels: number | null) =>
  api(`/projects/${project}/smallest-defect`, { pixels }, 'PUT');
/** 서버가 새 크기를 답할 때까지 (답은 만든 시간의 몇 배 동안 다시 쓰인다) */
const known = (pixels: number | null) =>
  until(
    `가장 작은 불량 ${pixels}`,
    () => api<{ pixels: number | null }>(`/projects/${project}/smallest-defect`),
    (r) => r.pixels === pixels,
    20_000,
  );

test.beforeAll(async () => {
  // 기능을 연 서버에서 도는 라인 확인은 이 프로젝트를 쓰지 않는다. 쓰지 않을 학습에 십여 분을 들이지 않는다.
  if (test.info().project.name.startsWith(OPENED_PREFIX)) return;
  // 이 학습은 4코어 CPU에서 757초가 걸린 적이 있다. trainFast가 진행 중인 학습을 기다리는 2,400초보다 먼저 끊지 않는다.
  test.setTimeout(2_700_000);
  project = (await seedDetection('e2e 사진을 본 만큼', 40, 28)).id;
  model = await trainFast(project, SHORT_DETECTOR);
});

test('여는 안내: 가장 작은 불량의 크기와 사진 크기에 따라 한 번 말하고 표시를 남긴다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const run = await inspect({
    'large-a.png': photo(5000, 4000),
    'large-b.png': photo(5000, 4000),
    'small.png': photo(1600, 1200),
  });

  await label(40);
  await known(40);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    // 1,600×1,200의 40px은 맞춤에서도 12 브라우저 픽셀을 넘는다
    await open(page, run, 'small.png');
    await expect.poll(() => zoom(page)).toBeGreaterThan(0.3);
    await page.waitForTimeout(500);
    await expect(note(page)).toHaveCount(0);
    await expect(mark(page)).toHaveCount(0);
  }

  await label(3);
  await known(3);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await open(page, run, 'large-a.png');
    await expect(said(page)).toHaveText(UNSEEN);
    await expect(mark(page)).toHaveText(/^400%로 확대\s*G$/);
    const fitted = await zoom(page);
    await page.keyboard.press('g');
    await expect.poll(() => zoom(page)).toBeCloseTo(4, 2);
    await page.keyboard.press('0');
    await expect.poll(() => zoom(page)).toBeCloseTo(fitted, 3);
    // 안내는 사진마다 그 사진의 크기로 말한다. 사진은 맞춤으로 열리고 L이 마지막 배율을 돌려준다.
    await page.keyboard.press(']');
    if ((await page.locator('.review .review-side .name').innerText()) !== 'large-b.png')
      await page.keyboard.press(']');
    await ready(page);
    if ((await page.locator('.review .review-side .name').innerText()) === 'large-b.png') {
      await expect(said(page)).toHaveText(UNSEEN);
      expect(await zoom(page)).toBeLessThan(0.3);
      await page.keyboard.press('l');
      await expect.poll(() => zoom(page)).toBeCloseTo(4, 2);
    }
  }

  await label(null);
  await known(null);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await open(page, run, 'large-a.png');
    await expect(said(page)).toHaveText(REDUCED);
    await expect(note(page).getByRole('link')).toHaveAttribute(
      'title',
      '찾아야 하는 가장 작은 불량의 크기는 프로젝트 설정에서 정합니다.',
    );
    await note(page)
      .getByRole('button', { name: /^100%로 확대/ })
      .click();
    await expect.poll(() => zoom(page)).toBeCloseTo(1, 3);
    await expect(mark(page)).toBeVisible();
  }

  // 안내의 링크는 설정 카드가 다 보이는 곳으로 간다
  await page.setViewportSize(SIZES[0]!);
  await open(page, run, 'large-a.png');
  await note(page).getByRole('link', { name: '불량 크기 설정' }).click();
  const card = page.locator('#smallest-defect');
  await expect(card).toBeInViewport({ ratio: 1 });
  await page.waitForTimeout(1_500);
  await expect(card).toBeInViewport({ ratio: 1 });
  // 화면 위에 붙은 머리글이 카드의 제목을 덮지 않는다
  const title = card.getByRole('heading', { name: '찾아야 하는 가장 작은 불량 크기' });
  expect(
    await title.evaluate((e) => {
      const { left, top } = e.getBoundingClientRect();
      return e.contains(document.elementFromPoint(left + 4, top + 2));
    }),
  ).toBe(true);

  await state(4);
  await known(4);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await open(page, run, 'large-a.png');
    await expect(said(page)).toHaveText(UNSEEN);
    await expect(note(page).getByRole('button', { name: /^300%로 확대/ })).toBeVisible();
  }
});

for (const size of SIZES)
  test(`합격 앞의 안내와 기록 ${size.width}×${size.height}`, async ({ page }) => {
    test.setTimeout(900_000);
    await page.setViewportSize(size);
    await label(null);
    await state(4);
    await known(4);
    const names = [
      ...['corner', 'every-part', 'fitted', 'lost', 'came', 'no-size', 'both'],
      ...['reject-part', 'reject-lost', 'reject-armed'],
    ].map((name) => `${name}.png`);
    const run = await inspect(Object.fromEntries(names.map((name) => [name, photo(2400, 1800)])));
    const window = { windowWidth: size.width, windowHeight: size.height, devicePixelRatio: 1 };

    await test.step('한 구석만 확대해 본 합격은 두 번째 누름에 기록한다', async () => {
      await open(page, run, 'corner.png');
      await enlarge(page);
      await page.keyboard.press('p');
      await expect(armed(page)).toContainText(PART);
      await expect(armed(page)).not.toContainText('원본을 보지 못했습니다');
      await page.waitForTimeout(500);
      await nothing(page, run, 'corner.png');
      await page.keyboard.press('Enter');
      const seen = await recorded(run, 'corner.png', 'OK');
      expect(seen).toMatchObject({
        ...window,
        neededScale: 3,
        shareSeenAtNeededScale: 0,
        passWithoutEnlargement: true,
        originalNotSeen: null,
        adjusted: false,
      });
      expect(seen.reasons).toContain('part');
      expect(seen.scale).toBeCloseTo(1, 2);
      expect(seen.fittedScale).toBeLessThan(0.6);
      expect(seen.largestScale).toBeGreaterThanOrEqual(seen.scale);
      expect(seen.shareSeenAtScale).toBeGreaterThan(0);
      expect(seen.shareSeenAtScale).toBeLessThan(1);
      expect(seen.betweenPressesMs).toBeGreaterThanOrEqual(400);
    });

    await test.step('모든 부분을 본 합격과 맞춤에서 본 합격은 그 사유로 묻지 않는다', async () => {
      await open(page, run, 'every-part.png');
      await enlarge(page);
      for (let i = 0; i < 40; i++) {
        if ((await stage(page).getAttribute('data-part-never-seen')) === 'false') break;
        await page.keyboard.press('n');
        await page.waitForTimeout(900);
      }
      await expect(stage(page)).toHaveAttribute('data-part-never-seen', 'false');
      const presses = await passed(page, run, 'every-part.png', [PART, ORIGINAL]);
      const seen = await recorded(run, 'every-part.png', 'OK');
      expect(seen.reasons).toEqual(presses);
      expect(seen.shareSeenAtScale).toBe(1);

      await open(page, run, 'fitted.png');
      const plain = await passed(page, run, 'fitted.png', [PART, ORIGINAL]);
      const whole = await recorded(run, 'fitted.png', 'OK');
      expect(whole).toMatchObject({ reasons: plain, passWithoutEnlargement: true });
      expect(whole.scale).toBeCloseTo(whole.fittedScale, 5);
      if (!plain.length) expect(whole.betweenPressesMs).toBeNull();
    });

    await test.step('원본이 오지 않으면 맞춤에서도 묻고, 다시 받으면 묻지 않는다', async () => {
      const allow = await blockTiles(page);
      await open(page, run, 'lost.png');
      await enlarge(page);
      await page.keyboard.press('0');
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', 'not-loaded');
      await ready(page);
      await page.keyboard.press('p');
      await expect(armed(page)).toContainText(ORIGINAL);
      await expect(armed(page)).not.toContainText('사진의 일부만');
      await page.waitForTimeout(500);
      await nothing(page, run, 'lost.png');
      await page.keyboard.press('Enter');
      const seen = await recorded(run, 'lost.png', 'OK');
      expect(seen.originalNotSeen).toBe('not-loaded');
      expect(seen.reasons).toContain('original');

      await open(page, run, 'came.png');
      await enlarge(page);
      await page.keyboard.press('0');
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', 'not-loaded');
      allow();
      await page.getByRole('button', { name: '다시 받기' }).click();
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', '', { timeout: 30_000 });
      const reasons = await passed(page, run, 'came.png', [PART, ORIGINAL]);
      const came = await recorded(run, 'came.png', 'OK');
      expect(came).toMatchObject({ originalNotSeen: null, reasons });
      await page.unrouteAll({ behavior: 'wait' });
    });

    await test.step('원본 크기를 받지 못하면 묻고, 화면의 다시 받기로 받는다', async () => {
      let refuse = true;
      await page.route(/\/photos\/\d+\/view$/, (route) =>
        refuse ? route.fulfill({ status: 503, body: '{}' }) : route.continue(),
      );
      await open(page, run, 'no-size.png');
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', 'size-unknown');
      await page.keyboard.press('p');
      await expect(armed(page)).toContainText(ORIGINAL);
      await nothing(page, run, 'no-size.png');
      refuse = false;
      await page.getByRole('button', { name: '다시 받기' }).click();
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', '', { timeout: 30_000 });
      const reasons = await passed(page, run, 'no-size.png', [PART, ORIGINAL]);
      expect(await recorded(run, 'no-size.png', 'OK')).toMatchObject({
        originalNotSeen: null,
        reasons,
      });
      await page.unrouteAll({ behavior: 'wait' });
    });

    await test.step('두 사유는 한 안내에서 말하고 두 번에 기록한다', async () => {
      await blockTiles(page);
      await open(page, run, 'both.png');
      await enlarge(page);
      await expect(stage(page)).toHaveAttribute('data-original-not-seen', 'not-loaded');
      await page.keyboard.press('p');
      await expect(armed(page)).toHaveCount(1);
      await expect(armed(page)).toContainText(`${PART} ${ORIGINAL}`);
      expect((await armed(page).innerText()).match(/한 번 더 누르십시오/g)).toHaveLength(1);
      await page.waitForTimeout(500);
      await nothing(page, run, 'both.png');
      await page.keyboard.press('Enter');
      const seen = await recorded(run, 'both.png', 'OK');
      expect(seen.reasons).toEqual(expect.arrayContaining(['part', 'original']));
    });

    await test.step('불합격은 언제나 한 번에 기록한다', async () => {
      await open(page, run, 'reject-lost.png');
      await enlarge(page);
      await page.keyboard.press('f');
      expect(await recorded(run, 'reject-lost.png', 'NG')).toMatchObject({
        originalNotSeen: 'not-loaded',
        passWithoutEnlargement: null,
        betweenPressesMs: null,
        reasons: [],
      });
      await page.unrouteAll({ behavior: 'wait' });
      await open(page, run, 'reject-part.png');
      await enlarge(page);
      await page.keyboard.press('f');
      expect((await recorded(run, 'reject-part.png', 'NG')).reasons).toEqual([]);
      await open(page, run, 'reject-armed.png');
      await enlarge(page);
      await page.keyboard.press('p');
      await expect(armed(page)).toBeVisible();
      await page.keyboard.press('f');
      expect((await recorded(run, 'reject-armed.png', 'NG')).reasons).toContain('part');
    });
  });

/** 기다리는 합격이 사진을 움직인 뒤에도 남는지 볼 때의 횟수와 사진의 수 */
const TRIES = 8;
const PHOTOS = 1;
/** 한 사진에서 해 볼 횟수: N이 마지막 부분을 지나 맞춤으로 돌아가기 전에 다음 사진으로 간다 */
const PER_PHOTO = 12;
/**
 * 사진 칸의 크기가 달라지는 사이에 사진을 움직이고 P를 누르는 여러 차례. 칸이 달라지면 N의 차례가 처음부터라 같은 자리에
 * 머물 수 있으므로 방향키로 움직인다. 창이 30픽셀 낮아지면 칸이 잠깐 창 밖으로 나가 그것만으로 기다림이 끝나므로,
 * 한 번씩 달라지는 차례에서는 창을 높인다. 차례마다 처음 크기로 돌아와 시작한다.
 */
const MOVES: [
  string,
  { width: number; height: number }[],
  (page: Page, n: number) => Promise<void>,
][] = [
  [
    '안내대로 N을 누른 바로 뒤 (도구 막대의 줄 수가 달라지던 폭)',
    [
      { width: 1093, height: 614 },
      { width: 1140, height: 700 },
    ],
    async (page, n) => {
      await page.keyboard.press('n');
      await page.waitForTimeout(170 + (n % 14) * 10);
    },
  ],
  [
    '칸이 한 번 달라지고 0.2초 안에 움직인 뒤',
    [
      { width: 1093, height: 614 },
      { width: 1366, height: 768 },
    ],
    async (page, n) => {
      await resize(page, 30);
      await page.waitForTimeout([0, 30, 80, 150][n % 4]!);
      await page.keyboard.press(n % 2 ? 'ArrowLeft' : 'ArrowRight');
      await page.waitForTimeout([10, 60, 150, 250][Math.floor(n / 4) % 4]!);
    },
  ],
  [
    '칸이 두 번 달라지고 그때마다 움직인 뒤',
    [
      { width: 1093, height: 614 },
      { width: 1366, height: 768 },
    ],
    async (page, n) => {
      for (const key of ['ArrowRight', 'ArrowDown']) {
        await resize(page, 30);
        await page.waitForTimeout([0, 30, 80, 150][n % 4]!);
        await page.keyboard.press(key);
        await page.waitForTimeout([10, 60, 150][Math.floor(n / 4) % 3]!);
      }
    },
  ],
  [
    '창의 가장자리를 끄는 동안 여러 번 움직인 뒤',
    [
      { width: 1093, height: 614 },
      { width: 1366, height: 768 },
    ],
    async (page, n) => {
      for (let step = 1; step <= 24; step++) {
        await resize(page, n % 2 ? 6 : -6);
        if (step % 4 === 0) await page.keyboard.press(n % 2 ? 'ArrowLeft' : 'ArrowRight');
        await page.waitForTimeout(20);
      }
    },
  ],
];
const resize = async (page: Page, by: number) => {
  const { width, height } = page.viewportSize()!;
  await page.setViewportSize({ width, height: height + by });
};
for (const [what, sizes, between] of MOVES)
  for (const size of sizes)
    test(`${what}에는 합격을 다시 묻는다 ${size.width}×${size.height}`, async ({ page }) => {
      test.setTimeout(900_000);
      const names = Array.from({ length: PHOTOS }, (_, i) => `moved-${i}.png`);
      const run = await inspect(Object.fromEntries(names.map((name) => [name, photo(3000, 2400)])));
      await page.setViewportSize(size);
      const name = page.locator('.review .review-side .name');
      let recorded = 0;
      let left = 0;
      for (let n = 0; n < TRIES; n++) {
        if (page.viewportSize()!.height !== size.height) {
          await page.setViewportSize(size);
          await page.waitForTimeout(400);
        }
        if (left === 0) {
          await open(page, run, names.shift()!);
          await enlarge(page);
          left = PER_PHOTO;
        }
        // 앞의 차례에서 다시 물은 누름이 이번 차례의 첫 누름이다: N은 늘 아직 받지 않은 자리로 간다.
        // 그 누름이 칸이 달라진 바로 뒤라 받지 않은 것이면 여기서 누른다.
        if ((await armed(page).count()) === 0) {
          await ready(page);
          await page.keyboard.press('p');
        }
        await expect(armed(page)).toContainText(PART);
        await page.waitForTimeout(800);
        const before = await name.innerText();
        await between(page, n);
        await page.keyboard.press('Enter');
        await page.waitForTimeout(500);
        left -= 1;
        if ((await name.count()) && (await name.innerText()) === before) continue;
        recorded += 1;
        left = 0;
      }
      console.log(`${what} ${size.width}×${size.height}: ${recorded}/${TRIES}`);
      expect(recorded).toBe(0);
    });

for (const size of [{ width: 1093, height: 614 }, { width: 1140, height: 700 }, ...SIZES])
  test(`N을 스무 번 누르는 동안 사진 칸의 높이가 그대로다 ${size.width}×${size.height}`, async ({
    page,
  }) => {
    test.setTimeout(300_000);
    const run = await inspect({ 'steady.png': photo(3000, 2400) });
    await page.setViewportSize(size);
    // 조각이 조금 늦게 오는 서버처럼: 받는 중이라는 말이 나왔다 사라지는 것을 놓치지 않는다
    await page.route(/\/view\/\d+\/\d+\/\d+\.jpg/, async (route) => {
      await new Promise((done) => setTimeout(done, 80));
      await route.continue();
    });
    await open(page, run, 'steady.png');
    await enlarge(page);
    await page.locator('.review .zs-viewport').evaluate((frame) => {
      const seen = { heights: [] as number[], loading: 0 };
      Object.assign(window, { steady: seen });
      const look = () => {
        const { height } = frame.getBoundingClientRect();
        if (seen.heights.at(-1) !== height) seen.heights.push(height);
        if (document.querySelector('.review .zs-original')) seen.loading += 1;
        requestAnimationFrame(look);
      };
      look();
    });
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('n');
      await page.waitForTimeout(400);
    }
    const seen = await page.evaluate(
      () => (window as unknown as { steady: { heights: number[]; loading: number } }).steady,
    );
    console.log(`${size.width}×${size.height}`, JSON.stringify(seen));
    expect(seen.loading).toBeGreaterThan(0);
    expect(seen.heights).toHaveLength(1);
    await page.unrouteAll({ behavior: 'wait' });
  });

test.describe('브라우저 배율 50%', () => {
  // 1366×768 화면에서 브라우저 배율을 50%로 두면 창은 2732×1536 브라우저 픽셀이고 장치 픽셀 비는 0.5다
  test.use({ viewport: { width: 2732, height: 1536 }, deviceScaleFactor: 0.5 });

  test('도구 막대의 배율이 필요한 배율에 이르면 확대 없이 합격이 아니고, 맞춤에서 한 번에 기록한다', async ({
    page,
  }) => {
    test.setTimeout(900_000);
    await label(null);
    await state(4);
    await known(4);
    const run = await inspect({ 'half.png': photo(2400, 1800) });
    await open(page, run, 'half.png');
    const percent = async () => parseFloat(await page.locator('.review .zs-zoom').innerText());
    // 사람이 보는 것은 도구 막대의 글자뿐이다: 300%(4px인 불량이 12px)가 될 때까지 +를 누른다
    for (let i = 0; i < 20 && (await percent()) < 300; i++) {
      await page.keyboard.press('+');
      await page.waitForTimeout(100);
    }
    expect(await percent()).toBeGreaterThanOrEqual(300);
    await page.waitForTimeout(1_000);
    await page.keyboard.press('0');
    await page.waitForTimeout(300);
    const reasons = await passed(page, run, 'half.png', [PART, ORIGINAL]);
    const seen = await recorded(run, 'half.png', 'OK');
    expect(seen).toMatchObject({
      devicePixelRatio: 0.5,
      neededScale: 3,
      passWithoutEnlargement: false,
      originalNotSeen: null,
      reasons,
    });
    expect(seen.largestScale).toBeGreaterThanOrEqual(3 - 1e-6);
    expect(seen.shareSeenAtNeededScale).toBeGreaterThan(0);
  });
});

test('필요한 배율이 1%로 떨어지지 않으면 올려 말하고, 그 수에 이르면 충분하다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  await label(null);
  await state(11);
  await known(11);
  const run = await inspect({ 'eleven.png': photo(2400, 1800) });
  await open(page, run, 'eleven.png');
  // 12 ÷ 11 = 109.09%: 109%라고 말하면 그 배율에 이르러도 모자란다
  await note(page)
    .getByRole('button', { name: /^110%로 확대/ })
    .click();
  await expect(page.locator('.review .zs-zoom')).toHaveText('110%');
  await page.waitForTimeout(1_000);
  await page.keyboard.press('0');
  await page.waitForTimeout(300);
  await passed(page, run, 'eleven.png', [PART, ORIGINAL]);
  const seen = await recorded(run, 'eleven.png', 'OK');
  expect(seen).toMatchObject({ neededScale: 1.1, passWithoutEnlargement: false });
  expect(seen.shareSeenAtNeededScale).toBeGreaterThan(0);
});

/**
 * 합격을 누른다. 모델의 판단 때문에 묻는 사진이면 한 번 더 누르되, 안내에 absent의 말이 없어야 한다.
 * 안내가 말한 사유의 이름을 돌려준다.
 */
async function passed(page: Page, run: Run, name: string, absent: string[]) {
  await ready(page);
  await page.keyboard.press('p');
  await page.waitForTimeout(600);
  if (!(await armed(page).count())) return [];
  const said = await armed(page).innerText();
  for (const text of absent) expect(said).not.toContain(text);
  expect(said).not.toContain(AGAIN);
  await nothing(page, run, name);
  await page.keyboard.press('Enter');
  return ['judgement'];
}

test(
  '라인 확인: 일부만 보았으면 늘 묻는 안내에 그 사유를 더하고, 두 번에 기록한다',
  {
    tag: OPENED,
  },
  async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: 'e2e 라인에서 본 만큼',
      task: 'classification',
    });
    const [first] = JSON.parse(await fixture('line_review_fixture', id, '1')) as [string];
    await page.goto(`/p/${id}/operate/inspect/line/${first}`);
    await ready64(page);
    for (let i = 0; i < 4; i++) await page.keyboard.press('+');
    await page.keyboard.press('p');
    await expect(armed(page)).toHaveCount(1);
    await expect(armed(page)).toContainText(PART);
    await expect(armed(page)).toContainText('라인 재검은 모델의 판단을 표시하지 않으므로');
    await page.waitForTimeout(500);
    await page.keyboard.press('Enter');
    await expect(page.locator('.decide-status')).toContainText('합격으로 확정했습니다.');
    const { items } = await api<{ items: { overrideHistory: Record<string, unknown>[] }[] }>(
      `/projects/${id}/decisions`,
    );
    // 본 만큼은 검사 사진과 같이 그 판정의 기록에 남는다
    expect(items[0]!.overrideHistory.at(-1)).toMatchObject({
      decision: 'OK',
      seen: { reasons: expect.arrayContaining(['part']), overlayOn: false },
    });
  },
);
const ready64 = (page: Page) =>
  expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
