import { expect, test, type Page } from '@playwright/test';
import type { ManifestEvaluation, PhotoResponse, RegionModelStatus } from '../src/api/generated';
import { partImage } from './images';
import { api, trainFast, upload } from './site-helpers';

/**
 * 진짜 백엔드의 검사 영역 (2-A). 합성 양품/불량 분류 프로젝트를 학습해 운영 모델로 지정한 뒤, 화면에서 검사 영역과 가리는
 * 제외 영역을 그려 저장한다. 서버가 새 판을 기록하고 운영 모델의 자동 합격을 보류하며, 모델이 보는 사진은 서버가
 * 가린 곳을 회색으로 칠해 만든다. 다시 평가하면 놓침 여부를 별도로 확인한다. 사진은 모두 시험이 만든 합성 PNG다.
 */

type RegionState = {
  region: { revision: number; masked: boolean; include: unknown[]; exclude: unknown[] };
  activeModel: RegionModelStatus | null;
  history: { revision: number; note: string | null; activeModelId: string | null }[];
};

const stage = (page: Page) => page.getByTestId('region-stage');

async function drag(page: Page, from: [number, number], to: [number, number]) {
  await stage(page).scrollIntoViewIfNeeded();
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('no stage');
  const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(from));
  await page.mouse.down();
  await page.mouse.move(...at(to), { steps: 6 });
  await page.mouse.up();
}

test('검사 영역: 현재 사진을 읽지 못하면 그리기와 저장을 막고 다른 사진에서 초안을 복원한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '영역 원본 확인',
    task: 'classification',
  });
  await upload(
    id,
    [1, 2].map((i) => ({ name: i + '.png', buffer: partImage(i, false) })),
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  const image = /\/photos\/[^/]+\/(?:original|preview|thumbnail)(?:\?|$)/;
  const draw = page.getByRole('button', { name: '검사 영역 □' });
  const save = page.getByRole('button', { name: '검사 영역 저장' });
  const retry = page.getByRole('button', { name: '사진 다시 불러오기' });
  const broken = () => page.route(image, (route) => route.abort('connectionreset'));
  await broken();
  await page.goto(`/p/${id}/settings/region`);
  await expect(draw).toBeDisabled();
  await expect(retry).toBeVisible();
  await expect(draw).toHaveCSS('cursor', 'not-allowed');
  await expect(save).toBeDisabled();
  await page.unroute(image);
  await retry.click();
  await draw.click();
  await drag(page, [0.1, 0.1], [0.8, 0.8]);
  await expect(save).toBeEnabled();
  await broken();
  await page.getByRole('button', { name: '다음 사진' }).click();
  await expect(retry).toBeVisible();
  await expect(draw).toBeDisabled();
  await page.keyboard.press('Delete');
  await expect(save).toBeDisabled();
  await page.unroute(image);
  await page.getByRole('button', { name: '이전 사진' }).click();
  await expect(draw).toBeEnabled();
  await expect(save).toBeEnabled();
  await expect(page.getByText('검사 영역 1 · 사각형', { exact: true })).toBeVisible();
});

async function designatedProject(name: string) {
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 15 ? '정상' : '불량'}/${i}.png`,
      buffer: partImage(i + 70, i >= 15),
    })),
  );
  // 사진 화면을 거치지 않는 시험 준비에서도 정상 역할을 학습 전에 확정한다.
  const roles = await api(`/projects/${id}`, { normalLabel: '정상' }, 'PATCH');
  expect(roles).toMatchObject({ normalLabel: '정상' });
  const modelId = await trainFast(id);
  await api(`/projects/${id}/models/${modelId}/active`, { reason: name }, 'PUT');
  return { id, modelId };
}

async function confirmEarlyPass(page: Page, modelId: string, minimum: number) {
  const dialog = page.getByRole('alertdialog', {
    name: '자동 합격 예외를 허용하시겠습니까?',
    exact: true,
  });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('현장 확인이 끝나기 전에도');
  await expect(dialog).toContainText('불량이 사람 확인 없이 통과할 수 있습니다.');
  await expect(dialog).toContainText('모델 ' + modelId.replace(/^job_/, '').slice(0, 6));
  await expect(dialog).toContainText(`최소 불량 사진 수 · ${minimum}장`);
  const input = dialog.getByRole('textbox');
  await expect(input).toHaveValue('');
  await input.fill('자동 합격 허용');
  await dialog.getByRole('button', { name: '확인하고 저장', exact: true }).click();
  await expect(dialog).toBeHidden();
}

test('최소 불량 사진 수가 바뀌면 예전 창의 예외를 막고 허용 당시의 숫자를 남긴다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const { id, modelId } = await designatedProject('예외 허용 기준 변경');
  const base = `/projects/${id}`;
  await page.goto(`/p/${id}/operate`);
  await page.getByText('기준 및 예외 변경').click();
  const checkbox = page.getByRole('checkbox', { name: /기준 미충족 시 자동 합격 예외 허용/ });
  const reason = page.getByRole('textbox', { name: '변경 사유', exact: true });
  const count = page.getByRole('textbox', { name: '최소 불량 사진 수', exact: true });
  await expect(count).toHaveAttribute('inputmode', 'numeric');
  const save = page.getByRole('button', { name: '저장', exact: true });
  await expect(count).toHaveAttribute('placeholder', '30');
  await checkbox.check();
  await reason.fill('처음에 본 조건입니다.');
  await checkbox.uncheck();
  await expect(save).toBeDisabled();
  await count.fill('30');
  await expect(save).toBeDisabled();
  await count.clear();
  await checkbox.check();
  await expect(page.getByText(/현장 확인이 끝나기 전에도/)).toBeVisible();
  await save.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('처음에 본 조건입니다.');
  await dialog.getByRole('textbox').fill('자동 합격');
  await expect(dialog.getByRole('button', { name: '확인하고 저장', exact: true })).toBeDisabled();
  await expect(dialog.getByText('입력한 문구가 다릅니다.')).toBeVisible();
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(reason).toHaveValue('처음에 본 조건입니다.');
  expect(await api(base + '/operations-status')).toMatchObject({
    passCriterion: { exceptionEnabled: false, minimumDefects: 30 },
  });
  await page.route(
    '**/pass-criterion',
    async (route) => {
      const req = route.request();
      expect(req.headers()['if-match']).toMatch(/^"[0-9a-f]{64}"$/);
      expect(req.postDataJSON()).toMatchObject({
        expectedModelId: modelId,
        allowException: true,
        expectedReleaseRevision: expect.stringMatching(/^"release-/),
      });
      const current = await api<{ passCriterionRevision: string }>(base + '/operations-status');
      expect(req.postDataJSON().expectedRevision).toBe(current.passCriterionRevision);
      expect(req.postDataJSON().expectedRevision).toMatch(/^[0-9a-f]{64}$/);
      expect(req.postDataJSON().expectedRevision).not.toBe(req.headers()['if-match']);
      expect(req.postDataJSON().confirmation).toBe('자동 합격 허용');
      await api(
        base + '/pass-criterion',
        {
          expectedModelId: modelId,
          expectedRevision: current.passCriterionRevision,
          minimumDefects: 40,
          reason: '현장 승인 수량을 높였습니다.',
        },
        'PUT',
      );
      await route.continue();
    },
    { times: 1 },
  );
  const stale = page.waitForResponse('**/pass-criterion');
  await save.click();
  await confirmEarlyPass(page, modelId, 30);
  const response = await stale;
  expect(response.status()).toBe(409);
  expect(await response.json()).toMatchObject({ code: 'criterion_changed' });
  await expect(
    page.getByText(/자동 합격 기준이나 근거가 바뀌어 입력한 내용을 저장할 수 없습니다/),
  ).toBeVisible();
  await expect(reason).toHaveValue('처음에 본 조건입니다.');
  await expect(save).toBeDisabled();
  await page.getByRole('button', { name: '입력을 지우고 다시 작성' }).click();
  await expect(count).toHaveAttribute('placeholder', '40');
  await expect(checkbox).not.toBeChecked();
  await checkbox.check();
  await reason.fill('검증 불량 사진 수를 다시 확인했습니다.');
  await save.click();
  await confirmEarlyPass(page, modelId, 40);
  await expect(page.getByText(/예외 허용 · 검증 불량 사진 수를 다시 확인했습니다/)).toBeVisible();
  await count.fill('45');
  await expect(checkbox).not.toBeChecked();
  await expect(page.getByText(/최소 불량 사진 수를 바꾸면 기존 예외가 해제됩니다/)).toBeVisible();
  await reason.fill('승인 없이 새 기준을 적용합니다.');
  const stricter = page.waitForResponse('**/pass-criterion');
  await save.click();
  expect(await (await stricter).json()).toMatchObject({
    minimumDefects: 45,
    exceptionEnabled: false,
  });
  await page.getByText('지정 이력 보기').click();
  const history = page.getByRole('region', { name: '자동 합격 기준 변경 이력' });
  await expect(
    history.getByRole('listitem').filter({ hasText: '허용 당시 불량 사진' }),
  ).toContainText(`번호 ${modelId.replace(/^job_/, '').slice(0, 6)}`);
  await expect(history).toContainText('허용 당시 불량 사진 최소 40장 · 목표 미검률 5% · 합격 기준');
  await expect(history).toContainText('최소 불량 사진 40장 → 45장 · 자동 합격 예외 해제');
  await expect(history).not.toContainText('처음에 본 조건입니다.');
});

test('판정 기준이 바뀌면 이전 창의 예외 허용을 거절하고 확인한 새 기준에서만 허용한다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const { id, modelId } = await designatedProject('판정 기준 변경');
  const base = `/projects/${id}`;
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/operate`);
  await page.getByText('기준 및 예외 변경').click();
  const checkbox = page.getByRole('checkbox', { name: /기준 미충족 시 자동 합격 예외 허용/ });
  const reason = page.getByRole('textbox', { name: '변경 사유', exact: true });
  const save = page.getByRole('button', { name: '저장', exact: true });
  await checkbox.check();
  await reason.fill('이전 판정 기준을 확인했습니다.');
  await page.route(
    '**/pass-criterion',
    async (route) => {
      expect(route.request().postDataJSON()).toMatchObject({
        expectedRuleRevision: 0,
        expectedModelId: modelId,
        allowException: true,
      });
      await api(base, { reviewThreshold: 1 }, 'PATCH');
      await route.continue();
    },
    { times: 1 },
  );
  const stale = page.waitForResponse('**/pass-criterion');
  await save.click();
  await confirmEarlyPass(page, modelId, 30);
  expect((await stale).status()).toBe(409);
  await expect(page.getByText(/판정 기준이 바뀌어 입력한 내용을 저장할 수 없습니다/)).toBeVisible();
  await expect(save).toBeDisabled();
  await expect(reason).toHaveValue('이전 판정 기준을 확인했습니다.');
  await page.getByRole('button', { name: '입력을 지우고 다시 작성' }).click();
  await expect(checkbox).not.toBeChecked();
  await expect(reason).toHaveValue('');
  await expect(page.getByText('현재 합격 기준 100%.')).toBeVisible();
  await checkbox.check();
  await reason.fill('변경한 판정 기준을 확인했습니다.');
  const approved = page.waitForResponse('**/pass-criterion');
  await save.click();
  await confirmEarlyPass(page, modelId, 30);
  const result = await approved;
  expect(result.status()).toBe(200);
  expect(await result.json()).toMatchObject({ ruleRevision: 1, exceptionEnabled: true });
  await expect(page.getByText(/예외 허용 · 변경한 판정 기준을 확인했습니다/)).toBeVisible();
  await api(base, { reviewThreshold: null }, 'PATCH');
  await page.reload();
  await page.getByText('기준 및 예외 변경').click();
  await expect(checkbox).not.toBeChecked();
  const updated = await api(`${base}/operations-status`);
  expect(updated).toMatchObject({ passCriterion: { ruleRevision: 2, exceptionEnabled: false } });
});

test('검사 영역: 그려 저장하면 서버가 판을 올리고 운영 모델의 자동 합격을 보류하며, 다시 평가한 결과와 가린 곳을 확인한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id, modelId } = await designatedProject('검사 영역 시험');

  await api(
    `/projects/${id}/pass-criterion`,
    {
      expectedModelId: modelId,
      expectedRevision: (
        await api<{ passCriterionRevision: string }>(`/projects/${id}/operations-status`)
      ).passCriterionRevision,
      confirmation: '자동 합격 허용',
      allowException: true,
      reason: '변경 전 영역 확인',
    },
    'PUT',
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/settings`);
  // 이어서 새 모델을 만들어도 두 모델 모두 학습 당시에는 전체 사진을 사용한다.
  const candidate = await trainFast(id);
  expect(candidate).not.toBe(modelId);
  const card = page.locator('[aria-labelledby="region-card-title"]');
  await expect(card).toContainText('사진 전체를 검사합니다.');
  await card.getByRole('link', { name: '검사 영역 설정' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 영역');
  await expect(page.getByText('운영 모델이 지금 검사 영역으로 평가되었습니다')).toBeVisible();

  // 목록을 받지 못하면 빈 사진 안내 대신 복구할 방법이 있어야 한다.
  const list = /\/projects\/[^/]+\/photos(?:\?|$)/;
  await page.route(list, (route) => route.abort('connectionreset'));
  await page.reload();
  await expect(page.getByRole('alert')).toContainText(
    '검사 영역을 확인할 사진 목록을 불러오지 못했습니다.',
  );
  await expect(page.getByText(/사진을 가져온 뒤/)).toHaveCount(0);
  await page.unroute(list);
  await page.getByRole('button', { name: '다시 시도' }).click();
  await expect(stage(page)).toBeVisible();

  // 결과를 보고 운영으로 나간 창이 다른 창의 영역 변경 뒤 돌아오는 경우도 확인한다.
  const revisit = await page.context().newPage();
  await revisit.goto(`/p/${id}/result`);
  await expect(
    revisit.getByTestId('decision-strip').locator('[data-figure="review"]'),
  ).toContainText('1,000장 중');
  await expect(revisit.getByTestId('threshold-preview')).toBeVisible();
  await revisit.getByRole('button', { name: '운영', exact: true }).click();
  await expect(revisit).toHaveURL(/\/operate/);

  // 부품이 있는 가운데를 검사 영역으로, 오른쪽 위 모서리를 가리는 제외 영역으로
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  await drag(page, [0.12, 0.08], [0.88, 0.92]);
  await page.getByRole('button', { name: '제외 영역 □' }).click();
  await drag(page, [0.8, 0.1], [0.87, 0.25]);
  await page
    .locator('.rg-ex')
    .getByRole('radio', { name: /가리고 검사하지 않음/ })
    .check();
  await page.locator('.rg-ex').getByLabel('가리는 사유').fill('고정 지그 자리');
  // Keep the first tab's request in flight while the second one saves a new region.
  const firstTab = await page.context().newPage();
  await firstTab.goto(`/p/${id}/operate`);
  await firstTab.getByText('기준 및 예외 변경').click();
  await firstTab.getByLabel('최소 불량 사진 수').fill('29');
  await firstTab.getByLabel('변경 사유').fill('이전 판을 확인했습니다.');
  let resume!: () => void;
  const hold = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await firstTab.route('**/pass-criterion', async (route) => {
    await hold;
    await route.continue();
  });
  const sent = firstTab.waitForRequest('**/pass-criterion');
  const refused = firstTab.waitForResponse('**/pass-criterion');
  await firstTab.getByRole('button', { name: '저장', exact: true }).click();
  const relax = firstTab.getByRole('alertdialog');
  await expect(relax.getByRole('button', { name: '확인하고 저장' })).toBeDisabled();
  await relax.getByRole('textbox').fill('기준 완화');
  await relax.getByRole('button', { name: '확인하고 저장' }).click();
  expect((await sent).postDataJSON()).toMatchObject({
    expectedRegionRevision: 0,
    confirmation: '기준 완화',
    minimumDefects: 29,
  });
  await page.getByLabel('변경 메모 (선택)').fill('시험용 영역');
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByText('검사 영역 판 1을 저장했습니다.')).toBeVisible();
  await expect(page.getByText('자동 합격 보류 중 · 운영 모델을 다시 평가하십시오')).toBeVisible();

  resume();
  expect((await refused).status()).toBe(409);
  await expect(
    firstTab.getByText(/검사 영역이 바뀌어 입력한 내용을 저장할 수 없습니다/),
  ).toBeVisible();
  await expect(firstTab.locator('[aria-labelledby="op-status"]')).toContainText(
    '현재 검사 영역으로 평가하기 전에는',
  );
  await expect(firstTab.getByLabel('최소 불량 사진 수')).toHaveValue('29');
  await expect(firstTab.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await firstTab.getByRole('button', { name: '입력을 지우고 다시 작성' }).click();
  await expect(firstTab.getByLabel('최소 불량 사진 수')).toHaveValue('');
  await expect(firstTab.getByLabel('최소 불량 사진 수')).toHaveAttribute('placeholder', '30');
  await firstTab.close();
  const saved = await api<RegionState>(`/projects/${id}/inspection-region`);
  expect(saved.region).toMatchObject({ revision: 1, masked: true });
  expect(saved.region.include).toHaveLength(1);
  expect(saved.region.exclude).toHaveLength(1);
  expect(saved.activeModel).toMatchObject({ evaluated: false, passesHeld: true });
  expect(saved.history[0]).toMatchObject({
    revision: 1,
    note: '시험용 영역',
    activeModelId: modelId,
  });

  // 모델이 보는 사진: 저장한 영역이면 서버가 만든 입력을 그대로 보인다
  await page.route('**/region-preview.jpg*', (route) => route.abort('connectionreset'));
  await page.getByLabel('모델이 보는 사진').check();
  await expect(page.getByRole('alert')).toContainText('모델에 입력할 사진을 불러오지 못했습니다.');
  await expect(page.getByText('서버가 만든 모델 입력입니다.')).toHaveCount(0);
  await expect(page.locator('.rg-preview-cover')).toBeVisible();
  await expect(page.locator('img.rg-preview')).toBeHidden();
  await page.unroute('**/region-preview.jpg*');
  await page.getByRole('button', { name: '검사 영역 다시 불러오기' }).click();
  const preview = page.locator('img.rg-preview');
  await expect(preview).toHaveAttribute('src', /region-preview\.jpg/);
  await expect
    .poll(() => preview.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth))
    .toBeGreaterThan(0);
  await expect(page.getByText('서버가 만든 모델 입력입니다.')).toBeVisible();
  await page.getByLabel('모델이 보는 사진').uncheck();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(1366);

  const exported = await page.context().newPage();
  await exported.setViewportSize({ width: 1366, height: 768 });
  const evidence = exported.locator('#pass-evidence').getByRole('button', { name: /근거 보기/ });
  const trainingScore = exported.locator('.score .cap').first();
  let scoreTop: number;
  let waitingTop: number;
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  await exported.route('**/routing-forecast', async (route) => {
    await delayed;
    await route.continue();
  });
  await revisit.route(/\/(?:routing-forecast|evaluation-charts)$/, async (route) => {
    await delayed;
    await route.continue();
  });
  await exported.goto(`/p/${id}/result`);
  try {
    await revisit.getByRole('button', { name: '결과 확인', exact: true }).click();
    await expect(revisit.getByTestId('result-region')).toContainText(
      '검사 영역을 확인하고 있습니다.',
    );
    await expect(revisit.locator('[data-figure="miss"] .decision-num')).toHaveCount(0);
    await expect(revisit.getByTestId('threshold-preview')).not.toBeVisible();
    await expect(exported.getByTestId('result-region')).toContainText(
      '검사 영역을 확인하고 있습니다.',
    );
    await expect(exported.locator('.score .cap').first()).toContainText('학습 당시 검사 영역');
    await expect(exported.locator('[data-figure="miss"] .decision-num')).toHaveCount(0);
    await expect(exported.getByTestId('readiness-region')).toContainText('검사 영역 확인 중');
    await expect(exported.getByTestId('readiness-region')).not.toContainText('놓친 불량 0장');
    await expect(evidence).toBeVisible();
    scoreTop = (await trainingScore.boundingBox())!.y;
    waitingTop = (await evidence.boundingBox())!.y;
  } finally {
    release();
  }
  await revisit.unrouteAll({ behavior: 'wait' });
  await expect(revisit.getByTestId('previous-region-preview')).toBeVisible();
  await revisit.close();
  await exported.unrouteAll({ behavior: 'wait' });
  const estimate = exported.getByTestId('decision-strip').locator('[data-figure="review"]');
  await expect(exported.getByTestId('result-region')).toContainText('이전 검사 영역');
  expect(Math.abs((await evidence.boundingBox())!.y - waitingTop)).toBeLessThan(8);
  expect(Math.abs((await trainingScore.boundingBox())!.y - scoreTop)).toBeLessThan(8);
  await expect(exported.locator('.score .cap').first()).toContainText('학습 당시 검사 영역');
  const historical = exported.getByTestId('previous-region-preview');
  await expect(historical.locator('summary')).toContainText('학습 당시 검사 영역');
  await expect(historical.getByTestId('threshold-preview')).not.toBeVisible();
  await historical.locator('summary').click();
  await expect(historical).toContainText(
    '현재 영역에서 놓칠 불량이나 재검 수를 나타내지 않습니다.',
  );
  await expect(historical.locator('.tp-clear, .is-clear')).toHaveCount(0);
  await historical.locator('summary').click();
  await expect(exported.locator('#pass-evidence')).toContainText(
    '현재 검사 영역으로 평가하기 전에는',
  );
  const operator = await page.context().newPage();
  await operator.goto(`/p/${id}/operate`);
  await expect(operator.getByText(/현재 검사 영역으로 평가하기 전에는/).first()).toBeVisible();
  await expect(operator.getByText(/학습 당시의 저장 평가는 현재 검사 영역/)).toBeVisible();
  await expect(
    operator.getByText(/학습 당시 검사 영역 · 저장 평가 · 비교한 불량 사진/),
  ).toBeVisible();
  await expect(operator.getByText(/현장에서 확인한 불량 부품이 아직 없습니다/)).toBeVisible();
  await expect(operator.getByText(/현장에서 확인한 불량 부품이 아직 없습니다/)).not.toContainText(
    '미측정입니다. ·',
  );
  await expect(operator.getByText(/놓친 불량 0개/)).toHaveCount(0);
  await expect(operator.getByText(/저장 평가 기준 충족/)).toHaveCount(0);
  await operator.getByText('기준 및 예외 변경').click();
  await operator.getByLabel('최소 불량 사진 수').fill('1');
  await expect(operator.getByText(/최소 불량 사진 수를 낮출 수 없습니다/)).toBeVisible();
  await expect(operator.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await expect(
    operator.getByText('이 상태에서는 자동 합격 예외를 허용할 수 없습니다.'),
  ).toBeVisible();
  await expect(
    operator.getByRole('checkbox', { name: /기준 미충족 시 자동 합격 예외 허용/ }),
  ).toHaveCount(0);
  await operator.close();
  await expect(estimate).toContainText('예측 보류');
  await expect(estimate).toContainText('학습 때와 검사 영역이 다릅니다.');
  await expect(estimate).not.toContainText('1,000장 중');
  await expect(exported.getByRole('link', { name: '검사 영역과 평가 상태 확인' })).toHaveAttribute(
    'href',
    `/p/${id}/settings/region`,
  );
  await exported.goto(`/p/${id}/operate/model/package`);
  await exported.getByRole('button', { name: '패키지 만들기' }).click();
  await expect(exported.locator('.package-ready')).toContainText(
    '이 검사 영역으로 평가하지 않은 모델입니다',
  );
  await expect(exported.getByTestId('package-contract')).toContainText('판 1 · 평가 전');
  await expect(exported.getByTestId('package-contract')).toContainText(
    '가린 곳의 불량은 검사하지 않습니다.',
  );
  await expect(exported.locator('.package-ready')).not.toContainText('시험 검사 · 현장 판정 아님');
  // 다시 평가하면 새 판으로 평가된다
  await page.getByRole('button', { name: '운영 모델 다시 평가' }).click();
  await expect(page.getByText('운영 모델이 지금 검사 영역으로 평가되었습니다')).toBeVisible({
    timeout: 600_000,
  });
  const after = await api<RegionState>(`/projects/${id}/inspection-region`);
  expect(after.activeModel).toMatchObject({ evaluated: true, passesHeld: false });
  expect(after.activeModel?.evaluatedRevisions).toContain(1);
  const measurement = after.activeModel?.latestEvaluation;
  expect(measurement?.evaluated).toBeGreaterThan(0);
  await expect(page.getByText(/현재 영역에서 다시 평가한 시험 사진/)).toContainText(
    `놓친 불량 ${measurement?.missed}장`,
  );
  await exported.goto(`/p/${id}/result`);
  await expect(estimate).toContainText('현재 검사 영역에서 다시 평가했습니다.');
  const summary = exported.getByTestId('result-region');
  await expect(summary).toContainText(`놓친 불량 ${measurement?.missed}장`);
  await expect(summary).toContainText(`과검출 ${measurement?.falseRejects}장`);
  await expect(summary).toContainText(`재검 ${measurement?.review}장`);
  const readiness = exported.locator('.usebar');
  await expect(readiness).toContainText(
    `현재 영역에서 다시 평가한 시험 사진 ${measurement!.evaluated}`,
  );
  await expect(readiness.getByTestId('designation-candidate')).toContainText(
    candidate.replace(/^job_/, '').slice(0, 6),
  );
  await expect(readiness.getByTestId('designation-candidate')).toContainText('학습 당시 검사 영역');
  await readiness.getByRole('button', { name: '운영 모델로 지정…' }).click();
  const change = exported.getByRole('alertdialog');
  const currentArea = change.getByTestId('designation-region');
  await expect(currentArea.getByRole('cell').first()).toHaveText('미측정');
  await expect(currentArea.getByRole('cell').last()).toHaveText(`${measurement?.missed}장`);
  await expect(change).toContainText('학습 당시 검사 영역');
  const verdict = change.locator('.dd-verdict');
  await expect(verdict).toContainText('현재 검사 영역으로 평가하기 전에는');
  expect((await verdict.innerText()).match(/합격 후보도 사람이 확인합니다/g)).toHaveLength(1);
  await change.getByRole('button', { name: '취소' }).click();
  await expect(estimate).not.toContainText('1,000장 중');
  await exported.goto(`/p/${id}/operate/model/package`);
  await exported.getByRole('button', { name: '패키지 만들기' }).click();
  const contract = exported.getByTestId('package-contract');
  await expect(contract).toContainText('불량 확신도 기준');
  await expect(contract).toContainText(
    `현재 영역에서 다시 평가한 시험 사진 ${measurement!.evaluated}`,
  );
  await expect(contract).toContainText(`놓친 불량 ${measurement!.missed}장`);
  if (measurement!.missed) {
    await expect(exported.locator('.package-ready')).toContainText(
      '현재 검사 영역에서 불량을 놓쳐 자동 합격을 보류합니다. 놓친 사진의 이름표와 검사 영역을 확인하십시오.',
    );
  }
  await exported.goto(`/p/${id}/operate`);
  await expect(exported.getByText(/다시 평가한 결과만으로는 자동 합격 기준/)).toBeVisible();
  await expect(exported.getByText('저장 평가의 불량 비교 결과가 미측정입니다.')).toHaveCount(0);
  await exported.setViewportSize({ width: 1366, height: 768 });
  await exported.goto(`/p/${id}/operate/inspect`);
  const masking = '검사 영역 판 1 · 모델은 가린 곳을 볼 수 없습니다.';
  await expect(exported.getByText(masking)).toBeVisible();
  await exported.getByRole('radio', { name: '내 컴퓨터의 사진' }).check({ force: true });
  const detail = exported.locator('.inspection .model-note summary').first();
  await expect(exported.locator('.inspection .model-note')).toContainText('운영 중');
  await expect(exported.getByRole('button', { name: '사진 선택' })).toBeInViewport({ ratio: 1 });
  const report = exported.getByRole('button', { name: '모델 결과 보고서' });
  await expect(report).toBeHidden();
  await detail.click();
  await expect(report).toBeVisible();
  await expect(exported.getByText(masking)).toBeInViewport({ ratio: 1 });
  await detail.click();
  const chooser = exported.waitForEvent('filechooser');
  await exported.getByRole('button', { name: '사진 선택' }).click();
  await (
    await chooser
  ).setFiles({ name: '검사.png', mimeType: 'image/png', buffer: partImage(104, false) });
  await exported.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(exported).toHaveURL(/\/operate\/inspect\/[^/]+$/);
  await expect(exported.getByText(masking)).toBeVisible();
  await exported.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await exported.getByRole('button', { name: /검사\.png/ }).click();
  await exported.getByRole('button', { name: '가린 곳과 원본 비교' }).click();
  const dialog = exported.getByRole('dialog');
  await expect(dialog).toContainText('회색 부분은 모델이 볼 수 없습니다.');
  await expect(dialog.locator('img').first()).toHaveAttribute('src', /modelInput=true/);
  await exported.keyboard.press('f');
  await exported.keyboard.press(']');
  await expect(dialog).toContainText('가린 곳도 직접 확인하십시오.');
  await expect(dialog.locator('img').first()).not.toHaveAttribute('src', /modelInput=true/);
  await exported.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(exported.getByRole('button', { name: '목록으로' })).toBeVisible();
  const runId = exported.url().split('/').at(-1);
  const rows = await api<{ items: { decision: string | null }[] }>(
    `/projects/${id}/inspections/${runId}/photos`,
  );
  expect(rows.items[0]?.decision).toBeNull();
  // 영역은 같아도 정상 이름표가 바뀌면 이전 평가로는 보류를 해제할 수 없다.
  await api(`/projects/${id}`, { normalLabel: '불량' }, 'PATCH');
  await exported.goto(`/p/${id}/settings/region`);
  await expect(exported.locator('.rg-side')).toContainText(
    '영역 평가 이후 정상 이름표가 바뀌어 자동 합격을 보류합니다.',
  );
  await expect(exported.locator('.rg-side')).not.toContainText(
    '현재 영역에서 다시 평가한 시험 사진',
  );
  await expect(exported.getByRole('button', { name: '운영 모델 다시 평가' })).toBeEnabled();
  const changedRole = (await api<RegionState>(`/projects/${id}/inspection-region`)).activeModel;
  expect(changedRole).toMatchObject({
    evaluated: false,
    passesHeld: true,
    approvalBlockedBy: 'inspection_region_normal_changed',
    latestEvaluation: null,
  });
  const revised = await page.context().newPage();
  await revised.goto(`/p/${id}/result`);
  const decisions = revised.getByTestId('decision-strip');
  await expect(decisions.locator('[data-figure="review"]')).toContainText(
    '정상 이름표가 바뀌어 이전 평가로는 재검량을 예측할 수 없습니다.',
  );
  await expect(decisions).not.toContainText(
    '영역 평가 이후 정상 이름표가 바뀌어 자동 합격을 보류합니다.',
  );
  await expect(revised.locator('.pass-evidence .evidence-lead')).toContainText(
    '영역 평가 이후 정상 이름표가 바뀌어 자동 합격을 보류합니다. 현재 이름표로 다시 평가하십시오.',
  );
  await revised.goto(`/p/${id}/operate/model/package`);
  await revised.getByRole('button', { name: '패키지 만들기' }).click();
  const ready = revised.locator('.package-ready');
  await expect(ready).toContainText('영역 평가 이후 정상 이름표가 바뀌어 자동 합격을 보류합니다.');
  await expect(ready).toContainText('가린 곳의 불량은 검사하지 않습니다.');
  await expect(ready).not.toContainText('이 검사 영역으로 평가하지 않은 모델입니다');
  await expect(revised.getByTestId('package-contract')).toContainText(
    '판 1 · 정상 이름표 변경 후 재평가 필요',
  );
  await api(`/projects/${id}`, { normalLabel: '정상' }, 'PATCH');
  // 양품 기준을 되돌려도 영역 평가 이후의 변경 기록이 남습니다.
  await revised.goto(`/p/${id}/result`);
  await expect(decisions.locator('[data-figure="use"]')).toContainText(
    '검사 영역을 평가한 뒤 양품 기준을 변경했습니다.',
  );
  await expect(decisions.locator('[data-figure="review"]')).toContainText(
    '정상 이름표가 바뀌어 이전 평가로는 재검량을 예측할 수 없습니다.',
  );
  await expect(revised.locator('.pass-evidence .evidence-lead')).toContainText(
    '현재 이름표로 다시 평가하십시오.',
  );
  await revised.close();
  await exported.reload();
  await expect(exported.locator('.rg-side')).toContainText('현재 이름표로 다시 평가하십시오.');
  await exported.getByRole('button', { name: '운영 모델 다시 평가' }).click();
  await expect(exported.locator('.rg-side')).toContainText(`놓친 불량 ${measurement!.missed}장`, {
    timeout: 60000,
  });
  await exported.close();

  // 편집하지 않은 창과 수정 중인 창이 동시에 열린 상태
  const idle = await page.context().newPage();
  await idle.goto(page.url());
  await expect(idle.getByText('검사 영역 1 · 사각형', { exact: true })).toBeVisible();
  // 다른 사람이 먼저 바꿨으면 덮어쓰지 않는다
  await api(
    `/projects/${id}/inspection-region`,
    { expectedRevision: 1, include: [], exclude: [] },
    'PUT',
  );
  await page.getByRole('button', { name: '제외 영역 □' }).click();
  await drag(page, [0.2, 0.2], [0.3, 0.3]);
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByRole('alert')).toContainText('다른 사람이');
  await expect(page.getByRole('button', { name: '검사 영역 저장' })).toBeDisabled();
  await expect(page.locator('.rg-ex')).toHaveCount(2);
  await page.getByRole('button', { name: '변경을 버리고 최신 판 열기' }).click();
  await expect(page.getByText('그린 검사 영역이 없어 사진 전체를 검사합니다.')).toBeVisible();
  await expect(page.locator('.rg-ex')).toHaveCount(0);
  expect((await api<RegionState>(`/projects/${id}/inspection-region`)).region.revision).toBe(2);
  // 이전 판으로 미리보기를 요청한 창은 새 판의 사진을 먼저 보여 주지 않는다.
  await idle.getByLabel('모델이 보는 사진').check();
  await idle.getByRole('button', { name: '검사 영역 다시 불러오기' }).click();
  await expect(idle.getByText('그린 검사 영역이 없어 사진 전체를 검사합니다.')).toBeVisible();
  await expect(idle.getByText('저장하지 않은 변경이 있습니다.')).toHaveCount(0);
  await expect(idle.getByRole('button', { name: '검사 영역 저장' })).toBeDisabled();
  await idle.close();
  // 정상 역할을 해제한 뒤에도 영역 이력을 보존하되 현재의 자동 합격 판정으로 표시하지 않는다.
  await api(`/projects/${id}`, { normalLabel: null }, 'PATCH');
  await page.goto(`/p/${id}/settings`);
  const area = page.locator('[aria-labelledby="region-card-title"]');
  await expect(area).toContainText('현재는 종류만 분류하며 합격과 불합격은 판정하지 않습니다.');
  await expect(area).not.toContainText('자동 합격을 보류');
  await area.getByRole('link', { name: '검사 영역 설정' }).click();
  await expect(page.getByText('검사 영역과 종류 분류')).toBeVisible();
  await expect(
    page.getByText('종류 분류 모델은 가린 곳을 제외한 사진 전체를 보고 종류를 정합니다.'),
  ).toBeVisible();
  await expect(page.locator('.rg-side')).not.toContainText(
    /자동 합격을 보류|자동 합격 보류 중|불량 위치를 알려/,
  );
});

test('검사 영역은 등록 순서로 마지막 사진까지 열고 다른 쪽을 다시 읽어도 초안이 남는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '전체 사진으로 영역 확인',
    task: 'classification',
    variant: 'goodbad',
  });
  const count = 243;
  await upload(
    id,
    Array.from({ length: count }, (_, i) => ({
      name: `사진-${i}.png`,
      path: `${i % 2 ? '정상' : '불량'}/사진-${i}.png`,
      buffer: partImage(i + 211, i % 2 === 0),
    })),
  );
  const { items } = await api<{ items: { name: string }[] }>(`/projects/${id}/photos?limit=500`);
  expect(items).toHaveLength(count);
  await page.goto(`/p/${id}/settings/region`);
  const nav = page.locator('.rg-nav');
  const number = nav.getByLabel('사진 번호');
  const next = nav.getByRole('button', { name: '다음 사진' });
  async function shown(n: number) {
    await expect(nav).toContainText(`사진 ${n} / ${count}`);
    await expect(stage(page)).toHaveAttribute(
      'aria-label',
      `${items[n - 1]!.name} 위의 검사 영역 편집`,
    );
  }
  for (const [width, height] of [
    [1920, 1080],
    [1366, 768],
  ] as const) {
    await page.setViewportSize({ width, height });
    await shown(1);
    await expect(stage(page)).toBeInViewport({ ratio: 1 });
    await expect(next).toBeInViewport({ ratio: 1 });
    await expect(number).toBeInViewport({ ratio: 1 });
    await expect(page.locator('.rg-legend')).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('button', { name: '검사 영역 저장' })).toBeInViewport({ ratio: 1 });
  }
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  await drag(page, [0.12, 0.08], [0.88, 0.92]);
  const memo = page.getByLabel('변경 메모 (선택)');
  await memo.fill('모서리 확인');
  await number.fill('244');
  await number.press('Enter');
  await expect(nav.getByRole('alert')).toContainText('1부터 243 사이');
  await shown(1);
  await number.fill('120');
  await number.press('Enter');
  await shown(120);
  const list = /\/projects\/[^/]+\/photos\?.*cursor=/;
  await page.route(list, (route) => route.abort('connectionreset'));
  await next.click();
  await expect(page.getByRole('alert')).toContainText(
    '검사 영역을 확인할 사진 목록을 불러오지 못했습니다.',
  );
  await expect(page.getByText(/사진을 가져온 뒤/)).toHaveCount(0);
  await expect(memo).toHaveValue('모서리 확인');
  await page.unroute(list);
  await page.getByRole('button', { name: '다시 시도' }).click();
  await shown(121);
  await nav.getByRole('button', { name: '이전 사진' }).click();
  await shown(120);
  await number.fill(String(count));
  await nav.getByRole('button', { name: '사진 열기' }).click();
  await shown(count);
  await expect(next).toBeDisabled();
  await expect(memo).toHaveValue('모서리 확인');
  await expect(page.getByText('검사 영역 1 · 사각형', { exact: true })).toBeVisible();
  await expect(page.getByText('저장하지 않은 변경이 있습니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '검사 영역 저장' })).toBeEnabled();
});

test('검사 영역과 결과에서 재평가가 놓친 정확한 사진을 열고 이전 기록의 이름표를 유지한다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '다시 평가한 불량 사진',
    task: 'classification',
    variant: 'goodbad',
  });
  const base = `/projects/${id}`;
  await upload(
    id,
    Array.from({ length: 40 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 20 ? '정상' : '불량'}/${i}.png`,
      buffer: partImage(i + 70, i >= 20),
    })),
  );
  await api(base, { normalLabel: '정상' }, 'PATCH');
  const model = await trainFast(id);
  const path = `${base}/models/${model}`;
  await api(path + '/active', { reason: '다시 평가 시험' }, 'PUT');
  const photos = async () =>
    (await api<{ items: PhotoResponse[] }>(base + '/photos?limit=100')).items;
  const first = await api<ManifestEvaluation>(path + '/evaluations', {});
  const before = await photos();
  const candidate = first.metrics!.photos!.find(
    (call) =>
      call.prediction === '정상' && before.some((p) => p.id === call.photoId && p.label === '정상'),
  );
  expect(candidate).toBeDefined();
  const selected = before.find((p) => p.id === candidate!.photoId)!;
  await api(
    `${base}/photos/${selected.id}`,
    { label: '불량', revision: selected.revision },
    'PATCH',
  );
  await page.goto(`/p/${id}/settings/region`);
  await expect(page.getByRole('button', { name: '운영 모델 다시 평가' })).toBeEnabled();
  if (first.metrics?.missed === 0)
    await expect(page.getByText(/평가 당시의 이름표로 계산했습니다/)).toBeVisible();
  const response = page.waitForResponse(
    (r) => r.url().includes(path + '/evaluations') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: '운영 모델 다시 평가' }).click();
  const record = (await (await response).json()) as ManifestEvaluation;
  const missed = record.metrics!.photos!.filter((p) => p.missed);
  const at = missed.findIndex((p) => p.photoId === selected.id);
  expect(at).toBeGreaterThanOrEqual(0);
  expect(missed.length).toBe(record.metrics!.missed);
  const button = { name: '놓친 사진 보기', exact: true };
  await expect(page.getByRole('button', button)).toBeEnabled();
  const lookup = '**/evaluations/' + record.id + '/missed?*';
  await page.route(lookup, (route) => route.abort('connectionreset'), { times: 1 });
  await page.getByRole('button', button).click();
  await expect(page.getByRole('alert')).toContainText('놓친 사진을 불러오지 못했습니다.');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  const open = async () => {
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    for (let i = 0; i < at; i++) await page.keyboard.press('ArrowRight');
    await expect(dialog).toContainText(selected.name);
    await expect(dialog).toContainText('다시 평가한 이름표 · 불량');
    await expect(dialog).toContainText('모델 예측 · 정상');
    const original = dialog.locator('.lb-photo img').first();
    await expect(original).toHaveAttribute(
      'src',
      new RegExp(`/models/${model}/evidence/photos/${selected.id}/(original|preview)`),
    );
    await expect
      .poll(() => original.evaluate((img: HTMLImageElement) => img.naturalWidth))
      .toBeGreaterThan(0);
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
  };
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await open();
  await page.goto(`/p/${id}/result`);
  const decision = page.getByTestId('decision-strip');
  await expect(decision.locator('[data-figure="miss"]')).toContainText(`${missed.length}장`);
  const labels = new Map((await photos()).map((p) => [p.id, p.label]));
  const defects = record.metrics!.photos!.filter(
    (row) => labels.get(row.photoId) === '불량',
  ).length;
  await expect(decision.locator('[data-figure="miss"]')).toContainText(`시험 불량 ${defects}장 중`);
  await expect(page.getByTestId('result-region')).toContainText(
    `놓친 불량 ${missed.length}장(시험 불량 ${defects}장 중)`,
  );
  await decision.getByRole('button', button).click();
  await open();
  const live = (await photos()).find((p) => p.id === selected.id)!;
  await api(`${base}/photos/${selected.id}`, { label: '정상', revision: live.revision }, 'PATCH');
  await api(path + '/evaluations', {});
  await page.reload();
  const bar = page.locator('.usebar');
  await bar.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  const history = bar.locator('details.record-history');
  await history.locator('summary').click();
  await expect(history.locator('tbody tr')).toHaveCount(3);
  await expect(history.locator('tbody tr').nth(1).locator('td').first()).toHaveText(
    /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/,
  );
  await history.locator('tbody tr').nth(1).getByRole('button', button).click();
  await open();
});
