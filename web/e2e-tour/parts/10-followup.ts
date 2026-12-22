import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, type Page } from '@playwright/test';
import { partImage } from '../../e2e-http/images';
import { settled, trained } from '../wait';
import { DATA, button, main, must, send, upload, type Tour } from '../tour';

/**
 * 앞 부분의 자료로 이어서 보는 것: 놓친 불량의 확인 요청과 확정, 검출 결과와 사전 박스, 모델이 본 곳,
 * 실패하고 멈춘 학습, 알림 설정의 거절, 백업과 복원 점검.
 */
export default async function followup(t: Tour) {
  const p = await t.as('manager');
  await t.step('label requests', () => labelRequests(t, p));
  await t.step('detection result', () => detection(t, p));
  await t.step('explanation', () => explanation(t));
  await t.step('failed training', () => failedTraining(t, p));
  await t.step('alerts', () => alerts(t));
  await t.step('backup', () => backup(t));
}

/** 양품 이름표는 방금 읽은 설정의 번호와 함께 보내야 저장된다 */
async function goodLabel(p: Page, id: string) {
  const { etag } = await send(p, `/projects/${id}`);
  await must(p, `/projects/${id}`, 'PATCH', { normalLabel: '양품' }, { 'If-Match': etag ?? '' });
}

async function labelRequests(t: Tour, p: Page) {
  // 불량 폴더에 양품과 같은 모양을 섞어, 모델이 놓친 불량으로 나오게 한다.
  if (!t.state.ids.asked) {
    const { id } = await must(p, '/projects', 'POST', {
      name: '표면 재확인',
      task: 'classification',
    });
    const images = (folder: string, prefix: string, n: number, seed: number, defect: boolean) =>
      Array.from({ length: n }, (_, i) => ({
        name: `${prefix}-${i}.png`,
        path: `${folder}/${prefix}-${i}.png`,
        data: partImage(seed + i, defect),
      }));
    await upload(p, id, [
      ...images('양품', 'good', 60, 5000, false),
      ...images('불량', 'bad', 30, 6000, true),
      ...images('불량', 'doubt', 24, 7000, false),
    ]);
    await goodLabel(p, id);
    await must(p, `/projects/${id}/access/assignment`, 'PUT', {
      userId: t.state.people.labeller!.id,
      role: 'labeller',
    });
    await must(p, `/projects/${id}/training`, 'POST', {
      speed: 'fast',
      confirmations: ['pretrained_required'],
    });
    if (!(await trained(p, id))) throw new Error('확인 요청용 모델을 만들지 못했습니다');
    t.remember('asked', id);
  }
  const id = t.id('asked');
  await t.stop('manager', 'result-missed', async (q) => {
    await q.goto(`/p/${id}/result`);
    await q.locator('.wrong-group.missed article.wrong').first().scrollIntoViewIfNeeded();
  });
  await t.stop('manager', 'label-request-dialog', async (q) => {
    await q
      .locator('.wrong-group.missed article.wrong')
      .first()
      .getByRole('button', { name: '확인 요청', exact: true })
      .click();
    await q.getByRole('alertdialog').getByLabel('요청 사유').fill('긁힘이 보이지 않음');
  });
  await p.getByRole('alertdialog').getByRole('button', { name: '확인 요청', exact: true }).click();
  await t.stop('manager', 'label-request-sent', () => p.waitForTimeout(1500), { brief: true });
  await t.stop('labeller', 'home-label-request', async (q) => {
    await q.goto('/');
    await expect(q.locator('.queue-row', { hasText: '이름표 변경 확인' }).first()).toBeVisible();
  });
  await t.stop('labeller', 'label-request-decide', async (q) => {
    await q
      .locator('.queue-row', { hasText: '이름표 변경 확인' })
      .first()
      .getByRole('button', { name: /맡고 확인 시작/ })
      .click();
    await expect(q.locator('.lightbox')).toBeVisible();
  });
  const l = await t.as('labeller');
  await l.locator('.claim-bar').getByRole('button', { name: '변경 확정', exact: true }).click();
  await t.stop('manager', 'label-request-done', (q) => q.goto(`/p/${id}/result`), { brief: true });
}

async function detection(t: Tour, p: Page) {
  const id = t.id('detection');
  // 부분을 나누어 돌리면 앞 부분의 서버가 멈출 때 이 학습도 중지된다
  if ((await send(p, `/projects/${id}`)).value.lastTraining?.state === 'stopped')
    await must(p, `/projects/${id}/training`, 'POST', {
      speed: 'fast',
      confirmations: ['pretrained_required'],
    });
  if (!(await trained(p, id))) throw new Error('검출 모델이 없습니다');
  await t.stop('manager', 'detection-result', (q) => q.goto(`/p/${id}/result`));
  const make = (q: Page) => q.getByRole('button', { name: /^사전 박스 만들기/ }).first();
  await t.stop('manager', 'prelabel-ready', async (q) => {
    await q.goto(`/p/${id}/data`);
    const measure = button(q, '검증 사진으로 사전 박스 기준 계산');
    await measure.waitFor({ timeout: 10_000 }).catch(() => {});
    if (await measure.isVisible()) {
      await measure.click();
      await expect(measure).toBeHidden({ timeout: 10_000 });
      await expect(main(q).getByRole('progressbar', { name: /사전 박스|검증/ })).toHaveCount(0, {
        timeout: 180_000,
      });
    }
    await q.waitForTimeout(1500);
  });
  // 불량을 하나도 찾지 못한 모델에는 이 단추가 없다
  if (
    await make(p)
      .isVisible()
      .catch(() => false)
  )
    await t.stop('manager', 'prelabel-made', async (q) => {
      await make(q).click();
      await q.waitForTimeout(20_000);
    });
}

async function explanation(t: Tour) {
  const id = t.id('main');
  await t.stop('manager', 'explain-result', async (q) => {
    await q.goto(`/p/${id}/result`);
    const box = q.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' });
    await box.check();
    await box.scrollIntoViewIfNeeded();
    await q.waitForTimeout(12_000);
  });
  await t.stop('inspector', 'explain-review', async (q) => {
    await q.goto(`/p/${id}/operate/inspect/${t.id('run')}`);
    await button(q, '확인 시작').click();
    const box = q.locator('.review').getByRole('checkbox', { name: '모델이 본 곳 표시' });
    // 판정하지 못한 사진에는 이 표시가 없다. 있는 사진까지 넘긴다
    for (let i = 0; i < 8 && !(await box.isVisible()); i += 1) {
      await q.keyboard.press(']');
      await q.waitForTimeout(900);
    }
    await box.check();
    await q.waitForTimeout(8_000);
  });
}

/** 순회가 띄운 서버가 시작한 학습의 프로세스 묶음만 끝낸다 (작업 기록에 적힌 번호, 학습 일꾼인지 확인한 뒤) */
function endOwnWorkers(ended: Set<string>) {
  const folder = join(DATA, 'team', 'state', 'local_jobs');
  if (!existsSync(folder)) return;
  for (const name of readdirSync(folder).filter((n) => n.endsWith('.json'))) {
    try {
      const job = JSON.parse(readFileSync(join(folder, name), 'utf8'));
      if (ended.has(job.job_id) || !job.owner_session) continue;
      const line = readFileSync(`/proc/${job.owner_pid}/cmdline`, 'utf8');
      if (!line.includes('basic-execute')) continue;
      process.kill(-job.owner_session, 'SIGKILL');
      ended.add(job.job_id);
    } catch {
      // 쓰는 중이거나 이미 끝난 작업
    }
  }
}

async function failedTraining(t: Tour, p: Page) {
  const { id } = await must(p, '/projects', 'POST', {
    name: '커넥터 핀 외관',
    task: 'classification',
  });
  t.remember('failing', id);
  await upload(
    p,
    id,
    (['양품', '불량'] as const).flatMap((folder, k) =>
      Array.from({ length: 16 }, (_, i) => ({
        name: `${folder}-${i}.png`,
        path: `${folder}/${folder}-${i}.png`,
        data: partImage(8000 + k * 100 + i, k === 1),
      })),
    ),
  );
  await goodLabel(p, id);
  const body = { speed: 'precise', confirmations: ['pretrained_required'] };
  await must(p, `/projects/${id}/training`, 'POST', body);
  await t.stop('manager', 'train-stop-dialog', async (q) => {
    await q.goto(`/p/${id}/train`);
    await button(q, /학습 (중지|멈추기|취소)/)
      .first()
      .click();
    await q.waitForTimeout(800);
  });
  const confirm = p.getByRole('alertdialog').getByRole('button').last();
  if (await confirm.isVisible().catch(() => false)) await confirm.click();
  await settled(p, id);
  await t.stop('manager', 'train-stopped', (q) => q.goto(`/p/${id}/train`));
  await must(p, `/projects/${id}/training`, 'POST', body);
  const ended = new Set<string>();
  await expect(async () => {
    endOwnWorkers(ended);
    expect((await send(p, `/projects/${id}`)).value.lastTraining.state).toBe('failed');
  }).toPass({ timeout: 900_000, intervals: [700] });
  await t.stop('manager', 'train-failed', (q) => q.goto(`/p/${id}/train`));
  await t.stop('manager', 'home-train-failed', (q) => q.goto('/'));
}

async function alerts(t: Tour) {
  const id = t.id('main');
  await t.stop('admin', 'alerts-refused', async (q) => {
    await q.goto('/admin/line-keys?project=' + id);
    const hook = q.locator('[aria-labelledby="webhook-title"]');
    await hook.scrollIntoViewIfNeeded();
    const address = hook.getByRole('textbox').first();
    await address.fill('http://localhost/quality');
    await hook.getByRole('button', { name: '저장', exact: true }).click();
    await q.waitForTimeout(1500);
  });
  await t.stop(
    'admin',
    'alert-mail',
    async (q) => {
      await q
        .locator('[aria-labelledby="mail-title"], section:has(h2:text("메일 알림"))')
        .first()
        .scrollIntoViewIfNeeded();
    },
    { brief: true, full: false },
  );
}

/** 복원 점검은 MV_TOUR_BACKUP=1로 만든 백업 파일이 있을 때 실제로 돈다 */
async function backup(t: Tour) {
  await t.stop('admin', 'admin-backup', async (q) => {
    await q.goto('/admin/storage');
    await q.getByRole('region', { name: '백업', exact: true }).scrollIntoViewIfNeeded();
  });
  await t.stop('admin', 'admin-drill-running', async (q) => {
    const drill = main(q).getByRole('button', { name: '복원 점검 시작' });
    await drill.scrollIntoViewIfNeeded();
    await main(q)
      .locator('form', { has: q.getByRole('button', { name: '복원 점검 시작' }) })
      .getByLabel('본인 비밀번호')
      .fill(t.state.people.admin!.password);
    await drill.click();
    await q.waitForTimeout(1500);
  });
  await t.stop('admin', 'admin-drill-done', async (q) => {
    await q.waitForTimeout(45_000);
    await q.reload();
    await main(q).getByRole('button', { name: '복원 점검 시작' }).scrollIntoViewIfNeeded();
  });
}
