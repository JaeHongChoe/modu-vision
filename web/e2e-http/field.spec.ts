import { fieldCapture } from './field-capture';
import { partImage } from './images';
import type { InspectionPhoto, FieldSummary } from '../src/api/generated';
import { expect, test } from '@playwright/test';
import { api, shot, call, upload, trainFast, until } from './site-helpers';
import { designate } from '../e2e/designate';

test.use({ actionTimeout: 20_000 });

test('사진이 없는 양품과 불량 분류는 종류 분류 안내 없이 사진과 이름표 준비로 연결합니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '첫 분류 준비',
    task: 'classification',
    variant: 'goodbad',
  });
  for (const path of [
    '',
    'model',
    'inspect',
    'inspect/watch',
    'model/calibration',
    'model/acceleration',
    'model/package',
  ]) {
    await page.goto(`/p/${id}/operate/${path}`);
    await expect(page.getByText(/학습을 마친 모델이 없습니다/)).toHaveCount(1);
    await expect(
      page.getByText(
        /합격과 불합격은 판정하지 않습니다|종류별로 나누는 모델|운영 모델을 먼저 지정/,
      ),
    ).toHaveCount(0);
    const name = path === '' ? '사진 추가' : '사진과 이름표로 이동';
    await page.getByRole('button', { name, exact: true }).click();
    await expect(page).toHaveURL(`/p/${id}/data`);
    await expect(page.getByRole('heading', { name: '사진과 이름표', exact: true })).toBeVisible();
  }
});

test('현장 후보가 없는 프로젝트에서 변화 감지 기준을 저장하고 다시 읽습니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 확인 시험',
    task: 'classification',
  });
  await page.goto(`/p/${id}/operate/model/field`);
  await expect(page.getByText(/아직 이름표 후보로 보낸 현장 사진이 없습니다/)).toBeVisible();
  for (const width of [1280, 820]) {
    await page.setViewportSize({ width, height: 860 });
    for (const path of ['field', 'drift']) {
      await page.goto(`/p/${id}/result/${path}`);
      await expect(page.locator('#main .card').first()).toBeVisible();
      const size = await page.evaluate(() => ({
        height: document.documentElement.scrollHeight,
        width: document.documentElement.scrollWidth,
        words: document.body.innerText.trim().split(/\s+/).length,
      }));
      console.log('FIELD_LAYOUT', width, path, size);
      expect(size.width).toBeLessThanOrEqual(width);
      if (width === 1280) expect(size.height).toBeLessThanOrEqual(1290);
      await shot(page, `field-${path}-${width}`);
    }
  }
  await expect(page.getByRole('button', { name: '사진과 이름표로 이동' })).toBeVisible();
  await expect(page.getByRole('link', { name: '결과 확인으로' })).toHaveCount(0);
  // 모델이 없는 프로젝트: 표 대신 무엇이 언제 생기는지 한 번 말하고, 허용 범위는 지금 정해 둔다
  await expect(page.getByRole('heading', { name: '운영 모델이 아직 없습니다' })).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('알 수 없음');
  await expect(page.locator('#main')).not.toContainText('표준시');
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  await page.getByLabel('재검률', { exact: true }).fill('18');
  await page.getByRole('button', { name: '허용 범위 저장' }).click();
  await expect(page.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await page.reload();
  await expect(page.locator('summary').filter({ hasText: /^허용 범위/ })).toContainText(
    '재검률 18%',
  );
});

test('현장에서 제안된 이름표를 확인하고 고정한 사진에서 두 모델을 비교한 뒤 사람이 지정합니다', async ({
  page,
}) => {
  test.setTimeout(750_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 분류',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const original = await trainFast(id);
  await api(base + '/models/' + original + '/active', { reason: '현장 시험' }, 'PUT');
  const form = new FormData();
  for (const i of Array.from({ length: 11 }, (_, index) => index))
    form.append(
      'files',
      new Blob([new Uint8Array(partImage(800 + i, i % 2 === 0))]),
      '현장' + i + '.png',
    );
  const start = await call<{ id: string }>(base + '/models/' + original + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = base + '/inspections/' + start.body.id;
  const rows = await until(
    '현장 검사',
    () => api<{ items: InspectionPhoto[] }>(run + '/photos'),
    (r) => r.items.length === 11,
  );
  const info = await api<{ policyRevision: string }>(run);
  for (const r of rows.items)
    await api(run + '/photos/' + r.id + '/decision', {
      decision: 'NG',
      override: true,
      revision: r.decisionRevision,
      policyRevision: info.policyRevision,
    });
  // 현장에서 배운 것은 운영 → 모델에 있다
  await page.goto('/p/' + id + '/operate/model');
  await page.getByRole('link', { name: '현장에서 배운 것' }).click();
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  const pick = page.getByLabel('사람이 판정한 사진');
  // 검사 시각과 무관하게 방금 사람이 판정한 사진이 첫 선택지다.
  await expect(pick.locator('option')).toHaveCount(rows.items.length + 1);
  await expect(pick.locator('option').nth(1)).toHaveAttribute(
    'value',
    start.body.id + '-' + rows.items.at(-1)!.id,
  );
  const send = page.getByRole('button', { name: '이름표 후보로 보내기' });
  await pick.selectOption(start.body.id + '-' + rows.items[0]!.id);
  const choice = page.locator('.field-choice');
  const number = '검사 번호 ' + start.body.id.slice(0, 6) + ' · No. ' + rows.items[0]!.id;
  const shortNumber = start.body.id.slice(0, 6) + '-' + rows.items[0]!.id;
  await expect(pick.locator('option:checked')).toHaveText(
    '불합격 · ' + shortNumber + ' · 현장0.png',
  );
  await expect(choice).toHaveText(number + ' · 현장0.png · 불합격');
  expect(await choice.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
  await page.route(
    '**' + base + '/field/candidates',
    async (route) => {
      const body = route.request().postDataJSON();
      expect(body.decisionRevision).toBe(1);
      await route.continue({ postData: JSON.stringify({ ...body, decisionRevision: 0 }) });
    },
    { times: 1 },
  );
  await send.click();
  await expect(page.getByRole('alert')).toContainText('다른 곳에서 먼저 바뀌었습니다.');
  await expect(pick).toHaveValue('');
  await expect(send).toBeDisabled();
  await pick.selectOption(start.body.id + '-' + rows.items[0]!.id);
  await send.click();
  const flagged = page.getByRole('button', { name: '검토 대상으로 표시하고 보내기' });
  const source = page.getByRole('link', { name: '원래 검사 보기' });
  await expect(source.or(flagged)).toBeVisible();
  if (await flagged.isVisible()) await flagged.click();
  await expect(source).toBeVisible();
  const link = await page
    .getByRole('link', { name: '이름표 검토', exact: true })
    .getAttribute('href');
  expect(link).toMatch(/\/data\?photo=p_[a-f0-9]{32}$/);
  const linked = await page.context().newPage();
  await linked.goto(link!);
  await expect(linked.getByRole('dialog').locator('.lb-title')).toContainText('현장0.png');
  await linked.close();
  await page
    .locator('summary')
    .filter({ hasText: /^제안된 이름표 검토/ })
    .click();
  await page.getByLabel('확정할 이름표').selectOption('불량');
  await fieldCapture(page, 'proposal');
  const second = await page.context().newPage();
  await second.goto(page.url());
  await second.route(
    '**' + base + '/photos/*/thumbnail*',
    (route) => route.abort('connectionreset'),
    { times: 1 },
  );
  await second
    .locator('summary')
    .filter({ hasText: /^제안된 이름표 검토/ })
    .click();
  await second.getByLabel('확정할 이름표').selectOption('양품');
  const proposal = second.getByRole('group', { name: '현장0.png' });
  await expect(proposal.getByRole('alert')).toContainText('사진을 불러오지 못했습니다.');
  const accept = proposal.getByRole('button', { name: '제안 채택' });
  await expect(accept).toBeDisabled();
  await expect(proposal.getByRole('button', { name: '제안 제외' })).toBeDisabled();
  const attempts: string[] = [];
  second.on('request', (request) => {
    if (request.url().endsWith(base + '/photos/move')) attempts.push(request.method());
  });
  await proposal.press('a');
  await proposal.press('r');
  await proposal.getByRole('button', { name: '사진 다시 불러오기' }).click();
  await expect(accept).toBeEnabled();
  await expect(proposal.getByRole('img')).toHaveCSS('object-fit', 'contain');
  await proposal.getByRole('button', { name: '현장0.png 크게 보기' }).click();
  const viewer = second.getByRole('dialog');
  await expect(viewer).toBeVisible();
  await second.keyboard.press('a');
  await second.keyboard.press('r');
  await second.keyboard.press('Escape');
  await expect(viewer).toHaveCount(0);
  expect(attempts).toEqual([]);
  await expect(second.locator('.stat-row b').first()).toHaveText('0장');
  await expect(second.getByText(/현장 후보 1장/)).toBeVisible();
  // 판을 빼고 전송한 경우 서버가 거절하며, 아직 남은 제안은 다시 선택할 수 있다.
  const target = page.getByRole('group', { name: '현장0.png' });
  await page.route(
    '**' + base + '/photos/move',
    async (route) => {
      const body = route.request().postDataJSON();
      expect(Object.values(body.revisions)).toEqual([0]);
      delete body.revisions;
      await route.continue({ postData: JSON.stringify(body) });
    },
    { times: 1 },
  );
  await target.press('a');
  await expect(page.getByRole('alert')).toContainText(
    '화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.',
  );
  await expect(page.getByRole('button', { name: '제안 채택' })).toBeEnabled();
  expect((await api<FieldSummary>(base + '/field')).confirmed).toBe(0);
  await page.getByRole('group', { name: '현장0.png' }).press('a');
  await expect.poll(async () => (await api<FieldSummary>(base + '/field')).confirmed).toBe(1);
  await expect(target).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await second.getByRole('group', { name: '현장0.png' }).press('a');
  await expect(second.getByRole('group', { name: '현장0.png' })).toHaveCount(0);
  const conflict = second.getByRole('alert');
  await expect(conflict).toContainText(
    '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
  );
  await expect(conflict).toContainText('현장0.png');
  await second.getByRole('button', { name: '안내 닫기', exact: true }).click();
  await expect(conflict).toHaveCount(0);
  await expect(second.locator('.stat-row b').first()).toHaveText('1장');
  const live = await api<{ items: { name: string; label: string }[] }>(base + '/photos?limit=100');
  expect(live.items.find((item) => item.name === '현장0.png')?.label).toBe('불량');
  await second.close();
  // 이미 확정한 사진은 다시 보내도 기존 이름표를 보존하고 제안 이력만 돌려준다.
  const resending = page.waitForResponse((r) => r.url().endsWith(base + '/field/candidates'));
  await send.click();
  if ((await resending).status() === 409) await flagged.click();
  await expect(
    page.getByRole('status').filter({ hasText: '판정 이력만 보관했습니다' }),
  ).toContainText('새로 검토할 제안이 없습니다.');
  await expect(page.getByRole('link', { name: '기존 이름표 보기' })).toBeVisible();
  await expect(page.getByRole('link', { name: '이름표 검토', exact: true })).toHaveCount(0);
  await expect(target).toHaveCount(0);
  await expect(page.locator('.stat-row b').first()).toHaveText('1장');
  await pick.selectOption(start.body.id + '-' + rows.items[1]!.id);
  await page.getByRole('button', { name: '평가 목록에 담기' }).click();
  const staleId = start.body.id + '-' + rows.items[2]!.id;
  await pick.selectOption(staleId);
  await page.getByRole('button', { name: '평가 목록에 담기' }).click();
  await page.route(
    '**' + base + '/field/holdout',
    async (route) => {
      const body = route.request().postDataJSON();
      expect(Object.values(body.decisionRevisions)).toEqual([1, 1]);
      body.decisionRevisions[staleId] = 0;
      await route.continue({ postData: JSON.stringify(body) });
    },
    { times: 1 },
  );
  await page.getByRole('button', { name: '평가 사진으로 고정' }).click();
  await page.getByRole('button', { name: '고정', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('다른 곳에서 먼저 바뀌었습니다.');
  await expect(page.getByText(/판정이 바뀐 ‘현장2.png’/)).toBeVisible();
  await expect(page.locator('.held-list li')).toHaveCount(1);
  await expect(page.locator('.held-list')).toContainText('현장1.png · 불합격');
  await page.getByRole('button', { name: '평가 사진으로 고정' }).click();
  await page.getByRole('button', { name: '고정', exact: true }).click();
  await expect(page.getByText('평가 사진 1장을 고정했습니다.')).toBeVisible();
  await page.reload();
  await expect(page.locator('summary', { hasText: /^고정한 사진으로 모델 비교/ })).toContainText(
    '고정한 평가 사진 1장',
  );
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  await pick.selectOption(start.body.id + '-' + rows.items[2]!.id);
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await expect(send).toBeEnabled();
  await pick.selectOption(start.body.id + '-' + rows.items[1]!.id);
  await expect(send).toBeDisabled();
  await expect(pick.locator('option:checked')).toContainText('평가 사진');
  await expect(page.getByText(/이미 고정한 평가 사진입니다/)).toBeVisible();
  await page
    .locator('summary')
    .filter({ hasText: /^고정한 사진으로 모델 비교/ })
    .click();
  await expect(page.getByText(/평가 사진을 고정한 뒤 학습한 모델이 없습니다/)).toBeVisible();
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  await expect(page.getByText(/11장 검사/)).toBeVisible();
  await expect(page.getByRole('heading', { name: '검사량과 현재 판정' })).toBeVisible();
  await expect(page.locator('.drift-facts')).toContainText('하루 평균 약 1.6장');
  await expect(page.locator('.drift-facts li').filter({ hasText: '확인 대기' })).toContainText(
    '0장 · 0%',
  );
  const initialReviews = rows.items.filter((r) => r.verdict === 'REVIEW').length;
  await expect(page.getByRole('row', { name: /^재검률/ })).toContainText(
    `11장 중 ${initialReviews}장`,
  );
  await expect(page.locator('.lead')).toContainText('현재 운영 모델이 판정한 사진만 셉니다(');
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  await page.getByLabel('사진 특성 변화', { exact: true }).fill('0');
  await page.getByLabel('재검률', { exact: true }).fill('0');
  await page.getByLabel('합격 → 불합격 변경률', { exact: true }).fill('0');
  await page.getByRole('button', { name: '허용 범위 저장' }).click();
  await expect(page.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await fieldCapture(page, 'thresholds');
  await page
    .locator('summary')
    .filter({ hasText: /^허용 범위/ })
    .click();
  // 자동 합격을 보류한 날뿐이다. 허용 범위가 0이어도 재검률은 보이기만 하고 허용 범위를 적용하지 않는다(S39).
  await expect(page.getByRole('row', { name: /^재검률/ })).toContainText(
    '적용하지 않음자동 합격 보류 중',
  );
  // 사진 특성은 그대로 비교한다.
  await expect(page.locator('#drift-state')).toContainText('허용 범위를 벗어난 항목이');
  const evidence = page.getByRole('img', { name: '근거 사진 1', exact: true }).first();
  await expect(evidence).toBeVisible();
  await expect
    .poll(() => evidence.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
  await fieldCapture(page, 'alert');
  // 변화 감지는 운영 현황으로 돌아간다. 현장에서 배운 것은 모델 묶음에 있다.
  await page.locator('.op-tabs').getByRole('link', { name: '모델', exact: true }).click();
  await page.getByRole('link', { name: '현장에서 배운 것' }).click();
  for (const photo of rows.items.slice(2)) {
    const proposed = await api<{ photoId: string }>(base + '/field/candidates', {
      decisionId: start.body.id + '-' + photo.id,
      flagged: true,
    });
    // A label save names the revision it read (two people can edit the same photo).
    const listed = await api<{ items: { id: string; revision?: number }[] }>(
      base + '/photos?limit=500',
    );
    const revision = listed.items.find((p) => p.id === proposed.photoId)?.revision;
    expect(revision).toBeDefined();
    await api(base + '/photos/' + proposed.photoId, { label: '불량', revision }, 'PATCH');
  }
  await page.reload();
  await expect(page.getByRole('link', { name: '다시 학습하기' })).toBeVisible();
  await expect(page.locator('.stat-row b').first()).toHaveText('10장');
  await expect(page.getByText(/이름표를 확인한 현장 사진이 10장 이상입니다/)).toBeVisible();
  await fieldCapture(page, 'suggestion');
  const candidate = await trainFast(id);
  expect(candidate).not.toBe(original);
  await page.reload();
  await page
    .locator('summary')
    .filter({ hasText: /^고정한 사진으로 모델 비교/ })
    .click();
  await page.getByLabel('비교할 모델').selectOption(candidate);
  await page.getByRole('button', { name: '비교하기', exact: true }).click();
  await expect(page.getByText(/평가 사진 1장 중 운영 모델은/)).toBeVisible({
    timeout: 60_000,
  });
  expect((await api<FieldSummary>(base + '/field')).activeModelId).toBe(original);
  const comparison = page.getByRole('table', { name: '고정한 사진의 판정 비교' });
  await expect(comparison).toContainText('놓친 불량');
  await expect(comparison.getByText('양품 없음')).toHaveCount(2);
  await expect(comparison.getByRole('row')).toHaveCount(3);
  await page.getByText('사진별 결과 1장', { exact: true }).click();
  const photo = page.getByRole('table', { name: '사진별 결과 1장' });
  await expect(photo).toContainText('현장1.png');
  await expect(photo.getByRole('row').nth(1).getByRole('cell').first()).toHaveText('불합격');
  await fieldCapture(page, 'comparison');
  const open = photo.getByRole('button', { name: '고정한 사진 크게 보기 · 현장1.png' });
  const verdicts = await photo.getByRole('row').nth(1).getByRole('cell').allInnerTexts();
  const sealed = page.waitForResponse(
    (response) => response.url().includes('/field/holdout/') && response.url().endsWith('/image'),
  );
  await open.click();
  expect((await sealed).status()).toBe(200);
  const holdoutViewer = page.getByRole('dialog', { name: '현장1.png' });
  await expect(holdoutViewer.getByRole('img', { name: '현장1.png' })).toBeVisible();
  await expect(holdoutViewer).toContainText('사람의 판정 불합격');
  for (const [i, label] of ['운영 모델', '새 모델'].entries()) {
    await expect(holdoutViewer).toContainText(label + ' ' + verdicts[i + 1]);
  }
  await holdoutViewer.getByRole('button', { name: '100%' }).click();
  await expect(holdoutViewer.locator('.zs-viewport')).toHaveAttribute('data-zoom', '1.0000');
  await holdoutViewer.locator('.zs-content').hover();
  await expect(holdoutViewer.getByText(/미리 보기 기준/)).toHaveCount(0);
  await expect(holdoutViewer.locator('.zs-coord')).toHaveText(/X 3[12] · Y 3[12]/);
  await expect(holdoutViewer.locator('.zs-pixel')).toHaveText(/^R 1[56]\d G 1[567]\d B 1[678]\d$/);
  await page.keyboard.press('Escape');
  await expect(open).toBeFocused();
  await designate(page, page.getByRole('button', { name: '운영 모델로 지정…', exact: true }));
  await expect(page.getByText('운영 모델을 지정했습니다.', { exact: true })).toBeVisible();
  expect((await api<FieldSummary>(base + '/field')).activeModelId).toBe(candidate);
  await page.locator('a.crumb').click();
  await expect(page.locator('.designation-history').first()).toContainText(
    '고정한 사진에서 불량 1장 중 놓친 불량',
  );
});

test('현장 화면에서 응답을 기다리거나 요청이 거절되면 해당 상태를 알립니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 응답 확인',
    task: 'classification',
  });
  for (const path of ['field', 'drift']) {
    const endpoint = new RegExp('/api/v2/projects/' + id + '/' + path + '(\\?.*)?$');
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(endpoint, async (route) => {
      await gate;
      await route.fulfill({
        status: 403,
        json: { code: 'forbidden', message: '이 작업에 필요한 권한이 없습니다.' },
      });
    });
    await page.goto('/p/' + id + '/result/' + path);
    await expect(page.locator('.state-block')).toBeVisible();
    await fieldCapture(page, path + '-loading');
    release();
    await expect(page.getByRole('alert')).toBeVisible({ timeout: 20000 });
    await fieldCapture(page, path + '-error');
    await page.unrouteAll({ behavior: 'wait' });
    await page.getByRole('button', { name: '다시 시도' }).click();
    await expect(page.locator('#main .card').first()).toBeVisible();
  }
});

test('두 창에서 변화 감지의 허용 범위를 바꿀 때 다른 담당자의 최신 값과 입력한 값을 함께 확인합니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '변화 감지 동시 수정',
    task: 'classification',
  });
  const path = `/p/${id}/operate/drift`;
  const other = await page.context().newPage();
  const review = page.getByLabel('재검률', { exact: true });
  const input = other.getByLabel('사진 특성 변화', { exact: true });
  const save = page.getByRole('button', { name: '허용 범위 저장' });
  const otherSave = other.getByRole('button', { name: '허용 범위 저장' });
  const saved = page.getByRole('status').filter({ hasText: /저장됨 · / });
  const summary = page.locator('summary', { hasText: /^허용 범위/ });
  await page.goto(path);
  await summary.click();
  await review.fill('20.019');
  await save.click();
  await expect(saved).toBeVisible();
  await page.reload();
  await summary.click();
  await expect(review).toHaveValue('20.019');
  await other.goto(path);
  await other.locator('summary', { hasText: /^허용 범위/ }).click();
  await input.fill('21');
  await review.fill('15');
  await save.click();
  await expect(saved).toBeVisible();
  await review.fill('19');
  await expect(saved).toBeHidden();
  await expect(
    page.getByRole('status').filter({ hasText: '저장하지 않은 변경이 있습니다.' }),
  ).toBeVisible();

  // 충돌 직후 한 차례 조회까지 실패해도 편집한 값을 버리지 않습니다.
  await other.route('**/drift?days=*', (route) => route.abort(), { times: 1 });
  const conflict = other.waitForResponse((r) => r.url().endsWith('/drift/thresholds'));
  await otherSave.click();
  expect((await conflict).status()).toBe(409);
  const retry = other.getByRole('button', { name: '다시 시도', exact: true });
  await expect(retry).toBeVisible();
  await expect(input).toHaveValue('21');
  await expect(otherSave).toBeDisabled();
  await retry.click();
  await expect(other.getByLabel('재검률', { exact: true })).toHaveValue('15');
  await expect(input).toHaveValue('21');
  await expect(otherSave).toBeDisabled();
  await other.getByRole('button', { name: '최신 값과 비교했습니다' }).click();
  await otherSave.click();
  await expect(other.getByRole('status').filter({ hasText: /저장됨 · / })).toBeVisible();
  await other.close();
  await page.getByRole('button', { name: '저장한 값으로 되돌리기' }).click();
  await expect(review).toHaveValue('15');
  await expect(page.getByLabel('사진 특성 변화', { exact: true })).toHaveValue('21');
  await expect(saved).toBeHidden();
  await page.reload();
  await expect(summary).toContainText('재검률 15% · 합격 → 불합격 2% · 사진 특성 21%');
});
