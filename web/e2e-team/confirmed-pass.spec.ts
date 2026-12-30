import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { expect, test, type Page, type Request } from '@playwright/test';
import { confirmKey } from '../e2e/confirm';
import { downloadInspectionReport } from '../e2e-http/inspection-report';
import { partImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, secondPerson, send, train } from './two-people';

/**
 * 제품이 나가는 값 그대로인 서버에서 폴더 검사부터 사람의 합격 확정, 판정별 복사, 통보, CSV, 새 보고서까지 간다.
 * 자동 합격을 열지 않는 것이 이 일을 막지 않는지 본다 (design-release-locks-2026-12-23.md의 T14). 두 번째 확인을 끈
 * 설정과 모든 합격을 확인하는 설정으로 한 번씩 걷는다. 사진은 시험이 만든 합성 PNG이고, 통보는 이 서버와 같은
 * 컴퓨터의 시험용 수신기(notice_receiver.py)가 받는다.
 */
test.skip(!process.env.MV_TEAM_NOTICES, 'Requires the team server with a notice receiver.');
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

const LOCKED = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';
const PASS = ['합격', 'OK'];

type Notice = { decisionId?: string; noticeRevision?: number; verdict?: string };
const notices = (decision: string) => {
  const file = join(process.env.MV_TEAM_NOTICES!, 'received.jsonl');
  const lines = existsSync(file) ? readFileSync(file, 'utf8').split('\n') : [];
  return lines
    .filter(Boolean)
    .map((line) => JSON.parse(line) as Notice)
    .filter((notice) => notice.decisionId === decision)
    .sort((a, b) => a.noticeRevision! - b.noticeRevision!)
    .map((notice) => (PASS.includes(notice.verdict!) ? '합격' : notice.verdict!));
};
const told = (decision: string) => expect.poll(() => notices(decision).at(-1), { timeout: 60_000 });

/** 모델이 이 사진을 양품으로 보고, 잠금 때문에 재검으로 보내는가 */
const passCandidate = (page: Page, path: string, data: Buffer) =>
  page.evaluate(
    async ({ path, data }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='))!;
      const form = new FormData();
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      form.append('file', new Blob([bytes], { type: 'image/png' }), 'candidate.png');
      const response = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf.split('=')[1]! },
        body: form,
      });
      return ((await response.json()) as { heldModelGood?: boolean }).heldModelGood === true;
    },
    { path, data: data.toString('base64') },
  );

const cells = (line: string) =>
  line
    .split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)
    .map((cell) => cell.replace(/^"|"$/g, '').replaceAll('""', '"'));

test('폴더 검사에서 사람의 합격 확정, 복사, 통보, CSV, 새 보고서까지 자동 합격 없이 간다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = realpathSync(mkdtempSync(join(tmpdir(), 'confirmed-pass-')));
  const [input, output] = [join(work, '입고'), join(work, '보관')];
  mkdirSync(input);
  mkdirSync(output);
  const tag = randomBytes(3).toString('hex');
  const inputName = `입고 ${tag}`;
  const outputName = `보관 ${tag}`;
  const photo = (seed: number, defect: boolean) => ({
    name: `p-${seed}.png`,
    data: partImage(seed, defect),
  });

  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const other = await secondPerson(page, browser);
  let root = '';
  let folder = '';
  try {
    const created = await send(page, '/projects', 'POST', {
      name: `합격 확정 ${tag}`,
      task: 'classification',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    const seeds = Array.from({ length: 20 }, (_, i) => i);
    await importPhotos(
      page,
      id,
      seeds.map((i) => photo(2100 + i, false)),
      '양품',
    );
    await importPhotos(
      page,
      id,
      seeds.map((i) => photo(2500 + i, true)),
      '불량',
    );
    expect((await saveGoodLabel(page, project, '양품')).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    // 이 시험은 학습이 아니라 합격의 확정을 본다. 학습된 모델의 자리에 판단이 늘 같은 분류 모델을 써 넣는다: 흠집이 없는
    // 사진은 합격 후보, 있는 사진은 불합격이다 (settled_model_fixture.py). 지정과 검사는 제품의 서버가 한다.
    execFileSync(
      process.env.MV_TEAM_PYTHON!,
      ['-m', 'web.e2e-team.settled_model_fixture', process.env.MV_TEAM_DATA!, id, model],
      { cwd: resolve('..'), env: { ...process.env, CUDA_VISIBLE_DEVICES: '' } },
    );
    const good = [partImage(3100, false), partImage(3200, false)];
    for (const data of good)
      expect(await passCandidate(page, `${project}/models/${model}/predict`, data)).toBe(true);
    writeFileSync(join(input, 'p-3100.png'), good[0]!);
    writeFileSync(join(input, 'p-3200.png'), good[1]!);
    writeFileSync(join(input, 'p-3300.png'), partImage(3300, true));
    for (const [path, method, body] of [
      ['/access/assignment', 'PUT', { userId: other.userId, role: 'inspector' }],
      ['/review/settings', 'PUT', { secondCheckPercent: 0, secondCheckBlind: false }],
      [`/models/${model}/active`, 'PUT', { reason: '합격 확정 시험' }],
      [
        '/decision-webhook',
        'PUT',
        { url: readFileSync(join(process.env.MV_TEAM_NOTICES!, 'url'), 'utf8') },
      ],
    ] as const) {
      const answer = await send(page, project + path, method, body);
      expect(answer.status, `${path} ${JSON.stringify(answer.value?.message)}`).toBe(200);
    }
    const registry = '/server/inspection-folders';
    const allowed = await send(page, `${registry}/roots`, 'POST', {
      path: work,
      password: process.env.MV_TEAM_TEST_PASSWORD!,
      orderRevision: (await send(page, registry)).value.orderRevision,
    });
    expect(allowed.status, JSON.stringify(allowed.value)).toBe(201);
    root = allowed.value.id;
    const registered = await send(page, registry, 'POST', {
      name: inputName,
      input,
      output,
      outputName,
    });
    expect(registered.status, JSON.stringify(registered.value)).toBe(201);
    folder = registered.value.id;

    /** 폴더 검사를 화면에서 시작하고 끝까지 기다린다. 사진 이름마다 번호를 돌려준다. */
    const inspect = async () => {
      await page.goto(`/p/${id}/operate/inspect`);
      await page.getByRole('radio', { name: '서버 폴더' }).check();
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption(inputName);
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
      const run = new URL(page.url()).pathname.split('/').at(-1)!;
      const path = `${project}/inspections/${run}`;
      await expect
        .poll(async () => (await send(page, path)).value?.state, { timeout: 180_000 })
        .toMatch(/^(completed|needs_review)$/);
      const rows = await photos(path);
      expect(rows).toHaveLength(3);
      return { run, path, no: (name: string) => rows.find((row) => row.name === name)!.id };
    };
    const photos = async (path: string) =>
      (await send(page, path + '/photos')).value.items as {
        id: number;
        name: string;
        verdict: string;
        decision: string | null;
        secondCheck: string | null;
      }[];
    const one = async (path: string, no: number) =>
      (await photos(path)).find((row) => row.id === no)!;
    const badge = (no: number) => page.locator(`[data-inspection-row="${no}"] .vbadge`);
    /** 검사 표에서 사진을 열어 키로 확정한다. 다시 묻는 사진이면 한 번 더 누른다. */
    const decide = async (run: string, no: number, key: 'p' | 'f') => {
      await page.goto('/');
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await page.locator(`[data-inspection-row="${no}"]`).getByRole('button').first().click();
      await answer(page, key, (request) => request.url().endsWith(`/photos/${no}/decision`));
    };
    const answer = async (as: Page, key: string, mine: (request: Request) => boolean) => {
      let done = false;
      const recorded = as
        .waitForResponse((r) => r.request().method() === 'POST' && mine(r.request()), {
          timeout: 40_000,
        })
        .then((response) => {
          done = true;
          return response;
        });
      const armed = as.locator('.decide-armed');
      await confirmKey(as, key);
      await expect.poll(async () => done || (await armed.isVisible())).toBe(true);
      if (!done) {
        // 한 번 더 묻는 안내가 0.4초 보인 뒤에 단추가 켜지고, Enter도 그때부터 받는다.
        await expect(
          as.getByRole('button', { name: /^(합격으로 확정|판정에 동의)/ }),
        ).toBeEnabled();
        await confirmKey(as, 'Enter');
      }
      expect((await recorded).status()).toBe(200);
    };
    /** 확정한 합격이 없는 동안의 사본: 이 사진들은 재검 폴더에 있고 합격 폴더는 생기지 않는다. */
    const copiedForReview = async (path: string, names: string[]) => {
      const before = readdirSync(output);
      const copy = await send(page, path + '/copy', 'POST', { folder: inputName });
      expect(copy.status, JSON.stringify(copy.value)).toBe(200);
      const [made, ...more] = readdirSync(output).filter((name) => !before.includes(name));
      expect(more).toEqual([]);
      expect(readdirSync(join(output, made!))).not.toContain('합격');
      const waiting = readdirSync(join(output, made!, '재검'));
      for (const name of names)
        expect(waiting.some((file) => file.includes(name.replace('.png', '')))).toBe(true);
    };
    /** 결과를 내보낸다: 판정별 복사, CSV, 새 보고서. 합격은 사람이 확정한 두 장뿐이다. */
    const handOut = async (run: string) => {
      const before = readdirSync(output);
      await page.goto('/');
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await page.locator('details.run-fold').first().waitFor({ state: 'attached' });
      await page.evaluate(() =>
        document
          .querySelectorAll('details.run-fold')
          .forEach((fold) => ((fold as HTMLDetailsElement).open = true)),
      );
      await page.getByLabel('판정별 복사 폴더').selectOption(outputName);
      await page.getByRole('button', { name: '복사', exact: true }).click();
      const copied = page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' });
      await expect(copied).toContainText('모두 3장');
      const [made, ...more] = readdirSync(output).filter((name) => !before.includes(name));
      expect(more).toEqual([]);
      const inside = (verdict: string) => readdirSync(join(output, made!, verdict)).length;
      expect([inside('합격'), inside('불합격')]).toEqual([2, 1]);
      expect(readdirSync(join(output, made!))).not.toContain('재검');

      const [file] = await Promise.all([
        page.waitForEvent('download'),
        page.getByRole('link', { name: '결과 파일(CSV) 내려받기' }).click(),
      ]);
      const lines = readFileSync((await file.path())!, 'utf8')
        .replace(/^\uFEFF/, '')
        .trim()
        .split(/\r?\n/)
        .map(cells);
      const column = (name: string) => lines[0]!.indexOf(name);
      const listed = lines
        .slice(1)
        .map((line) => [line[column('사진')], line[column('현재 판정')]])
        .sort();
      expect(listed).toEqual([
        ['p-3100.png', '합격'],
        ['p-3200.png', '합격'],
        ['p-3300.png', '불합격'],
      ]);
      expect(lines.slice(1).map((line) => line[column('자동 판정')])).not.toContain('합격');

      const card = page.getByRole('group', { name: '보고서와 CSV' });
      const report = await downloadInspectionReport(card, false);
      for (const promise of ['더 확인하고', '남은 조건', '예상 시점', '허용 후', '이후 버전'])
        expect(report).not.toContain(promise);
    };

    const first = await inspect();
    const [a, b, bad] = ['p-3100.png', 'p-3200.png', 'p-3300.png'].map(first.no) as [
      number,
      number,
      number,
    ];
    await test.step('모델의 판정만으로는 합격이 없고, 화면이 그 까닭을 말한다', async () => {
      for (const row of await photos(first.path)) expect(row.verdict).not.toBe('OK');
      await page.goto('/');
      await page.goto(`/p/${id}/operate/inspect/${first.run}`);
      await expect(badge(a)).toBeVisible();
      await expect(page.locator('[data-inspection-row] .vbadge.ok')).toHaveCount(0);
      // 문장은 화면마다 한 번이고, 표의 행에는 짧은 표시만 있다
      await expect(page.getByText(LOCKED)).toHaveCount(1);
      await expect(page.getByText(LOCKED)).toBeVisible();
      await page.goto(`/p/${id}/operate/records`);
      const held = page.locator('table.decision-table tbody tr', {
        hasText: /자동 합격(을)? 보류/,
      });
      await expect(held.first()).toBeVisible();
      await expect(page.getByText(LOCKED)).toHaveCount(1);
      await page.goto(`/p/${id}/operate/inspect/${first.run}`);
      await expect(badge(a)).toBeVisible();
      await told(`${first.run}-${a}`).toBe('재검');
    });

    await test.step('확정한 합격을 되돌리면 재검이고, 합격은 돌아오지 않는다', async () => {
      await decide(first.run, a, 'p');
      await told(`${first.run}-${a}`).toBe('합격');
      const undone = page.waitForResponse((r) => r.request().method() === 'DELETE');
      await page.keyboard.press('z');
      expect((await undone).status()).toBe(200);
      const row = await one(first.path, a);
      expect([row.verdict, row.decision]).toEqual(['REVIEW', null]);
      await told(`${first.run}-${a}`).toBe('재검');
      await copiedForReview(first.path, ['p-3100.png']);
    });

    await test.step('두 번째 확인을 끈 설정: 한 사람이 확정한 합격이 모든 곳으로 나간다', async () => {
      await decide(first.run, a, 'p');
      await decide(first.run, b, 'p');
      await decide(first.run, bad, 'f');
      await told(`${first.run}-${a}`).toBe('합격');
      await told(`${first.run}-${b}`).toBe('합격');
      await told(`${first.run}-${bad}`).toBe('불합격');
      await handOut(first.run);
    });

    const next = await inspect();
    await test.step('같은 사진의 다음 검사: 이전 합격은 재검이고 사람의 불합격만 이어받는다', async () => {
      for (const name of ['p-3100.png', 'p-3200.png']) {
        const row = await one(next.path, next.no(name));
        expect([row.verdict === 'OK', row.decision]).toEqual([false, null]);
        expect(notices(`${next.run}-${row.id}`)).not.toContain('합격');
      }
      await page.goto('/');
      await page.goto(`/p/${id}/operate/inspect/${next.run}`);
      await expect(badge(next.no('p-3300.png'))).toHaveText('불합격');
      await expect(page.locator('[data-inspection-row] .vbadge.ok')).toHaveCount(0);
      await told(`${next.run}-${next.no('p-3300.png')}`).toBe('불합격');
    });

    // 두 사람 확인을 켜면 한 사람의 불합격도 두 번째 확인 전에는 이어받지 않으므로, 다음 검사를 마친 뒤에 켠다.
    const settings = { secondCheckPercent: 100, secondCheckBlind: false };
    expect((await send(page, project + '/review/settings', 'PUT', settings)).status).toBe(200);
    await test.step('모든 합격을 확인하는 설정: 한 사람의 합격은 아직 재검이다', async () => {
      for (const name of ['p-3100.png', 'p-3200.png']) {
        await decide(next.run, next.no(name), 'p');
        const row = await one(next.path, next.no(name));
        expect([row.decision, row.secondCheck]).toEqual(['REVIEW', 'pending']);
      }
      await page.goto('/');
      await page.goto(`/p/${id}/operate/inspect/${next.run}`);
      await expect(badge(next.no('p-3100.png'))).toHaveText('재검');
      await copiedForReview(next.path, ['p-3100.png', 'p-3200.png']);
    });

    await test.step('다른 사람이 동의하면 합격이 모든 곳으로 나간다', async () => {
      const two = other.second;
      for (const name of ['p-3100.png', 'p-3200.png'])
        expect(notices(`${next.run}-${next.no(name)}`)).not.toContain('합격');
      await two.goto('/');
      // 불합격의 두 번째 확인은 제목이 다른 묶음에 따로 있다. 여기서는 합격이 기다리는 재검 묶음을 연다.
      await two
        .getByRole('region', { name: '재검 확인' })
        .locator('.queue-row', { hasText: `합격 확정 ${tag}` })
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      // 두 사람 확인을 켜면 앞선 검사의 합격 두 장도 두 번째 확인을 기다린다. 그 검사부터 열리므로 네 장을 차례로 확인한다.
      const waiting = async () =>
        [...(await photos(first.path)), ...(await photos(next.path))].filter(
          (row) => row.secondCheck === 'pending' && row.decision === 'REVIEW',
        ).length;
      expect(await waiting()).toBe(4);
      for (const left of [3, 2, 1, 0]) {
        // 다음 사진을 여는 동안에는 앞 사진의 단추를 누르지 않는다.
        await expect(two.locator('.review-decide')).toContainText(
          `${4 - left}번째 · 남은 ${left + 1}장`,
        );
        const agree = two.getByRole('button', { name: /판정에 동의/ });
        await expect(agree).toBeEnabled();
        await answer(
          two,
          'a',
          (request) =>
            request.url().endsWith('/review/actions') &&
            (request.postDataJSON() as { action: string }).action === 'agree',
        );
        await expect.poll(waiting).toBe(left);
      }
      for (const name of ['p-3100.png', 'p-3200.png']) {
        const row = await one(next.path, next.no(name));
        expect([row.decision, row.secondCheck]).toEqual(['OK', 'agreed']);
        await told(`${next.run}-${row.id}`).toBe('합격');
      }
      await handOut(next.run);
    });
  } finally {
    await other.context.close();
    if (folder) await send(page, `/server/inspection-folders/${folder}`, 'DELETE');
    if (root) await send(page, `/server/inspection-folders/roots/${root}`, 'DELETE');
    rmSync(work, { recursive: true, force: true });
  }
});
