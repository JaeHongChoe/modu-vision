import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { DATA, button, must, runDone, send, unfold, type Tour } from '../tour';
import { part, unlabelled, type Kind } from '../photos';

/** 폴더 검사, 실시간 검사, 한 장씩 확인, 두 사람 확인, 재검 목록, 라인 키와 라인 사진 */
export const LOT: Kind[] = Array.from({ length: 24 }, (_, i) =>
  i % 4 === 1 ? '긁힘' : i % 6 === 5 ? '찍힘' : '양품',
);

export default async function inspection(t: Tour) {
  const id = t.id('main');
  const admin = await t.as('admin');
  const p = await t.as('manager');
  const base = `/projects/${id}`;
  const input = join(DATA, 'share/in/라인 1');
  const output = join(DATA, 'share/out/검사 보관');
  mkdirSync(input, { recursive: true });
  mkdirSync(output, { recursive: true });
  await t.stop('manager', 'inspect-start-no-folder', (q) => q.goto(`/p/${id}/operate/inspect`));
  await t.stop('admin', 'admin-folders-empty', (q) => q.goto('/admin/folders'));
  await t.step('register folders', async () => {
    const { items } = await must(admin, '/server/inspection-folders');
    if (items.length) return;
    await admin.goto('/admin/folders');
    await admin.getByLabel('이름', { exact: true }).fill('라인 1 입고');
    await admin.getByLabel('입력 폴더 경로').fill(input);
    await admin.getByRole('button', { name: '등록', exact: true }).click();
    await expect(admin.getByText(/등록했습니다/).first()).toBeVisible();
    await must(admin, '/server/inspection-folders', 'POST', { name: '검사 보관', input, output });
  });
  await t.stop('admin', 'admin-folders', (q) => q.goto('/admin/folders'));

  if (!t.state.ids.run) {
    rmSync(input, { recursive: true, force: true });
    unlabelled(input, LOT, 9000);
    writeFileSync(join(input, 'lot-broken.png'), 'not an image');
    await t.stop('manager', 'inspect-start', async (q) => {
      await q.goto(`/p/${id}/operate/inspect`);
      await q.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    });
    await button(p, '검사 시작').click();
    await expect(p).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    t.remember('run', new URL(p.url()).pathname.split('/').pop()!);
    await t.stop('manager', 'inspect-running', () => p.waitForTimeout(300), { brief: true });
    await runDone(p, id, t.id('run'));
  }
  const run = t.id('run');
  const runPath = `/p/${id}/operate/inspect/${run}`;
  await t.stop('manager', 'inspect-done', (q) => q.goto(runPath));
  await t.stop(
    'manager',
    'inspect-done-open',
    async (q) => {
      await q.goto(runPath);
      await q.waitForTimeout(800);
      await unfold(q);
      await q.getByRole('radio', { name: /^전체/ }).check({ force: true });
    },
    { brief: true },
  );
  await t.stop('manager', 'review', async (q) => {
    await q.goto(runPath);
    await button(q, '확인 시작').click();
    await expect(q.locator('.review h2').first()).toBeVisible();
    await q.waitForTimeout(1500);
  });
  await t.stop('inspector', 'inspect-list', (q) => q.goto(`/p/${id}/operate/inspect`));
  await t.stop('inspector', 'inspect-run', (q) => q.goto(runPath));
  await t.stop('inspector', 'review', async (q) => {
    await q.goto(runPath);
    await button(q, '확인 시작').click();
    await expect(q.locator('.review h2').first()).toBeVisible();
    await q.waitForTimeout(1500);
  });
  // 목록의 처음은 열 수 없는 파일이다. 다음 사진부터 보통의 확인이다.
  await t.stop('inspector', 'review-photo', async (q) => {
    await q.keyboard.press(']');
    await expect(q.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled({
      timeout: 30_000,
    });
    await q.waitForTimeout(700);
  });
  await t.stop('inspector', 'review-decided', async (q) => {
    const fail = q.getByRole('button', { name: '불합격으로 확정', exact: true });
    await expect(fail).toBeEnabled({ timeout: 30_000 });
    await q.waitForTimeout(700);
    await q.keyboard.press('f');
    await q.waitForTimeout(900);
  });
  for (const role of ['labeller', 'viewer'] as const) {
    await t.stop(role, 'inspect-list', (q) => q.goto(`/p/${id}/operate/inspect`), { brief: true });
    await t.stop(role, 'inspect-run', (q) => q.goto(runPath), { brief: true });
  }

  // 두 사람 확인: 박검사가 먼저 판정하고 김담당이 앞 판정을 보지 않고 확인한다
  await t.step('second check on', () =>
    must(p, `${base}/review/settings`, 'PUT', { secondCheckPercent: 100, secondCheckBlind: true }),
  );
  await t.step('first opinions', async () => {
    const q = await t.as('inspector');
    const summary = await must(q, `${base}/inspections/${run}`);
    const { items } = await must(q, `${base}/inspections/${run}/photos?verdict=REVIEW&limit=100`);
    let decided = 0;
    for (const row of items) {
      if (row.decision || row.name === 'lot-broken.png' || decided >= 6) continue;
      const good = /good/.test(row.name);
      await q.evaluate(
        (url) => fetch(url).then((r) => r.arrayBuffer()),
        `/api/v2${base}/inspections/${run}/photos/${row.id}/image`,
      );
      await q.waitForTimeout(600);
      await must(q, `${base}/inspections/${run}/photos/${row.id}/decision`, 'POST', {
        decision: good ? 'OK' : 'NG',
        revision: row.decisionRevision,
        policyRevision: summary.policyRevision,
      });
      decided += 1;
    }
    return decided;
  });
  await t.stop('manager', 'home-second-check', (q) => q.goto('/'));
  await t.stop('manager', 'second-check', async (q) => {
    await q.goto('/');
    await q
      .getByRole('radio', { name: /^두 사람 확인/ })
      .first()
      .check({ force: true });
    await q
      .locator('.queue-row', { hasText: '하우징' })
      .first()
      .getByRole('button', { name: /맡고 확인 시작/ })
      .click();
    await q.waitForTimeout(2500);
  });
  await t.stop('inspector', 'home-review', (q) => q.goto('/'));
  await t.stop('manager', 'inspect-waiting', (q) => q.goto(runPath));

  // 실시간 검사
  const live = join(DATA, 'share/in/라인 2');
  mkdirSync(live, { recursive: true });
  await t.step('live folder', async () => {
    const { items } = await must(admin, '/server/inspection-folders');
    if (!items.some((f: { name: string }) => f.name === '라인 2 실시간'))
      await must(admin, '/server/inspection-folders', 'POST', {
        name: '라인 2 실시간',
        input: live,
      });
  });
  await t.stop('manager', 'watch-start', async (q) => {
    await q.goto(`/p/${id}/operate/inspect/watch`);
    await q.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 2 실시간');
  });
  await t.step('start watch', async () => {
    if (t.state.ids.watch) return;
    await p.goto(`/p/${id}/operate/inspect/watch`);
    await p.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 2 실시간');
    await button(p, '실시간 검사 시작').click();
    await expect(p.locator('.watch-panel')).toBeVisible({ timeout: 60_000 });
    t.remember('watch', new URL(p.url()).pathname.split('/').pop()!);
  });
  await t.stop('manager', 'watch-waiting', () => p.waitForTimeout(500));
  await t.step('live photos', async () => {
    const kinds: Kind[] = ['양품', '양품', '긁힘', '양품', '찍힘', '양품', '양품', '긁힘'];
    kinds.forEach((kind, i) =>
      writeFileSync(
        join(live, `shot-${String(i + 1).padStart(3, '0')}.png`),
        part(9600 + i, kind).data,
      ),
    );
    await expect
      .poll(async () => (await send(p, `${base}/inspections/${t.id('watch')}`)).value.processed, {
        timeout: 300_000,
        intervals: [2000],
      })
      .toBeGreaterThanOrEqual(8);
  });
  await t.stop('manager', 'watch-running', async (q) => {
    await q.goto(`/p/${id}/operate/inspect/${t.id('watch')}`);
    await expect(q.locator('.watch-panel')).toBeVisible();
  });

  // 라인: 키 발급, 장비의 요청, 라인 재검, 라인 사진 보관, 응답 시간
  await t.stop('admin', 'admin-line-keys-empty', (q) => q.goto('/admin/line-keys?project=' + id));
  if (!t.state.ids.lineKey) {
    await admin.goto('/admin/line-keys?project=' + id);
    await admin.getByLabel('라인 키 이름', { exact: true }).fill('최종 검사 장비');
    await admin.getByRole('button', { name: '키 발급', exact: true }).click();
    const shown = admin.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
    await expect(shown).toBeVisible();
    const key = await shown.locator('input[readonly]').first().inputValue();
    // 한 번만 보이는 키는 그림에 남기지 않는다.
    await admin.evaluate(() =>
      document
        .querySelectorAll<HTMLInputElement>('[role="alert"] input[readonly]')
        .forEach((i) => (i.value = '••••••••••••••••••••••••••••••••')),
    );
    await t.shot(admin, 'admin-line-key-issued', { brief: true });
    await admin.reload();
    t.state.ids.lineSecret = key;
    t.remember('lineKey', (await must(admin, `${base}/inference-keys`)).items[0].id);
  }
  const infer = async (name: string, seed: number, kind: Kind, query: string) => {
    const response = await admin.request.post(
      `/api/v2${base}/models/operating/infer?timeoutSeconds=25&${query}`,
      {
        headers: { Authorization: 'Bearer ' + t.id('lineSecret') },
        multipart: { file: { name, mimeType: 'image/png', buffer: part(seed, kind).data } },
        timeout: 60_000,
      },
    );
    return { status: response.status(), body: await response.json() };
  };
  await t.step('line photos', async () => {
    if (t.state.ids.lineSent) return;
    const kinds: Kind[] = ['양품', '긁힘', '양품', '찍힘', '양품', '긁힘'];
    const answers = [];
    for (const [i, kind] of kinds.entries())
      answers.push(await infer(`cam-${i + 1}.png`, 9800 + i, kind, `partId=P-${1001 + i}`));
    t.log(
      'line',
      'answers',
      JSON.stringify(answers.map((a) => [a.status, a.body.verdict, a.body.reasons])),
    );
    t.remember('lineSent', JSON.stringify(answers.map((a) => a.body.decisionId)));
  });
  await t.stop('admin', 'admin-line-keys', (q) => q.goto('/admin/line-keys?project=' + id));
  await t.stop('inspector', 'home-line', (q) => q.goto('/'));
  await t.stop('inspector', 'line-review', async (q) => {
    await q.goto(`/p/${id}/operate`);
    await q
      .getByRole('button', { name: /라인 재검 .*확인 시작/ })
      .first()
      .click();
    await expect(q.locator('.review')).toBeVisible();
    await q.waitForTimeout(1500);
  });
  await t.stop('inspector', 'line-review-list', async (q) => {
    await q.locator('.review').getByRole('button', { name: '대기 목록 보기' }).click();
    await q.getByRole('dialog').waitFor();
  });
  await t.stop('manager', 'line-response', (q) => q.goto(`/p/${id}/operate/line-response`));
  await t.stop('manager', 'operate', (q) => q.goto(`/p/${id}/operate`));
}
