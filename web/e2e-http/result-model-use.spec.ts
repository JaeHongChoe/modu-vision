import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import type { ModelUse } from '../src/api/generated';
import { fixture } from './site-helpers';

/** 채운 단추의 말: 서버가 판단과 함께 고른 걸음을 따른다. 이름표의 사진이 적으면 그 이름표의 사진 추가가 먼저다. */
const filled = ({ step, shortLabel, short }: ModelUse) =>
  step === 'photos'
    ? shortLabel
      ? `‘${shortLabel}’ 사진 추가`
      : short?.length === 1
        ? { defect: '불량 사진 추가', good: '양품 사진 추가' }[short[0]!]
        : '사진 추가'
    : step === 'advanced'
      ? '고급 학습으로 다시 학습'
      : step === 'settings'
        ? '학습 설정 열기'
        : step === 'misses'
          ? '사진 추가 후 다시 학습'
          : '폴더 검사 시작';

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`저장한 평가 하나로 모델 목록과 지정 창, 담당자와 조회자의 결과를 설명한다 (${width})`, async ({
    page,
    request,
  }) => {
    const ids = JSON.parse(await fixture('model_use_fixture')) as Record<string, string>;
    await page.setViewportSize({ width, height });
    for (const [code, id] of Object.entries(ids)) {
      const capture = async (name: string) => {
        if (process.env.MV_CAPTURE_DIR)
          await page.screenshot({
            path: join(process.env.MV_CAPTURE_DIR, `${width}-${code}-${name}.png`),
          });
      };
      const project = `/api/v2/projects/${id}`;
      const model = project + '/models/job_browser_saved_evaluation';
      await expect(await request.get(model + '/results')).toBeOK();
      const forecast = await request.get(model + '/routing-forecast');
      await expect(forecast).toBeOK();
      const use = (await forecast.json()).modelUse;
      expect(use?.code).toBe(code);
      const line = page.locator(`[data-model-use="${code}"]`);
      await page.goto(`/p/${id}/operate/model`);
      const table = page.getByRole('table', { name: '완료한 모델' });
      // 상태는 한 낱말이고, 까닭은 그 도움말과 한 번 누른 자리(평가·설정 보기)에 서버의 문장 그대로 있다
      await expect(table.getByText(use.name, { exact: true })).toHaveAttribute(
        'title',
        use.sentence,
      );
      await table.getByRole('button', { name: '평가·설정 보기' }).click();
      await expect(line).toBeVisible();
      await expect(line).toContainText(use.sentence);
      await capture('list-open');
      await page.getByRole('button', { name: '평가·설정 접기' }).click();
      await table.scrollIntoViewIfNeeded();
      await capture('list');
      await table.getByRole('button', { name: '운영 모델로 지정…' }).click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog.locator('.dd-verdict')).toHaveAttribute('data-model-use', code);
      if (code === 'too_few') {
        await expect(dialog).not.toContainText('평가에서 놓친 불량이 없습니다');
        await expect(dialog.getByTestId('designation-daily')).toContainText('95% 범위');
        await expect(dialog.getByTestId('designation-daily')).not.toContainText('약 500장');
      }
      if (code === 'not_usable') {
        await expect(dialog.getByTestId('designation-daily')).toContainText(
          '양품을 가리지 못합니다',
        );
        const warning = dialog.locator('.dd-verdict');
        await expect(warning).toContainText(use.sentence);
        await expect(dialog).not.toContainText('지정하려면 사유를 적으십시오');
        // 사유만으로는 지정되지 않는다: 검사에 쓰지 말라는 모델임을 확인한 표시가 함께 있어야 한다
        const confirm = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
        await expect(confirm).toBeDisabled();
        await dialog.getByRole('textbox', { name: '지정 사유 (필수)' }).fill('시험 운영');
        await expect(confirm).toBeDisabled();
        await dialog
          .getByRole('checkbox', { name: '검사에 쓰지 말라는 모델임을 확인했습니다' })
          .check();
        await expect(confirm).toBeEnabled();
      }
      await capture('dialog');
      await page.goto(`/p/${id}/result`);
      const strip = page.getByTestId('decision-strip');
      await expect(strip.locator('[data-verdict]')).toHaveAttribute('data-model-use', code);
      // 놓친 불량은 화면 어디에서나 서버의 한 수이고, 표의 줄은 그 분모와 맞는다
      expect(use.missUpper95).not.toBeNull();
      await expect(strip.getByTestId('miss-bound')).toContainText(`최대 ${use.missUpper95}%`);
      // 상한은 센 수와 함께, 표의 제목은 서버가 센 묶음과 함께 보인다
      expect(use.missUnits).toBeGreaterThan(0);
      await expect(strip.getByTestId('miss-bound')).toContainText(
        use.missUnits === use.defects
          ? `불량 ${use.missUnits}장 기준`
          : `독립 불량 ${use.missUnits}건 기준`,
      );
      await expect(strip.locator('caption')).toContainText(
        `${use.split === 'val' ? '검증' : '시험'} 사진 ${use.total}장`,
      );
      const defects = await strip.locator('[data-row="defect"] td').allInnerTexts();
      expect(defects.map((t) => Number.parseInt(t, 10)).reduce((a, b) => a + b)).toBe(use.defects);
      expect(Number.parseInt(defects[0]!, 10)).toBe(use.missed);
      if (code === 'usable') {
        await page.evaluate(() => window.scrollTo(0, 0));
        await capture('score');
      }
      if (code === 'too_few') {
        await expect(strip).toContainText('사진이 적어 판단할 수 없습니다.');
        await expect(page.locator('[data-figure="review"]')).toContainText('95% 범위');
        await expect(page.locator('[data-figure="review"]')).not.toContainText('약 500장');
        await expect(page.locator('#pass-evidence')).not.toContainText('약 500장');
      }
      if (code === 'not_usable')
        await expect(page.locator('[data-figure="review"]')).toContainText(
          '양품을 가리지 못합니다',
        );
      if (code === 'not_usable') {
        await expect(page.getByText(/사진을 모두 잘못 분류했습니다/)).toHaveCount(1);
        await expect(page.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(0);
        // 다음 할 일은 서버의 문장과 채운 단추가 같은 말을 한다
        await expect(page.locator('.usebar')).toContainText(use.action);
        await expect(page.locator('.usebar button.primary')).toHaveText(filled(use));
        await expect(
          page.locator('.usebar').getByRole('button', { name: '폴더 검사 시작' }),
        ).toHaveCount(0);
      }
      if (code === 'too_few')
        await expect(page.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(1);
      await strip.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await capture('result');
      await expect(
        await request.put(model + '/active', { data: { reason: '저장한 평가 확인' } }),
      ).toBeOK();
      await page.reload();
      const bar = page.locator('.usebar');
      const badge = page.locator('.result-title .pill');
      await expect(badge).toHaveText(code === 'not_usable' ? '운영 중 · 교체 필요' : '운영 중');
      await expect(strip).not.toContainText('지정하려면 사유');
      const primary = bar.locator('button.primary:visible');
      await expect(primary).toHaveText(filled(use));
      if (code === 'misses')
        await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).toBeVisible();
      await bar.scrollIntoViewIfNeeded();
      await capture('active');
      await page.route('**' + project, async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        data.access = {
          role: 'viewer',
          actions: ['read'],
          canDesignate: false,
          canSetTeamDefault: false,
          teamDefaultRole: 'viewer',
        };
        await route.fulfill({ response, json: data });
      });
      await page.reload();
      // 첫 카드는 결론을 크게, 까닭을 그 아래에 적는다. 보는 사람에게도 같다
      await expect(line).toBeVisible();
      const copy = page.locator('.use-copy');
      await expect(copy.locator('[data-figure="miss"]')).toHaveText(
        code === 'too_few'
          ? '사진이 적어 판단할 수 없습니다.'
          : use.missed
            ? new RegExp(`^불량 ${use.defects}장 중 ${use.missed}장을 `)
            : code === 'not_usable'
              ? '이 모델로 검사하지 마십시오.'
              : new RegExp(`^불량 ${use.defects}장 중 .+ 사진이 없습니다`),
      );
      // 큰 글자가 다시 쓰는 문장(놓친 수, 판단 불가)을 뺀 서버의 문장은 모두 그대로 있다
      for (const said of use.sentence.split(/(?<=\.) /))
        if (
          !/^판단할 수 없습니다|\d+장을 (놓쳤|양품으로 보았)|불량이 없습니다|본 사진이 없습니다\.$/.test(
            said,
          )
        )
          await expect(copy).toContainText(said);
      const seen = await strip.locator('[data-row="defect"] td').allInnerTexts();
      expect(Number.parseInt(seen[0]!, 10)).toBe(use.missed);
      expect(seen.map((t) => Number.parseInt(t, 10)).reduce((a, b) => a + b)).toBe(use.defects);
      await expect(strip.getByTestId('miss-bound')).toContainText(`최대 ${use.missUpper95}%`);
      await expect(page.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
      await capture('viewer');
      // 화면이 프로젝트를 다시 읽는 중에 시험이 끝나면 진행 중이던 요청이 실패로 남는다.
      await page.unrouteAll({ behavior: 'ignoreErrors' });
    }
  });
}

test('적은 사진으로 학습을 시작하기 전에 장수를 밝힌다', async ({ page }) => {
  const { api, upload } = await import('./site-helpers');
  const { partImage } = await import('./images');
  const name = '학습 사진 수 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 10 }, (_, i) => ({
      name: i + '.png',
      path: (i < 5 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(100 + i, i >= 5),
    })),
  );
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  const search = resume.getByRole('searchbox', { name: '이름으로 찾기' });
  if (await search.count()) await search.fill(name);
  const row = resume.locator('.recent-row', { hasText: name });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(row).toContainText('사진이 10장뿐입니다');
    await row.scrollIntoViewIfNeeded();
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `${width}-start.png`) });
  }
});

for (const width of [1366, 1920]) {
  test(`판단을 다시 읽는 동안에도 같은 자리에서 이름표를 바꿀 수 있다 (${width})`, async ({
    page,
  }) => {
    const { too_few: id } = JSON.parse(await fixture('model_use_fixture'));
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
    await page.goto(`/p/${id}/result`);
    const strip = page.getByTestId('decision-strip');
    await expect(strip.locator('[data-verdict]')).toHaveAttribute('data-model-use', 'too_few');
    const edit = page.getByRole('button', { name: '이름표 바꾸기' });
    await edit.scrollIntoViewIfNeeded();
    const before = (await edit.boundingBox())!;
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route('**/routing-forecast', async (route) => {
      await held;
      await route.continue();
    });
    try {
      const reading = page.waitForRequest('**/routing-forecast');
      await page.evaluate(() => {
        window.dispatchEvent(new Event('offline'));
        window.dispatchEvent(new Event('online'));
      });
      await reading;
      // 이미 보인 답은 새 답이 올 때까지 그대로다 (R742)
      await expect(strip.locator('[data-verdict]')).toHaveAttribute('data-model-use', 'too_few');
      await expect(page.getByTestId('result-region')).toHaveCount(0);
      await expect(edit).toBeVisible();
      const after = (await edit.boundingBox())!;
      // 스크롤 위치는 정수이고 본문의 줄 높이는 소수일 수 있다. 원래 자리에서 직접 누른다.
      expect(Math.abs(after.y - before.y)).toBeLessThan(1);
      expect(after).toMatchObject({ x: before.x, width: before.width, height: before.height });
      const saved = page.waitForRequest(
        (r) => r.method() === 'PATCH' && r.url().includes('/photos/'),
      );
      await page.mouse.click(before.x + before.width / 2, before.y + before.height / 2);
      expect((await saved).postDataJSON()).toMatchObject({ existingLabelOnly: true });
    } finally {
      release();
    }
    await expect(page.locator('.wrong.fixed')).toHaveCount(1);
  });
}

test('같은 답을 다시 묻는 동안과 그 뒤에 첫 단추와 초점이 그대로이고, 바뀐 답의 단추는 누르던 손에 눌리지 않는다 (R742)', async ({
  page,
}) => {
  const { misses: id } = JSON.parse(await fixture('model_use_fixture')) as Record<string, string>;
  const url = '**/routing-forecast';
  const first = page.waitForResponse(url);
  await page.goto(`/p/${id}/result`);
  const answer = (await (await first).json()) as { modelUse: Record<string, unknown> };
  const strip = page.getByTestId('decision-strip');
  await expect(strip.locator('[data-verdict]')).toHaveAttribute('data-model-use', 'misses');
  const button = strip.locator('.use-actions button').first();
  await button.focus();
  await expect(button).toBeFocused();
  const node = (await button.elementHandle())!;
  const state = () =>
    node.evaluate((el) => ({
      connected: el.isConnected,
      focused: document.activeElement === el,
      text: el.closest('[data-testid="decision-strip"]')?.textContent,
      top: Math.round(el.getBoundingClientRect().top),
    }));
  const before = await state();
  expect(before).toMatchObject({ connected: true, focused: true });

  /** 다시 묻고, 답이 오기 전에 한 일을 마친 뒤 이 답을 준다 */
  const askAgain = async (json: object, meanwhile: () => Promise<void>) => {
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    let asked = false;
    await page.route(url, async (route) => {
      asked = true;
      await held;
      await route.fulfill({ json });
    });
    const read = page.waitForResponse(url);
    try {
      // 앞의 물음은 답을 받은 뒤 설정 번호를 한 번 더 읽는다. 그동안의 재연결은 새로 묻지 않으므로 물을 때까지 알린다.
      await expect
        .poll(async () => {
          if (!asked)
            await page.evaluate(() => {
              window.dispatchEvent(new Event('offline'));
              window.dispatchEvent(new Event('online'));
            });
          return asked;
        })
        .toBe(true);
      await meanwhile();
    } finally {
      release();
    }
    await (await read).finished();
    await page.unroute(url);
  };
  await askAgain(answer, async () => expect(await state()).toEqual(before));
  // 답을 받은 뒤의 그리기까지 기다린다
  await page.evaluate(
    () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
  );
  expect(await state()).toEqual(before);

  const box = (await button.boundingBox())!;
  const here = page.url();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await askAgain({ ...answer, modelUse: { ...answer.modelUse, step: 'settings' } }, () =>
    page.mouse.down(),
  );
  await expect.poll(async () => (await state()).connected).toBe(false);
  await page.mouse.up();
  expect(page.url()).toBe(here);
  await button.click();
  await expect(page).toHaveURL(/\/train\/advanced\/settings/);
});

test('판정 기준을 저장하면 앞의 예상량을 거두고 새 답까지 확인 중이며, 읽지 못하면 앞의 경고도 남지 않는다 (V4, V5)', async ({
  page,
}) => {
  const { classification: id } = JSON.parse(
    await fixture('evaluation_charts_fixture', '--test'),
  ) as { classification: string };
  const url = '**/routing-forecast';
  const warning = '‘긁힘’ 사진을 모두 잘못 분류했습니다';
  let saved = false;
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(url, async (route) => {
    if (saved) {
      await held;
      return route.fulfill({ status: 500, json: { detail: '읽기 실패' } });
    }
    const response = await route.fetch();
    const answer = await response.json();
    await route.fulfill({
      response,
      json: { ...answer, modelUse: { ...answer.modelUse, wrongClasses: ['긁힘'] } },
    });
  });
  await page.goto(`/p/${id}/result`);
  const strip = page.getByTestId('decision-strip');
  await expect(strip.locator('[data-model-use]')).toHaveCount(1);
  await expect(page.locator('#main')).toContainText(warning);
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  const panel = page.getByTestId('threshold-preview');
  await panel.getByRole('slider', { name: '판정 기준' }).press('ArrowRight');
  await panel.getByRole('button', { name: '판정 기준 저장…' }).click();
  saved = true;
  await page.getByRole('alertdialog').getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  await expect(strip.locator('[data-model-use]')).toHaveCount(0);
  await expect(strip).toContainText('확인 중');
  await expect(page.locator('#main')).not.toContainText(warning);
  release();
  await expect(strip).toContainText('확인 실패');
  await expect(strip.locator('[data-model-use]')).toHaveCount(0);
  await expect(page.locator('#main')).not.toContainText(warning);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('다른 창에서 바뀐 설정을 프로젝트가 먼저 알려도 앞의 예상량을 거두고 한 번만 다시 묻는다 (V17)', async ({
  page,
  request,
}) => {
  const { classification: id } = JSON.parse(
    await fixture('evaluation_charts_fixture', '--test'),
  ) as { classification: string };
  let changed = false;
  let asks = 0;
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(new RegExp(`/projects/${id}$`), async (route) => {
    const response = await route.fetch();
    const headers = response.headers();
    // 설정 번호만 다른 창이 바꾼 것처럼 바꾼다.
    await route.fulfill({ response, headers: changed ? { ...headers, etag: '"99"' } : headers });
  });
  await page.route('**/routing-forecast', async (route) => {
    asks += 1;
    if (!changed) return route.continue();
    // 바뀐 뒤에 물은 답은 바뀐 번호를 말한다 (V29)
    await held;
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), settingsRevision: '"99"' },
    });
  });
  const { latestModelId: model } = await (await request.get(`/api/v2/projects/${id}`)).json();
  await page.goto(`/p/${id}/result/model/${encodeURIComponent(model)}`);
  const strip = page.getByTestId('decision-strip');
  await expect(strip.locator('[data-model-use]')).toHaveCount(1);
  await page.waitForTimeout(1000);
  const before = asks;
  changed = true;
  // 프로젝트는 20초마다 스스로 다시 읽는다
  await expect(strip).toContainText('확인 중', { timeout: 40000 });
  await expect(strip.locator('[data-model-use]')).toHaveCount(0);
  release();
  await expect(strip.locator('[data-model-use]')).toHaveCount(1);
  await page.waitForTimeout(1500);
  await expect(strip.locator('[data-model-use]')).toHaveCount(1);
  expect(asks).toBe(before + 1);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});
