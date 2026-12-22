import { expect } from '@playwright/test';
import { main, must, upload, type Tour } from '../tour';
import { HEIGHT, WIDTH, part, type Kind } from '../photos';

/** 박스 편집기와 마스크 편집기, 사전 박스, 불량 정의서, 두 사람 확인(이름표), 검출 학습의 시작 */
const KINDS: Kind[] = Array.from({ length: 24 }, (_, i) =>
  i % 3 === 0 ? '양품' : i % 3 === 1 ? '긁힘' : '찍힘',
);

export default async function editors(t: Tour) {
  const p = await t.as('manager');
  const parts = KINDS.map((kind, i) => ({
    name: `cover-${String(i + 1).padStart(3, '0')}.png`,
    kind,
    ...part(7000 + i, kind),
  }));
  const seed = async (key: string, name: string, task: string) => {
    if (t.state.ids[key]) return t.id(key);
    const { id } = await must(p, '/projects', 'POST', { name, task });
    t.remember(key, id);
    for (const label of ['긁힘', '찍힘'])
      await must(p, `/projects/${id}/labels`, 'POST', { name: label });
    for (const role of ['labeller', 'inspector', 'viewer'] as const)
      await must(p, `/projects/${id}/access/assignment`, 'PUT', {
        userId: t.state.people[role]!.id,
        role,
      });
    return id;
  };

  const det = await seed('detection', '커버 불량 위치', 'detection');
  await t.stop('manager', 'box-empty', (q) => q.goto(`/p/${det}/data`));
  await t.step('boxes', async () => {
    const list = await must(p, `/projects/${det}/photos?limit=100`);
    if (!list.items.length) await upload(p, det, parts);
    const labeller = await t.as('labeller');
    const { items } = await must(p, `/projects/${det}/photos?limit=100`);
    for (const it of parts.slice(0, 18)) {
      const photo = items.find((x: { name: string }) => x.name === it.name);
      if (photo.reviewed) continue;
      await must(labeller, `/projects/${det}/photos/${photo.id}/annotation`, 'PUT', {
        revision: photo.revision,
        reviewed: true,
        boxes: it.defect ? [{ id: 'b-' + it.name, cls: it.kind, ...it.defect }] : [],
      });
    }
  });
  await t.stop('labeller', 'box-editor', async (q) => {
    await q.goto(`/p/${det}/data`);
    await q
      .getByRole('button', { name: /^cover-002\.png/ })
      .first()
      .click();
    await expect(q.locator('.boxlist')).toContainText('긁힘');
  });
  await t.stop('labeller', 'box-editor-draw', async (q) => {
    await q
      .getByRole('button', { name: /^cover-020\.png/ })
      .first()
      .click();
    await q.waitForTimeout(800);
    await main(q).getByRole('button', { name: '긁힘', exact: true }).first().click();
    const box = (await q.locator('.stage').boundingBox())!;
    const d = parts[19]!.defect ?? { x: 180, y: 120, w: 60, h: 50 };
    const at = (x: number, y: number) =>
      [box.x + (x / WIDTH) * box.width, box.y + (y / HEIGHT) * box.height] as const;
    await q.mouse.move(...at(d.x, d.y));
    await q.mouse.down();
    await q.mouse.move(...at(d.x + d.w, d.y + d.h), { steps: 8 });
    await q.mouse.up();
    await expect(q.locator('.save-line')).toContainText('저장됨', { timeout: 20_000 });
  });
  await t.stop('labeller', 'box-shortcuts', async (q) => {
    await q.keyboard.press('?');
    await q.getByRole('dialog').waitFor();
  });
  await t.step('close shortcuts', async () => (await t.as('labeller')).keyboard.press('Escape'));
  for (const role of ['manager', 'inspector', 'viewer'] as const)
    await t.stop(role, 'box-editor', (q) => q.goto(`/p/${det}/data`), {
      brief: role !== 'manager',
    });
  await t.stop('manager', 'prelabel', async (q) => {
    await q.goto(`/p/${det}/data`);
    await main(q)
      .locator('summary')
      .filter({ hasText: /사전|박스/ })
      .first()
      .click();
    await q.waitForTimeout(1000);
  });

  // 두 사람 확인: 이표시가 확인한 박스를 김담당이 가린 채 다시 그린다
  await t.step('second labels', () =>
    must(p, `/projects/${det}/review/settings`, 'PUT', { secondCheckPercent: 100 }),
  );
  await t.stop('manager', 'home-second-label', (q) => q.goto('/'));
  await t.stop('manager', 'second-label', async (q) => {
    await q.goto('/');
    await q.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
    await q
      .locator('.queue-row')
      .first()
      .getByRole('button', { name: /맡고 확인 시작/ })
      .click();
    await expect(q.locator('.claim-bar')).toBeVisible();
    await expect(q.getByTestId('label-canvas')).toBeVisible();
  });
  await t.stop('manager', 'second-label-result', async (q) => {
    const canvas = q.getByTestId('label-canvas');
    await canvas.scrollIntoViewIfNeeded();
    const box = (await canvas.boundingBox())!;
    await q.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.3);
    await q.mouse.down();
    await q.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.5, { steps: 6 });
    await q.mouse.up();
    await q.getByRole('button', { name: '내 표시 제출' }).click();
    await q.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
    await q.waitForTimeout(2000);
  });
  await t.step('release', async () => {
    await p.locator('.claim-bar').getByRole('button', { name: '맡기 해제' }).click();
  });
  await t.stop('manager', 'defect-book', (q) => q.goto(`/p/${det}/label-quality`));
  await t.stop('manager', 'agreement', (q) => q.goto(`/p/${det}/label-quality?view=agreement`));

  const seg = await seed('segmentation', '커버 불량 영역', 'segmentation');
  await t.step('masks', async () => {
    const list = await must(p, `/projects/${seg}/photos?limit=100`);
    if (!list.items.length) await upload(p, seg, parts);
    const { items } = await must(p, `/projects/${seg}/photos?limit=100`);
    for (const it of parts.slice(0, 18)) {
      const photo = items.find((x: { name: string }) => x.name === it.name);
      if (photo.reviewed) continue;
      const d = it.defect;
      await must(p, `/projects/${seg}/photos/${photo.id}/mask`, 'PUT', {
        revision: photo.revision,
        reviewed: true,
        base: 'current',
        strokes: d
          ? [
              {
                kind: 'rectangle',
                cls: it.kind,
                points: [
                  [d.x, d.y],
                  [d.x + d.w, d.y + d.h],
                ],
              },
            ]
          : [],
      });
    }
  });
  const stage = (q: import('@playwright/test').Page) =>
    q.getByRole('application', { name: /마스크 편집 영역/ });
  await t.stop('labeller', 'mask-editor', async (q) => {
    await q.goto(`/p/${seg}/data`);
    await q
      .getByRole('button', { name: /^cover-002\.png/ })
      .first()
      .click();
    await expect(stage(q)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
  });
  await t.stop('labeller', 'mask-editor-draw', async (q) => {
    await q
      .getByRole('button', { name: /^cover-020\.png/ })
      .first()
      .click();
    await expect(stage(q)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
    await stage(q).focus();
    await q.keyboard.press('1');
    await q.keyboard.press('b');
    const box = (await stage(q).boundingBox())!;
    await q.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.4);
    await q.mouse.down();
    await q.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.52, { steps: 8 });
    await q.mouse.up();
    await q.waitForTimeout(400);
  });
  await t.step('save mask', async () => {
    const q = await t.as('labeller');
    await q.keyboard.press('Control+s');
    await expect(q.getByText('저장했습니다.').first()).toBeVisible();
  });
  await t.stop('viewer', 'mask-editor', (q) => q.goto(`/p/${seg}/data`), { brief: true });
  await t.stop('manager', 'region', (q) => q.goto(`/p/${seg}/settings/region`));

  // 검출 학습은 오래 걸린다. 여기서 시작하고 끝난 뒤의 화면은 뒤 부분이 찍는다.
  await t.step('detection training', async () => {
    if (t.state.ids.detectionJob) return;
    const job = await must(p, `/projects/${det}/training`, 'POST', {
      speed: 'fast',
      confirmations: ['pretrained_required'],
    });
    t.remember('detectionJob', job.id);
  });
  await t.stop('manager', 'train-detection-running', (q) => q.goto(`/p/${det}/train`), {
    brief: true,
  });
}
