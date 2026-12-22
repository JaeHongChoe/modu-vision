import { type Page } from '@playwright/test';
import { partImage } from '../../e2e-http/images';
import { trained } from '../wait';
import { main, must, runDone, send, sendPhotos, unfold, upload, type Tour } from '../tour';

/**
 * 자동 합격이 켜진 운영과 그것이 멈추는 순간. 두 종류를 진짜로 학습한 뒤 저장 평가와 현장 근거는
 * 시험 자료(open_gate.py)로 채우고, 사진 40장(양품 32, 불량 8)을 검사한다. 정답을 알므로 장수를 견줄 수 있다.
 * 마지막에 자동 합격한 사진 하나를 검사자가 불합격으로 고쳐, 놓친 불량이 자동 합격을 멈추는 것을 본다.
 */
const COUNT = 40;
const good = (i: number) => i % 5 !== 2;

export default async function autopass(t: Tour) {
  const p = await t.as('manager');
  if (!t.state.ids.auto) {
    const { id } = await must(p, '/projects', 'POST', {
      name: '클립 자동 판정',
      task: 'classification',
      normalLabel: '양품',
    });
    await upload(
      p,
      id,
      Array.from({ length: 80 }, (_, i) => ({
        name: `clip-${i}.png`,
        path: `${i % 2 ? '불량' : '양품'}/clip-${i}.png`,
        data: partImage(40_000 + i, i % 2 === 1),
      })),
    );
    for (const role of ['inspector', 'viewer'] as const)
      await must(await t.as('admin'), `/projects/${id}/access/assignment`, 'PUT', {
        userId: t.state.people[role]!.id,
        role,
      });
    await must(p, `/projects/${id}/training`, 'POST', {
      speed: 'fast',
      confirmations: ['pretrained_required'],
    });
    const model = await trained(p, id);
    // 지정한 뒤에 모델 파일이 바뀌면 운영이 멈추므로 파일을 먼저 적고 지정한다
    await t.fixture('web.e2e-tour.open_gate', id, model, '--files');
    await must(p, `/projects/${id}/models/${model}/active`, 'PUT', { reason: '자동 판정 시작' });
    t.remember('autoModel', model);
    t.remember('auto', id);
  }
  const id = t.id('auto');
  const base = `/projects/${id}`;
  await t.step('open gate', async () => {
    if (t.state.ids.autoGate) return;
    // 변화 감지는 같은 입력의 사진 200장을 본 뒤에야 연다. 여기서는 담당자가 그 보류를 끈 상태를 본다
    const { settings } = await must(p, `${base}/drift/watch`);
    if (settings.holdAt !== 'off')
      await must(p, `${base}/drift/watch/settings`, 'PUT', {
        holdAt: 'off',
        revision: settings.revision,
      });
    t.log(
      'gate',
      'output',
      await t.fixture('web.e2e-tour.open_gate', id, t.id('autoModel'), '--passing'),
    );
    t.remember('autoGate', 'open');
  });
  await t.stop('manager', 'auto-operate-open', (q) => q.goto(`/p/${id}/operate`));
  if (!t.state.ids.autoRun) {
    const { value } = await sendPhotos(
      p,
      `${base}/models/${t.id('autoModel')}/inspections/upload`,
      Array.from({ length: COUNT }, (_, i) => ({
        name: `clip-lot-${String(i + 1).padStart(2, '0')}.png`,
        data: partImage(50_000 + i, !good(i)),
      })),
    );
    if (!value?.id) throw new Error('검사를 시작하지 못했습니다: ' + JSON.stringify(value));
    await runDone(p, id, value.id, 20);
    t.remember('autoRun', value.id);
  }
  const run = t.id('autoRun');
  const rows = async (q: Page) =>
    (await must(q, `${base}/inspections/${run}/photos?limit=100`)).items as {
      id: string;
      name: string;
      verdict: string;
      decisionRevision: number;
    }[];
  await t.step('count', async () => {
    const counts: Record<string, number> = {};
    for (const row of await rows(p)) {
      const i = Number(/(\d+)\.png/.exec(row.name)![1]) - 1;
      const key = `${good(i) ? '양품' : '불량'} → ${row.verdict}`;
      counts[key] = (counts[key] ?? 0) + 1;
    }
    t.log('auto', 'counts', JSON.stringify(counts));
  });
  await t.stop('manager', 'auto-run', (q) => q.goto(`/p/${id}/operate/inspect/${run}`));
  await t.stop('manager', 'auto-operate', (q) => q.goto(`/p/${id}/operate`));
  await t.stop('manager', 'auto-trends', (q) => q.goto(`/p/${id}/operate/trends?days=30`));
  await t.stop('manager', 'auto-records', (q) => q.goto(`/p/${id}/operate/records`), {
    brief: true,
  });
  await t.stop('inspector', 'auto-home', (q) => q.goto('/'), { brief: true });
  await t.stop('inspector', 'auto-operate', (q) => q.goto(`/p/${id}/operate`), { brief: true });
  await t.stop('viewer', 'auto-run', (q) => q.goto(`/p/${id}/operate/inspect/${run}`), {
    brief: true,
  });
  await t.stop('inspector', 'auto-passed-photo', async (q) => {
    await q.goto(`/p/${id}/operate/inspect/${run}`);
    const row = main(q)
      .getByRole('row')
      .filter({ hasText: (await rows(q)).find((r) => r.verdict === 'OK')!.name })
      .first();
    await row.getByRole('button').first().click();
    await q.waitForTimeout(2500);
  });
  await t.step('missed defect', async () => {
    if (t.state.ids.autoMissed) return;
    const q = await t.as('inspector');
    const passed = (await rows(q)).find((row) => row.verdict === 'OK');
    if (!passed) throw new Error('자동 합격한 사진이 없습니다');
    const { policyRevision } = await must(q, `${base}/inspections/${run}`);
    await q.evaluate(
      (url) => fetch(url).then((r) => r.arrayBuffer()),
      `/api/v2${base}/inspections/${run}/photos/${passed.id}/image`,
    );
    const r = await send(q, `${base}/inspections/${run}/photos/${passed.id}/decision`, 'POST', {
      decision: 'NG',
      override: true,
      revision: passed.decisionRevision,
      policyRevision,
    });
    t.log('auto', 'override', JSON.stringify([passed.name, r.status]));
    if (r.status < 400) t.remember('autoMissed', passed.id);
  });
  await t.stop('manager', 'auto-operate-stopped', (q) => q.goto(`/p/${id}/operate`));
  await t.stop('manager', 'auto-stopped-unfolded', async (q) => {
    await q.goto(`/p/${id}/operate`);
    await q.waitForTimeout(1500);
    await unfold(q);
  });
  await t.stop('manager', 'auto-home-stopped', (q) => q.goto('/'), { brief: true });
}
