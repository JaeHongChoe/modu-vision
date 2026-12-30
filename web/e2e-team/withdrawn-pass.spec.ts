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
import { importPhotos, login, saveGoodLabel, secondPerson, send, train } from './two-people';
import {
  COPY,
  MARK,
  NOTICE,
  receiverUrl,
  refuse,
  standsInView,
  told,
  warning,
  working,
} from './withdrawn';

/**
 * 합격을 취소했지만 부품이 아직 양품으로 나갈 수 있는 두 경우를 제품이 나가는 값 그대로인 서버에서 걷는다:
 * 수신처가 취소 통보를 확인하지 않은 때와, 합격 폴더의 사본을 옮기지 못한 때. 경고는 취소한 자리, 다시 연 검사,
 * 운영 현황에 있고, 끝난 뒤 새로 읽은 답만 거둔다. 사진은 합성 PNG이고 수신기는 이 컴퓨터의 시험용이다.
 */
test.skip(!process.env.MV_TEAM_NOTICES, 'Requires the team server with a notice receiver.');
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

test('취소한 합격이 아직 나갈 수 있으면 취소한 자리, 다시 연 검사, 운영 현황에 경고가 남는다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = realpathSync(mkdtempSync(join(tmpdir(), 'withdrawn-pass-')));
  const [input, output] = [join(work, '입고'), join(work, '보관')];
  mkdirSync(input);
  mkdirSync(output);
  const tag = randomBytes(3).toString('hex');
  const password = process.env.MV_TEAM_TEST_PASSWORD!;
  const registry = '/server/inspection-folders';
  await login(page, 'admin', password);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const viewer = await secondPerson(page, browser);
  let root = '';
  let folder = '';
  try {
    const created = await send(page, '/projects', 'POST', {
      name: `합격 취소 ${tag}`,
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
      ['/access/assignment', 'PUT', { userId: viewer.userId, role: 'viewer' }],
      ['/review/settings', 'PUT', { secondCheckPercent: 0, secondCheckBlind: false }],
      [`/models/${model}/active`, 'PUT', { reason: '합격 취소 시험' }],
      ['/decision-webhook', 'PUT', { url: receiverUrl() }],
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
    const [a, b] = ['p-5100.png', 'p-5200.png'].map(
      (name) => rows.find((row) => row.name === name)!.id,
    ) as [number, number];
    const runPage = `/p/${id}/operate/inspect/${run}`;
    const operation = `/p/${id}/operate`;
    const box = warning(page);
    /** 검사 표에서 사진을 열어 합격으로 확정한다. */
    const pass = async (no: number) => {
      await page.goto('/');
      await page.goto(runPage);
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
      await told(`${run}-${no}`).toBe('합격');
    };
    /** 방금 확정한 합격을 되돌린다. 답에 실린 두 경고를 돌려준다. */
    const undo = async () => {
      const answered = page.waitForResponse((r) => r.request().method() === 'DELETE');
      await page.keyboard.press('z');
      const response = await answered;
      expect(response.status()).toBe(200);
      return (await response.json()) as { passCopyWarning?: string; correctionWarning?: string };
    };
    const marks = (as = page) =>
      as.locator('[data-inspection-row]').filter({ has: as.getByText(MARK, { exact: true }) });

    await pass(a);
    const copied = await send(page, inspected + '/copy', 'POST', { folder: inputName });
    expect(copied.status, JSON.stringify(copied.value)).toBe(200);
    const made = join(
      output,
      readdirSync(output, { withFileTypes: true }).find((entry) => entry.isDirectory())!.name,
    );
    const holding = (verdict: string, name: string) =>
      readdirSync(join(made, verdict)).some((file) => file.includes(name));
    expect(holding('합격', 'p-5100')).toBe(true);

    await test.step('통보를 확인하지 않은 수신처: 취소한 자리에 경고가 남는다', async () => {
      await expect(box).toHaveCount(0);
      refuse(true);
      const answer = await undo();
      expect(answer.correctionWarning).toBe(NOTICE);
      expect(answer.passCopyWarning ?? null).toBeNull();
      expect(holding('합격', 'p-5100')).toBe(false);
      await expect(box).toContainText(NOTICE);
      await expect(box).not.toContainText(COPY);
      await expect(box.locator('button, a, summary, [tabindex]')).toHaveCount(0);
      await expect(page.locator('.review .pill', { hasText: MARK })).toBeVisible();
      await standsInView(page, 'correction-at-act', working(page));
      // 경고가 있어도 키보드로 다음 사진을 보고 돌아온다. 경고는 그대로 있다.
      await page.keyboard.press(']');
      await expect(page.locator('.review .pill', { hasText: MARK })).toHaveCount(0);
      await expect(box).toContainText(NOTICE);
      await page.keyboard.press('[');
      await expect(page.locator('.review .pill', { hasText: MARK })).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(marks()).toHaveCount(1);
      await expect(box).toContainText(NOTICE);
    });

    await test.step('다시 연 검사와 운영 현황, 보기 전용인 사람에게도 있다', async () => {
      await page.goto('/');
      await page.goto(runPage);
      await expect(box).toContainText(NOTICE);
      await expect(marks()).toHaveCount(1);
      await expect(page.locator(`[data-inspection-row="${a}"]`)).toContainText(MARK);
      await standsInView(page, 'correction-inspection');
      await page.goto(operation);
      await expect(box).toContainText(NOTICE);
      await expect(page.getByText(NOTICE)).toHaveCount(1);
      await standsInView(page, 'correction-operation');
      const two = viewer.second;
      for (const at of [runPage, operation]) {
        await two.goto(at);
        await expect(warning(two)).toContainText(NOTICE);
      }
      await two.goto(runPage);
      await expect(marks(two)).toHaveCount(1);
    });

    await test.step('수신처가 확인하면 새로 읽은 답이 거둔다', async () => {
      await page.goto(runPage);
      await expect(box).toContainText(NOTICE);
      refuse(false);
      await told(`${run}-${a}`).toBe('재검');
      await expect
        .poll(
          async () =>
            (await send(page, project + '/operations-status')).value.correctionWarning ?? null,
          { timeout: 90_000 },
        )
        .toBeNull();
      await expect(box).toHaveCount(0, { timeout: 40_000 });
      await expect(marks()).toHaveCount(0);
      await page.goto(operation);
      await expect(page.locator('#op-notices, .op-notices').first()).toBeAttached();
      await expect(box).toHaveCount(0);
    });

    await test.step('옮길 폴더가 막힌 사본: 합격 폴더에 남아 있는 동안 경고가 있다', async () => {
      await pass(b);
      await expect.poll(() => holding('합격', 'p-5200'), { timeout: 90_000 }).toBe(true);
      // 재검 폴더가 있을 자리에 파일이 있어 아무것도 옮길 수 없다.
      const [review, aside] = [join(made, '재검'), join(work, '재검-치움')];
      renameSync(review, aside);
      writeFileSync(review, '');
      try {
        const answer = await undo();
        expect(answer.passCopyWarning).toBe(COPY);
        expect(holding('합격', 'p-5200')).toBe(true);
        await expect(box).toContainText(COPY);
        await standsInView(page, 'copy-at-act', working(page));
        await page.goto('/');
        await page.goto(runPage);
        await expect(box).toContainText(COPY);
        await expect(page.locator(`[data-inspection-row="${b}"]`)).toContainText(MARK);
        await standsInView(page, 'copy-inspection');
        await page.goto(operation);
        await expect(box).toContainText(COPY);
        await expect(page.getByText(COPY)).toHaveCount(1);
        await standsInView(page, 'copy-operation');
      } finally {
        rmSync(review);
        renameSync(aside, review);
      }
      // 서버가 몇 초마다 다시 옮긴다. 화면은 스스로 다시 읽어 경고를 거둔다.
      await expect(box).toHaveCount(0, { timeout: 180_000 });
      expect(holding('합격', 'p-5200')).toBe(false);
      await page.goto(runPage);
      await expect(page.locator(`[data-inspection-row="${b}"]`)).toBeVisible();
      await expect(box).toHaveCount(0);
      await expect(marks()).toHaveCount(0);
    });
  } finally {
    refuse(false);
    await viewer.context.close();
    // 새 창에서 치운다. 이동하던 화면에서 치우다 실패하면 앞의 실패를 가린다.
    const tidy = await page.context().newPage();
    await tidy.goto('/');
    if (folder) await send(tidy, `${registry}/${folder}`, 'DELETE');
    if (root) await send(tidy, `${registry}/roots/${root}`, 'DELETE');
    await tidy.close();
    rmSync(work, { recursive: true, force: true });
  }
});
