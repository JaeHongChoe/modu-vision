import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import type { OperationsStatus, ValidationFacts } from '../src/api/generated';

const model = 'job_browser_saved_evaluation';
const cohorts = ['missed', 'zero', 'unmeasured', 'legacy'] as const;

test('업데이트로 해제한 이전 예외는 지정 이력에서 담당자와 구분해 한 번만 표시한다', async ({
  page,
}) => {
  const id = execFileSync(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    [
      '-m',
      'web.e2e-http.evaluation_fixture',
      join(process.env.MV_E2E_TMP!, 'projects'),
      'prior-approval',
    ],
    { cwd: resolve('..'), encoding: 'utf8' },
  ).trim();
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

test('갱신 때 정하지 못한 정상 이름표는 운영 현황에서 지정하고 자동 기록은 이력에서 확인한다', async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);
  const { pending, recorded } = JSON.parse(
    execFileSync(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      [
        '-m',
        'web.e2e-http.evaluation_fixture',
        join(process.env.MV_E2E_TMP!, 'projects'),
        'normal-roles',
      ],
      { cwd: resolve('..'), encoding: 'utf8' },
    ),
  ) as { pending: string; recorded: string };
  const status = async () => {
    const result = await request.get(`/api/v2/projects/${pending}/operations-status`);
    await expect(result).toBeOK();
    return (await result.json()) as OperationsStatus;
  };
  expect((await status()).normalLabelRequired).toBe(true);
  const warning = page.getByText('정상 이름표를 지정하십시오', { exact: true });
  for (const theme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize(
      theme === 'light' ? { width: 1366, height: 768 } : { width: 1920, height: 1080 },
    );
    await page.goto(`/p/${pending}/operate`);
    await expect(warning).toBeInViewport();
    await expect(page.getByRole('heading', { name: '자동 합격 기준', exact: true })).toBeVisible();
    await expect(warning).toBeInViewport();
    await expect(
      page.getByText(/지정할 때까지 사진을 재검으로 보내고 라인 검사를 중지합니다/),
    ).toBeVisible();
    const link = page.getByRole('link', { name: '사진과 이름표에서 정상 이름표 확인' });
    await expect(link).toHaveAttribute('href', `/p/${pending}/data#normal-label`);
    if (process.env.MV_CAPTURE_DIR) {
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `normal-required-${theme}.png`),
      });
    }
    await link.click();
    const choice = page.getByRole('combobox', { name: '정상 이름표' });
    await expect(choice).toBeInViewport();
    await expect(choice).toHaveValue('');
    await expect(
      page.getByText('정상 이름표를 지정할 때까지 사진을 재검으로 보내고 라인 검사를 중지합니다.'),
    ).toBeVisible();
    if (theme === 'dark') {
      await choice.selectOption('OK');
      const confirmation = page.getByRole('alertdialog', {
        name: '정상 이름표를 변경하시겠습니까?',
      });
      await expect(confirmation).toBeVisible();
      await confirmation.getByRole('button', { name: '정상 이름표 변경', exact: true }).click();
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
  await expect(history).toContainText('갱신 시 기존 판정에 쓰던 정상 이름표를 기록했습니다(‘OK’).');
});

for (const method of ['binary', 'classes', 'detection', 'segmentation', 'anomaly']) {
  for (const theme of ['light', 'dark'] as const) {
    test(`저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (${method}, ${theme})`, async ({
      page,
      request,
    }) => {
      await page.emulateMedia({ colorScheme: theme });
      const ids = JSON.parse(
        execFileSync(
          (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
          [
            '-m',
            'web.e2e-http.evaluation_fixture',
            join(process.env.MV_E2E_TMP!, 'projects'),
            method,
          ],
          { cwd: resolve('..'), encoding: 'utf8' },
        ),
      ) as Record<(typeof cohorts)[number], string>;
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
        const metrics = (await list.json()).items[0].metrics;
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
          await expect(criterion).toContainText(
            '운영 모델을 지정하면 그 모델의 저장 평가 결과를 여기에 표시합니다.',
          );
          await expect(criterion).not.toContainText('미측정');
          await criterion.getByText('최소 불량 사진 수 변경').click();
          const minimum = criterion.getByRole('textbox', {
            name: '최소 불량 사진 수',
            exact: true,
          });
          await expect(minimum).toHaveAttribute('inputmode', 'numeric');
          await expect(minimum).toHaveAttribute('placeholder', '30');
          await expect(criterion.getByRole('checkbox')).toHaveCount(0);
        }
        await page.goto(`/p/${id}/operate/model`);
        const modelTable = page.getByRole('table', { name: '완료한 모델' });
        const captures =
          cohort === 'zero' || cohort === 'missed' ? process.env.MV_CAPTURE_DIR : undefined;
        const shot = (name: string) =>
          join(captures!, `${method}-${theme}-${page.viewportSize()!.width}-${name}.png`);
        const evaluation = modelTable.locator('tbody tr').first();
        if (facts) await expect(evaluation).toContainText(`놓친 불량 ${facts.missed}장`);
        else {
          await expect(evaluation).toContainText('놓친 불량 미측정');
          await expect(evaluation).not.toContainText(/놓친 불량\s*0/);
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
        await expect(missed).toHaveText(facts ? `검증에서 놓친 불량 ${facts.missed}장` : '미측정');
        for (const [label, count] of [
          ['평가 사진의 불량', facts?.defects],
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
        await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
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
          await page.goto('/');
          // 담당자 첫 화면은 보류를 맨 위 자동 합격 줄에서 한 번만 말하고, 이어하기 줄은 되풀이하지 않는다
          await expect(page.locator('.recent-open').first()).toBeVisible();
          // 단일 모드의 사용자는 모든 프로젝트의 담당자이므로 자동 합격 줄이 반드시 뜬다
          const line = page.locator('.pass-line').filter({ hasText: project.name });
          await expect(line.locator('.pass-flag.held')).toContainText('보류');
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
            '/help/auto-pass#' + encodeURIComponent('저장-평가-기준과-예외-변경'),
          );
          if (facts) {
            const checkedStatus = await request.get(`${api}/operations-status`);
            await expect(checkedStatus).toBeOK();
            const status = (await checkedStatus.json()) as OperationsStatus;
            expect(status.passCriterion?.facts).toMatchObject({
              split: 'val',
              defects: facts.defects,
              missed: facts.missed,
            });
            await expect(savedCard).toContainText('검증 사진');
            await expect(savedCard).toContainText(
              `비교한 불량 사진 ${facts.defects}장 · 놓친 불량 ${facts.missed}장`,
            );
            if (method === 'detection' || method === 'segmentation') {
              expect(facts.missedLocations).toBe(0);
              await expect(savedCard).toContainText('위치를 찾지 못한 불량 사진 0장');
              await expect(savedCard).not.toContainText('놓친 불량 위치');
              await expect(savedCard).toContainText('같은 사진이 두 수에 모두');
            }
          }
          if (unmeasuredGoodOnly) {
            await expect(
              page.getByText('저장 평가의 불량 비교 결과가 미측정입니다.'),
            ).toBeVisible();
          }
          if (method === 'detection' || method === 'segmentation') {
            const checked = page.getByRole('checkbox', {
              name: /저장 평가 기준 미충족 시 자동 합격 예외 허용/,
            });
            await page.getByText('기준 및 예외 변경').click();
            await expect(page.getByText(/저장 평가만 예외로 허용합니다/)).toBeVisible();
            await checked.check();
            await page
              .getByRole('textbox', { name: '변경 사유', exact: true })
              .fill('저장된 비교 결과만 확인했습니다.');
            const grant = page.waitForResponse('**/pass-criterion');
            await page.getByRole('button', { name: '저장', exact: true }).click();
            const dialog = page.getByRole('alertdialog');
            await expect(dialog).toContainText('저장 평가만 예외로 허용합니다.');
            await expect(dialog.getByRole('button', { name: '확인하고 저장' })).toBeDisabled();
            await dialog.getByRole('textbox').fill('자동 합격 허용');
            await dialog.getByRole('button', { name: '확인하고 저장' }).click();
            expect((await grant).status()).toBe(200);
            await page.reload();
            const area = page.getByRole('region', { name: '상태', exact: true });
            await expect(area).toContainText('보류');
            await expect(area).not.toContainText('담당자 허용');
            await expect(area).not.toContainText('자동 합격을 허용했습니다');
            await expect(page.getByText(/저장 평가에 담당자 서면 예외 허용/).first()).toBeVisible();
            const decisions = await request.get(`${api}/designations`);
            expect((await decisions.json()).passCriterionHistory.at(-1)).toMatchObject({
              scope: 'stored_evaluation',
            });
            const revoke = await request.put(`${api}/pass-criterion`, {
              data: {
                expectedModelId: model,
                expectedRevision: (await (await request.get(`${api}/operations-status`)).json())
                  .passCriterionRevision,
                allowException: false,
                reason: '예외 해제',
              },
            });
            await expect(revoke).toBeOK();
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
            await expect(card).toContainText(
              '불량 사진을 30장 이상 비교하고 한 장도 놓치지 않아야 합니다.',
            );
            // 보류 여부는 위 상태 카드가 한 번 말한다. 기준 카드는 기준과 잰 값만 보이고 충족·예외로 읽히지 않는다
            await expect(card).not.toContainText('저장 평가 기준 충족');
            await expect(card).not.toContainText('담당자 서면 예외 허용');
            await expect(page.getByText('보류', { exact: true }).first()).toBeVisible();
            expect(
              await page.evaluate(() => document.documentElement.scrollWidth),
            ).toBeLessThanOrEqual(size);
            if (captures) await card.screenshot({ path: shot('criterion') });
          }
          if (cohort === 'zero') {
            const change = async (edit: {
              minimumDefects?: number;
              allowException?: boolean;
              confirmation?: string;
            }) => {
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
            await expect(
              await change({ allowException: true, confirmation: '자동 합격 허용' }),
            ).toContainText('담당자 서면 예외 허용');
            await expect(
              await change({ minimumDefects: 1, confirmation: '예외 유지' }),
            ).toContainText('저장 평가 기준 충족');
            const held = await change({ minimumDefects: 30, allowException: false });
            await expect(held).toContainText('불량 사진을 30장 이상 비교하고');
            await expect(held).not.toContainText('저장 평가 기준 충족');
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
        // 검출·분할은 같은 줄에 위치를 찾지 못한 불량 수가 " · " 뒤에 다른 이름으로 붙는다
        const figure = facts ? `놓친 불량 ${facts.missed.toLocaleString()}장` : '놓친 불량 미측정';
        await expect(page.locator('.usebar p.small').first()).toHaveText(
          new RegExp(`^${figure}( · |$)`),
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
