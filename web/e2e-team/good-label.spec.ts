import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { partImage } from '../e2e-http/images';
import { capture, SIZES } from './small-defect';
import { importPhotos, jobDone, login, saveGoodLabel, send, train } from './two-people';

/**
 * 양품 이름표를 잘못 고른 채 학습하고 평가하면 양품 사진이 놓친 불량으로 남는다. 혼자 일하는 담당자가 선택을
 * 바로잡을 때 서버는 한 번 거절하고 장수를 알리며, 화면은 읽을 시간이 지난 누르기만 확정으로 보낸다.
 * 놓친 불량의 기록은 그대로 남는다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

type ModelUse = {
  code: string;
  sentence: string;
  short: ('defect' | 'good')[];
  defects: number | null;
  missed: number | null;
  good: number | null;
};
type Answer = {
  modelUse: ModelUse;
  regionHold?: string | null;
  regionEvaluation?: { defectPhotos: number | null; missed: number | null } | null;
};

test('잘못 고른 양품 이름표를 바로잡으면 놓친 불량의 수를 확인하고, 기록은 남는다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.setViewportSize(SIZES[0]);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();

  // 같은 사진은 언제나 같게 나뉘어 같은 결과가 나오므로, 다시 준비할 때는 다른 사진을 쓴다.
  // 잘못 고른 이름표 쪽으로 판정한 사진이 한 장도 없던 네 묶음 다음부터 준비한다.
  let turn = 4;
  const images = (prefix: string, n: number, seed: number, defect: boolean) =>
    Array.from({ length: n }, (_, i) => ({
      name: `${prefix}-${i}.png`,
      data: partImage(turn * 10_000 + seed + i, defect),
    }));
  // wrong: 잘못 고른 양품 이름표, right: 나중에 바로잡아 고를 이름표
  const prepare = async (wrong: string, right: string) => {
    const name = '처음 선택 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    // 두 이름표에 같은 모양을 섞는다.
    await importPhotos(page, id, images('bad', 120, 5000, true), '불량');
    await importPhotos(page, id, images('good', 60, 6000, false), '정상');
    await importPhotos(page, id, images('doubt', 40, 7000, true), '정상');
    expect((await saveGoodLabel(page, project, wrong)).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    // 학습이 끝났어도 결과 계산은 별도 작업일 수 있습니다. 202는 그 작업의 접수증입니다.
    const path = `${project}/models/${model}/results`;
    let result = await send(page, path);
    if (result.status === 202) {
      expect(result.value).toMatchObject({ kind: 'results', modelId: model, state: 'running' });
      await jobDone(page, id, result.value.id, 600_000);
      result = await send(page, path);
    }
    expect(result.status, JSON.stringify(result.value)).toBe(200);
    expect(result.value.modelId).toBe(model);
    const { mistakes } = result.value as {
      mistakes: { photo: { id: string }; truth?: string }[];
    };
    expect(Array.isArray(mistakes)).toBe(true);
    return { id, project, model, wrong, right, missed: mistakes.filter((m) => m.truth === right) };
  };
  // 짧게 학습한 모델은 거의 모든 사진을 한 이름표로 판정하기도 하며, 어느 쪽인지는 사진과 장비에 따라 다르다.
  // 모델이 고른 이름표를 양품으로 잘못 정한 쪽에서만 놓친 불량이 나오므로 두 쪽을 번갈아 준비한다.
  const sides = [
    ['정상', '불량'],
    ['불량', '정상'],
  ] as const;
  let ready = await prepare('정상', '불량');
  for (let again = 1; again < 8 && !ready.missed.length; again += 1) {
    turn += 1;
    const [wrong, right] = sides[again % 2]!;
    ready = await prepare(wrong, right);
  }
  const { id, project, model, missed, wrong, right } = ready;
  expect(missed.length).toBeGreaterThan(0);

  const good = async () => (await send(page, project)).value.normalLabel as string | null;
  await page.goto(`/p/${id}/data`);
  const select = page.getByLabel('양품 이름표', { exact: true });
  await expect(select).toHaveValue(wrong);
  await select.selectOption(right);
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '양품 이름표 변경', exact: true })
    .click();
  const notice = page.locator('.normalbox').getByRole('alert');
  await expect(notice).toContainText('모델이 찾지 못한 불량으로 남은 사진이');
  const count = Number(/사진이 (\d+)장/.exec((await notice.textContent())!)![1]);
  expect(count).toBeGreaterThanOrEqual(missed.length);
  await expect(notice).toContainText('이 기록은 남고, 사진마다 확정할 때까지 불량으로 셉니다');
  await expect(select).toHaveValue(wrong);
  expect(await good()).toBe(wrong);
  const confirm = notice.getByRole('button', { name: `${count}장을 불량으로 두고 지정` });
  for (const size of [...SIZES].reverse()) {
    await page.setViewportSize(size);
    await confirm.scrollIntoViewIfNeeded();
    await capture(page, 'good-label-1-waiting');
  }

  // 안내가 나오자마자 누른 것은 보내지 않는다. 시계를 멈추어, 느린 실행에서도 같은 때에 누르게 한다.
  await page.reload();
  await select.selectOption(right);
  await page.evaluate(() => {
    const held = performance.now();
    const clock = window as unknown as { heldAt: number };
    clock.heldAt = held;
    performance.now = () => clock.heldAt;
  });
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '양품 이름표 변경', exact: true })
    .click();
  await expect(confirm).toBeVisible();
  const sent: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'PATCH') sent.push(r.postData() ?? '');
  });
  const later = (ms: number) =>
    page.evaluate((ms) => {
      (window as unknown as { heldAt: number }).heldAt += ms;
    }, ms);
  await confirm.click();
  await later(950);
  await confirm.click();
  await expect(confirm).toBeVisible();
  expect(sent).toEqual([]);
  await later(100);
  await confirm.click();
  await expect(select).toHaveValue(right);
  await expect(notice).toHaveCount(0);
  expect(sent.map((body) => JSON.parse(body))).toEqual([
    { normalLabel: right, unsettledMisses: count },
  ]);
  expect(await good()).toBe(right);
  await capture(page, 'good-label-2-changed');

  // 놓친 불량의 기록은 남아 있고, 이제 양품이라고 제안할 수 있다
  const check = (await send(page, `${project}/label-requests/photo/${missed[0]!.photo.id}`)).value;
  expect(check.missed).toBe(true);
  expect(check.proposals).toContainEqual({ kind: 'label', label: right });

  // 결과 화면의 수, 재검 예상, 오판정 사진의 묶음은 같은 말을 한다
  await page.goto(`/p/${id}/result`);
  const group = page.getByRole('region', { name: '불량을 양품으로 오분류' });
  await expect(group).toBeVisible();
  const grouped = Number(/([\d,]+)장/.exec(await group.locator('.count').innerText())![1]);
  expect(grouped).toBeGreaterThanOrEqual(missed.length);
  await expect(page.getByText(`불량을 양품으로 오분류 ${grouped}장`).first()).toBeVisible();
  // 이름표를 바꾸기 전의 평가로는 운영을 예상하지 않고, 다시 평가해야 한다고 말한다
  const summary = page.getByRole('region', { name: '이 모델을 쓸 수 있는가' });
  await expect(summary.locator('[data-figure="miss"]')).toHaveText('다시 평가 필요.');
  await expect(
    summary.getByText('평가한 뒤 양품 이름표가 바뀌었습니다. 결과 확인에서 다시 평가하십시오.'),
  ).toHaveCount(1);
  // 옛 이름표로 센 예상량은 접힌 곳에도 없다
  const forecast = page.getByText(/^시험 (\d+장 중 (재검|사람이 확인할 사진)|사진에 양품이 없어)/);
  await expect(forecast).toHaveCount(0);
  // 채운 단추는 다시 평가 하나다
  await expect(page.locator('#main .btn.primary')).toHaveText(['현재 기준으로 다시 평가']);
  // 새 이름표로 세지 않은 수는 표로도 보이지 않는다
  await expect(summary.getByRole('table')).toHaveCount(0);
  await expect(page.getByText(/^시험 양품 .*불합격 후보입니다/)).toHaveCount(0);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await page.evaluate(() => window.scrollTo(0, 0));
    await capture(page, 'good-label-3-result');
    await group
      .locator('.wrong-group-head')
      .evaluate((head) => head.scrollIntoView({ block: 'center' }));
    await expect(group.locator('img').first()).toBeVisible();
    await capture(page, 'good-label-4-result-groups');
  }

  // 다시 평가하면 새 이름표로 말한다. 결론은 서버가 낸 것과 같다. 실패하면 `다시 평가 필요`가 그대로 남는다.
  await page
    .getByTestId('evaluation-orientation')
    .getByRole('button', { name: '현재 기준으로 다시 평가' })
    .click();
  const headline = summary.locator('[data-figure="miss"]');
  await expect(headline).not.toHaveText(/다시 평가 필요|확인 중/, { timeout: 120_000 });
  const answer = await send(page, `${project}/models/${model}/routing-forecast`);
  expect(answer.status).toBe(200);
  const { modelUse: use, regionHold, regionEvaluation: again } = answer.value as Answer;
  console.log(`good-label: ${JSON.stringify({ use, regionHold, again })}`);
  // 다시 평가해 불량을 놓치면 서버는 그 사실로 보류하면서도 판단을 준다. 화면은 보류를 까닭으로 판단을 감추지 않는다.
  if (regionHold) {
    expect(regionHold).toBe('inspection_region_missed');
    expect(again).toMatchObject({ defectPhotos: use.defects, missed: use.missed });
  }
  await expect(headline).toHaveAttribute('data-model-use', use.code);
  if (use.code === 'too_few') {
    // 사진이 적다고 말하려면 서버가 다섯 장이 안 되는 쪽과 그 장수를 준 것이어야 한다
    expect(use.short.length).toBeGreaterThan(0);
    for (const kind of use.short)
      expect(kind === 'defect' ? use.defects : use.good).toBeLessThan(5);
    await expect(headline).toHaveText('사진이 적어 판단할 수 없습니다.');
    for (const said of use.sentence.split(/(?<=\.) /).slice(1))
      await expect(summary).toContainText(said);
  } else {
    await expect(headline).toHaveText(
      /놓쳤습니다|양품으로 보았습니다|사진이 없습니다|검사하지 마십시오/,
    );
    if (use.code === 'not_usable')
      await expect(summary).toContainText('이 모델로 검사하지 마십시오.');
  }
  // 제목이 바뀐 것만으로는 금지가 남았는지 알 수 없다. 서버가 금지하면 그 문장을, 아니면 없음을 확인한다.
  const ban = '이 모델로 검사하지 마십시오.';
  if (use.sentence.includes(ban)) await expect(summary).toContainText(ban);
  else await expect(summary).not.toContainText(ban);
  // 접힌 상세에는 새 이름표로 다시 낸 예상량이나 예상하지 못하는 까닭이 있다
  await expect(page.locator('[data-figure="review"]')).toContainText(
    /시험 (\d+장 중 (재검|사람이 확인할 사진)|사진에 양품이 없어)|신규 부품 전부|양품을 가리지 못합니다/,
  );
  await expect(summary).not.toContainText('평가한 뒤 양품 이름표가 바뀌었습니다');
  await expect(page.getByText(/^시험 양품 .*불합격 후보입니다/)).toHaveCount(0);
  await expect(page.getByText(`불량을 양품으로 오분류 ${grouped}장`).first()).toBeVisible();

  // 같은 평가의 답이 금지이면, 영역의 다른 안내가 함께 와도 금지가 남는다 (V1)
  const banned = {
    ...use,
    code: 'not_usable',
    name: '검사 부적합',
    defects: 20,
    missed: 11,
    sentence: '이 모델로 검사하지 마십시오. 불량 20장 중 11장을 놓쳤습니다.',
    step: 'advanced',
    cells: null,
  };
  await page.route('**/routing-forecast', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        modelUse: banned,
        regionHold: 'inspection_region_hidden',
        regionMismatch: 'evaluated',
        regionEvaluation: {
          evaluationId: 'e',
          originalTotal: 30,
          evaluated: 30,
          missed: 11,
          defectPhotos: 20,
        },
      },
    });
  });
  await page.reload();
  await expect(headline).toHaveAttribute('data-model-use', 'not_usable');
  for (const said of [ban, '가린 곳의 불량은 모델이 볼 수 없습니다.'])
    await expect(summary).toContainText(said);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  expect(errors).toEqual([]);
});
