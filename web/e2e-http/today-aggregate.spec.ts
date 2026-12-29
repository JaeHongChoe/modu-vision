import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, upload } from './site-helpers';

test('오늘의 첫 다섯 프로젝트는 뒤쪽을 읽는 동안에도 열리고 요약이 도착해도 누르던 링크가 유지된다', async ({
  page,
}) => {
  const suffix = Date.now().toString(36);
  const { items } = await api<{ items: { id: string; name: string }[] }>('/projects?limit=4');
  for (let i = items.length; i < 6; i++) {
    const name = `먼저 열기 ${i} ${suffix}`;
    const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
    items.unshift({ id, name });
  }
  const latest = items[0]!;
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  const projectCalls: number[] = [];
  await page.route(
    (url) => url.pathname.endsWith('/projects') || url.pathname.endsWith('/home'),
    async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/projects'))
        projectCalls.push(Number(url.searchParams.get('offset') ?? 0));
      if (url.pathname.endsWith('/home') || url.searchParams.has('offset')) await hold;
      await route.continue();
    },
  );
  const recent = page.getByRole('navigation', { name: '최근 프로젝트 열기' });
  const first = recent.getByRole('link', { name: latest.name, exact: true });
  const resume = page.getByRole('region', { name: '이어하기' });
  let position;
  try {
    await page.goto('/');
    await expect(first).toBeVisible({ timeout: 1_000 });
    await expect(recent.getByRole('link')).toHaveCount(5);
    await expect(recent.locator(`a[href^="/p/${items[5]!.id}/"]`)).toHaveCount(0);
    await expect(first).toHaveAttribute('href', `/p/${latest.id}/data`);
    await expect(page.locator('.pass-line, .recent-row, .queue-row')).toHaveCount(0);
    await first.focus();
    position = await first.boundingBox();
  } finally {
    release();
  }
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  expect(projectCalls.slice(0, 2)).toEqual([0, 5]);
  await expect(first).toBeFocused();
  expect(await first.boundingBox()).toEqual(position);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new RegExp(`/p/${latest.id}/data$`));
});

test('오늘은 여러 프로젝트의 확인 수와 첫 사진을 한 번에 읽고 실패한 항목도 다시 확인한다', async ({
  page,
}) => {
  const make = async (name: string, count: number) => {
    const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
    await upload(
      id,
      Array.from({ length: count }, (_, i) => ({
        name: `확인-${i}.png`,
        buffer: partImage(3100 + i, i % 2 === 0),
      })),
    );
    return id;
  };
  const firstName = '확인 묶음 가 ' + Date.now().toString(36);
  const lastName = '확인 묶음 나 ' + Date.now().toString(36);
  const first = await make(firstName, 3);
  await make(lastName, 2);
  const queue = (url: URL) => url.pathname.endsWith('/review') && url.searchParams.has('summary');
  let requests = 0;
  page.on('request', (request) => {
    if (queue(new URL(request.url()))) requests++;
  });
  await page.route(
    queue,
    async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      expect(data.otherProjects[first][0].group.total).toBe(3);
      delete data.otherProjects[first];
      data.unavailable[first] = 'review_origin_missing';
      await route.fulfill({ response, json: data });
    },
    { times: 1 },
  );
  await page.goto('/');
  const section = page.getByRole('region', { name: '이름표 확인' });
  await expect(section).toHaveAttribute('aria-busy', 'false');
  const failure = section.getByRole('alert');
  await expect(failure).toContainText(firstName);
  await expect(failure).toContainText('재검할 사진의 검사 기록을 확인할 수 없습니다.');
  const row = (name: string) => section.locator('.queue-row', { hasText: name });
  if (!(await row(lastName).isVisible()))
    await section.getByRole('button', { name: /목록 모두 보기/ }).click();
  await expect(row(lastName)).toContainText('2건');
  await expect(row(firstName)).toHaveCount(0);
  expect(requests).toBe(1);
  await failure.getByRole('button', { name: '다시 시도' }).click();
  await expect(failure).toHaveCount(0);
  await expect(row(firstName)).toContainText('3건');
  expect(requests).toBe(2);
  await row(firstName)
    .getByRole('button', { name: /확인 시작/ })
    .click();
  await expect(page.getByRole('dialog').locator('.lb-title')).toContainText('확인-0.png');
});

test('담당자에게 확인할 사진, 이어하기, 자동 합격 순으로 보이고 확인한 보류만 묶는다', async ({
  page,
}) => {
  const projects: { id: string; name: string }[] = [];
  for (let i = 0; i < 5; i++) {
    const name = `작업 순서 ${i} ${Date.now().toString(36)}`;
    projects.push(
      await api<{ id: string; name: string }>('/projects', { name, task: 'classification' }),
    );
  }
  await page.route(
    (url) => url.pathname.endsWith('/projects') || url.pathname.endsWith('/home'),
    async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const home = new URL(route.request().url()).pathname.endsWith('/home');
      data.items = data.items.filter((item: { id: string; projectId: string }) =>
        projects.some((p) => p.id === (home ? item.projectId : item.id)),
      );
      for (const item of home ? data.items : []) {
        const index = projects.findIndex((p) => p.id === item.projectId);
        item.automaticPassHeld = index < 0 || index === 4 ? null : index < 3;
        item.automaticPassUnknown = index === 4;
        if (index === 0)
          item.passCriterion = {
            rule: 'held',
            minimumDefects: 60,
            facts: { defects: 3, missed: 0 },
          };
      }
      await route.fulfill({ response, json: data });
    },
  );
  await page.goto('/');
  const summary = page.getByText('자동 합격 보류 · 프로젝트 3개', { exact: true });
  await expect(summary).toBeVisible();
  await expect(page.locator('.recent-row .primary')).toHaveCount(1);
  await expect(page.locator('.queue-row')).toHaveCount(0);
  for (const [i, project] of projects.slice(0, 2).entries())
    await upload(project.id, [{ name: '확인.png', buffer: partImage(900 + i, false) }]);
  await page.reload();
  await expect(page.locator('.queue-row')).toHaveCount(2);
  await expect(page.locator('.queue-row .primary')).toHaveCount(1);
  // 채운 단추와 보통 단추의 왼쪽 끝이 맞는다
  const edges = await page
    .locator('.queue-row .acts > .btn')
    .evaluateAll((all) => all.map((button) => Math.round(button.getBoundingClientRect().left)));
  expect(edges).toHaveLength(2);
  expect(new Set(edges).size).toBe(1);
  await expect(page.locator('.recent-row .primary, .pass-line .primary')).toHaveCount(0);
  await expect(page.locator('.pass-line.is-open')).toContainText(projects[3]!.name);
  await expect(page.locator('.pass-line:visible')).toHaveCount(2);
  await expect(page.locator('.pass-line:visible .unknown')).toHaveText('자동 합격 상태 미확인');
  await expect(page.locator('.queue-row, #home-resume, #home-pass').last()).toHaveId('home-pass');
  await summary.click();
  await expect(page.locator('details .pass-line')).toHaveCount(3);
  const row = page.locator('.pass-line', { hasText: projects[0]!.name });
  await expect(row).toContainText('저장 평가의 불량 사진 3장 · 기준 60장 이상');
  await expect(row.getByRole('link', { name: /근거 보기/ })).toBeVisible();
  await row.getByRole('link', { name: projects[0]!.name, exact: true }).click();
  await expect(page).toHaveURL(new RegExp('/p/' + projects[0]!.id + '/'));
});
