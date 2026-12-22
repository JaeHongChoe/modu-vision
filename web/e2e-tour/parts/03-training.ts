import { expect, type Page } from '@playwright/test';
import { confirmScratchStart } from '../../e2e-http/site-helpers';
import { button, main, must, send, unfold, upload, type Tour } from '../tour';
import { part } from '../photos';
import { trained } from '../wait';

/** 학습 시작·진행·실패·중지, 결과와 평가, 모델 비교, 운영 모델 지정과 되돌리기 */
export default async function training(t: Tour) {
  const id = t.id('main');
  const p = await t.as('manager');
  const project = `/projects/${id}`;
  if (!t.state.ids.first) {
    const running = (await send(p, project)).value.lastTraining;
    if (!running)
      await t.stop('manager', 'train-start', async (q) => {
        await q.goto(`/p/${id}/train`);
        await expect(q.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
        await q.getByText('학습 방식').click();
        await q.getByRole('radio', { name: '빠르게' }).check({ force: true });
      });
    if (!running) {
      await confirmScratchStart(p, 60_000);
      await button(p, '학습 시작').click();
    } else await p.goto(`/p/${id}/train`);
    await t.stop('manager', 'train-accepted', () =>
      expect(p.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/, {
        timeout: 60_000,
      }),
    );
    await t.stop('labeller', 'home-training', (q) => q.goto('/'), { brief: true });
    await t.stop('manager', 'train-running', async (q) => {
      await expect
        .poll(
          async () => {
            const bar = q.locator('#main [role="progressbar"]').first();
            if (await bar.count()) return Number(await bar.getAttribute('aria-valuenow'));
            const title = await q.getByRole('heading', { level: 1 }).innerText();
            return title === '모델 학습 중' ? 0 : 100;
          },
          { timeout: 600_000, intervals: [1500] },
        )
        .toBeGreaterThan(25);
    });
    t.remember('first', await trained(p, id));
  }
  const first = t.id('first');
  await t.stop('manager', 'result', (q) => q.goto(`/p/${id}/result`));
  await t.stop(
    'manager',
    'result-open',
    async (q) => {
      await q.goto(`/p/${id}/result`);
      await q.waitForTimeout(1500);
      await unfold(q);
    },
    { brief: true },
  );
  await t.stop('manager', 'result-new-photo', async (q) => {
    await q.goto(`/p/${id}/result`);
    const chooser = q.waitForEvent('filechooser');
    await q.locator('#testdrop').getByRole('button').first().click();
    await (
      await chooser
    ).setFiles({
      name: 'plate-new.png',
      mimeType: 'image/png',
      buffer: part(5200, '긁힘').data,
    });
    await expect(q.locator('#testres .vbadge').first()).toBeVisible({ timeout: 120_000 });
    await q.locator('#testres').scrollIntoViewIfNeeded();
  });
  for (const role of ['labeller', 'inspector', 'viewer', 'admin'] as const)
    await t.stop(role, 'result', (q) => q.goto(`/p/${id}/result`), { brief: role !== 'admin' });
  if (!t.state.ids.second) {
    await t.stop('manager', 'operate-no-model', (q) => q.goto(`/p/${id}/operate`));
    await t.stop('manager', 'model-list-one', (q) => q.goto(`/p/${id}/operate/model`));
    await t.stop('manager', 'designate-dialog', async (q) => {
      await q.goto(`/p/${id}/result`);
      await q.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
      await q.getByRole('alertdialog').waitFor();
      await q.waitForTimeout(1500);
    });
  }
  await t.step('designate', async () => {
    if ((await send(p, project)).value.activeModelId) return;
    await must(p, `${project}/models/${first}/active`, 'PUT', { reason: '첫 운영 시험' });
  });

  // 두 번째 모델: 사진을 더 넣고 다시 학습해 비교하고 바꾸고 되돌린다
  if (!t.state.ids.second) {
    // 앞선 실행이 맡긴 학습이 아직 돌고 있거나 끝나 있으면 사진을 또 넣지 않는다
    const now = (await send(p, project)).value;
    const given = now.lastTraining?.id !== first && !/failed|stopped/.test(now.lastTraining?.state);
    const added = now.lastTraining?.id !== first;
    const more = (['양품', '긁힘', '찍힘'] as const).flatMap((kind, k) =>
      Array.from({ length: 6 }, (_, i) => ({
        name: `plate-${2000 + k * 10 + i}.png`,
        path: `${kind}/plate-${2000 + k * 10 + i}.png`,
        data: part(2000 + k * 10 + i, kind).data,
      })),
    );
    if (!added) await upload(p, id, more);
    await t.stop('manager', 'result-after-photos', (q) => q.goto(`/p/${id}/result`), {
      brief: true,
    });
    if (!given)
      await must(p, `${project}/training`, 'POST', {
        speed: 'fast',
        confirmations: ['pretrained_required'],
      });
    t.remember('second', await trained(p, id));
  }
  const second = t.id('second');
  await t.stop('manager', 'model-list', (q) => q.goto(`/p/${id}/operate/model`));
  await t.stop('manager', 'designate-dialog-second', async (q) => {
    await q.goto(`/p/${id}/operate/model`);
    await q.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
    await q.getByRole('alertdialog').waitFor();
    await q.waitForTimeout(1500);
  });
  const choose = async (q: Page, names: string[]) => {
    await q.goto(`/p/${id}/operate/model`);
    for (const name of names)
      await main(q)
        .getByRole('row')
        .filter({ hasText: name.slice(4, 10) })
        .getByRole('checkbox')
        .check();
    await q.waitForTimeout(800);
  };
  // 사진을 더해 학습한 모델은 앞 모델과 비교 묶음이 달라 단추가 눌리지 않는다
  await t.stop('manager', 'model-compare-refused', (q) => choose(q, [first, second]));
  await t.step('second operating model and back', async () => {
    if (first === second) throw new Error('두 번째 모델이 없습니다');
    await must(p, `${project}/models/${second}/active`, 'PUT', {
      reason: '사진 18장 추가 후 재학습',
    });
    await must(p, `${project}/models/${first}/active`, 'PUT', { reason: '재검 증가로 되돌림' });
    await must(p, `${project}/models/${second}/active`, 'PUT', {
      reason: '원인 확인 후 다시 지정',
    });
  });
  await t.stop('manager', 'model-history', (q) => q.goto(`/p/${id}/operate/model`));
  for (const role of ['labeller', 'inspector', 'viewer', 'admin'] as const)
    await t.stop(role, 'model', (q) => q.goto(`/p/${id}/operate/model`), { brief: true });
  await t.stop('manager', 'train-again', (q) => q.goto(`/p/${id}/train`), { brief: true });
  for (const part of ['settings', 'search'])
    await t.stop(
      'manager',
      'train-advanced-' + part,
      (q) => q.goto(`/p/${id}/train/advanced/${part}`),
      {
        brief: part !== 'settings',
      },
    );
  await t.stop('manager', 'package', (q) => q.goto(`/p/${id}/operate/model/package`));
  await t.stop('manager', 'acceleration', (q) => q.goto(`/p/${id}/operate/model/acceleration`));

  // 같은 사진으로 한 번 더 학습해야 비교 화면이 열린다
  await t.step('third model', async () => {
    if (t.state.ids.third) return;
    if ((await send(p, project)).value.lastTraining?.id === second)
      await must(p, `${project}/training`, 'POST', {
        speed: 'fast',
        confirmations: ['pretrained_required'],
      });
    t.remember('third', await trained(p, id));
  });
  const compare = async (q: Page) => {
    await choose(q, [second, t.id('third')]);
    await button(q, '선택한 모델 비교').click();
    await q.waitForTimeout(1500);
  };
  await t.stop('manager', 'model-compare-confirm', compare);
  await t.stop('manager', 'model-compare', async (q) => {
    await compare(q);
    const use = q.getByRole('button', { name: '시험 사진을 사용해 비교' });
    if (await use.isVisible()) await use.click();
    await q.waitForTimeout(8000);
  });
}
