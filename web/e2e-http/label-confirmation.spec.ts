import { expect, test, type Page } from '@playwright/test';
import type {
  LabelRequestPage,
  ManifestEvaluation,
  ModelResultsResponse,
} from '../src/api/generated';
import { partImage } from './images';
import { api, call, trainFast, upload } from './site-helpers';

/**
 * 모델이 놓친 불량의 이름표를 의심할 때: 바로 양품으로 바꾸지 못하고 다른 사람에게 확인을 맡긴다.
 * 이 시험 서버는 한 사람만 쓰므로 요청은 확인 대기로 남고, 요청한 사람은 어떤 경로로도 확정할 수 없다.
 * 다른 사람이 확정하는 과정은 팀 서버 시험(e2e-team/label-confirmation)이 걷는다.
 */
const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_LABELASK_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}.png` });
};

test('놓친 불량은 다른 사람이 확정하기 전까지 원래 이름표를 유지하고, 요청한 사람은 확정할 수 없다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  page.setDefaultTimeout(60_000);
  await page.setViewportSize({ width: 1366, height: 900 });
  // 놓친 불량이 있어야 볼 것이 있고, 불량을 전부 틀린 모델에서는 이름표 변경을 요청할 수 없다. 맞힌 불량과 놓친 불량이 함께
  // 나온 프로젝트로 진행하고, 세 번 안에 나오지 않으면 실패한다. 같은 사진은 언제나 같게 나뉘어 같은 결과가 나오므로, 다시
  // 준비할 때는 다른 사진을 쓴다. 아래에서 고른 세 묶음은 모두 시험 불량 15장 가운데 3장을 놓친 것이다.
  const prepare = async (set: number) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: `이름표 확인 요청 ${set}`,
      task: 'classification',
      variant: 'goodbad',
    });
    const base = `/projects/${id}`;
    // 불량 폴더의 일부를 정상과 같은 모양으로 섞어, 모델이 놓친 불량으로 나오게 한다.
    await upload(id, [
      ...Array.from({ length: 160 }, (_, i) => ({
        name: `good-${i}.png`,
        path: `정상/good-${i}.png`,
        buffer: partImage(set * 10_000 + 5000 + i, false),
      })),
      ...Array.from({ length: 60 }, (_, i) => ({
        name: `bad-${i}.png`,
        path: `불량/bad-${i}.png`,
        buffer: partImage(set * 10_000 + 6000 + i, true),
      })),
      ...Array.from({ length: 40 }, (_, i) => ({
        name: `doubt-${i}.png`,
        path: `불량/doubt-${i}.png`,
        buffer: partImage(set * 10_000 + 7000 + i, false),
      })),
    ]);
    // 화면처럼 방금 읽은 설정의 판번호를 함께 보낸다.
    const saved = await call(base, {
      method: 'PATCH',
      json: { normalLabel: '정상' },
      headers: { 'If-Match': (await call(base)).headers.get('etag')! },
    });
    expect(saved.status, JSON.stringify(saved.body)).toBe(200);
    const model = await trainFast(id);
    const results = `${base}/models/${model}/results`;
    return { id, base, model, results, recorded: await api<ModelResultsResponse>(results) };
  };
  const eligible = (r: ModelResultsResponse) => {
    const wrong = (r.mistakes ?? []).filter(
      (m) => m.truth === '불량' && m.prediction === '정상',
    ).length;
    return wrong > 0 && wrong < (r.evaluationFacts?.defects ?? 0);
  };
  let ready = await prepare(7);
  for (const set of [9, 11]) if (!eligible(ready.recorded)) ready = await prepare(set);
  expect(eligible(ready.recorded)).toBe(true);
  const { id, base, model, results, recorded } = ready;

  await page.goto(`/p/${id}/result`);
  const missed = page.locator('.wrong-group.missed article.wrong');
  await expect(missed.first()).toBeVisible();
  const card = missed.first();
  const photoId = (await card.locator('[data-photo]').getAttribute('data-photo'))!;
  const photo = `${base}/photos/${photoId}`;
  // 놓친 불량에는 바로 바꾸는 단추가 없다
  await expect(card.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(0);
  await card.scrollIntoViewIfNeeded();
  await shot(page, 'result-missed');

  const dialog = page.getByRole('alertdialog');
  const counts = () => api<{ labels: Record<string, number> }>(`${base}/photos/counts`);
  const moveAll = async () => {
    await page.goto(`/p/${id}/data`);
    await page.getByRole('button', { name: "'불량' 칸 사진 전체 선택" }).click();
    const bar = page.getByRole('region', { name: '선택한 사진' });
    await expect(bar).toContainText('100장');
    await bar.getByRole('button', { name: '→ 정상' }).click();
    // 10장보다 많이 옮기므로 먼저 묻는다.
    await expect(dialog).toContainText("사진 100장을 '정상'으로 옮깁니다.");
    await dialog.getByRole('button', { name: '옮기기', exact: true }).click();
  };
  await test.step('사진 화면에서 양품으로 옮기려 해도 요청 창이 열리고 한 장도 옮기지 않는다', async () => {
    const before = await counts();
    await page.goto(`/p/${id}/data?photo=${photoId}`);
    await page.locator('.lightbox').getByRole('button', { name: /^정상/ }).click();
    await expect(dialog).toContainText('사진 1장');
    await expect(dialog).toContainText('모델이 찾지 못한 불량');
    await shot(page, 'ask-from-photos');
    await dialog.getByRole('button', { name: '취소', exact: true }).click();
    await moveAll();
    await expect(dialog).toContainText('모델이 찾지 못한 불량');
    await shot(page, 'ask-bulk');
    await dialog.getByRole('button', { name: '취소', exact: true }).click();
    expect(await counts()).toEqual(before);
    await page.goto(`/p/${id}/result`);
  });

  await card.getByRole('button', { name: '이름표 확인 요청', exact: true }).click();
  await expect(dialog.getByRole('heading')).toHaveText('이름표 확인 요청');
  await expect(dialog).toContainText('모델이 찾지 못한 불량');
  await expect(dialog).toContainText(
    '한 사람이 쓰는 설치에서는 확정할 수 없으며, 팀 서버에서 다른 사람이 확정해야 합니다.',
  );
  await expect(dialog.getByLabel('바꿀 이름표')).toHaveValue('정상');
  const submit = dialog.getByRole('button', { name: '이름표 확인 요청', exact: true });
  await expect(submit).toBeDisabled();
  await dialog.getByLabel('요청 사유').fill('확대해 보니 긁힘이 아니라 조명 반사');
  await shot(page, 'ask-dialog');
  await submit.click();
  await expect(dialog).toHaveCount(0);
  await expect(card).toContainText('확인 대기');
  await expect(card).toContainText('불량 → 정상');
  await expect(card).toContainText('다른 사람이 확정할 때까지 원래 이름표를 씁니다.');
  await expect(card).toContainText(
    '한 사람이 쓰는 설치에서는 확정할 수 없으며, 팀 서버에서 다른 사람이 확정해야 합니다.',
  );
  await expect(card.getByRole('button', { name: '이름표 확인 요청', exact: true })).toHaveCount(0);
  await shot(page, 'result-open');

  await test.step('요청한 사람은 어떤 경로로도 이름표를 바꾸거나 확정하지 못한다', async () => {
    const { items } = await api<LabelRequestPage>(`${base}/label-requests`);
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ photoId, state: 'open', missed: true, mine: true });
    const { revision } = (await api<ModelResultsResponse>(results + '?includeCurrentLabels=true'))
      .currentLabels![photoId]!;
    const direct = await call(photo, {
      method: 'PATCH',
      json: { label: '정상', revision, reason: '조명 반사' },
    });
    expect(direct).toMatchObject({
      status: 409,
      body: { code: 'label_request_open', details: { photoIds: [photoId] } },
    });
    const queue = await api<{ items: { id: string }[] }>(`${base}/review`);
    expect(queue.items.filter((row) => row.id.startsWith('correction/'))).toEqual([]);
    for (const action of ['claim', 'agree']) {
      const answer = await call(`${base}/review/actions`, {
        method: 'POST',
        json: { item: `correction/${items[0]!.id}`, action },
      });
      expect(answer.status).toBe(404);
    }
    const after = (await api<ModelResultsResponse>(results + '?includeCurrentLabels=true'))
      .currentLabels![photoId]!;
    expect(after).toMatchObject({ label: '불량', revision });
  });

  await test.step('다시 평가는 원래 이름표로 계산한 새 결과이고 이전 결과는 그대로다', async () => {
    await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
    await page.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
    const history = page.locator('.record-history');
    await expect(history).toBeVisible({ timeout: 120_000 });
    await history.locator('summary').first().click();
    const row = history.locator('tbody tr').first();
    await expect(row).toContainText(/0 \/ [\d,]+장/);
    await expect(history.getByRole('columnheader', { name: '이름표 변경' })).toBeVisible();
    await history.scrollIntoViewIfNeeded();
    await shot(page, 'reevaluation-history');
    const runs = await api<ManifestEvaluation[]>(`${base}/models/${model}/evaluations`);
    expect(runs[0]!.labelChanges).toMatchObject({ since: 'training', changed: 0, toGood: 0 });
    const now = await api<ModelResultsResponse>(results);
    expect(now.mistakes).toEqual(recorded.mistakes);
  });

  await test.step('이미 요청한 사진은 일괄 이동에서 다시 요청하지 않는다', async () => {
    const before = await counts();
    await moveAll();
    await expect(dialog).toContainText('이미 확인 대기인 사진 1장은 다시 요청하지 않습니다.');
    await shot(page, 'ask-bulk-again');
    await dialog.getByRole('button', { name: '취소', exact: true }).click();
    expect(await counts()).toEqual(before);
  });

  await test.step('이름표 품질의 목록에 남고, 취소하면 다시 요청할 수 있다', async () => {
    await page.goto(`/p/${id}/label-quality?view=requests`);
    await expect(page.getByText('확인 대기 1건 · 변경 확정 0건')).toBeVisible();
    await expect(page.locator('table.label-requests tbody tr')).toHaveCount(1);
    await shot(page, 'request-list');
    await page.goto(`/p/${id}/result`);
    const again = page
      .locator('article.wrong')
      .filter({ has: page.locator(`[data-photo="${photoId}"]`) });
    const withdraw = again.getByRole('button', { name: '요청 취소' });
    await expect(withdraw).toBeEnabled();
    // 목록이 늦게 와도 취소한 결과를 먼저 알리고, 그동안 다시 누르지 못한다
    let release!: () => void;
    const held = new Promise<void>((done) => {
      release = done;
    });
    const lists = /\/label-requests(\?|$)/;
    await page.route(lists, async (route) => {
      await held;
      await route.continue();
    });
    await withdraw.click();
    await expect(page.locator('.toast')).toHaveText('이름표 확인 요청을 취소했습니다.');
    await expect(withdraw).toBeDisabled();
    release();
    await page.unroute(lists);
    await expect(
      again.getByRole('button', { name: '이름표 확인 요청', exact: true }),
    ).toBeVisible();
    await expect(again).toContainText('요청 취소');
  });
});
