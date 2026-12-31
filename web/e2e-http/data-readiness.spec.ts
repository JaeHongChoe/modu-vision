import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { partImage, writeFolder } from './images';
import { waitForMarks, waitForSeen } from './label-photos';
import { expect, test } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { api, confirmScratchStart, detectionImage, seedDetection, upload } from './site-helpers';

for (const task of ['anomaly', 'segmentation'] as const) {
  test(`${task}: 가져오기 미리 보기에서 양품 폴더를 한 번에 지정한다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { name: '사진 준비', task });
    const folder = mkdtempSync(join(tmpdir(), 'readiness-good-'));
    try {
      writeFileSync(join(folder, 'part.png'), new Uint8Array(detectionImage(1, false).buffer));
      await page.goto(`/p/${id}/data`);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택' }).first().click();
      await (await chooser).setFiles(folder);
      const preview = page.getByRole('dialog', { name: '사진 가져오기 미리 보기' });
      await expect(preview).toContainText('선택한 파일 1개');
      if (process.env.MV_READINESS_CAPTURES)
        await page.screenshot({
          animations: 'disabled',
          path: join(process.env.MV_READINESS_CAPTURES, `${task}-preview.png`),
        });
      await preview.getByRole('button', { name: '이 사진 전체를 양품으로 가져오기' }).click();
      await expect
        .poll(async () => {
          const { items } = await api<{ items: { label: string; reviewed: boolean }[] }>(
            `/projects/${id}/photos`,
          );
          return task === 'anomaly' ? items[0]?.label : items[0]?.reviewed;
        })
        .toBe(task === 'anomaly' ? 'good' : true);
      if (task === 'anomaly') {
        // 사진이 들어오면 분류 판이 열리고 검사 유형 머리말은 제목 줄로 옮겨 간다.
        await expect(page.locator('.data-screen .eyebrow')).toHaveText(
          '양품 사진으로 이상 영역 찾기',
        );
      }
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });
}

test('양품 이름표를 저장하면서 검색해도 첫 지정은 한 번만 보낸다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '지정 대기 중 검색',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 12 }, (_, i) => ({
      name: `part-${i}.png`,
      path: `${i < 6 ? '양품' : '불량'}/part-${i}.png`,
      buffer: partImage(890 + i, i >= 6),
    })),
  );
  const path = '/api/v2/projects/' + id;
  let release!: () => void;
  const resume = new Promise<void>((done) => {
    release = done;
  });
  const saved: string[] = [];
  await page.route('**' + path, async (route) => {
    if (route.request().method() === 'PATCH') {
      saved.push(route.request().postDataJSON().normalLabel);
      await resume;
    }
    await route.continue();
  });
  try {
    await page.goto(`/p/${id}/data`);
    const question = page.getByRole('group', { name: /^어느 이름표가 양품입니까/ });
    await expect(question).toBeVisible();
    expect(saved).toEqual([]);
    await question.getByRole('button', { name: '양품 · 6장' }).click();
    await expect(page.getByText('양품 이름표를 저장하고 있습니다.')).toBeVisible();
    await openFind(page);
    await page.getByLabel('사진 이름 검색').fill('part-2');
    await expect(page.getByText('검색 결과 1장')).toBeVisible();
    await expect(page.getByRole('button', { name: '다음: 학습' })).toBeDisabled();
    await expect(page.getByText('양품 이름표를 저장하고 있습니다.')).toBeVisible();
    expect(saved).toEqual(['양품']);
    await expect(page.locator('p.eyebrow')).toHaveText('양품 이름표 저장 중');
  } finally {
    release();
  }
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('양품');
  await expect(page.getByRole('button', { name: '다음: 학습' })).toBeEnabled();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.locator('p.eyebrow')).toHaveText('양품/불량 분류');
  expect(saved).toEqual(['양품']);
});

test('검색한 뒷장의 이름표를 같은 칸에 다시 저장해도 새 판으로만 재시도한다', async ({ page }) => {
  test.setTimeout(60_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '조건 검색과 동시 저장',
    task: 'classification',
    variant: 'goodbad',
  });
  const root = `/projects/${id}/photos`;
  await upload(
    id,
    Array.from({ length: 72 }, (_, i) => ({
      name: `part-${100 + i}.png`,
      path: `양품/part-${100 + i}.png`,
      buffer: partImage(100 + i, false),
    })).concat({ name: 'ng.png', path: '불량/ng.png', buffer: partImage(99, true) }),
  );
  const { items } = await api<{ items: { id: string; name: string; revision: number }[] }>(
    root + '?label=' + encodeURIComponent('양품') + '&limit=100',
  );
  const last = items[70]!;
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  await page.goto(`/p/${id}/data`);
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('양품');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await openFind(page);
  await page.getByLabel('사진 이름 검색').fill(last.name);
  await expect(page.getByText('검색 결과 1장')).toBeVisible();
  await page.getByRole('button', { name: last.name, exact: true }).click();
  await api(root + '/' + last.id, { label: '양품', revision: last.revision }, 'PATCH');
  const revisions: number[] = [];
  page.on('request', (req) => {
    if (req.method() === 'POST' && req.url().endsWith(root + '/move'))
      revisions.push(req.postDataJSON().revisions?.[last.id]);
  });
  await page.getByRole('button', { name: '→ 불량' }).click();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('다른 편집자가 사진을 수정했습니다');
  await expect(alert).toContainText(
    '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
  );
  const retry = page.getByRole('button', { name: '이름표 다시 저장' });
  await retry.click();
  await expect.poll(() => revisions).toEqual([last.revision, last.revision + 1]);
  await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 1장')).toBeVisible();
  await page
    .getByRole('region', { name: /^불량 칸,/ })
    .getByRole('button', { name: last.name, exact: true })
    .click();
  await page.route(
    '**' + root + '/move',
    async (route) => {
      const payload = route.request().postDataJSON();
      delete payload.revisions;
      await route.continue({ postData: JSON.stringify(payload) });
    },
    { times: 1 },
  );
  await page.getByRole('button', { name: '→ 양품' }).click();
  await expect(alert).toContainText('화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.');
  await expect(alert).toContainText('‘양품’');
  await retry.click();
  await expect(page.getByText('이름표 변경 완료 · 양품 · 사진 1장')).toBeVisible();
});

test('분류 저장 충돌 뒤 지정할 이름표를 보관하여 다시 저장한다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이름표 변경',
    task: 'classification',
    variant: 'goodbad',
  });
  const root = `/projects/${id}`;
  await upload(id, [
    { name: 'part.png', path: '양품/part.png', buffer: detectionImage(11, false).buffer },
    { name: 'part-b.png', path: '불량/part-b.png', buffer: detectionImage(21, true).buffer },
  ]);
  const { items } = await api<{ items: { id: string; label: string; revision: number }[] }>(
    root + '/photos',
  );
  const good = items.find((item) => item.label === '양품')!;
  await page.goto(`/p/${id}/data`);
  await page.locator('[id="bin-l:양품"] .thumb').first().click();
  await api(`${root}/photos/${good.id}`, { label: '양품', revision: good.revision }, 'PATCH');
  await page.getByRole('button', { name: '→ 불량' }).click();
  await expect(page.getByRole('alert')).toContainText('다른 편집자가 사진을 수정했습니다');
  if (process.env.MV_READINESS_CAPTURES)
    await page.screenshot({
      path: join(process.env.MV_READINESS_CAPTURES, 'classification-conflict.png'),
    });
  await page.getByRole('button', { name: '이름표 다시 저장' }).click();
  await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 1장')).toBeVisible();
});

test('이상 영역 학습 전에 학습·기준 설정·시험용 양품과 불량, 이름표가 없는 사진 수를 구분한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '양품과 불량의 쓰임',
    task: 'anomaly',
  });
  await upload(
    id,
    Array.from({ length: 17 }, (_, i) => {
      const name = 'p' + i + '.png';
      return {
        name,
        path: i < 10 ? 'good/' + name : i < 16 ? 'defect/' + name : name,
        buffer: detectionImage(i, i >= 10 && i < 16).buffer,
      };
    }),
  );
  await page.goto(`/p/${id}/train`);
  const recap = page.locator('.recap');
  await expect(recap).toContainText('학습용 양품 7장');
  await expect(recap).toContainText('기준 설정용 양품 2장');
  await expect(recap).toContainText('시험용 양품 1장');
  await page.getByText('학습 방식과 안내').click();
  await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toBeVisible();
  await expect(
    page.getByText(/불량 사진 6장은 학습에 쓰지 않고 기준 설정·시험에만 사용합니다/),
  ).toBeVisible();
  await expect(page.getByText(/이름표가 없는 사진 1장은 제외합니다/)).toBeVisible();
});

test('사진을 확인하고 돌아오면 새 장수와 학습 조건이 도착해야 시작할 수 있다', async ({ page }) => {
  const { id } = await seedDetection('학습 전에 다시 확인', 16, 12);
  await upload(id, [{ name: 'ready.png', buffer: detectionImage(19, false).buffer }]);
  await page.goto(`/p/${id}/train`);
  const recap = page.locator('.recap');
  const start = page.getByRole('button', { name: '학습 시작', exact: true });
  const edit = page.getByRole('button', { name: '사진과 이름표', exact: true });
  const next = page.getByRole('button', { name: '다음: 학습', exact: true });
  await expect(recap).toContainText('16장');
  await confirmScratchStart(page);
  await expect(start).toBeEnabled();
  await edit.click();
  await expect(page.locator('.nav-pos')).toHaveText('17 / 17');
  await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeEnabled();
  await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
  await waitForMarks(page); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await waitForSeen(page);
  await page.keyboard.press('Shift+N');
  await expect(page.getByText(/확인한 사진 17장/).first()).toBeVisible();
  const estimate = '**/training/estimate?*';
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(estimate, async (route) => {
    await wait;
    await route.continue();
  });
  try {
    await next.click();
    await expect(recap).toContainText('확인하는 중');
    await expect(recap).not.toContainText('16장');
    await expect(start).toBeDisabled();
  } finally {
    release();
  }
  await expect(recap).toContainText('17장');
  await confirmScratchStart(page);
  await expect(start).toBeEnabled();
  await page.unrouteAll({ behavior: 'wait' });
  for (const pattern of ['**/photos/counts', estimate]) {
    await edit.click();
    await expect(next).toBeEnabled();
    await page.route(pattern, (route) => route.abort('connectionreset'));
    await next.click();
    await expect(page.getByText(/사진 수와 학습 조건을 확인하지 못했습니다/)).toBeVisible();
    await expect(recap).not.toContainText('17장');
    await expect(start).toBeDisabled();
    await page.unroute(pattern);
    await page.getByRole('alert').getByRole('button', { name: '다시 시도' }).click();
    await expect(recap).toContainText('17장');
    await confirmScratchStart(page);
    await expect(start).toBeEnabled();
  }
});

test('분류 이름표마다 5장이 있어야 오늘과 기본·고급 학습에서 시작할 수 있다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '개수 점검',
    task: 'classification',
    variant: 'goodbad',
  });
  const sample = (i: number) => ({
    name: `view-${i}.png`,
    path: `${i < 5 ? '적색' : '청색'}/view-${i}.png`,
    buffer: detectionImage(i, i < 5).buffer,
  });
  await upload(
    id,
    Array.from({ length: 9 }, (_, i) => sample(i)),
  );
  const action = async () =>
    (await api<{ items: { projectId: string; nextAction: string }[] }>('/home')).items.find(
      (p) => p.projectId === id,
    )?.nextAction;
  await page.goto(`/p/${id}/train`);
  const start = page.getByRole('button', { name: '학습 시작', exact: true });
  await expect(page.locator('.recap')).toContainText('9장');
  await expect(start).toBeDisabled();
  await expect(page.getByText(/'청색' 사진이 4장입니다.+1장/)).toBeVisible();
  expect(await action()).toBe('label_photos');
  await page.goto(`/p/${id}/train/advanced/settings`);
  await confirmScratchStart(page);
  await expect(page.getByText(/'청색' 사진이 4장입니다.+1장/)).toBeVisible();
  await expect(page.getByRole('button', { name: '이 설정으로 학습' })).toBeDisabled();
  await page.getByRole('link', { name: '후보 시험' }).click();
  await expect(page.getByText(/'청색' 사진이 4장입니다.+1장/)).toBeVisible();
  await expect(page.getByRole('button', { name: '후보 시험 시작' })).toBeDisabled();
  await expect(page.getByText(/시험이나 학습이 진행 중이면/)).toHaveCount(0);
  await upload(id, [sample(9)]);
  expect(await action()).toBe('train_model');
  await page.goto(`/p/${id}/train`);
  await expect(page.locator('.recap')).toContainText('10장');
  await confirmScratchStart(page);
  await expect(start).toBeEnabled();
});

test('사진을 일부만 가져온 뒤와 다시 보낸 뒤에 서버의 양품 이름표가 새로 고침 없이 보인다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '전송 뒤 양품 이름표',
    task: 'classification',
  });
  const folder = mkdtempSync(join(tmpdir(), 'label-retry-'));
  try {
    const sample = writeFolder(folder, 30, ['긁힘', '양품'], false, 7301);
    const imports = (url: URL) => url.pathname.endsWith('/' + id + '/imports');
    await page.route(imports, (route) =>
      route.request().headers()['idempotency-key']?.endsWith('.1')
        ? route.abort('failed')
        : route.continue(),
    );
    await page.goto(`/p/${id}/data`);
    const choose = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).first().click();
    await (await choose).setFiles(sample);
    const retry = page.getByRole('button', { name: '실패한 25장 다시 보내기' });
    await expect(retry).toBeVisible({ timeout: 60_000 });
    const verify = async (count: number) => {
      const state = await api<{ photoCount: number; legacyNormalLabels: string[] }>(
        '/projects/' + id,
      );
      expect(state.photoCount).toBe(count);
      expect(state.legacyNormalLabels).toEqual(['양품']);
      await expect(page.locator('.data-screen .title-row > .eyebrow')).toHaveText('양품/불량 분류');
      await expect(page.locator('.normalbox')).not.toContainText('이전 설정을 사용합니다.');
      await expect(page.locator('.normalbox')).toContainText(
        '다음 학습에서 양품으로 볼 이름표는 ‘양품’입니다.',
      );
      await expect(page.locator('.tag.ok').filter({ hasText: '양품' })).toBeVisible();
    };
    await verify(35);
    await retry.click();
    await expect(page.getByText(/사진 25장을 가져왔습니다/)).toBeVisible();
    await verify(60);
    const saved = await api<{ duplicateCount: number; counts: { labels: Record<string, number> } }>(
      `/projects/${id}/photos?limit=1`,
    );
    expect(saved.duplicateCount).toBe(0);
    expect(saved.counts.labels).toEqual({ 긁힘: 30, 양품: 30 });
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test('이전 분류에서 양품으로 쓰는 이름을 학습 전에 확인하고 종류만 분류하도록 변경한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이름 기준 확인',
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 12 }, (_, i) => ({
      name: `part-${i}.png`,
      path: `${i < 6 ? '양품' : '불량'}/part-${i}.png`,
      buffer: partImage(990 + i, i >= 6),
    })),
  );
  const project = () =>
    api<{ normalLabel: string | null; legacyNormalLabels?: string[]; normalLabelCleared: boolean }>(
      '/projects/' + id,
    );
  const writes: string[] = [];
  page.on('request', (req) => {
    if (req.method() === 'PATCH' && req.url().endsWith('/projects/' + id))
      writes.push(req.method());
  });
  await page.goto(`/p/${id}/data`);
  const title = page.locator('.data-screen .title-row > .eyebrow');
  const box = page.locator('.normalbox');
  const dialog = page.getByRole('alertdialog');
  const stop = box.getByRole('button', { name: '자동 구분을 끄고 종류만 분류' });
  await expect(title).toHaveText('양품/불량 분류');
  await expect(box).toContainText('다음 학습에서 양품으로 볼 이름표는 ‘양품’입니다.');
  await expect(page.locator('.tag.ok').filter({ hasText: '양품' })).toBeVisible();
  await expect(page.locator('.tag.bad').filter({ hasText: '불량' })).toBeVisible();
  expect(await project()).toMatchObject({ normalLabel: null, legacyNormalLabels: ['양품'] });
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await expect(page.locator('main .eyebrow').first()).toHaveText('양품/불량 분류');
  await page.getByRole('button', { name: '사진과 이름표', exact: true }).click();
  await stop.click();
  await expect(dialog).toContainText('이름에 따른 자동 구분을 끄고');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(stop).toBeEnabled();
  expect(writes).toEqual([]);
  await stop.click();
  await dialog.getByRole('button', { name: '양품 이름표 변경' }).click();
  await expect(title).toHaveText('종류 분류');
  await page.reload();
  await expect(title).toHaveText('종류 분류');
  await expect(box).toHaveCount(0);
  await expect(page.locator('.tag.ok,.tag.bad')).toHaveCount(0);
  const saved = await project();
  expect(saved.normalLabel).toBeNull();
  expect(saved.normalLabelCleared).toBe(true);
  expect(saved.legacyNormalLabels).toBeUndefined();
  expect(writes).toEqual(['PATCH']);
});
