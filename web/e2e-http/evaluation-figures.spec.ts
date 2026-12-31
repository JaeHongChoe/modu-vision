import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import type { OperationsStatus, ValidationFacts } from '../src/api/generated';
import { fixture } from './site-helpers';

const LOCKED = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';
const model = 'job_browser_saved_evaluation';
const cohorts = ['missed', 'zero', 'unmeasured', 'legacy'] as const;

test('업데이트로 해제한 이전 예외는 지정 이력에서 담당자와 구분해 한 번만 표시한다', async ({
  page,
}) => {
  const id = (await fixture('evaluation_fixture', 'prior-approval')).trim();
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/operate/model`);
  const history = page.getByRole('region', { name: '자동 합격 기준 변경 이력' });
  await expect(history.getByRole('listitem')).toHaveCount(1);
  await expect(history).toContainText('서버 업데이트');
  await expect(history).toContainText('판정 기준을 확인할 수 없어 자동 합격 예외를 해제했습니다.');
  await expect(history).not.toContainText('server');
  if (process.env.MV_CAPTURE_DIR) {
    await history.evaluate((section) => section.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, 'prior-approval.png') });
  }
});

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`읽을 수 없는 평가는 놓친 불량 0장으로 보이지 않는다 (${width})`, async ({ page }) => {
    const id = (await fixture('evaluation_fixture', 'unread-results')).trim();
    const look = async (name: string) => {
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `${name}-${width}.png`) });
    };
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/result`);
    const title = page.getByText('저장된 평가 결과를 읽을 수 없습니다', { exact: true });
    await expect(title).toBeVisible();
    await expect(
      page.getByText(/학습할 때의 평가에 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지/),
    ).toBeVisible();
    // 읽지 못한 행이 있으므로 오판정이 없다고 말하지 않는다.
    const partial = page.getByText(/오판정이 없다는 뜻이 아닙니다\.$/);
    await expect(partial).toBeVisible();
    await expect(page.getByText(/오판정한 사진이 없습니다|모두 맞혔습니다/)).toHaveCount(0);
    await expect(
      page.getByText(/(확인 중|계산하는 중)…|확인하고 있습니다/).filter({ visible: true }),
    ).toHaveCount(0);
    await look('unread-result');
    await partial.evaluate((line) => line.scrollIntoView({ block: 'center' }));
    await look('unread-list');

    await page.goto(`/p/${id}/operate/model`);
    const open = page.getByRole('button', { name: '운영 모델로 지정…' }).first();
    await expect(open).toBeVisible();
    await look('unread-models');
    await open.click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText('저장된 평가 결과를 읽을 수 없습니다');
    await expect(dialog).toContainText('놓친 불량이 몇 장인지 알 수 없습니다.');
    await expect(dialog.getByRole('row', { name: /놓친 불량/ }).first()).toContainText(
      '알 수 없음',
    );
    await expect(dialog).not.toContainText(/놓친 불량 0장|0장 놓침/);
    await look('unread-choice');
    // 사유 없이는 지정하지 않는다.
    await expect(
      dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
    ).toBeDisabled();
    await dialog.getByRole('button', { name: '지정 사유를 두 글자 이상 적으십시오.' }).click();
    await expect(dialog.getByRole('textbox', { name: '지정 사유 (필수)' })).toBeFocused();
    await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
    await expect(
      dialog.getByText(/서버 관리자에게 이 모델의 저장된 평가를 확인하도록 요청하십시오/),
    ).toBeVisible();
    await look('unread-choice-details');

    await page.goto('/');
    const resume = page.getByRole('region', { name: '이어하기' });
    await expect(resume).toHaveAttribute('aria-busy', 'false');
    await look('unread-start');
  });

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`이상 탐지의 읽을 수 없는 평가는 읽은 사진만 센 수로 표시한다 (${width})`, async ({
    page,
  }) => {
    const id = (await fixture('evaluation_fixture', 'unread-results', 'anomaly')).trim();
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/result`);
    await expect(
      page.getByText('저장된 평가 결과를 읽을 수 없습니다', { exact: true }),
    ).toBeVisible();
    await expect(page.getByText(/목록과 수치에는 읽을 수 있는 사진만 있어/)).toBeVisible();
    // 카드는 다 읽지 못한 평가의 장수를 말하지 않는다. 읽은 사진만 센 수는 접은 칸에 그 말과 함께 있다.
    const strip = page.getByTestId('decision-strip');
    await expect(strip.locator('[data-figure="miss"]')).toHaveText(/판단할 수 없습니다\.$/);
    await expect(strip).not.toContainText(/불량 \d+장|놓친 사진이 없습니다/);
    await expect(strip.getByRole('table')).toHaveCount(0);
    await page.getByText('사진별 판정과 판정 기준', { exact: true }).click();
    await expect(page.getByText('읽을 수 있는 시험 불량 1장 중 1장 검출').first()).toBeVisible();
    await expect(page.getByText('시험 불량 1장 중 1장 검출', { exact: true })).toHaveCount(0);
    // 제목 아래의 문장도 읽은 사진만 센 수임을 밝히고 초록으로 표시하지 않는다.
    const fact = page.getByText('읽을 수 있는 시험 불량 1장의 이상 점수가 모두 기준 이상입니다.');
    await expect(fact).toBeVisible();
    await expect(fact).not.toHaveClass(/ok/);
    await expect(
      page.getByText(/(확인 중|계산하는 중)…|확인하고 있습니다/).filter({ visible: true }),
    ).toHaveCount(0);
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `unread-anomaly-${width}.png`),
      });
  });

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`검출의 읽을 수 없는 평가에는 초록 표시와 온전한 목록이 없다 (${width})`, async ({
    page,
  }) => {
    test.setTimeout(180_000);
    const look = async (name: string) => {
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `${name}-${width}.png`) });
    };
    await page.setViewportSize({ width, height });
    const preview = page.getByTestId('threshold-preview');
    const mistakes = page.getByTestId('detection-mistakes');
    const clear = page.getByText('이 기준에서는 검증 불량을 모두 재검이나 불합격으로 보냅니다.');
    const open = async (damage: string) => {
      const id = (await fixture('evaluation_fixture', 'unread-detector', damage)).trim();
      await page.goto(`/p/${id}/result`);
      await expect(preview).toBeAttached();
      const fold = page.locator('[data-testid="threshold-fold"] > summary');
      if (await fold.count()) await fold.click();
      await expect(preview).toBeVisible();
      // 놓치거나 잘못 검출한 사진이 없는 온전한 평가에는 빈 카드를 두지 않는다
      await expect(mistakes).toHaveCount(damage === 'nothing' ? 0 : 1);
      await expect(
        page.getByText(/(확인 중|계산하는 중)…|확인하고 있습니다/).filter({ visible: true }),
      ).toHaveCount(0);
      return id;
    };

    // 온전한 평가: 초록 표시와 장수가 있다. 아래의 확인이 다른 까닭으로 통과하지 않는다.
    await open('nothing');
    await expect(clear).toHaveClass('tp-clear');
    await expect(preview.locator('.tp-tile.is-clear')).toContainText('0장');

    // 목록을 읽을 수 없다: 점수 기록은 읽을 수 있어 미리 보기가 있다.
    await open('list');
    await expect(
      page.getByText('저장된 평가 결과를 읽을 수 없습니다', { exact: true }),
    ).toBeVisible();
    await expect(preview.locator('[data-tile="missed"]')).toContainText('최소 0장');
    await expect(preview.locator('.is-clear, .tp-clear')).toHaveCount(0);
    await expect(clear).toHaveCount(0);
    await expect(preview).toContainText('놓치는 불량이 없는지 확인할 수 없습니다.');
    await expect(mistakes).toContainText('오류가 없다는 뜻이 아닙니다.');
    await expect(mistakes.getByRole('heading')).not.toContainText('0장');
    const none = page.getByText('평가에서 놓친 불량 없음');
    const title = page.locator('.result-figures .lead');
    await expect(title).toHaveText(/^읽을 수 있는 사진 기준 · 검증 불량 사진 30장 중 30장/);
    await expect(none).toHaveCount(0);
    await expect(preview).not.toContainText('경계');
    await look('unread-detector-top');
    await preview.evaluate((card) => card.scrollIntoView({ block: 'start' }));
    await look('unread-detector-preview');
    await mistakes.evaluate((card) => card.scrollIntoView({ block: 'center' }));
    await look('unread-detector-list');

    // 검출 평가 파일을 읽을 수 없다: 점수 분포를 그리지 않는다.
    await open('file');
    await expect(preview).toContainText('저장된 평가에 읽을 수 없는 부분이 있어 점수 분포와');
    await expect(none).toHaveCount(0);
    await expect(preview.locator('.is-clear, .tp-clear')).toHaveCount(0);
    await preview.evaluate((card) => card.scrollIntoView({ block: 'center' }));
    await look('unread-detector-file');

    // 이름표마다 센 수를 읽을 수 없다: 화면 전체가 오류로 바뀌지 않고 무엇이 손상되었는지 알린다.
    await open('classes');
    await expect(
      page.getByText('저장된 평가 결과를 읽을 수 없습니다', { exact: true }),
    ).toBeVisible();
    await expect(page.getByText('결과를 불러오지 못했습니다.')).toHaveCount(0);
    await expect(none).toHaveCount(0);
    await expect(preview.locator('.is-clear, .tp-clear')).toHaveCount(0);
    await look('unread-detector-classes');

    // 놓친 불량이 있다: 비용을 알리는 상자도 위의 수처럼 최솟값이라고 말한다.
    await open('missed');
    await expect(preview.locator('[data-tile="missed"]')).toContainText('최소 2장');
    // 최솟값 아래에는 비율을 적지 않는다.
    await expect(preview.locator('[data-tile="missed"] .tp-sub')).toHaveText('검증 불량 30장');
    await preview.evaluate((card) => card.scrollIntoView({ block: 'start' }));
    await look('unread-detector-tiles');
    const cost = preview.locator('.tp-cost').first();
    await expect(cost.getByRole('heading')).toHaveText(
      '이 기준에서 불량 최소 2장이 합격 후보가 됩니다.',
    );
    await expect(cost).toContainText(
      '검증 불량 30장 중 최소 2장입니다. 합격 후보는 사람이 확인합니다.',
    );
    await cost.evaluate((card) => card.scrollIntoView({ block: 'center' }));
    await look('unread-detector-missed');

    // 다시 평가한 결과만 읽을 수 없다: 모델 목록의 펼친 행이 그 평가가 있음을 알린다.
    const id = await open('later');
    await page.goto(`/p/${id}/operate/model`);
    const row = page.getByText(
      '현재 기준으로 다시 평가한 결과가 있으나 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다.',
    );
    await expect(row).toHaveCount(0);
    await page.getByRole('button', { name: '평가·설정 보기' }).first().click();
    await expect(row).toBeVisible();
    await row.evaluate((line) => line.scrollIntoView({ block: 'center' }));
    await look('unread-later-row');

    // 영역 분할의 제목도 읽은 사진만 센 수임을 밝힌다.
    const masks = (await fixture('evaluation_fixture', 'unread-results', 'segmentation')).trim();
    await page.goto(`/p/${masks}/result`);
    await expect(
      page.getByText('저장된 평가 결과를 읽을 수 없습니다', { exact: true }),
    ).toBeVisible();
    await page.getByText('종류별 표, 사진별 판정과 판정 기준', { exact: true }).click();
    await expect(
      page.getByRole('heading', { level: 3, name: /^읽을 수 있는 사진 기준 · / }),
    ).toBeVisible();
    await expect(none).toHaveCount(0);
    await expect(
      page.getByText(/(확인 중|계산하는 중)…|확인하고 있습니다/).filter({ visible: true }),
    ).toHaveCount(0);
    await look('unread-segmentation');
  });

test('갱신 때 정하지 못한 양품 이름표는 운영 현황에서 지정하고 자동 기록은 이력에서 확인한다', async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);
  const { pending, recorded } = JSON.parse(await fixture('evaluation_fixture', 'normal-roles')) as {
    pending: string;
    recorded: string;
  };
  const status = async () => {
    const result = await request.get(`/api/v2/projects/${pending}/operations-status`);
    await expect(result).toBeOK();
    return (await result.json()) as OperationsStatus;
  };
  expect((await status()).normalLabelRequired).toBe(true);
  const warning = page.getByText('양품 이름표를 지정하십시오', { exact: true });
  for (const theme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize(
      theme === 'light' ? { width: 1366, height: 768 } : { width: 1920, height: 1080 },
    );
    await page.goto(`/p/${pending}/operate`);
    await expect(warning).toBeInViewport();
    await expect(page.getByRole('heading', { name: '자동 합격 기준', exact: true })).toBeVisible();
    await expect(warning).toBeInViewport();
    await expect(page.getByText(/지정할 때까지 사진을 재검으로 보냅니다/)).toBeVisible();
    const link = page.getByRole('link', { name: '사진과 이름표에서 양품 이름표 확인' });
    await expect(link).toHaveAttribute('href', `/p/${pending}/data#normal-label`);
    if (process.env.MV_CAPTURE_DIR) {
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `normal-required-${theme}.png`),
      });
    }
    await link.click();
    const choice = page.getByRole('combobox', { name: '양품 이름표' });
    await expect(choice).toBeInViewport();
    await expect(choice).toHaveValue('');
    await expect(
      page.getByText('양품 이름표를 지정할 때까지 사진을 재검으로 보냅니다.'),
    ).toBeVisible();
    if (theme === 'dark') {
      await choice.selectOption('OK');
      const confirmation = page.getByRole('alertdialog', {
        name: '양품 이름표를 변경하시겠습니까?',
      });
      await expect(confirmation).toBeVisible();
      await confirmation.getByRole('button', { name: '양품 이름표 변경', exact: true }).click();
      await expect(choice).toHaveValue('OK');
    }
  }
  await expect.poll(async () => (await status()).normalLabelRequired).toBe(false);
  await page.goto(`/p/${pending}/operate`);
  await expect(page.getByRole('heading', { name: '운영 현황', exact: true })).toBeVisible();
  await expect(warning).toHaveCount(0);
  await page.goto(`/p/${recorded}/operate/model`);
  const history = page.getByRole('region', { name: '자동 합격 기준 변경 이력' });
  await expect(history.getByRole('listitem')).toHaveCount(1);
  await expect(history).toContainText('서버 업데이트');
  await expect(history).toContainText('갱신 시 기존 판정에 쓰던 양품 이름표를 기록했습니다(‘OK’).');
});

for (const method of ['binary', 'classes', 'detection', 'segmentation', 'anomaly']) {
  for (const theme of ['light', 'dark'] as const) {
    test(`저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (${method}, ${theme})`, async ({
      page,
      request,
    }) => {
      await page.emulateMedia({ colorScheme: theme });
      const ids = JSON.parse(await fixture('evaluation_fixture', method)) as Record<
        (typeof cohorts)[number],
        string
      >;
      for (const cohort of cohorts) {
        const id = ids[cohort];
        const api = `/api/v2/projects/${id}`;
        const modelApi = `${api}/models/${model}`;
        const result = await request.get(`${modelApi}/results`);
        await expect(result).toBeOK();
        const facts = (await result.json()).evaluationFacts as ValidationFacts | null;
        expect(facts?.missed ?? null).toBe(
          cohort === 'unmeasured' ? null : cohort === 'zero' ? 0 : 1,
        );

        const list = await request.get(`${api}/models`);
        await expect(list).toBeOK();
        const { metrics, modelUse } = (await list.json()).items[0];
        expect(metrics.val?.missed ?? null).toBe(facts?.missed ?? null);
        await page.setViewportSize({
          width: cohort === 'zero' || cohort === 'legacy' ? 1920 : 1280,
          height: 900,
        });
        if (cohort === 'zero' && method !== 'classes') {
          const unavailable = method === 'binary';
          const endpoint = `**/projects/${id}/operations-status`;
          if (unavailable) await page.route(endpoint, (route) => route.abort());
          await page.goto(`/p/${id}/operate`);
          if (unavailable) {
            await expect(page.getByText(/운영 상태를 불러오지 못했습니다/)).toBeVisible();
            await expect(
              page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
            ).toHaveCount(0);
            await page.unroute(endpoint);
            await page.getByRole('button', { name: '운영 상태 다시 불러오기' }).click();
          }
          const criterion = page.locator('.card').filter({
            has: page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
          });
          await expect(criterion).toContainText(LOCKED);
          await expect(criterion).not.toContainText(/미측정|저장 평가/);
          await expect(criterion.getByRole('link')).toHaveCount(0);
        }
        await page.goto(`/p/${id}/operate/model`);
        const modelTable = page.getByRole('table', { name: '완료한 모델' });
        const captures =
          cohort === 'zero' || cohort === 'missed' ? process.env.MV_CAPTURE_DIR : undefined;
        const shot = (name: string) =>
          join(captures!, `${method}-${theme}-${page.viewportSize()!.width}-${name}.png`);
        const evaluation = modelTable.locator('tbody tr').first();
        // 놓친 불량은 그 이름의 칸에 있다. 분모를 알면 서버의 불량 장수와 같아야 한다.
        const missedColumn = await modelTable
          .getByRole('columnheader', { name: '놓친 불량', exact: true })
          .evaluate((head) => (head as HTMLTableCellElement).cellIndex);
        const listed = evaluation.locator('th, td').nth(missedColumn);
        if (facts)
          await expect(listed).toHaveText(new RegExp(`^${facts.missed}(장| / ${facts.defects}장)`));
        else {
          await expect(listed).toContainText('미측정');
          await expect(listed).not.toContainText(/\d/);
        }

        if (captures) await modelTable.screenshot({ path: shot('list') });

        const preview = await request.get(`${modelApi}/designation-preview`);
        await expect(preview).toBeOK();
        expect((await preview.json()).candidate).toEqual(facts);
        await modelTable.getByRole('button', { name: '운영 모델로 지정…' }).click();
        const dialog = page.getByRole('alertdialog');
        const missed = dialog
          .getByRole('row', { name: /^놓친 불량/ })
          .getByRole('cell')
          .first();
        await expect(missed).toHaveText(
          facts ? `검증 ${facts.missed}장 / ${facts.defects}장` : '미측정',
        );
        // 분류는 같은 평가에서 센 '불량을 양품으로 오분류' 수를 자세히 안에 적는다. 같은 수이면 한 번만 말한다.
        const errors = facts?.misclassifiedDefects;
        if (facts)
          await expect(dialog.getByTestId('designation-saved-misses')).toContainText(
            (errors == null || errors === facts.missed
              ? ''
              : `불량을 양품으로 오분류 ${errors}장 · `) + `검증에서 놓친 불량 ${facts.missed}장`,
          );
        for (const [label, count] of [
          ...(facts ? [] : ([['평가 사진의 불량', undefined]] as const)),
          ['과검출', facts?.overcalls],
        ] as const) {
          const row = dialog.getByRole('row', { name: new RegExp('^' + label) });
          await expect(row.getByRole('cell')).toHaveText(
            facts ? `검증 ${count == null ? '알 수 없음' : count + '장'}` : '기록 없음',
          );
        }
        if (method === 'binary') {
          await expect(dialog).toContainText('지정 후 자동 합격:');
          // 첫 지정에는 이전 운영 모델이 없으므로 이전 모델의 라인 요청·예외 안내를 보이지 않는다
          await expect(dialog).not.toContainText('라인 요청은 판정 없이 거절됩니다.');
        }
        if (captures) await dialog.screenshot({ path: shot('dialog') });
        if (facts?.missed !== 0) await dialog.getByLabel(/지정 사유/).fill('저장된 평가 결과 확인');
        const designate = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
        // 검사에 쓰지 말라는 모델은 그 사실을 확인했다고 표시해야 지정할 수 있다.
        const unfit = dialog.getByRole('checkbox', {
          name: '검사에 쓰지 말라는 모델임을 확인했습니다',
        });
        if (modelUse?.code === 'not_usable') {
          await expect(designate).toBeDisabled();
          await unfit.check();
        } else await expect(unfit).toHaveCount(0);
        await designate.click();
        await expect(dialog).toBeHidden();
        const history = await request.get(`${api}/designations`);
        await expect(history).toBeOK();
        expect((await history.json()).items[0].validation).toEqual(facts);
        const saved = page.getByRole('table', { name: /^운영 모델 지정 이력/ });
        await expect(saved.locator('tbody tr').first()).toContainText(
          facts ? `놓친 불량 ${facts.missed}장` : '미측정',
        );

        const unmeasuredGoodOnly = method === 'anomaly' && cohort === 'unmeasured';
        if (cohort === 'zero' || unmeasuredGoodOnly) {
          const project = await (await request.get(api)).json();
          const home = await (await request.get('/api/v2/home?limit=500')).json();
          const card = home.items.find((item: { projectId: string }) => item.projectId === id);
          const expectedHeld =
            project.validationPolicy.reviewAllNormal ??
            Boolean(project.validationPolicy.reason && !project.validationPolicy.autoOkOverride);
          expect(expectedHeld).toBe(true);
          expect(card.automaticPassHeld).toBe(expectedHeld);
          const opened = Date.now();
          await page.goto('/');
          // 이어하기 줄은 첫 화면이 다 읽은 뒤에 나온다. 서버는 `/projects`와 `/home`마다 프로젝트 하나에 50~60ms를 쓰고
          // (두 프로세서에서 잰 값), 이 서버에는 앞선 시험 95건까지의 프로젝트가 남아 있다. 읽기가 끝나기를 먼저 기다린다.
          await expect(
            page.locator('section[aria-labelledby="home-resume"][aria-busy="false"]'),
          ).toBeVisible({ timeout: 60_000 });
          const reading = Date.now() - opened;
          if (reading > 15_000)
            console.log(
              `첫 화면을 읽는 데 ${(reading / 1000).toFixed(1)}초, 서버의 프로젝트 ${home.items.length}개`,
            );
          // 담당자 첫 화면은 보류를 자동 합격 목록에서 한 번만 말하고, 이어하기 줄은 되풀이하지 않는다
          await expect(page.locator('.recent-open').first()).toBeVisible();
          // 단일 모드의 사용자는 모든 프로젝트의 담당자이므로 자동 합격 줄이 반드시 뜬다
          const line = page.locator('.pass-line').filter({ hasText: project.name });
          await page.locator('summary', { hasText: '자동 합격 보류 · 프로젝트' }).click();
          await expect(line.locator('.pass-flag.held')).toBeVisible();
          await expect(
            page.locator('.recent-open').filter({ hasText: project.name }),
          ).not.toContainText('자동 합격 보류');
          await page.goto(`/p/${id}/operate`);
          await expect(page.getByText('보류', { exact: true }).first()).toBeVisible();
          const savedCard = page
            .locator('.card')
            .filter({ has: page.locator('#op-pass-criterion') });
          await expect(savedCard.getByRole('link')).toHaveAttribute(
            'href',
            `/p/${id}/result#pass-evidence`,
          );
          await expect(savedCard).toContainText(LOCKED);
          await expect(savedCard).not.toContainText(/저장 평가|놓친 불량|30장/);
          if (facts) {
            const checkedStatus = await request.get(`${api}/operations-status`);
            await expect(checkedStatus).toBeOK();
            const status = (await checkedStatus.json()) as OperationsStatus;
            expect(status.passCriterion?.facts).toMatchObject({
              split: 'val',
              defects: facts.defects,
              missed: facts.missed,
            });
            if (method === 'detection' || method === 'segmentation')
              expect(facts.missedLocations).toBe(0);
          }
          if (method === 'detection' || method === 'segmentation') {
            // 어떤 유형에도 담당자 예외가 없다: 선택란이 없고, 서버는 직접 요청도 거절한다.
            const refusedStatus = (await (
              await request.get(`${api}/operations-status`)
            ).json()) as OperationsStatus;
            const refused = await request.put(`${api}/pass-criterion`, {
              data: {
                expectedModelId: model,
                expectedRevision: refusedStatus.passCriterionRevision,
                reason: '저장된 비교 결과만 확인했습니다.',
                allowException: true,
                confirmation: '자동 합격 허용',
              },
            });
            expect(refused.status()).toBe(409);
            expect((await refused.json()).code).toBe('exception_unavailable');
            const area = page.getByRole('region', { name: '상태', exact: true });
            await expect(area).toContainText('보류');
            await expect(area).not.toContainText('담당자 허용');
            await expect(area).not.toContainText('자동 합격을 허용했습니다');
            await expect(page.getByText(/담당자 서면 예외 허용/)).toHaveCount(0);
          }
          await page.goto(`/p/${id}/operate/model`);
        }

        if (method === 'binary' && (cohort === 'zero' || cohort === 'missed')) {
          const width = page.viewportSize()!.width;
          await page.goto('/');
          await expect(page.locator('.recent-open').first()).toBeVisible();
          if (captures) await page.screenshot({ path: shot('today') });
          for (const size of [width, 390]) {
            await page.setViewportSize({ width: size, height: 900 });
            await page.goto(`/p/${id}/operate`);
            const card = page
              .locator('.card')
              .filter({ has: page.getByRole('heading', { name: '자동 합격 기준', exact: true }) });
            // 기준 카드는 잠금 문장만 말하고, 조건이나 잰 값을 적지 않는다
            await expect(card).toContainText(LOCKED);
            await expect(card).not.toContainText(/저장 평가|30장|담당자 서면 예외 허용/);
            await expect(page.getByText('보류', { exact: true }).first()).toBeVisible();
            expect(
              await page.evaluate(() => document.documentElement.scrollWidth),
            ).toBeLessThanOrEqual(size);
            if (captures) await card.screenshot({ path: shot('criterion') });
          }
          if (cohort === 'zero') {
            const change = async (edit: { minimumDefects?: number; confirmation?: string }) => {
              const status = await request.get(`${api}/operations-status`);
              await expect(status).toBeOK();
              const current = (await status.json()) as OperationsStatus;
              expect(current.activeModelId).toBe(model);
              const reply = await request.put(`${api}/pass-criterion`, {
                data: {
                  expectedModelId: model,
                  expectedRevision: current.passCriterionRevision,
                  reason: '저장된 비교 결과 확인',
                  ...edit,
                },
              });
              await expect(reply).toBeOK();
              await page.reload();
              return page.locator('.card').filter({
                has: page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
              });
            };
            // 분류 모델에도 담당자 예외가 없다. 서버가 직접 호출도 거절하고 기준 카드에 예외가 보이지 않는다.
            const refusedStatus = (await (
              await request.get(`${api}/operations-status`)
            ).json()) as OperationsStatus;
            const refused = await request.put(`${api}/pass-criterion`, {
              data: {
                expectedModelId: model,
                expectedRevision: refusedStatus.passCriterionRevision,
                reason: '저장된 비교 결과 확인',
                allowException: true,
                confirmation: '자동 합격 허용',
              },
            });
            expect(refused.status()).toBe(409);
            expect((await refused.json()).code).toBe('exception_miss_bound_exceeded');
            await expect(await change({ minimumDefects: 30 })).not.toContainText(
              '담당자 서면 예외 허용',
            );
            const held = await change({ minimumDefects: 30 });
            await expect(held).toContainText(LOCKED);
            await expect(page.getByText('보류', { exact: true }).first()).toBeVisible();
          }
          await page.setViewportSize({ width, height: 900 });
          await page.goto(`/p/${id}/operate/inspect`);
          await expect(page.getByRole('button', { name: '실시간 검사 시작하기' })).toBeVisible();
          if (captures) await page.screenshot({ path: shot('start') });
          await page.goto(`/p/${id}/operate/model`);
        }
        if (captures) await saved.screenshot({ path: shot('history') });

        await page.goto(`/p/${id}/result`);
        if (facts?.missed)
          await expect(page.getByTestId('decision-strip')).toContainText(
            `${facts.missed.toLocaleString()}장을 놓쳤습니다.`,
          );
        if (captures) {
          await page.locator('.usebar').screenshot({ path: shot('result') });
          const evidence = page.locator('#pass-evidence');
          if (await evidence.count()) await evidence.screenshot({ path: shot('pass-evidence') });
        }
        if (!facts) await expect(page.getByText('놓친 불량 0장', { exact: true })).toHaveCount(0);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
          page.viewportSize()!.width,
        );
      }
    });
  }
}
