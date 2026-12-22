import { cpSync, existsSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { startProject } from '../../e2e/home';
import { button, main, must, pick, send, upload, type Role, type Tour } from '../tour';
import { labelled, part } from '../photos';

/** 분류 프로젝트: 만들기, 사람 정하기, 사진 가져오기, 이름표 정리, 다른 사람에게 확인 요청, 불량 정의서 */
export const NAME = '하우징 외관 검사';
/** 학습 폴더에 넣은 장수. 화면의 숫자를 이것과 견준다. */
export const COUNTS = { 양품: 32, 긁힘: 16, 찍힘: 14 };

export default async function photos(t: Tour) {
  const p = await t.as('manager');
  await t.stop('manager', 'home-create', async () => {
    await p.goto('/');
    await main(p)
      .getByRole('radio', { name: /^양품\/불량 분류/ })
      .check({ force: true });
    await p.getByLabel('프로젝트 이름').fill(NAME);
  });
  if (!t.state.ids.main) t.remember('main', await startProject(p, NAME));
  const id = t.id('main');
  await t.stop('manager', 'data-empty', (q) => q.goto(`/p/${id}/data`));
  await t.stop('manager', 'train-empty', (q) => q.goto(`/p/${id}/train`), { brief: true });
  await t.stop('manager', 'result-empty', (q) => q.goto(`/p/${id}/result`), { brief: true });
  await t.stop('manager', 'operate-empty', (q) => q.goto(`/p/${id}/operate`), { brief: true });
  await t.stop('manager', 'settings', (q) => q.goto(`/p/${id}/settings`));
  await t.step('members', async () => {
    for (const role of ['labeller', 'inspector', 'viewer'] as Exclude<Role, 'admin'>[])
      await must(p, `/projects/${id}/access/assignment`, 'PUT', {
        userId: t.state.people[role]!.id,
        role,
      });
  });
  await t.stop('manager', 'settings-members', async (q) => {
    await q.goto(`/p/${id}/settings`);
    await q.locator('#people-title').scrollIntoViewIfNeeded();
  });

  const folder = t.folder('train');
  if (!existsSync(join(folder, '양품'))) {
    labelled(folder, COUNTS, 1000);
    // 같은 사진 한 장을 다른 이름으로, 그리고 사진이 아닌 파일 하나를 섞는다.
    cpSync(join(folder, '양품/plate-1000.png'), join(folder, '양품/plate-1000-copy.png'));
    writeFileSync(join(folder, '촬영 조건.txt'), '동축 조명, 노출 4 ms');
  }
  const { value: before } = await send(p, `/projects/${id}/photos?limit=1`);
  if (!before.counts.total) {
    let release = () => {};
    const wait = new Promise<void>((resolve) => (release = resolve));
    await p.route('**/imports?**', async (route) => {
      await wait;
      await route.continue();
    });
    await t.stop('manager', 'data-uploading', async (q) => {
      await q.goto(`/p/${id}/data`);
      await pick(q, '폴더 선택', folder);
      await q.waitForTimeout(1500);
    });
    release();
    await t.stop('manager', 'data-imported', async (q) => {
      await expect(q.getByText(/사진 \d+장을 가져왔습니다/).first()).toBeVisible({
        timeout: 180_000,
      });
    });
    await p.unroute('**/imports?**');
  }
  await t.stop('manager', 'data-board-question', async (q) => {
    await q.goto(`/p/${id}/data`);
    await expect(q.locator('.thumb').first()).toBeVisible();
  });
  await t.step('good label', async () => {
    await main(p)
      .getByRole('group', { name: /^어느 이름표가 양품입니까/ })
      .getByRole('button', { name: /^양품 · / })
      .click();
    await expect(button(p, '다음: 학습')).toBeEnabled();
  });
  await t.stop('manager', 'data-board', (q) => q.goto(`/p/${id}/data`));
  await t.stop('manager', 'data-selection', async (q) => {
    await q.locator('.thumb').nth(1).click();
    await q
      .locator('.thumb')
      .nth(4)
      .click({ modifiers: ['Shift'] });
  });
  await t.stop('manager', 'data-lightbox', async (q) => {
    await q.goto(`/p/${id}/data`);
    await q.locator('[id^="bin-"] button.thumb').first().dblclick();
    await q.getByRole('dialog').waitFor();
  });
  for (const [tool, name] of [
    ['이름표 가져오기', 'labels-in'],
    ['이름표 내보내기', 'labels-out'],
    ['불량 사진 합성', 'synthetic'],
  ] as const)
    await t.stop(
      'manager',
      'data-tool-' + name,
      async (q) => {
        await q.goto(`/p/${id}/data`);
        await button(q, '도구').click();
        await q.getByRole('menuitem', { name: new RegExp('^' + tool) }).click();
        await q.getByRole('dialog').waitFor();
      },
      { brief: name !== 'labels-in' },
    );
  await t.stop('manager', 'data-tools-menu', async (q) => {
    await q.goto(`/p/${id}/data`);
    await button(q, '도구').click();
  });
  await t.stop('manager', 'data-filtered', async (q) => {
    await q.goto(`/p/${id}/data?q=plate-103`);
    await expect(q.locator('.thumb').first()).toBeVisible();
  });
  await t.stop('manager', 'data-filter-none', async (q) => {
    await q.goto(`/p/${id}/data?q=없는이름`);
  });
  for (const role of ['labeller', 'inspector', 'viewer'] as const) {
    await t.stop(role, 'home-project', (q) => q.goto('/'));
    await t.stop(role, 'data', (q) => q.goto(`/p/${id}/data`));
    await t.stop(role, 'train-refused', (q) => q.goto(`/p/${id}/train`), { brief: true });
    await t.stop(role, 'settings-refused', (q) => q.goto(`/p/${id}/settings`), { brief: true });
  }
  await t.stop('manager', 'label-quality', (q) => q.goto(`/p/${id}/label-quality`));
  for (const view of ['agreement', 'people', 'requests'])
    await t.stop('manager', 'label-quality-' + view, (q) =>
      q.goto(`/p/${id}/label-quality?view=${view}`),
    );
  await t.stop('labeller', 'label-quality', (q) => q.goto(`/p/${id}/label-quality`));
  await t.stop('manager', 'train-ready', (q) => q.goto(`/p/${id}/train`));

  // 양품 사진만 있는 프로젝트와 사진이 적은 프로젝트의 안내
  if (!t.state.ids.goodonly) {
    const made = await must(p, '/projects', 'POST', {
      name: '신규 커버 외관',
      task: 'classification',
      variant: 'goodbad',
    });
    t.remember('goodonly', made.id);
    await upload(
      p,
      made.id,
      Array.from({ length: 5 }, (_, i) => ({
        name: `cover-${i}.png`,
        path: `양품/cover-${i}.png`,
        data: part(3000 + i, '양품').data,
      })),
    );
  }
  await t.stop('manager', 'data-good-only', (q) => q.goto(`/p/${t.id('goodonly')}/data`));
}
