import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { partImage } from '../e2e-http/images';
import { capture, SIZES } from './small-defect';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';

/**
 * 양품 이름표를 잘못 고른 채 학습하고 평가하면 양품 사진이 놓친 불량으로 남는다. 혼자 일하는 담당자가 선택을
 * 바로잡을 때 서버는 한 번 거절하고 장수를 알리며, 화면은 읽을 시간이 지난 누르기만 확정으로 보낸다.
 * 놓친 불량의 기록은 그대로 남는다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

test('잘못 고른 양품 이름표를 바로잡으면 놓친 불량의 수를 확인하고, 기록은 남는다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.setViewportSize(SIZES[0]);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();

  const images = (prefix: string, n: number, seed: number, defect: boolean) =>
    Array.from({ length: n }, (_, i) => ({
      name: `${prefix}-${i}.png`,
      data: partImage(seed + i, defect),
    }));
  const prepare = async () => {
    const name = '처음 선택 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    // 불량을 양품 이름표로 잘못 고른다. 불량과 같은 모양의 정상 사진은 모델이 그 양품으로 판정한다.
    await importPhotos(page, id, images('bad', 120, 5000, true), '불량');
    await importPhotos(page, id, images('good', 60, 6000, false), '정상');
    await importPhotos(page, id, images('doubt', 40, 7000, true), '정상');
    expect((await saveGoodLabel(page, project, '불량')).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    const { mistakes } = (await send(page, `${project}/models/${model}/results`)).value as {
      mistakes: { photo: { id: string }; truth?: string }[];
    };
    return { id, project, missed: mistakes.filter((m) => m.truth === '정상') };
  };
  // 시험 몫은 사진 번호에 따라 달라진다. 놓친 불량이 나온 프로젝트로 진행하고, 세 번 안에 나오지 않으면 실패한다.
  let ready = await prepare();
  for (let again = 0; again < 2 && !ready.missed.length; again += 1) ready = await prepare();
  const { id, project, missed } = ready;
  expect(missed.length).toBeGreaterThan(0);

  const good = async () => (await send(page, project)).value.normalLabel as string | null;
  await page.goto(`/p/${id}/data`);
  const select = page.getByLabel('양품 이름표', { exact: true });
  await expect(select).toHaveValue('불량');
  await select.selectOption('정상');
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '양품 이름표 변경', exact: true })
    .click();
  const notice = page.locator('.normalbox').getByRole('alert');
  await expect(notice).toContainText('모델이 찾지 못한 불량으로 남은 사진이');
  const count = Number(/사진이 (\d+)장/.exec((await notice.textContent())!)![1]);
  expect(count).toBeGreaterThanOrEqual(missed.length);
  await expect(notice).toContainText('이 기록은 남고, 사진마다 확정할 때까지 불량으로 셉니다');
  await expect(select).toHaveValue('불량');
  expect(await good()).toBe('불량');
  const confirm = notice.getByRole('button', { name: `${count}장을 불량으로 두고 지정` });
  for (const size of [...SIZES].reverse()) {
    await page.setViewportSize(size);
    await confirm.scrollIntoViewIfNeeded();
    await capture(page, 'good-label-1-waiting');
  }

  // 안내가 나오자마자 누른 것은 보내지 않는다. 시계를 멈추어, 느린 실행에서도 같은 때에 누르게 한다.
  await page.reload();
  await select.selectOption('정상');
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
  await later(650);
  await confirm.click();
  await expect(confirm).toBeVisible();
  expect(sent).toEqual([]);
  await later(100);
  await confirm.click();
  await expect(select).toHaveValue('정상');
  await expect(notice).toHaveCount(0);
  expect(sent.map((body) => JSON.parse(body))).toEqual([
    { normalLabel: '정상', unsettledMisses: count },
  ]);
  expect(await good()).toBe('정상');
  await capture(page, 'good-label-2-changed');

  // 놓친 불량의 기록은 남아 있고, 이제 양품이라고 제안할 수 있다
  const check = (await send(page, `${project}/label-requests/photo/${missed[0]!.photo.id}`)).value;
  expect(check.missed).toBe(true);
  expect(check.proposals).toContainEqual({ kind: 'label', label: '정상' });

  // 결과 화면의 수, 재검 예상, 오판정 사진의 묶음은 같은 말을 한다
  await page.goto(`/p/${id}/result`);
  const group = page.getByRole('region', { name: '불량을 양품으로 오분류' });
  await expect(group).toBeVisible();
  const grouped = Number(/([\d,]+)장/.exec(await group.locator('.count').innerText())![1]);
  expect(grouped).toBeGreaterThanOrEqual(missed.length);
  await expect(page.getByText(`불량을 양품으로 오분류 ${grouped}장`).first()).toBeVisible();
  await expect(page.getByText(/^시험 \d+장 중 재검/)).toBeVisible();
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
  expect(errors).toEqual([]);
});
