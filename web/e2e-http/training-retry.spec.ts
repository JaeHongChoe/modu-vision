import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { writeSegmentationSet } from './images';
import { api, confirmScratchStart, seedDetection, until, upload } from './site-helpers';

test('학습을 중지한 뒤 사진이 부족해지면 현재의 이유와 돌아갈 곳을 표시한다', async ({ page }) => {
  const { id } = await seedDetection('학습 조건 변경', 10, 6);
  const root = `/projects/${id}`;
  const job = await api<{ id: string }>(root + '/training', {
    confirmations: ['pretrained_required'],
  });
  const url = root + '/jobs/' + job.id;
  await api(url + '/cancel', {});
  await until(
    '중지 확인',
    () => api<{ state: string }>(url),
    (j) => j.state === 'stopped',
  );

  const { items } = await api<{ items: { id: string; name: string; revision: number }[] }>(
    root + '/photos',
  );
  const photo = items.find((item) => item.name === 'part-009.png')!;
  await api(
    `${root}/photos/${photo.id}/annotation`,
    { revision: photo.revision, reviewed: false, boxes: [] },
    'PUT',
  );
  await page.goto(`/p/${id}/train`);
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { level: 1 })).toContainText('중지');
  await expect(main.getByRole('button', { name: '다시 학습', exact: true })).toBeDisabled();
  await expect(
    main.getByRole('button', { name: '다시 학습', exact: true }),
  ).toHaveAccessibleDescription(/보통.*후보를 최대 2개/);
  await expect(main.getByText('아직 학습할 수 없습니다')).toBeVisible();
  await expect(main.getByText('학습하려면 사진을 10장 이상 확인해야 합니다.')).toBeVisible();
  await main.getByRole('button', { name: '사진과 이름표로 돌아가기', exact: true }).click();
  await expect(page).toHaveURL(`/p/${id}/data`);
});

test('고급 학습 중지 후 새로 열어 설정을 불러오고 되돌려도 학습을 시작하지 않는다', async ({
  page,
}) => {
  const { id } = await seedDetection('중지한 고급 학습', 12, 8);
  const root = `/projects/${id}`;
  const advanced = { model: 'yolox_tiny', epochs: 11, seed: 0, batchSize: 4 };
  const job = await api<{ id: string }>(root + '/training', {
    advanced,
    confirmations: ['pretrained_required'],
  });
  const url = root + '/jobs/' + job.id;
  await api(url + '/cancel', {});
  await until(
    '고급 학습 중지',
    () => api<{ state: string }>(url),
    (item) => item.state === 'stopped',
  );
  await page.goto(`/p/${id}/train`);
  const main = page.getByRole('main');
  await main.getByRole('button', { name: '고급 학습 설정 확인' }).click();
  await expect(page).toHaveURL(`/p/${id}/train/advanced/settings`);
  await page.reload();
  const previous = main.getByRole('region', { name: '마지막 고급 학습 설정' });
  await expect(previous).toContainText('중지한 고급 학습');
  await main.getByText('학습 설정 바꾸기', { exact: true }).click();
  const epochs = main.getByLabel('최대 회차');
  await epochs.fill('8');
  const load = previous.getByRole('button', { name: '마지막 학습 설정 불러오기' });
  await load.click();
  await expect(epochs).toHaveValue('11');
  await expect(main.getByLabel('한 번에 보는 사진 수')).toHaveValue('4');
  await previous.getByRole('button', { name: '불러오기 전으로 되돌리기' }).click();
  await expect(epochs).toHaveValue('8');
  await load.click();
  const sent = page.waitForRequest(
    (r) => r.url().endsWith('/training/preflight') && r.method() === 'POST',
  );
  await main.getByRole('button', { name: '시작 전 점검' }).click();
  const request = await sent;
  expect(request.postDataJSON().advanced).toEqual(advanced);
  expect((await request.response())?.ok()).toBe(true);
  expect(
    (await api<{ lastTraining: { id: string; state: string } }>(root)).lastTraining,
  ).toMatchObject({ id: job.id, state: 'stopped' });
});

for (const task of ['detection', 'segmentation'] as const) {
  test(`${task} 학습에 쓰는 종류에만 가중치를 보내고 합성으로 추가한 종류는 포함한다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', { name: '종류별 가중치', task });
    const root = `/projects/${id}`;
    const work = mkdtempSync(join(tmpdir(), 'weight-inputs-'));
    try {
      const dir = writeSegmentationSet(work, 12, 3);
      await upload(
        id,
        readdirSync(dir).map((name) => ({ name, buffer: readFileSync(join(dir, name)) })),
      );
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
    await api(root + '/labels', { name: '기타' });
    await page.goto(`/p/${id}/train/advanced/settings`);
    await confirmScratchStart(page);
    await page.getByText('학습 설정 바꾸기', { exact: true }).click();
    const main = page.getByRole('main');
    const pit = main.getByRole('textbox', { name: /'pit' 가중치/ });
    const empty = main.getByRole('textbox', { name: /'기타' 가중치/ });
    await expect(pit).toBeVisible();
    await expect(pit).toHaveAttribute('placeholder', '자동');
    await expect(empty).toHaveCount(0);
    const segmentation = task === 'segmentation';
    await expect(main.getByRole('textbox', { name: /배경 픽셀 가중치/ })).toHaveCount(
      segmentation ? 1 : 0,
    );
    await expect(main.getByText("'background' 가중치")).toHaveCount(0);
    await pit.fill('4');
    const dent = main.getByRole('textbox', { name: /'dent' 가중치/ });
    await expect(dent).toHaveAttribute('placeholder', '1');
    const check = main.getByRole('button', { name: '시작 전 점검' });
    const sent = page.waitForRequest(
      (r) => r.method() === 'POST' && r.url().endsWith('/training/preflight'),
    );
    await check.click();
    const request = await sent;
    expect(request.postDataJSON().advanced.classWeights).toEqual(
      segmentation ? { background: 1, dent: 1, pit: 4 } : { dent: 1, pit: 4 },
    );
    expect((await request.response())?.ok()).toBe(true);
    if (segmentation) {
      await main.getByRole('radio', { name: /^혼합/ }).check();
      const rate = main.getByLabel('양품 타일 하나당 생성 수');
      await expect(main.getByText(/한 번 이상 합성을 시도합니다/)).toHaveCount(0);
      await rate.fill('0.25');
      await expect(main.getByText(/한 번 이상 합성을 시도합니다/)).toBeVisible();
      await main.locator('#synthesis-target').selectOption('기타');
      await expect(empty).toBeVisible();
      await empty.fill('5');
      const mixed = page.waitForRequest(
        (r) => r.method() === 'POST' && r.url().endsWith('/training/preflight'),
      );
      await check.click();
      const recheck = await mixed;
      expect(recheck.postDataJSON().advanced.classWeights).toEqual({
        background: 1,
        dent: 1,
        pit: 4,
        기타: 5,
      });
      expect((await recheck.response())?.ok()).toBe(true);
      await main.getByRole('radio', { name: /^사용 안 함/ }).check();
      await expect(empty).toHaveCount(0);
      await expect(check).toBeDisabled();
      await main.getByRole('button', { name: '빠진 종류의 가중치 지우기' }).click();
      await expect(check).toBeEnabled();
      await expect(pit).toHaveValue('4');
    }
  });
}
