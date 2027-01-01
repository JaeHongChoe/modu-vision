import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { withdrawal as W } from '../src/messages';
import { overview } from '../src/messages.operation';
import { login, send } from './two-people';
import { COPY } from './withdrawn';

const M = overview.passCopy;
const row = (photoId: number) => ({
  run: 'b'.repeat(32),
  photoId,
  name: `sample-${photoId}.png`,
  folder: 'input',
  at: '2026-12-20T12:00:00Z',
  state: 'waiting',
  place: '합격' as string | null,
  target: '불합격' as string | null,
  inPassFolder: true,
  warnsPhoto: true,
});
type Row = ReturnType<typeof row>;
const many = (count: number) => Array.from({ length: count }, (_, i) => row(i + 1));
/** 서버처럼 한 목록에서 수와 한 쪽을 만든다. */
const part = (all: Row[], offset: number) => ({
  missing: 0,
  waiting: all.filter((item) => item.state === 'waiting').length,
  released: all.filter((item) => item.state === 'released').length,
  inPassFolder: all.length,
  warnsPhoto: all.length,
  items: all.slice(offset, offset + 20),
  next: offset + 20 < all.length ? offset + 20 : null,
});
const rows = (page: Page) => page.locator('.pass-copies li');

/** 현황과 뒤 목록을 준비한 프로젝트의 운영 현황을 열고, 있는 목록을 모두 편다. */
async function open(
  page: Page,
  first: () => object,
  later: (offset: number) => object | null,
  counts: number[],
) {
  await page.clock.install();
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const made = await send(page, '/projects', 'POST', {
    name: '뒷장 대조 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(made.status).toBe(201);
  const id = made.value.id as string;
  const at = `**/api/v2/projects/${id}/operations-status`;
  await page.route(at, (route) =>
    route.fulfill({
      json: {
        activeModelId: null,
        watches: [],
        lineKeys: [],
        failedAlerts: [],
        passCopyWarning: COPY,
        passCopyIssues: first(),
      },
    }),
  );
  await page.route(at + '/pass-copies?*', (route) => {
    const answer = later(Number(new URL(route.request().url()).searchParams.get('offset')));
    return answer ? route.fulfill({ json: answer }) : route.abort('failed');
  });
  await page.goto(`/p/${id}/operate`);
  for (const count of counts) {
    await page.getByRole('button', { name: M.next }).click();
    await expect(rows(page)).toHaveCount(count);
  }
  return id;
}

test('WP27 뒤 목록을 다시 읽지 못해도 새 첫 목록이 알린 직접 꺼낼 사본과 그 지시가 보인다', async ({
  page,
}) => {
  test.fail(true, 'WP27 새 첫 목록을 받고도 뒤 목록을 읽을 때까지 그 행과 지시를 감춥니다.');
  let all = many(61);
  let fail = false;
  await open(
    page,
    () => part(all, 0),
    (offset) => (fail ? null : part(all, offset)),
    [40],
  );
  // 사람만 꺼낼 수 있는 사본이 새로 생겼다. 서버는 그런 사본을 첫 목록의 맨 앞에 싣는다.
  all = [{ ...row(99), state: 'released', place: null, target: null }, ...all];
  fail = true;
  await page.clock.runFor(16_000);
  const notice = page.locator('.pass-copies');
  await expect(notice.getByText(/뒤 목록을 다시 읽지 못해/)).toBeVisible();
  await expect(notice).toContainText(M.released(1));
  await expect(rows(page).filter({ hasText: 'sample-99.png' })).toHaveCount(1);
});

test('WP28 다시 읽는 사이에 사본 하나가 옮겨져도 편 범위와 고른 뒷줄의 초점이 남는다', async ({
  page,
}) => {
  test.fail(true, 'WP28 뒤 목록이 맞지 않으면 편 범위가 스무 행으로 줄고 초점이 없어집니다.');
  let all = many(61);
  let moving = false;
  let after = 0;
  await open(
    page,
    () => {
      if (all.length === 60) after++;
      return part(all, 0);
    },
    (offset) => {
      // 현황의 답과 뒤 목록의 물음 사이에 서버가 3번 사본을 옮겼다.
      if (moving) all = many(61).filter((item) => item.photoId !== 3);
      return part(all, offset);
    },
    [40, 60, 61],
  );
  const link = rows(page).filter({ hasText: 'sample-45.png' }).getByRole('link', { name: M.link });
  await link.focus();
  await expect(link).toBeFocused();
  moving = true;
  await page.clock.runFor(16_000);
  await expect.poll(() => after).toBeGreaterThan(0);
  await expect(rows(page)).toHaveCount(60);
  await expect(link).toBeFocused({ timeout: 2_000 });
});

test('WP29 운영 현황을 떠난 뒤 첫 목록이 바뀌어도 틀이 끝나지 않는 확인 중으로 남지 않는다', async ({
  page,
}) => {
  test.fail(true, 'WP29 뒤 목록을 다시 읽는 화면이 없어 바꾸는 중이라는 상태가 끝나지 않습니다.');
  const all = many(21);
  let moved = 0;
  let reads = 0;
  const id = await open(
    page,
    () => {
      reads++;
      return { ...part(all, 0), moved };
    },
    (offset) => ({ ...part(all, offset), moved }),
    [21],
  );
  const run = (letter: string) => ({
    id: letter.repeat(32),
    modelId: 'm',
    mode: 'inspection',
    classes: ['OK', 'NG'],
    state: 'completed',
    total: 2,
    processed: 2,
    counts: { OK: 2 },
    reviewCount: 0,
    createdAt: '2026-12-20T12:00:00Z',
    folder: null,
    uploadedCount: 2,
    policyRevision: 'x',
    policy: null,
    passCopyWarning: COPY,
  });
  // 현황의 수에 들지 않은 두 검사에 경고가 있어 수를 정할 수 없다.
  await page.route(`**/api/v2/projects/${id}/inspections?*`, (route) =>
    route.fulfill({ json: { items: [run('c'), run('d')], unreadable: [], nextCursor: null } }),
  );
  await page.evaluate((to) => {
    history.pushState({}, '', to);
    dispatchEvent(new PopStateEvent('popstate', { state: {} }));
  }, `/p/${id}/operate/inspect`);
  const frame = page.locator('.project-warnings');
  const told = frame.getByText(W.everyList).or(frame.getByText(W.firstList));
  const turn = async () => {
    const before = reads;
    await page.clock.runFor(31_000);
    await expect.poll(() => reads).toBeGreaterThan(before);
  };
  await turn();
  await expect(told).toBeVisible();
  moved = 1;
  for (let i = 0; i < 3; i++) await turn();
  await expect(frame.locator('b')).not.toHaveText(W.project(null));
  await expect(told).toBeVisible();
});
