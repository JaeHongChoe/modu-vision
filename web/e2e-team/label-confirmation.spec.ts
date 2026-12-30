import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { colourImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, secondPerson, send, shot, train } from './two-people';

/**
 * 팀 서버에서 이름표 확인을 다른 사람에게 맡긴다: 담당자가 놓친 불량 두 장의 확인을 요청하고,
 * 라벨러가 오늘에서 맡아 한 장은 확정하고 한 장은 원래 이름표를 유지한다. 요청한 사람은 확정할 수 없다.
 * 확정한 뒤 다시 평가하면 새 결과에 바꾼 수와 두 사람의 이름이 남는다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

test('이름표 확인 요청: 다른 사람이 확정해야 이름표가 바뀌고, 다시 평가한 결과에 두 사람이 남는다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const { context, second, username, userId } = await secondPerson(page, browser);
  second.on('pageerror', (e) => errors.push(e.message));

  try {
    // 불량을 전부 틀린 모델에서는 이름표 변경을 요청할 수 없으므로, 맞힌 불량과 놓친 불량이 함께 있어야 한다. 양품은 초록,
    // 불량은 붉은 단색이고, 학습이 보지 않는 시험용 사진 가운데 초록 4장만 불량으로 이름표를 바꾼다. 분할은 사진을 넣을 때
    // 정해지고 이름표를 바꾸어도 그대로다. 학습용 사진에 섞은 초록 불량은 모델이 점의 위치로 가려내어 놓친 불량이 하나도
    // 없었다. 시험 서버의 한 회차만 학습하는 'fast'로는 모든 사진에 같은 답을 하는 모델이 나와, 나아지지 않을 때까지 학습한다.
    const name = '확인 요청 시험 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    const images = (prefix: string, n: number, seed: number, defect: boolean) =>
      Array.from({ length: n }, (_, i) => ({
        name: `${prefix}-${i}.png`,
        data: colourImage(seed + i, defect),
      }));
    await importPhotos(page, id, images('good', 80, 0, false), '정상');
    await importPhotos(page, id, images('bad', 80, 1000, true), '불량');
    expect((await saveGoodLabel(page, project, '정상')).status).toBe(200);
    const held = (
      await send(page, `${project}/photos?label=${encodeURIComponent('정상')}&split=test&limit=4`)
    ).value.items as { id: string; revision: number }[];
    const mislabelled = await send(page, project + '/photos/move', 'POST', {
      ids: held.map((p) => p.id),
      label: '불량',
      revisions: Object.fromEntries(held.map((p) => [p.id, p.revision])),
    });
    expect(mislabelled.status, JSON.stringify(mislabelled.value)).toBe(200);
    expect(mislabelled.value.items.map((p: { split: string }) => p.split)).toEqual(
      Array(4).fill('test'),
    );
    expect(
      (await send(page, project + '/access/assignment', 'PUT', { userId, role: 'labeller' }))
        .status,
    ).toBe(200);
    const model = await train(page, id, { speed: 'precise' });
    const results = `${project}/models/${model}/results`;
    const recorded = (await send(page, results)).value;
    const wrong = recorded.mistakes.filter((m: { truth?: string }) => m.truth === '불량');
    const said = `놓친 불량 ${wrong.length}장, 시험 불량 ${recorded.evaluationFacts.defects}장, 과검출 ${recorded.mistakes.length - wrong.length}장`;
    expect(wrong.length, said).toBeGreaterThanOrEqual(2);
    expect(wrong.length, said).toBeLessThan(recorded.evaluationFacts.defects);

    await page.goto(`/p/${id}/result`);
    const missed = page.locator('.wrong-group.missed article.wrong');
    await expect(missed.first()).toBeVisible();
    expect(await missed.count()).toBeGreaterThanOrEqual(2);
    const dialog = page.getByRole('alertdialog');
    const asked: string[] = [];
    for (const [i, reason] of ['조명 반사로 보임', '긁힘이 보이지 않음'].entries()) {
      const card = missed.nth(i);
      asked.push((await card.locator('[data-photo]').getAttribute('data-photo'))!);
      await card.getByRole('button', { name: '이름표 확인 요청', exact: true }).click();
      await expect(dialog.getByLabel('바꿀 이름표')).toHaveValue('정상');
      await dialog.getByLabel('요청 사유').fill(reason);
      await dialog.getByRole('button', { name: '이름표 확인 요청', exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect(card).toContainText('확인 대기');
    }
    const label = async (photo: string) =>
      (await send(page, results + '?includeCurrentLabels=true')).value.currentLabels[photo].label;
    const requests = (await send(page, project + '/label-requests')).value.items as {
      id: string;
      photoId: string;
    }[];

    await test.step('요청한 사람에게는 이 확인이 오늘에 나오지 않고 직접 확정할 수도 없다', async () => {
      for (const { id: request } of requests)
        for (const action of ['claim', 'agree'])
          expect(
            (
              await send(page, project + '/review/actions', 'POST', {
                item: 'correction/' + request,
                action,
              })
            ).status,
          ).toBe(404);
      await page.goto('/');
      await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
      await expect(page.getByRole('button', { name: /이름표 확인 요청/ })).toHaveCount(0);
      for (const photo of asked) expect(await label(photo)).toBe('불량');
    });

    const bar = second.locator('.claim-bar');
    const open = async () => {
      await second.goto('/');
      const row = second.locator('.queue-row', { hasText: '이름표 확인 요청' });
      await expect(row).toContainText(name);
      await expect(row).toContainText('요청 이유');
      await row.scrollIntoViewIfNeeded();
      await shot(second, 'team-today');
      await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
      await expect(second.locator('.lightbox')).toBeVisible();
      await expect(bar).toContainText('불량 → 정상');
      await expect(bar).toContainText('모델이 찾지 못한 불량');
    };
    let confirmed = '';
    await test.step('다른 사람이 사진을 보고 한 장을 확정한다', async () => {
      await open();
      confirmed = (await bar.locator('bdi').first().innerText()).trim();
      const agree = bar.getByRole('button', { name: '변경 확정', exact: true });
      await expect(agree).toBeEnabled();
      await shot(second, 'team-decide');
      // 불량을 양품으로 바꾸는 확정은 사유가 있어야 한다
      await agree.click();
      await expect(bar.getByRole('alert')).toContainText(
        '불량을 양품으로 바꾸는 사유를 두 글자 이상 적으십시오.',
      );
      await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
      await agree.click();
      await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
    });
    await test.step('다른 한 장은 사유를 적고 원래 이름표를 유지한다', async () => {
      await open();
      const keep = bar.getByRole('button', { name: '원래 이름표 유지', exact: true });
      await expect(keep).toBeEnabled();
      await keep.click();
      await expect(bar).toContainText('원래 이름표를 유지하는 사유를 두 글자 이상 적으십시오.');
      await shot(second, 'team-keep-needs-note');
      await bar.getByLabel('의견').fill('가장자리에 긁힘이 있음');
      await keep.click();
      await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
      await expect(second.getByRole('button', { name: /이름표 확인 요청/ })).toHaveCount(0);
    });
    const list = (await send(page, project + '/label-requests?state=decided')).value;
    expect(list.totals).toMatchObject({ open: 0, confirmed: 1, kept: 1 });
    const changed = list.items.find((r: { state: string }) => r.state === 'confirmed');
    expect(changed.photoName).toBe(confirmed);
    expect(changed).toMatchObject({ requestedBy: 'admin', decidedBy: username });
    const kept = asked.find((photo) => photo !== changed.photoId)!;
    expect(await label(changed.photoId)).toBe('정상');
    expect(await label(kept)).toBe('불량');

    await test.step('이전 결과는 그대로이고, 다시 평가한 결과에 바꾼 수와 두 사람이 남는다', async () => {
      await page.goto(`/p/${id}/result`);
      const done = page
        .locator('article.wrong')
        .filter({ has: page.locator(`[data-photo="${changed.photoId}"]`) });
      await expect(done.locator('.label-request')).toContainText('변경 확정');
      await expect(done).toContainText(`확인: ${username}`);
      await expect(done.getByRole('button', { name: '이름표 확인 요청', exact: true })).toHaveCount(
        0,
      );
      await done.scrollIntoViewIfNeeded();
      await shot(page, 'team-result-decided');
      expect((await send(page, results)).value.mistakes).toEqual(recorded.mistakes);
      // 평가한 뒤 이름표가 바뀌었다고 말하는 곳에서 바로 다시 평가한다.
      const orientation = page.getByTestId('evaluation-orientation');
      await expect(orientation).toContainText('평가한 뒤 사진 1장의 이름표가 바뀌었습니다.');
      await orientation.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
      await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
      const history = page.locator('.record-history');
      await expect(history).toBeVisible({ timeout: 120_000 });
      await history.locator('summary').first().click();
      const row = history.locator('tbody tr').first();
      const run = (await send(page, `${project}/models/${model}/evaluations`)).value[0];
      // 다시 평가는 시험 사진만 쓴다. 확정한 사진이 그 안에 있을 때만 바꾼 수에 들어간다.
      const inTest = recorded.mistakes.find(
        (m: { photoId?: string; id?: string }) => (m.photoId ?? m.id) === changed.photoId,
      );
      expect(run.labelChanges.changed).toBeLessThanOrEqual(1);
      if (run.labelChanges.changed) {
        expect(run.labelChanges).toMatchObject({
          toGood: 1,
          people: [{ changedBy: 'admin', confirmedBy: username, count: 1 }],
        });
        await expect(row).toContainText('불량에서 양품으로 1장');
      } else expect(inTest).toBeTruthy();
      await history.scrollIntoViewIfNeeded();
      await shot(page, 'team-reevaluation');
      await page.goto(`/p/${id}/label-quality?view=requests`);
      await expect(page.getByText('확인 대기 0건 · 변경 확정 1건')).toBeVisible();
      await shot(page, 'team-request-list');
    });
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});
