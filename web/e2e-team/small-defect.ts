import { expect, type Browser, type Locator, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { png } from '../e2e-http/images';
import { importPhotos, login, secondPerson, send } from './two-people';

/**
 * 큰 사진의 작은 불량을 두 사람이 확인하는 시험의 공통 도구. 사진은 시험이 만든 4,900×3,700 합성 PNG이고 불량은
 * 12픽셀이다. MV_SECONDLABEL_SHOTS에 폴더를 주면 화면을 남긴다.
 */
export const WIDTH = 4900;
export const HEIGHT = 3700;
export const DEFECT = { x: 3300, y: 2400, w: 12, h: 12 };
export const BOX = { cls: '긁힘', ...DEFECT };
export type Spot = typeof DEFECT;
export const inside = (x: number, y: number, r: Spot = DEFECT) =>
  x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h;
// 바탕의 무늬는 자리마다 달라, 윤곽이나 채우기가 덮으면 픽셀이 달라진다.
const drawn = new Map<string, Buffer>();
/** spots를 주면 그 자리에도 같은 불량을 그린다 */
export const plate = (spots: readonly Spot[] = []) => {
  const key = JSON.stringify(spots);
  const made =
    drawn.get(key) ??
    png(
      WIDTH,
      (x, y) => {
        if (inside(x, y) || spots.some((spot) => inside(x, y, spot)))
          return (x + y) % 3 ? [58, 50, 46] : [86, 72, 60];
        const tone = 176 + (((x >> 5) + (y >> 5)) % 4) * 6;
        return [tone, tone + 2, tone + 4];
      },
      HEIGHT,
    );
  drawn.set(key, made);
  return made;
};

export const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
] as const;

export type Task = 'detection' | 'segmentation';

/** 표시를 넣은 사진 한 장의 프로젝트. first는 관리자가 확인한 표시다. */
export async function plateProject(
  page: Page,
  userId: string,
  task: Task,
  first: (typeof BOX)[],
  percent: number,
  {
    labels = ['긁힘'],
    spots = [],
    confirmed = true,
  }: {
    labels?: string[];
    spots?: Spot[];
    /** false면 표시도 확인도 없는 사진 */ confirmed?: boolean;
  } = {},
) {
  const name = '작은 불량 ' + randomBytes(4).toString('hex');
  const created = await send(page, '/projects', 'POST', { name, task });
  expect(created.status).toBe(201);
  const id: string = created.value.id;
  const project = '/projects/' + id;
  for (const label of labels)
    expect((await send(page, project + '/labels', 'POST', { name: label })).status).toBeLessThan(
      300,
    );
  expect(
    (await send(page, project + '/access/assignment', 'PUT', { userId, role: 'labeller' })).status,
  ).toBe(200);
  expect(
    (await send(page, project + '/review/settings', 'PUT', { secondCheckPercent: percent })).status,
  ).toBe(200);
  await importPhotos(page, id, [{ name: 'plate.png', data: plate(spots) }]);
  const [photo] = (await send(page, project + '/photos')).value.items;
  if (!confirmed) return { name, id, project, photo: photo.id as string };
  const saved =
    task === 'detection'
      ? await send(page, `${project}/photos/${photo.id}/annotation`, 'PUT', {
          revision: photo.revision,
          reviewed: true,
          boxes: first.map((b, i) => ({ id: 'b' + i, ...b })),
        })
      : await send(page, `${project}/photos/${photo.id}/mask`, 'PUT', {
          revision: photo.revision,
          reviewed: true,
          base: 'empty',
          strokes: first.map((b) => ({
            kind: 'rectangle',
            cls: b.cls,
            points: [
              [b.x, b.y],
              [b.x + b.w, b.y + b.h],
            ],
          })),
        });
  expect(saved.status, JSON.stringify(saved.value)).toBe(200);
  return { name, id, project, photo: photo.id as string };
}

export type Plate = Awaited<ReturnType<typeof plateProject>>;
export const stored = async (page: Page, plate: Plate) =>
  (await send(page, plate.project + '/photos')).value.items[0];

/** 오늘의 목록을 끝까지 펼친다. 다른 시험이 남긴 일이 많으면 처음 다섯 줄에 들지 않는다 */
async function wholeLists(page: Page) {
  await expect(page.locator('.queue-row').first()).toBeVisible();
  const more = page.getByRole('button', { name: /목록 모두 보기/ });
  while (await more.count()) await more.first().click();
}

/** 오늘에서 그 프로젝트의 줄을 찾는다 */
export async function todayRow(page: Page, section: string, name: string) {
  await page.goto('/');
  await wholeLists(page);
  return page.locator(`section[aria-labelledby="${section}"] .queue-row`).filter({ hasText: name });
}

/** 오늘에서 그 프로젝트의 확인을 맡아 연다 */
export async function claim(page: Page, name: string, kind: RegExp) {
  await page.goto('/');
  // 확인할 일이 한 종류뿐이면 종류 고르기가 나오지 않는다
  const kinds = page.getByRole('radio', { name: kind });
  await expect(page.locator('.queue-row').first()).toBeVisible();
  if (await kinds.count()) await kinds.check({ force: true });
  await wholeLists(page);
  await page
    .locator('.queue-row', { hasText: name })
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
}

export const viewport = (page: Page) => page.locator('.zs-viewport');
export const zoom = async (page: Page) => Number(await viewport(page).getAttribute('data-zoom'));

/** 원본 픽셀 자리의 화면 좌표 */
export async function onScreen(page: Page, x: number, y: number) {
  const content = (await page.locator('.zs-content').boundingBox())!;
  const scale = content.width / WIDTH;
  return { x: content.x + x * scale, y: content.y + y * scale, scale };
}

/** 표시 안쪽 픽셀만 찍는다 (표시한 사각형보다 조금도 넓지 않게) */
export async function defectPixels(page: Page) {
  const from = await onScreen(page, DEFECT.x, DEFECT.y);
  const to = await onScreen(page, DEFECT.x + DEFECT.w, DEFECT.y + DEFECT.h);
  const x = Math.ceil(from.x);
  const y = Math.ceil(from.y);
  // 원본 해상도가 두 그림 사이에 들어오면 덮은 것이 없어도 픽셀이 달라진다
  await expect(page.getByText(/^(사진을|원본 해상도를) 불러오는 중…$/)).toHaveCount(0);
  // 포인터와 읽는 값이 그림에 남지 않게 한다
  await page.mouse.move(2, 2);
  return page.screenshot({
    clip: { x, y, width: Math.floor(to.x) - x, height: Math.floor(to.y) - y },
  });
}

/** 불량 자리로 확대한다: 포인터 자리를 중심으로 휠을 굴린다 */
export async function zoomToDefect(page: Page, atLeast: number) {
  await page.getByRole('button', { name: '맞춤', exact: true }).click();
  for (let i = 0; i < 40 && (await zoom(page)) < atLeast; i++) {
    const at = await onScreen(page, DEFECT.x + 6, DEFECT.y + 6);
    await page.mouse.move(at.x, at.y);
    const before = await viewport(page).getAttribute('data-zoom');
    await page.mouse.wheel(0, -240);
    await expect(viewport(page)).not.toHaveAttribute('data-zoom', before!);
  }
}

export async function drag(page: Page, from: [number, number], to: [number, number]) {
  const a = await onScreen(page, ...from);
  const b = await onScreen(page, ...to);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move(b.x, b.y, { steps: 6 });
  await page.mouse.up();
}

export const capture = async (page: Page, name: string, loading = false) => {
  const dir = process.env.MV_SECONDLABEL_SHOTS;
  if (!dir) return;
  if (!loading)
    await expect(page.getByText(/^(사진을|원본 해상도를) 불러오는 중…$/)).toHaveCount(0);
  await page.screenshot({ path: `${dir}/${page.viewportSize()!.width}-${name}.png` });
};

export const plain = async (button: Locator) => {
  await expect(button).toBeVisible();
  await expect(button).not.toHaveClass(/primary/);
};

export async function twoPeople(
  page: Page,
  browser: Browser,
  size: (typeof SIZES)[number],
  errors: string[],
) {
  page.on('pageerror', (e) => errors.push(e.message));
  await page.setViewportSize(size);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const people = await secondPerson(page, browser);
  await people.second.setViewportSize(size);
  people.second.on('pageerror', (e) => errors.push(e.message));
  return people;
}

/** 다른 사람이 표시한 사진을 열고, 표시 없이 100%로 본 뒤 제출한다 */
export async function submitEmpty(second: Page) {
  const submit = second.getByRole('button', { name: '내 표시 제출' });
  await expect(submit).toBeEnabled();
  await second.getByRole('button', { name: '100%', exact: true }).click();
  // 원본 해상도를 받은 뒤에야 100%로 본 것이다
  await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
  await submit.click();
  const ask = second.getByRole('alertdialog');
  await expect(ask).toContainText('표시한 불량이 없습니다. 이 사진을 불량 없음으로 제출합니다.');
  await ask.getByRole('button', { name: '제출' }).click();
  await expect(second.getByRole('heading', { level: 1 })).toHaveText('종류별 일치 점수');
}
