import { mkdirSync, mkdtempSync, rmSync, truncateSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { writeSegmentationSet } from './images';
import { api, detectionImage, upload } from './site-helpers';

// 진짜 백엔드와 함께: 다른 도구의 이름표를 파일 이름으로 짝 맞추기, 짝이 없을 때 가져오기 전에 크게 알리기,
// 가져온 뒤 실제로 일어난 일을 말하기, 이상 영역 가져오기 미리 보기가 알아본 폴더와 다른 안내를 하지 않기,
// 분할 편집기에서 가져오기 완료 알림이 다음: 학습 단추를 가리지 않기.

type Listed = {
  items: {
    id: string;
    revision: number;
    name: string;
    label: string | null;
    reviewed: boolean;
    boxes?: unknown[];
  }[];
};

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

const coco = (names: string[]) =>
  JSON.stringify({
    images: names.map((file_name, id) => ({ id, file_name, width: 160, height: 96 })),
    categories: [{ id: 1, name: 'scratch' }],
    annotations: names.map((_, id) => ({
      id,
      image_id: id,
      category_id: 1,
      bbox: [40, 30, 40, 14],
    })),
  });

async function cocoFolder(names: string[], photos = 3) {
  const work = mkdtempSync(join(tmpdir(), 'coco-'));
  const dir = join(work, '납품자료');
  mkdirSync(join(dir, 'images'), { recursive: true });
  for (let i = 0; i < photos; i++)
    writeFileSync(join(dir, 'images', `part_${i}.png`), detectionImage(20 + i, true).buffer);
  writeFileSync(join(dir, 'annotations.json'), coco(names));
  return { work, dir };
}

async function detectionProject(name: string) {
  const { id } = await api<{ id: string }>('/projects', { name, task: 'detection' });
  await upload(id, [
    { name: 'seed.png', path: 'seed.png', buffer: detectionImage(99, false).buffer },
  ]);
  return id;
}

test('이름표 미리보기 전에 전송 한도와 파일 한 개의 한도를 따로 안내한다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이름표 묶음 크기',
    task: 'detection',
  });
  const { work, dir } = await cocoFolder(['part_0.png'], 6);
  const pick = async (name = '폴더 고르기') => {
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name }).click();
    await (await chooser).setFiles(dir);
  };
  const preview = page.getByRole('button', { name: '미리보기', exact: true });
  try {
    await page.goto(`/p/${id}/data`);
    const photosOnly = page.getByRole('button', { name: '사진만 가져오기', exact: true });
    const file = (n: number) => join(dir, 'images', `part_${n}.png`);
    for (let i = 0; i < 6; i++) truncateSync(file(i), 45 * 1024 ** 2);
    await pick('폴더 선택');
    await expect(photosOnly).toBeEnabled();
    await expect(page.getByText(/파일 7개를 골랐습니다.*270 MiB/)).toBeVisible();
    await expect(page.getByText(/전송 정보를 합쳐 한 번에 256 MiB/)).toBeVisible();
    await expect(preview).toBeDisabled();
    truncateSync(file(0), 1);
    truncateSync(file(5), 51 * 1024 ** 2);
    await pick();
    await expect(page.getByText(/50 MiB를 넘는 파일이 1개/)).toBeVisible();
    await expect(page.getByText(/images\/part_5\.png/)).toBeVisible();
    await expect(preview).toBeDisabled();
    for (let i = 0; i < 5; i++) truncateSync(file(i), 51 * 1024 ** 2);
    await pick();
    await expect(photosOnly).toBeDisabled();
    for (let i = 0; i < 5; i++) truncateSync(file(i), 1);
    truncateSync(file(5), 49 * 1024 ** 2);
    await pick();
    await expect(preview).toBeEnabled();
    await expect(page.getByText(/미리보기용 원본은 서버에 임시 보관합니다.*30분/)).toBeVisible();
    await expect(photosOnly).toBeEnabled();
    expect((await api<Listed>(`/projects/${id}/photos`)).items).toHaveLength(0);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

async function previewCoco(page: Page, id: string, dir: string) {
  await page.goto(`/p/${id}/data`);
  await openTool(page, '이름표 가져오기');
  const format = page.getByRole('radio', { name: 'COCO', exact: true });
  const reviewed = page.getByRole('radio', { name: /^확인한 이름표로 가져오기/ });
  await format.check();
  await expect(format).toBeChecked();
  await reviewed.check();
  await expect(reviewed).toBeChecked();
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 고르기' }).click();
  await (await chooser).setFiles(dir);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const report = page.getByRole('group', { name: '미리보기 결과' });
  await expect(report).toContainText('사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.', {
    timeout: 60_000,
  });
  return report;
}

for (let round = 0; round < 25; round++)
test(`import round ${round}`, async ({ page }) => {
  const log: string[] = [];
  const t0 = Date.now();
  const short = (u: string) => u.replace(/^.*\/api\/v2/, '').replace(/[0-9a-f]{32}/g, 'J').replace(/projects\/[^/]+/, 'P').slice(0, 90);
  const mark = (x: string) => log.push(`${Date.now() - t0}ms ${x}`);
  page.on('request', (r) => r.url().includes('/api/v2') && mark(`> ${r.method()} ${short(r.url())}`));
  page.on('requestfailed', (r) => mark(`x ${r.method()} ${short(r.url())} ${r.failure()?.errorText}`));
  page.on('response', async (r) => {
    if (!r.url().includes('/api/v2')) return;
    const text = /jobs\/|apply|reserve/.test(r.url()) || r.status() >= 400 ? await r.text().catch(() => '?') : '';
    mark(`< ${r.status()} ${r.request().method()} ${short(r.url())} ${text.slice(0, 260)}`);
  });
  const id = await detectionProject('가져오기 취소와 결과 확인');
  const { work, dir } = await cocoFolder(['part_0.png', 'part_1.png', 'part_2.png']);
  const apply = '**/label-imports/apply';
  const applied: string[] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/label-imports/apply')) applied.push(r.method());
  });
  const start = page.getByRole('button', { name: '가져오기', exact: true });
  const cancel = page.getByRole('button', { name: '취소', exact: true });
  const list = async () => (await api<Listed>(`/projects/${id}/photos`)).items;
  try {
    await previewCoco(page, id, dir);
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      '**/imports/reserve',
      async (route) => {
        await gate;
        await route.continue();
      },
      { times: 1 },
    );
    await start.click();
    try {
      await cancel.click();
    } finally {
      release();
    }
    await expect(
      page.getByText('가져오기를 취소했습니다. 프로젝트에 사진과 이름표를 등록하지 않았습니다.'),
    ).toBeVisible();
    expect(applied).toEqual([]);
    expect(await list()).toHaveLength(1);

    let saved!: () => void;
    const committed = new Promise<void>((resolve) => {
      saved = resolve;
    });
    const lose = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      apply,
      async (route) => {
        const response = await route.fetch();
        expect(response.ok()).toBe(true);
        saved();
        await lose;
        await route.abort('connectionreset');
      },
      { times: 1 },
    );
    await start.click();
    await committed;
    try {
      await cancel.click();
    } finally {
      release();
    }
    const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
    await expect(done).toContainText('사진 3장을 확인한 이름표로 가져왔습니다.');
    await expect(done).toContainText('취소가 늦어 가져오기가 이미 끝났습니다.');
    await expect(start).toHaveCount(0);
    expect(applied).toEqual(['POST']);
    expect(await list()).toHaveLength(4);
    mark('end');
    if (round === 0) console.log('PROBE round 0 as expected\n    ' + log.slice(-40).join('\n    '));
  } catch (error) {
    const shown = await page.getByRole('dialog').innerText().catch(() => '(no dialog)');
    console.log('PROBE round', round, 'FAILED', String(error).split('\n')[0], '\n shown:', shown.replace(/\s+/g, ' ').slice(-900), '\n    ' + log.slice(-60).join('\n    '));
    throw error;
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
