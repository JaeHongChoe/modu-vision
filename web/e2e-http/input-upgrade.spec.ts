import { expect, test } from '@playwright/test';
import { api, detectionImage, trainFast, upload } from './site-helpers';
import { partImage } from './images';

type Listed = { items: { id: string; name: string; revision: number }[] };

test.afterEach(async ({ page }) => {
  // 화면을 옮기며 시작한 새로 고침도 응답을 마친 뒤 시험용 경로를 해제한다.
  await page.unrouteAll({ behavior: 'wait' });
});

test('사진 형식 때문에 사용을 중지한 모델은 기록을 남기고 검사·지정·내보내기를 안내하지 않는다', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const { id } = await api<{ id: string }>('/projects', {
    task: 'classification',
    name: '이전 평가 확인',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 8, i >= 10),
    })),
  );
  const model = await trainFast(id);
  // 새 버전에서 직접 만들 수 없는 이전 자료의 중지 표시만 더한다.
  const root = '/api/v2/projects/' + id;
  await page.route(
    (url) => url.pathname === root,
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), blockedModelIds: [model] },
      });
    },
  );
  await page.route(
    (url) => url.pathname === root + '/models',
    async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      expect(json.items[0].id).toBe(model);
      Object.assign(json.items[0], {
        inputFormatBlocked: true,
        warmStart: false,
        canReevaluate: false,
      });
      await route.fulfill({ response, json });
    },
  );
  await page.route(
    (url) => url.pathname === root + '/models/' + model + '/results',
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), inputFormatBlocked: true },
      });
    },
  );
  const path = '/p/' + id + '/';
  const main = page.locator('#main');
  for (const sub of [
    'result',
    'operate',
    'operate/inspect',
    'operate/inspect/watch',
    'operate/model/package',
    'operate/model',
  ]) {
    await page.goto(path + sub);
    await expect(main).toContainText('사진의 형식 문제로 모델 사용을 중지했습니다');
    await expect(main.getByRole('link', { name: '사진 형식 확인' })).toHaveAttribute(
      'href',
      path + 'data',
    );
    await expect(
      main.getByRole('button', { name: /운영 모델로 지정|검사 시작$|모델 패키지 만들기/ }),
    ).toHaveCount(0);
    if (sub === 'result') {
      await main.getByText('이전 평가 기록', { exact: true }).click();
      await expect(main).toContainText('학습 당시에 저장한 기록');
      await expect(main.locator('.usebar')).toHaveCount(0);
    }
  }
  await expect(main.getByText('사용 중지', { exact: true })).toBeVisible();
  await expect(main.locator('.model-table input[type=checkbox]')).toBeDisabled();
  await main.getByRole('link', { name: '사진 형식 확인' }).click();
  await expect(page).toHaveURL(path + 'data');
});

for (const task of ['detection', 'segmentation']) {
  test(`${task}: 이전 버전에서 잘못 읽은 사진은 막고 다음 사진으로 이동한다`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    const { id } = await api<{ id: string }>('/projects', { task, name: '기존 사진 확인' });
    const base = `/projects/${id}`;
    await api(`${base}/labels`, { name: '긁힘' });
    await upload(
      id,
      [1, 2].map((i) => ({ name: `part-${i}.png`, buffer: detectionImage(i, false).buffer })),
    );
    const [first] = (await api<Listed>(`${base}/photos`)).items;
    // 새 서버는 이 형식을 등록 단계에서 거릅니다. 이전 자료에서만 오는 두 필드를 보태고
    // 사진·확인 상태·제외·페이지 이동은 실제 서버의 응답과 기록으로 검증합니다.
    const reason = 'unsupported_depth';
    await page.route('**/photos/counts', async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      if (json.counts.total === 2)
        json.inputIssues = {
          total: 1,
          excludableCount: 1,
          excludableIds: [first!.id],
          revisions: { [first!.id]: first!.revision },
          samples: [{ ...first, reason }],
        };
      await route.fulfill({ response, json });
    });
    await page.route('**/photos?limit=500*', async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      const old = json.items.find((item: { id: string }) => item.id === first!.id);
      if (old) old.inputIssue = reason;
      await route.fulfill({ response, json });
    });
    await page.goto(`/p/${id}/data`);
    // 처음에는 편집 가능한 사진을 엽니다. 오류 사진은 직접 열어 차단과 이동을 확인합니다.
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    await page.getByRole('button', { name: /이전 사진/ }).click();
    await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
    const notice = page.locator('.editor-input-issue');
    await expect(notice).toContainText(first!.name);
    await expect(notice).toContainText('8비트');
    const next = page.getByRole('button', { name: /다음 사진/ });
    const noDefect = page.getByRole('button', { name: /^불량 없음/ });
    await expect(noDefect).toBeDisabled();
    await page.keyboard.press('Shift+N');
    await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
    const nav = (await next.boundingBox())!;
    expect((await notice.boundingBox())!.y).toBeGreaterThanOrEqual(nav.y + nav.height);
    await next.click();
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    await expect(noDefect).toBeEnabled();
    await page.getByRole('button', { name: '형식 오류 사진 1장 제외' }).click();
    await expect(page.locator('.nav-pos')).toHaveText('1 / 1');
    await expect(page.getByText('사진 1장의 형식을 바꿔야 합니다')).toHaveCount(0);
    expect((await api<Listed>(`${base}/photos`)).items.map((p) => p.id)).not.toContain(first!.id);
  });
}

for (const task of ['anomaly', 'classification']) {
  test(`${task}: 제외한 사진에서 양품 참조의 역할만 한국어로 표시한다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { task, name: '제외 목록의 역할' });
    const base = `/projects/${id}`;
    await upload(id, [
      { name: 'a.png', path: 'good/a.png', buffer: detectionImage(1, false).buffer },
      { name: 'b.png', path: 'defect/b.png', buffer: detectionImage(2, true).buffer },
      { name: 'c.png', path: 'good/c.png', buffer: detectionImage(3, false).buffer },
    ]);
    const ids = (await api<Listed>(`${base}/photos`)).items
      .filter((p) => p.name !== 'c.png')
      .map((p) => p.id);
    await api(`${base}/photos/exclude`, { ids });
    await page.goto(`/p/${id}/data`);
    await page.getByRole('button', { name: '도구', exact: true }).click();
    await page.getByRole('menuitem', { name: '제외한 사진' }).click();
    const list = page.getByRole('dialog', { name: '제외한 사진' });
    await expect(list.locator('li').filter({ hasText: 'a.png' })).toContainText(
      task === 'anomaly' ? '양품 ·' : 'good ·',
    );
    await expect(list.locator('li').filter({ hasText: 'b.png' })).toContainText(
      task === 'anomaly' ? '불량 ·' : 'defect ·',
    );
  });
}
