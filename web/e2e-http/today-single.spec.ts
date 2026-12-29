import { expect, test } from '@playwright/test';
import { partImage } from './images';
import {
  api,
  call,
  requirePassCandidates,
  trainFast,
  until,
  upload,
  uploadGoodAndBad,
} from './site-helpers';
import { confirmKey } from '../e2e/confirm';

test('오늘은 장수와 먼저 열 사진을 한 번에 읽고, 그 사진부터 확인한다', async ({ page }) => {
  const name = '교대 전 확인 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  const base = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 240 }, (_, i) => ({
      name: `표면-${i}.png`,
      buffer: partImage(1700 + i, i % 2 === 0),
    })),
  );
  const list = await api<{ items: { photoName: string }[] }>(base + '/review');
  expect(list.items).toHaveLength(100);
  const requests: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith(base + '/review')) requests.push(url.search);
  });
  await page.goto('/');
  const section = page.getByRole('region', { name: '이름표 확인' });
  await expect(section).toHaveAttribute('aria-busy', 'false');
  const row = section.locator('.queue-row', { hasText: name });
  if (!(await row.isVisible()))
    await section.getByRole('button', { name: /목록 모두 보기/ }).click();
  await expect(row).toContainText('240건');
  expect(requests).toHaveLength(1);
  await row.getByRole('button', { name: /확인 시작/ }).click();
  await expect(page.getByRole('dialog').locator('.lb-title')).toContainText(
    list.items[0]!.photoName,
  );
});

// 혼자 쓰는 설치(팀 로그인 없음)에서는 맡을 사람이 없다. 오늘의 재검 확인은 '맡기' 없이
// 바로 확인을 시작하고, 확인 화면에도 맡기 막대가 없다.
test('혼자 쓰는 설치의 재검 확인은 맡지 않고 바로 시작한다', async ({ page }) => {
  test.setTimeout(600_000);
  const name = '혼자 재검 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  const base = `/projects/${id}`;
  await uploadGoodAndBad(id);
  const model = await trainFast(id);
  // 두 검사에 재검이 남으려면 검사마다 합격 후보가 있어야 한다.
  await requirePassCandidates(id, model, {
    '첫 검사의 양품': partImage(701, false),
    '두 번째 검사의 양품': partImage(811, false),
  });
  const form = new FormData();
  for (let i = 0; i < 6; i++)
    form.append('files', new Blob([new Uint8Array(partImage(700 + i, i % 2 === 0))]), `r${i}.png`);
  const start = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const done = await until(
    '검사',
    () =>
      api<{ processed: number; state: string; reviewCount: number }>(
        `${base}/inspections/${start.body.id}`,
      ),
    (r) => r.processed === 6 && r.state !== 'running' && r.state !== 'accepted',
  );

  expect(done.reviewCount).toBeGreaterThan(0);
  const queue = page.getByRole('region', { name: '재검 확인' });
  const row = queue.locator('.queue-row', { hasText: name });
  const openToday = async (total = done.reviewCount) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
    await expect(page.getByRole('region', { name: '이어하기' })).toHaveAttribute(
      'aria-busy',
      'false',
    );
    if (!(await row.isVisible())) {
      // 이전 검사로 다섯 줄이 찼으면 비운영 검사는 '모두 보기' 안에 있다.
      const more = queue.getByRole('button', { name: /^재검 확인 목록 모두 보기/ });
      await expect(more).toHaveAttribute('aria-expanded', 'false');
      await more.click();
      await expect(queue.getByRole('button', { name: '처음 5개만 보기' })).toHaveAttribute(
        'aria-expanded',
        'true',
      );
    }
    await expect(row).toContainText(`${total}장`);
    await expect(row).toContainText('비운영 검사 · 현장 판정 아님');
  };
  await openToday();
  await expect(row).toBeVisible();
  await expect(row).not.toContainText('맡은 사람');
  await expect(queue).not.toContainText('다른 사람이 맡은 사진');
  await expect(row.getByRole('button', { name: /맡고/ })).toHaveCount(0);
  await expect(row.getByRole('button', { name: /맡기 해제|이어서/ })).toHaveCount(0);
  const go = row.getByRole('button', { name: new RegExp(`‘${name}’ .* 확인 시작`) });
  await expect(go).toHaveText('확인 시작');
  await go.click();

  await expect(page).toHaveURL(new RegExp(`/p/${id}/operate/inspect/`));
  await expect(page.getByRole('heading', { name: /한 장씩 확인/ })).toBeVisible();
  await expect(page.locator('.claim-bar')).toHaveCount(0);
  await expect(page.getByText('내가 맡은 확인')).toHaveCount(0);

  // 맡기를 만들지 않았으므로 돌아와도 같은 단추다
  await openToday();
  await expect(
    page.locator('.queue-row', { hasText: name }).getByRole('button', { name: /확인 시작/ }),
  ).toHaveText('확인 시작');

  await test.step('앞선 확정 한 건의 저장이 늦거나 실패하면 완료라고 하지 않는다', async () => {
    await go.click();
    const review = page.getByLabel('한 장씩 확인');
    const reject = review.getByRole('button', { name: '불합격으로 확정', exact: true });
    const count = review.locator('.review-remaining');
    const finish = review.locator('.review-done');
    const path = `${base}/inspections/${start.body.id}`;
    const pending = async () => (await api<{ reviewCount: number }>(path)).reviewCount;
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      `**${path}/photos/*/decision`,
      async (route) => {
        await held;
        await route.abort('connectionreset');
      },
      { times: 1 },
    );
    const number = review.getByRole('heading').locator('.mono');
    const first = await number.innerText();
    try {
      for (let left = done.reviewCount; left > 0; left--) {
        await expect(count).toHaveText(`남은 사진 ${left}장`);
        await expect(reject).toBeEnabled();
        await confirmKey(page, 'f');
      }
      await expect.poll(pending).toBe(1);
      await expect(review.getByText('판정 1장 저장 중')).toBeVisible();
      await expect(review).not.toContainText('남은 사진 없음');
      await expect(finish).toHaveCount(0);
    } finally {
      release();
    }
    await expect(count).toHaveText('남은 사진 1장');
    const failure = page.locator('.toast').filter({ hasText: first });
    await expect(failure).toContainText('서버에 연결하지 못했습니다');
    await expect(finish).toHaveCount(0);
    // 앞선 사진으로 돌아가 같은 사진을 확정한 뒤에는 저장 실패 알림이 남지 않는다.
    for (let i = 0; i < done.processed && (await number.innerText()) !== first; i++) {
      await page.keyboard.press('[');
    }
    await expect(number).toHaveText(first);
    await expect(reject).toBeEnabled();
    await confirmKey(page, 'f');
    await expect(review.locator('.review-last')).toContainText(`${first} · 불합격으로 확정`);
    expect(await failure.count()).toBe(0);
    // 비운영 검사에서 재검으로 보내지 않은 사진은 모델이 불합격으로 본 사진이다.
    const unchecked = done.processed - done.reviewCount;
    // 확인하지 않은 불합격 사진이 있으면 남은 사진이 없다고 하지 않는다.
    await expect(count).toHaveText(unchecked ? '' : '남은 사진 없음');
    const link = finish.getByRole('link', { name: '불합격 사진 확인' });
    if (unchecked) {
      await expect(finish).toContainText(
        `모델이 불합격으로 본 사진 ${unchecked}장은 사람이 확인하지 않았습니다.`,
      );
      await expect(link).toBeVisible();
      await expect(finish).not.toContainText('재검 사진을 모두 확정했습니다');
    } else {
      await expect(finish).toContainText('재검 사진을 모두 확정했습니다');
      await expect(link).toHaveCount(0);
    }
    expect(await pending()).toBe(0);

    const undoHeld = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      `**${path}/photos/*/decision?*`,
      async (route) => {
        await undoHeld;
        await route.continue();
      },
      { times: 1 },
    );
    try {
      await page.keyboard.press('z');
      await expect(review.getByText('확정을 되돌리는 중입니다.')).toBeVisible();
      await expect(review).not.toContainText('남은 사진 없음');
      await expect(finish).toHaveCount(0);
    } finally {
      release();
    }
    await expect(count).toHaveText('남은 사진 1장');
    expect(await pending()).toBe(1);
  });

  await test.step('이전 첫 화면의 재검 장수를 다시 표시하지 않고 현재 요약 오류를 복구한다', async () => {
    const summary = /\/api\/v2\/home(?:\?|$)/;
    let fail!: () => void;
    const blocked = new Promise<void>((resolve) => {
      fail = resolve;
    });
    await page.route(summary, async (route) => {
      await blocked;
      await route.abort('connectionreset');
    });
    const resume = page.getByRole('region', { name: '이어하기' });
    const pass = page.locator('.pass-line', { hasText: name });
    try {
      await page.getByRole('link', { name: /모두비전 오늘로/ }).click();
      await expect(resume).toHaveAttribute('aria-busy', 'true');
      await expect(pass).toHaveCount(0);
    } finally {
      fail();
    }
    const retry = page.getByRole('button', { name: '다시 읽기' });
    await expect(retry).toBeVisible();
    await expect(pass).toHaveCount(0);
    await page.unrouteAll({ behavior: 'wait' });
    await retry.click();
    await expect(retry).toHaveCount(0);
    await expect(resume).toHaveAttribute('aria-busy', 'false');
    if (!(await row.isVisible()))
      await queue.getByRole('button', { name: /^재검 확인 목록 모두 보기/ }).click();
    await expect(row).toContainText('1장');
  });

  await test.step('프로젝트 한 곳을 늦게 읽거나 읽지 못하면 일부만 읽은 사실과 다시 시도를 알린다', async () => {
    const stallName = '목록 확인 ' + Date.now().toString(36);
    const stall = await api<{ id: string }>('/projects', {
      name: stallName,
      task: 'classification',
    });
    const path = new RegExp('/projects/' + stall.id + '/review(?:[?]|$)');
    let fail!: () => void;
    const held = new Promise<void>((resolve) => {
      fail = resolve;
    });
    await page.route(path, async (route) => {
      await held;
      await route.abort('connectionreset');
    });
    try {
      await page.goto('/');
      await expect(queue).toHaveAttribute('aria-busy', 'true');
      await expect(queue).toContainText('불러온 항목만 표시합니다.');
      await expect(queue.getByRole('radio', { name: /^전체/ })).toHaveCount(0);
    } finally {
      fail();
    }
    await expect(queue.getByRole('alert')).toContainText(
      '일부 프로젝트의 할 일을 불러오지 못했습니다.',
      { timeout: 20_000 },
    );
    await expect(queue.getByRole('radio', { name: /^전체/ })).toHaveCount(0);
    await expect(queue.getByRole('alert')).toContainText(stallName);
    await expect(queue.getByRole('alert')).toContainText(stall.id.slice(0, 6));
    await page.unrouteAll({ behavior: 'wait' });
    await queue.getByRole('button', { name: '다시 시도', exact: true }).click();
    await expect(queue).toHaveAttribute('aria-busy', 'false');
    await expect(queue.getByRole('alert')).toHaveCount(0);
    await expect(queue).not.toContainText('불러온 항목만 표시합니다.');
  });

  await test.step('두 검사에 재검이 남으면 프로젝트 전체와 먼저 여는 검사의 장수를 나눈다', async () => {
    const more = new FormData();
    for (let i = 0; i < 6; i++)
      more.append(
        'files',
        new Blob([new Uint8Array(partImage(810 + i, i % 2 === 0))]),
        `s${i}.png`,
      );
    const another = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
      method: 'POST',
      body: more,
    });
    expect(another.status).toBeLessThan(300);
    const second = await until(
      '두 번째 검사',
      () =>
        api<{ processed: number; reviewCount: number; state: string }>(
          `${base}/inspections/${another.body.id}`,
        ),
      (r) => r.processed === 6 && r.state === 'completed',
    );
    expect(second.reviewCount).toBeGreaterThan(0);
    await openToday(second.reviewCount + 1);
    const label = await row.innerText();
    await go.click();
    await expect(page.getByRole('heading', { name: /한 장씩 확인/ })).toBeVisible();
    const opened = page.url().split('/').at(-1)!;
    expect([start.body.id, another.body.id]).toContain(opened);
    const here = opened === start.body.id ? 1 : second.reviewCount;
    expect(label).toContain(`이 중 ${here}장이 있는 검사부터 확인 (번호 ${opened.slice(0, 6)})`);
    await expect(page.locator('.review-remaining')).toHaveText(`남은 사진 ${here}장`);
  });
});

test('오늘은 서버가 멈췄다고 답한 프로젝트와 누가 무엇을 해야 하는지 말한다', async ({ page }) => {
  const message =
    '프로젝트 설정을 읽을 수 없습니다. 관리자가 백업에서 프로젝트 설정을 복원해야 합니다.';
  const again =
    '이 프로젝트의 요약을 지금 읽을 수 없습니다. 잠시 후 자동으로 다시 시도합니다. 계속되면 관리자가 서버 로그에서 원인을 확인하십시오.';
  await page.route('**/api/v2/home*', async (route) => {
    const response = await route.fetch();
    const stopped = {
      noticeKey: '0123456789abcdef',
      projectId: 'a1b2c3d4',
      name: '브래킷 검사',
      since: '2026-12-23T08:00:00Z',
      reason: 'project_settings_unreadable',
      message,
      inspections: [],
    };
    const later = {
      ...stopped,
      noticeKey: 'fedcba9876543210',
      projectId: 'e5f60718',
      name: '커버 검사',
      since: null,
      reason: 'project_summary_unavailable',
      message: again,
    };
    await route.fulfill({
      response,
      json: { ...(await response.json()), stoppedProjects: [stopped, later] },
    });
  });
  await page.goto('/');
  const main = page.locator('#main');
  await expect(main.getByText('브래킷 검사: 프로젝트 설정을 읽을 수 없습니다')).toHaveCount(1);
  await expect(main.getByText(message)).toBeVisible();
  // One that only could not be summarized: nobody is told to restore it.
  await expect(main.getByText('커버 검사: 프로젝트 요약을 읽을 수 없습니다')).toHaveCount(1);
  await expect(main.getByText(again)).toBeVisible();
});
