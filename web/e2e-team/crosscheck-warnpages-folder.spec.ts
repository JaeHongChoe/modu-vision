import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import {
  mkdirSync,
  mkdtempSync,
  readdirSync,
  realpathSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { confirmKey } from '../e2e/confirm';
import { partImage } from '../e2e-http/images';
import { overview } from '../src/messages.operation';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';
import { MARK, warning } from './withdrawn';

/** 실제 서버가 만든 사본의 합격 폴더가 없어진 뒤 합격을 취소한다. 답을 준비하거나 장부에 행을 넣지 않는다. */
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

test('합격 폴더가 없어진 사본: 서버가 말한 수와 행, 화면의 문장과 표시가 맞는다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const work = realpathSync(mkdtempSync(join(tmpdir(), 'missing-folder-')));
  const [input, output] = [join(work, '입고'), join(work, '보관')];
  mkdirSync(input);
  mkdirSync(output);
  const tag = randomBytes(3).toString('hex');
  const password = process.env.MV_TEAM_TEST_PASSWORD!;
  const registry = '/server/inspection-folders';
  await login(page, 'admin', password);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  let root = '';
  let folder = '';
  try {
    const created = await send(page, '/projects', 'POST', {
      name: `폴더 없음 ${tag}`,
      task: 'classification',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    for (const [from, defect, label] of [
      [4100, false, '양품'],
      [4500, true, '불량'],
    ] as const)
      await importPhotos(
        page,
        id,
        Array.from({ length: 20 }, (_, i) => ({
          name: `p-${from + i}.png`,
          data: partImage(from + i, defect),
        })),
        label,
      );
    expect((await saveGoodLabel(page, project, '양품')).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    execFileSync(
      process.env.MV_TEAM_PYTHON!,
      ['-m', 'web.e2e-team.settled_model_fixture', process.env.MV_TEAM_DATA!, id, model],
      { cwd: resolve('..'), env: { ...process.env, CUDA_VISIBLE_DEVICES: '' } },
    );
    for (const seed of [5100, 5200, 5300])
      writeFileSync(join(input, `p-${seed}.png`), partImage(seed, false));
    for (const [path, method, body] of [
      ['/review/settings', 'PUT', { secondCheckPercent: 0, secondCheckBlind: false }],
      [`/models/${model}/active`, 'PUT', { reason: '폴더 확인 시험' }],
    ] as const) {
      const answer = await send(page, project + path, method, body);
      expect(answer.status, `${path} ${JSON.stringify(answer.value?.message)}`).toBe(200);
    }
    const allowed = await send(page, `${registry}/roots`, 'POST', {
      path: work,
      password,
      orderRevision: (await send(page, registry)).value.orderRevision,
    });
    expect(allowed.status, JSON.stringify(allowed.value)).toBe(201);
    root = allowed.value.id;
    const inputName = `입고 ${tag}`;
    const registered = await send(page, registry, 'POST', {
      name: inputName,
      input,
      output,
      outputName: `보관 ${tag}`,
    });
    expect(registered.status, JSON.stringify(registered.value)).toBe(201);
    folder = registered.value.id;

    await page.goto(`/p/${id}/operate/inspect`);
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption(inputName);
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    const run = new URL(page.url()).pathname.split('/').at(-1)!;
    const inspected = `${project}/inspections/${run}`;
    await expect
      .poll(async () => (await send(page, inspected)).value?.state, { timeout: 180_000 })
      .toMatch(/^(completed|needs_review)$/);
    const rows = (await send(page, inspected + '/photos')).value.items as {
      id: number;
      name: string;
    }[];
    const no = rows.find((row) => row.name === 'p-5100.png')!.id;
    const M = overview.passCopy;
    await page.goto(`/p/${id}/operate/inspect/${run}`);
    await page.locator(`[data-inspection-row="${no}"]`).getByRole('button').first().click();
    let done = false;
    const recorded = page
      .waitForResponse((r) => r.url().endsWith(`/photos/${no}/decision`))
      .then((response) => {
        done = true;
        return response;
      });
    await confirmKey(page, 'p');
    const armed = page.locator('.decide-armed');
    await expect.poll(async () => done || (await armed.isVisible())).toBe(true);
    if (!done) {
      await expect(page.getByRole('button', { name: /^합격으로 확정/ })).toBeEnabled();
      await confirmKey(page, 'Enter');
    }
    expect((await recorded).status()).toBe(200);
    const copied = await send(page, inspected + '/copy', 'POST', { folder: inputName });
    expect(copied.status, JSON.stringify(copied.value)).toBe(200);
    const made = join(
      output,
      readdirSync(output, { withFileTypes: true }).find((entry) => entry.isDirectory())!.name,
    );
    const pass = join(made, '합격');
    expect(readdirSync(pass).some((file) => file.includes('p-5100'))).toBe(true);
    renameSync(pass, join(work, '치운 합격 폴더'));

    const answered = page.waitForResponse((r) => r.request().method() === 'DELETE');
    await page.keyboard.press('z');
    expect((await answered).status()).toBe(200);
    const status = async () => (await send(page, project + '/operations-status')).value;
    await expect
      .poll(async () => (await status()).passCopyIssues?.passFolderMissing ?? null, {
        timeout: 90_000,
      })
      .toBe(1);
    const { passCopyIssues: issues, passCopyWarning } = await status();
    expect(issues).toMatchObject({ missing: 1, waiting: 0, inPassFolder: 0, warnsPhoto: 1 });
    expect(issues.items).toHaveLength(1);
    expect(issues.items[0]).toMatchObject({
      run,
      photoId: no,
      state: 'missing',
      passFolderMissing: true,
      warnsPhoto: true,
    });

    await page.goto(`/p/${id}/operate`);
    const notice = page.locator('.pass-copies');
    await expect(notice).toHaveAccessibleName(M.titleMissingFolder);
    await expect(notice).toContainText(M.missingFolder(1));
    await expect(notice).toContainText('사본이 있으면 직접 꺼내고');
    await expect(notice.locator('li')).toHaveCount(1);
    await expect(notice.locator('li')).toContainText(M.stateMissingFolder);
    await expect(warning(page)).toContainText(passCopyWarning);
    await page.goto(`/p/${id}/operate/inspect/${run}`);
    await expect(
      page.locator('[data-inspection-row]').filter({ has: page.getByText(MARK, { exact: true }) }),
    ).toHaveCount(1);
    await expect(page.locator(`[data-inspection-row="${no}"]`)).toContainText(MARK);
  } finally {
    const tidy = await page.context().newPage();
    await tidy.goto('/');
    if (folder) await send(tidy, `${registry}/${folder}`, 'DELETE');
    if (root) await send(tidy, `${registry}/roots/${root}`, 'DELETE');
    await tidy.close();
    rmSync(work, { recursive: true, force: true });
  }
});
