import { chmodSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, trainFast } from './site-helpers';

// 진짜 서버의 폴더로 본 두 시작 화면: 경로와 사진 수, 열 수 없는 폴더, 학습 사진을 가져온 폴더, 이미 있는 사진.
test('시작 전에 고른 폴더의 상태를 말하고, 읽은 폴더에 딸린 복사 폴더를 고른다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '시작 폴더',
    task: 'classification',
  });
  const root = join(process.env.MV_E2E_INSPECT_IN!, '..', '..', 'folders-e2e');
  mkdirSync(root, { recursive: true });
  const top = mkdtempSync(join(root, 'start '));
  const registered: string[] = [];
  const make = async (name: string, output = false) => {
    const input = join(top, name + ' 사진');
    mkdirSync(input);
    const out = join(top, name + ' 복사');
    if (output) mkdirSync(out);
    const added = await api<{ id: string }>('/server/inspection-folders', {
      name,
      input,
      ...(output ? { output: out } : {}),
    });
    registered.push(added.id);
    return input;
  };
  const learn = await make('학습 자료');
  for (let i = 0; i < 24; i++) {
    const at = join(learn, i < 12 ? 'OK' : 'NG');
    mkdirSync(at, { recursive: true });
    writeFileSync(join(at, i + '.png'), partImage(i + 40, i >= 12));
  }
  const body = { folder: '학습 자료', format: 'folders', reviewed: true };
  const { preview } = await api<{ preview: { previewToken: string } }>(
    `/projects/${id}/label-imports/folder`,
    body,
  );
  await api(`/projects/${id}/label-imports/folder`, {
    ...body,
    previewToken: preview.previewToken,
  });
  const model = await trainFast(id);
  await api(`/projects/${id}/models/${model}/active`, { reason: '확인' }, 'PUT');
  const twelve = await make('1라인 입고 (오전 근무)', true);
  for (let i = 0; i < 12; i++)
    writeFileSync(join(twelve, `앞면 ${i}.png`), partImage(i + 100, i % 2 === 0));
  const many = await make('2라인 입고');
  for (let i = 0; i < 5100; i++) writeFileSync(join(many, `${i}.png`), 'x');
  const closed = await make('3라인 입고', true);
  writeFileSync(join(closed, '1.png'), 'x');
  chmodSync(closed, 0);
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    const history = `**/projects/${id}/inspections?archive=available`;
    await page.route(history, (route) => route.fulfill({ status: 503, json: {} }));
    await page.goto(`/p/${id}/operate/inspect`);
    const error = page.locator('.err').filter({ hasText: '검사 기록을 불러오지 못했습니다.' });
    await expect(error).toBeInViewport({ ratio: 0.999 });
    const retry = error.getByRole('button', { name: '다시 시도' });
    await retry.focus();
    await page.keyboard.press('Tab');
    await expect(error.getByRole('link')).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(retry).toBeFocused();
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      const box = (await error.boundingBox())!;
      expect(box.y + box.height).toBeLessThan((await page.locator('.start-bar').boundingBox())!.y);
      if (process.env.SB_SHOTS) {
        for (const colorScheme of ['light', 'dark'] as const) {
          await page.emulateMedia({ colorScheme });
          await page.waitForTimeout(200);
          await page.screenshot({
            path: `${process.env.SB_SHOTS}/read-${width}-${colorScheme}.png`,
          });
        }
      }
    }
    await page.unroute(history);
    await retry.click();
    await expect(error).toHaveCount(0);
    await page.setViewportSize({ width: 1366, height: 768 });
    const input = page.getByLabel('서버에 등록된 입력 폴더');
    const answer = page.locator('.start-bar .folder-answer');
    const path = page.locator('.folder-path-line');
    const start = page.getByRole('button', { name: /^(실시간 )?검사 시작$/ });
    for (const [mode, address] of [
      ['folder', ''],
      ['live', '/watch'],
    ] as const) {
      await page.goto(`/p/${id}/operate/inspect${address}`);
      if (mode === 'folder')
        await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await input.waitFor();
      await expect(input.locator('option').last()).toHaveText(
        '학습 자료 (학습 사진을 가져온 폴더)',
      );
      for (const [name, says, ready] of [
        [
          '1라인 입고 (오전 근무)',
          mode === 'live'
            ? '이미 사진 12장이 있습니다. 시작하면 이 사진들도 검사합니다.'
            : '이 폴더에 사진 12장이 있습니다.',
          true,
        ],
        [
          '2라인 입고',
          mode === 'live'
            ? '이미 사진 5,000장 이상이 있습니다. 시작하면 이 사진들도 검사합니다.'
            : '이 폴더에는 사진이 5,000장보다 많아 한 번에 검사할 수 없습니다.',
          mode === 'live',
        ],
        ['3라인 입고', '이 폴더를 열 수 없어 검사를 시작할 수 없습니다.', false],
      ] as const) {
        await input.selectOption(name);
        await expect(answer).toContainText(says);
        await expect(path).toContainText(join(top, name + ' 사진'));
        await expect(start).toBeEnabled({ enabled: ready });
        await expect(start).toBeInViewport({ ratio: 1 });
      }
    }
    await input.selectOption('1라인 입고 (오전 근무)');
    await expect(start).toBeEnabled();
    await start.click();
    await expect(
      page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
    ).toBeVisible();
    const run = page.url().split('/inspect/')[1]!.split(/[/?]/)[0];
    await expect
      .poll(
        async () =>
          (await api<{ processed: number }>(`/projects/${id}/inspections/${run}`)).processed,
        { timeout: 60_000 },
      )
      .toBe(12);
    await page.goto(`/p/${id}/operate/inspect`);
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await input.selectOption('1라인 입고 (오전 근무)');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await page
      .getByRole('heading', { level: 1, name: /검사를 마쳤|다시 판정할/ })
      .waitFor({ timeout: 60_000 });
    await page.locator('.run-summary').getByRole('button', { name: '보고서·파일' }).click();
    const summary = page.locator('summary', { hasText: '보고서 · 결과 파일 저장 · 보관' });
    await expect(summary).toBeFocused();
    await expect(summary).toBeInViewport({ ratio: 1 });
    await expect(page.getByLabel('판정별 복사 폴더', { exact: true })).toHaveValue(
      '1라인 입고 (오전 근무)',
    );
    await api(`/projects/${id}/inspections/${run}/cancel`, {});
    await expect
      .poll(async () => (await api<{ state: string }>(`/projects/${id}/inspections/${run}`)).state)
      .toBe('aborted');
  } finally {
    chmodSync(closed, 0o700);
    for (const folder of registered)
      await api(`/server/inspection-folders/${folder}`, undefined, 'DELETE');
  }
});
