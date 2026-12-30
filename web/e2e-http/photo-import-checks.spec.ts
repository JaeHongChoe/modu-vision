import { captureLabelPage } from '../e2e/label-page';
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

test('작업 번호 대기 중 취소하면 적용을 보내지 않고, 저장 응답이 끊기면 작업 기록을 확인한다', async ({
  page,
}) => {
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
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('미리보기 후 프로젝트가 바뀌면 같은 미리보기의 적용을 중지하고 재확인으로 안내한다', async ({
  page,
}) => {
  const id = await detectionProject('미리보기 변경');
  const { work, dir } = await cocoFolder(['part_0.png', 'part_1.png', 'part_2.png']);
  try {
    const report = await previewCoco(page, id, dir);
    await upload(id, [
      { name: 'next.png', path: 'next.png', buffer: detectionImage(70, false).buffer },
    ]);
    const start = report.getByRole('button', { name: '가져오기', exact: true });
    await start.click();
    await expect(report.getByRole('alert')).toContainText('미리보기 뒤에 바뀌었습니다');
    await expect(start).toBeDisabled();
    await report.getByRole('button', { name: '다시 미리보기', exact: true }).click();
    await expect(start).toBeEnabled();
    await expect(report.getByRole('alert')).toHaveCount(0);
    expect((await api<Listed>(`/projects/${id}/photos`)).items).toHaveLength(2);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('COCO의 사진 경로가 고른 폴더와 달라도 파일 이름이 하나뿐이면 짝을 찾아 박스를 가져온다', async ({
  page,
}) => {
  const id = await detectionProject('다른 디스크의 COCO');
  const { work, dir } = await cocoFolder([
    '/home/someone/export/part_0.png',
    'C:\\data\\set\\part_1.png',
    'other/dir/part_2.png',
  ]);
  try {
    const report = await previewCoco(page, id, dir);
    await expect(report).toContainText('scratch · 3개');
    await expect(report.getByRole('alert')).toHaveCount(0);
    await page.getByRole('button', { name: '가져오기', exact: true }).click();
    await expect(page.getByText('사진 3장을 확인한 이름표로 가져왔습니다.')).toBeVisible({
      timeout: 60_000,
    });
    const { items } = await api<Listed>(`/projects/${id}/photos?limit=500`);
    const parts = items.filter((p) => p.name.startsWith('part_'));
    expect(parts).toHaveLength(3);
    expect(parts.every((p) => p.reviewed && (p.boxes?.length ?? 0) === 1)).toBe(true);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('짝이 하나도 없으면 가져오기 전에 크게 알리고, 가져온 뒤에는 이름표 없이 들어왔다고 말한다', async ({
  page,
}) => {
  const id = await detectionProject('짝 없는 COCO');
  const { work, dir } = await cocoFolder(['export/a.png', 'export/b.png', 'export/c.png']);
  try {
    const report = await previewCoco(page, id, dir);
    const alert = report.getByRole('alert');
    await expect(alert).toContainText('이름표와 짝을 찾은 사진이 없습니다.');
    await expect(alert).toContainText('사진 3장이 박스·영역·이름표 없이 들어옵니다.');
    // 짝 없는 이름표 기록 3개와 이름표 없는 사진 3장을 한 번씩만 센다 (전에는 6개로 셌다)
    await expect(report).toContainText('짝을 찾지 못한 파일 3개');
    await expect(report).toContainText('이름표가 없는 사진 3장');
    await expect(page.getByRole('button', { name: '가져오기', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: '이름표 없이 사진만 가져오기' }).click();
    const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
    await expect(done).toContainText(
      '사진 3장을 이름표 없이 가져왔습니다. 이름표와 짝을 찾은 사진이 없었습니다.',
      { timeout: 60_000 },
    );
    await expect(done).not.toContainText('확인한 이름표로 들어갔습니다');
    await expect(done).toContainText('사진을 프로젝트에 저장했습니다.');
    await expect(done).not.toContainText('사진과 이름표가 프로젝트에 저장되었습니다.');
    await expect(done.locator('button.primary')).toHaveText('이름표 붙이기');
    await captureLabelPage(page, 'labels');
    await done.getByRole('button', { name: '이름표 붙이기' }).click();
    await expect(done).toHaveCount(0);
    await expect(page).toHaveURL(/\/data$/);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

for (const [good, defect] of [
  ['good', 'defect'],
  ['양품', '불량'],
  ['양품'.normalize('NFD'), '불량'.normalize('NFD')],
] as const) {
  test(`이상 영역: ${good}·${defect} 폴더를 알아보면 그대로 나누어 가져오고, 전체를 양품으로 가져오는 단추는 두지 않는다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '양품 불량 폴더',
      task: 'anomaly',
    });
    const work = mkdtempSync(join(tmpdir(), 'anomaly-folders-'));
    const dir = join(work, 'candle');
    try {
      mkdirSync(join(dir, good), { recursive: true });
      mkdirSync(join(dir, defect));
      for (let i = 0; i < 2; i++)
        writeFileSync(join(dir, good, `g${i}.png`), detectionImage(30 + i, false).buffer);
      writeFileSync(join(dir, defect, 'd0.png'), detectionImage(40, true).buffer);

      await page.goto(`/p/${id}/data`);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택' }).first().click();
      await (await chooser).setFiles(dir);
      const drawer = page.getByRole('dialog', { name: '사진 가져오기 미리 보기' });
      await expect(drawer).toContainText(
        '폴더 이름으로 양품 2장, 불량 1장을 알아보았습니다. 가져오면 그대로 나누어 들어갑니다.',
      );
      await expect(drawer).not.toContainText('따로 선택해');
      await expect(
        drawer.getByRole('button', { name: '이 사진 전체를 양품으로 가져오기' }),
      ).toHaveCount(0);
      await drawer.getByRole('button', { name: '폴더대로 나누어 가져오기' }).click();
      await expect
        .poll(async () => (await api<Listed>(`/projects/${id}/photos`)).items.length, {
          timeout: 60_000,
        })
        .toBe(3);
      const { items } = await api<Listed>(`/projects/${id}/photos`);
      expect(items.map((p) => [p.name, p.label]).sort()).toEqual([
        ['d0.png', 'defect'],
        ['g0.png', 'good'],
        ['g1.png', 'good'],
      ]);
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
  });
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`분할 편집기 ${width} 폭: 가져오기 완료 알림이 다음: 학습 단추를 가리지 않는다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: `분할 알림 ${width}`,
      task: 'segmentation',
    });
    await upload(
      id,
      Array.from({ length: 4 }, (_, i) => ({
        name: `s${i}.png`,
        path: `s${i}.png`,
        buffer: detectionImage(i, true).buffer,
      })),
    );
    const work = mkdtempSync(join(tmpdir(), 'seg-toast-'));
    const dir = join(work, '추가');
    mkdirSync(dir);
    try {
      for (let i = 0; i < 2; i++)
        writeFileSync(join(dir, `n${i}.png`), detectionImage(50 + i, false).buffer);
      await page.setViewportSize({ width, height });
      await page.goto(`/p/${id}/data`);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '사진 더 넣기' }).click();
      await (await chooser).setFiles(dir);
      await page
        .getByRole('dialog', { name: '사진 가져오기 미리 보기' })
        .getByRole('button', { name: '가져오기', exact: true })
        .click();
      const toast = page.locator('.toast').last();
      await expect(toast).toContainText('사진 2장을 가져왔습니다.', { timeout: 60_000 });
      const next = page.getByRole('button', { name: /다음: 학습/ });
      // 알림은 막대 위치를 다시 재어 곧 막대 위로 올라간다: 자리 잡은 뒤에는 겹치지 않는다
      await expect
        .poll(
          async () => {
            const [a, b] = await Promise.all([toast.boundingBox(), next.boundingBox()]);
            if (!a || !b) return 'missing';
            const overlapX = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
            const overlapY = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
            return overlapX <= 0 || overlapY <= 0 ? 'apart' : 'overlap';
          },
          { timeout: 2000 },
        )
        .toBe('apart');
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
  });
}

for (const confirm of [false, true]) {
  test(`검출의 빈 이름표는 별도 확인해야 불량 없음으로 가져온다 (${confirm ? '확인' : '미확인'})`, async ({
    page,
  }) => {
    const id = await detectionProject('불량 없음 확인');
    const names = ['part_0.png', 'part_1.png'];
    const { work, dir } = await cocoFolder(names);
    try {
      const data = JSON.parse(coco(names));
      data.annotations.pop();
      writeFileSync(join(dir, 'annotations.json'), JSON.stringify(data));
      const report = await previewCoco(page, id, dir);
      const empty = report.getByRole('checkbox', {
        name: '이 사진 1장을 모두 확인했으며 불량이 없습니다.',
      });
      const apply = page.getByRole('button', { name: '가져오기', exact: true });
      await expect(report.getByText(/이름표가 없는 사진 1장/)).toBeVisible();
      await expect(report).toContainText('확인 1장 · 미확인 2장');
      await expect(empty).not.toBeChecked();
      if (confirm) {
        await empty.check();
        await expect(report).toContainText('가져오기 설정을 바꿨습니다');
        await expect(report).not.toContainText('매핑을 바꿨습니다');
        await expect(apply).toBeDisabled();
        await report.getByRole('button', { name: '설정을 적용해 다시 미리보기' }).click();
        await expect(report).toContainText('확인 2장 · 미확인 1장');
      }
      await apply.click();
      const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
      await expect(done).toContainText(confirm ? '확인 2장 · 미확인 1장' : '확인 1장 · 미확인 2장');
      await expect(done).not.toContainText('사진 3장을 확인한 이름표로');
      await expect(page.getByRole('radio', { name: /확인한 이름표로/ })).toHaveCount(0);
      const { items } = await api<Listed>(`/projects/${id}/photos`);
      expect(
        items
          .filter((p) => p.reviewed)
          .map((p) => p.name)
          .sort(),
      ).toEqual(confirm ? names : [names[0]]);
      await done.getByRole('button', { name: '다른 자료 가져오기' }).click();
      await expect(page.getByRole('radio', { name: /확인하지 않은 이름표로/ })).toBeChecked();
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
  });
}

test('빈 기록이 50장보다 많아도 마지막 파일까지 넘기고 검색할 수 있다', async ({ page }) => {
  const id = await detectionProject('긴 이름표 목록');
  const names = Array.from({ length: 54 }, (_, i) => `part_${i}.png`);
  const { work, dir } = await cocoFolder(names);
  try {
    for (let i = 3; i < names.length; i++)
      writeFileSync(join(dir, 'images', names[i]!), detectionImage(20 + i, true).buffer);
    const data = JSON.parse(coco(names));
    data.annotations = [];
    writeFileSync(join(dir, 'annotations.json'), JSON.stringify(data));
    const report = await previewCoco(page, id, dir);
    await report.getByText('파일에 불량 표시가 없는 사진 54장').click();
    const next = report.getByRole('button', { name: '다음 파일 목록' });
    await expect(report).toContainText('1–10 / 54개');
    for (let i = 0; i < 5; i++) await next.click();
    await expect(report).toContainText('51–54 / 54개');
    await expect(next).toBeDisabled();
    const search = report.getByRole('searchbox', { name: '파일 이름 검색' });
    await search.fill('part_0.png');
    await expect(report).toContainText('1–1 / 1개');
    await expect(report.getByText(/images\/part_0\.png/)).toBeVisible();
    await search.fill('empty');
    await expect(report).toContainText('일치하는 파일이 없습니다.');
    await search.clear();
    await expect(report).toContainText('1–10 / 54개');
    await expect(report.getByRole('checkbox', { name: /54장을 모두 확인/ })).not.toBeChecked();
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('이미 올린 사진은 중복으로 추가하지 않고 미편집 원본에만 이름표를 붙인다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '기존 사진에 박스 추가',
    task: 'detection',
  });
  const names = ['part_0.png', 'part_1.png', 'part_2.png'];
  const { work, dir } = await cocoFolder(names);
  try {
    await upload(
      id,
      names.map((name, i) => ({ name, path: name, buffer: detectionImage(20 + i, true).buffer })),
    );
    const initial = await api<Listed>(`/projects/${id}/photos`);
    expect(initial.items).toHaveLength(3);
    const report = await previewCoco(page, id, dir);
    // 기본은 이미 있는 사진에 이름표를 넣는 것이다. 건너뛰면 가져올 것이 없다.
    await expect(
      report.getByRole('radio', { name: /^이미 있는 사진에 이름표 넣기/ }),
    ).toBeChecked();
    await expect(report).toContainText('이름표를 넣을 기존 사진 3장 · 새로 추가할 사진 0장');
    const attach = report.getByRole('button', { name: '이름표만 가져오기' });
    await expect(attach).toBeEnabled();
    await report.getByRole('radio', { name: '이미 있는 사진은 건너뛰기' }).check();
    await expect(attach).toBeDisabled();
    await report.getByRole('button', { name: '설정을 적용해 다시 미리보기' }).click();
    await expect(report).toContainText('중복 사진을 제외하면 가져올 사진이 없습니다.');
    await expect(report.getByRole('button', { name: '가져오기', exact: true })).toBeDisabled();
    await expect(report.getByText(/이름을 바꾸거나/)).toHaveCount(0);
    await report.getByRole('radio', { name: /^이미 있는 사진에 이름표 넣기/ }).check();
    await report.getByRole('button', { name: '설정을 적용해 다시 미리보기' }).click();
    await expect(report).toContainText('확인 3장 · 미확인 0장');
    await attach.click();
    const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
    await expect(done).toContainText('기존 사진 3장에 이름표를 저장했습니다.');
    await expect(done).toContainText('확인 3장 · 미확인 0장');
    const after = await api<Listed>(`/projects/${id}/photos`);
    expect(after.items.map((p) => p.id).sort()).toEqual(initial.items.map((p) => p.id).sort());
    expect(after.items.every((p) => p.reviewed && p.boxes?.length === 1)).toBe(true);
    await page.keyboard.press('Escape');
    const again = await previewCoco(page, id, dir);
    await expect(again).toContainText('새로 추가하거나 바꿀 것이 없습니다.');
    await expect(again).toContainText('그대로 두는 사진: 확인 3장 · 미확인 0장');
    await expect(again.getByRole('button', { name: '가져오기', exact: true })).toBeDisabled();
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('영역 분할의 배경 이름을 가져오기와 편집에서 바로잡을 수 있다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '영역 이름 확인',
    task: 'segmentation',
  });
  const work = mkdtempSync(join(tmpdir(), 'seg-class-'));
  try {
    const dir = writeSegmentationSet(work, 12, 3);
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
    await (await chooser).setFiles(dir);
    const dialog = page.getByRole('dialog', { name: '이름표 가져오기' });
    await dialog.getByRole('button', { name: '미리보기', exact: true }).click();
    const target = dialog.getByRole('textbox', { name: 'pit의 새 이름' });
    const preview = dialog.getByRole('button', { name: '매핑을 적용해 다시 미리보기' });
    const apply = dialog.getByRole('button', { name: '가져오기', exact: true });
    await target.fill(' background ');
    await expect(target).toHaveAttribute('aria-invalid', 'true');
    await expect(dialog.getByRole('alert').filter({ hasText: 'background' })).toContainText('배경');
    await expect(dialog.getByText('가져온 뒤의 이름표')).toHaveCount(0);
    await expect(preview).toBeDisabled();
    await expect(apply).toBeDisabled();
    const skip = dialog.getByRole('checkbox', { name: 'pit 건너뛰기' });
    await skip.check();
    await expect(preview).toBeEnabled();
    await skip.uncheck();
    await target.fill('얼룩');
    await preview.click();
    await apply.click();
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: '불량 종류 이름 바꾸기' }).click();
    const name = page.getByRole('textbox', { name: '불량 종류 이름' });
    await name.fill('background');
    await name.press('Enter');
    await expect(name).toHaveAttribute('aria-invalid', 'true');
    await expect(page.getByRole('alert').filter({ hasText: 'background' })).toContainText('배경');
    await name.fill('배경');
    await name.press('Enter');
    await expect(name).toHaveCount(0);
    const photos = await api<{ items: { maskClasses: string[] }[] }>(`/projects/${id}/photos`);
    expect(photos.items.some((p) => p.maskClasses.includes('배경'))).toBe(true);
    expect(photos.items.every((p) => !p.maskClasses.includes('background'))).toBe(true);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('분할 폴더에서 사진만 가져와도 암묵적으로 확인하지 않고 이름표를 나중에 붙일 수 있다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진만 선택',
    task: 'segmentation',
  });
  const work = mkdtempSync(join(tmpdir(), 'seg-photos-only-'));
  const dir = writeSegmentationSet(work, 12, 3);
  try {
    const choose = async (button: string) => {
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: button, exact: true }).click();
      await (await chooser).setFiles(dir);
      await expect(page.getByRole('radio', { name: 'LabelMe', exact: true })).toBeChecked();
      await expect(page.getByText('선택한 폴더 ‘seg’')).toBeVisible();
      await expect(page.getByText(/다각형을 불량 영역으로 읽습니다/)).toBeVisible();
      await expect(page.getByText(/회전 박스로 읽습니다/)).toHaveCount(0);
      await expect(page.getByRole('radio', { name: /^확인하지 않은 이름표로/ })).toBeChecked();
    };
    await page.goto(`/p/${id}/data`);
    await choose('폴더 선택');
    await page.getByRole('button', { name: '사진만 가져오기', exact: true }).click();
    const skipped = page.locator('.upload.warn');
    await expect(skipped).toContainText('가져오지 않은 파일 12개');
    await skipped.getByRole('button', { name: '다음 파일 목록' }).click();
    await expect(skipped).toContainText('11–12 / 12개');
    await expect(skipped.getByRole('listitem')).toHaveCount(2);
    await skipped.getByRole('searchbox', { name: '파일 이름 검색' }).fill('s11.json');
    await expect(skipped).toContainText('1–1 / 1개');
    await expect(skipped.getByRole('listitem')).toContainText('s11.json');
    const before = await api<Listed>(`/projects/${id}/photos`);
    expect(before.items).toHaveLength(12);
    expect(before.items.every((p) => !p.reviewed)).toBe(true);
    await choose('사진 더 넣기');
    await page.getByRole('button', { name: '미리보기', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '이름표 가져오기' });
    // 표시가 없는 기록 3장은 바꿀 것이 없으므로 이름표를 넣을 사진은 9장이다.
    await expect(dialog).toContainText('이름표를 넣을 기존 사진 9장 · 새로 추가할 사진 0장');
    await expect(dialog).toContainText('파일에 표시가 없는 사진은 모두 3장입니다.');
    await expect(dialog).toContainText('확인 0장 · 미확인 9장');
    await dialog.getByRole('button', { name: '이름표만 가져오기' }).click();
    await expect(dialog).toContainText('기존 사진 9장에 이름표를 저장했습니다.');
    await page.keyboard.press('Escape');
    await expect(page.locator('.upload.warn')).toHaveCount(0);
    const after = await api<{ items: { id: string; reviewed: boolean; maskClasses: string[] }[] }>(
      `/projects/${id}/photos`,
    );
    expect(after.items.map((p) => p.id).sort()).toEqual(before.items.map((p) => p.id).sort());
    expect(after.items.filter((p) => p.maskClasses.length > 0)).toHaveLength(9);
    expect(after.items.every((p) => !p.reviewed)).toBe(true);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('다른 폴더에 앞의 확인을 넘기지 않고 빈 폴더를 고르면 이전 자료의 저장을 막는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '폴더 다시 선택',
    task: 'detection',
  });
  const { work, dir } = await cocoFolder(['part_0.png'], 1);
  const other = await cocoFolder(['part_0.png', 'part_1.png'], 2);
  const empty = join(work, '비어 있음');
  mkdirSync(empty);
  const pick = async (button: string, path: string) => {
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: button, exact: true }).click();
    await (await chooser).setFiles(path);
  };
  try {
    await page.goto(`/p/${id}/data`);
    await pick('폴더 선택', empty);
    const warning = page.getByText(/선택한 폴더에 파일이 없습니다/);
    await expect(warning).toBeVisible();
    await page.getByRole('button', { name: '박스가 있는 폴더 가져오기' }).click();
    await expect(warning).toHaveCount(0);
    await page.keyboard.press('Escape');
    await pick('폴더 선택', dir);
    await expect(warning).toHaveCount(0);
    const review = page.getByRole('radio', { name: /^확인한 이름표로 가져오기/ });
    await review.check();
    const preview = page.getByRole('button', { name: '미리보기', exact: true });
    await preview.click();
    const summary = page.getByRole('group', { name: '미리보기 결과' });
    await expect(summary).toContainText('확인 1장 · 미확인 0장');
    await pick('폴더 고르기', other.dir);
    await expect(summary).toHaveCount(0);
    await expect(review).not.toBeChecked();
    await preview.click();
    await expect(summary).toContainText('확인 0장 · 미확인 2장');
    const save = page.getByRole('button', { name: '가져오기', exact: true });
    await expect(save).toBeEnabled();
    await pick('폴더 고르기', empty);
    await expect(warning).toBeVisible();
    await expect(summary).toHaveCount(0);
    await expect(save).toHaveCount(0);
    await expect(preview).toBeDisabled();
    await pick('폴더 고르기', dir);
    await expect(warning).toHaveCount(0);
    await expect(preview).toBeEnabled();
    expect((await api<Listed>(`/projects/${id}/photos`)).items).toHaveLength(0);
  } finally {
    rmSync(work, { recursive: true, force: true });
    rmSync(other.work, { recursive: true, force: true });
  }
});

test('읽을 사진이 없는 큰 폴더도 사유를 검색하고 다른 폴더를 선택해 검출에 복귀할 수 있다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { name: '잘못된 폴더', task: 'detection' });
  const { work, dir } = await cocoFolder(['part_0.png']);
  const folder = join(work, '자료');
  mkdirSync(folder);
  for (let n = 1; n <= 155; n++) writeFileSync(join(folder, `목록${n}.txt`), 'abc');
  try {
    await page.goto(`/p/${id}/data`);
    const pick = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
    await (await pick).setFiles(folder);
    const alert = page.locator('.err');
    const change = alert.getByRole('button', { name: '다른 폴더 선택' });
    await expect(change).toBeInViewport();
    await expect(alert.getByRole('button', { name: '사진 선택', exact: true })).toBeVisible();
    await alert.getByText(/가져오지 않은 파일 155개/).click();
    await alert.getByRole('button', { name: '마지막', exact: true }).click();
    await expect(alert).toContainText('151–155 / 155개');
    await alert.getByRole('searchbox', { name: '파일 이름 검색' }).fill('목록155');
    await expect(alert.getByRole('listitem')).toContainText('목록155.txt');
    const next = page.waitForEvent('filechooser');
    await change.click();
    await (await next).setFiles(dir);
    await expect(page.getByRole('radio', { name: 'COCO', exact: true })).toBeChecked();
    await page.keyboard.press('Escape');
    await expect(alert).toHaveCount(0);
    await expect(page.getByRole('button', { name: '폴더 선택', exact: true })).toBeVisible();
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

for (const task of ['anomaly', 'segmentation'] as const) {
  test(`${task} 폴더 깊이가 달라도 불량을 양품으로 한꺼번에 확인하지 않는다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { name: '깊이가 다른 폴더', task });
    const work = mkdtempSync(join(tmpdir(), 'mixed-roles-'));
    const dir = join(work, '검사 자료');
    const junk = join(work, '문서만');
    const pick = async (path: string) => {
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택', exact: true }).first().click();
      await (await chooser).setFiles(path);
    };
    try {
      mkdirSync(junk);
      writeFileSync(join(junk, '자료.txt'), 'ok');
      mkdirSync(join(dir, '양품', 'Ng'), { recursive: true });
      mkdirSync(join(dir, 'A', '불량'.normalize('NFD')), { recursive: true });
      writeFileSync(join(dir, '양품', 'part1.png'), detectionImage(40, false).buffer);
      writeFileSync(join(dir, '양품', 'Ng', 'part2.png'), detectionImage(41, true).buffer);
      writeFileSync(
        join(dir, 'A', '불량'.normalize('NFD'), 'part3.png'),
        detectionImage(42, true).buffer,
      );
      writeFileSync(join(dir, 'part4.png'), detectionImage(43, false).buffer);
      writeFileSync(join(dir, '건너뜀.txt'), 'ok');
      await page.goto(`/p/${id}/data`);
      await pick(junk);
      const error = page.locator('.err');
      await expect(error).toContainText('사진을 한 장도 가져오지 못했습니다.');
      await expect(error).toContainText('PNG, JPEG, BMP, TIFF, WebP');
      const preview = page.getByRole('dialog', { name: '사진 가져오기 미리 보기' });
      await expect(preview).toHaveCount(0);
      await error.getByRole('button', { name: '닫기', exact: true }).click();
      await pick(dir);
      await expect(preview).toContainText('선택한 파일 5개');
      await expect(preview).toContainText('가져올 사진 4장 · 제외할 파일 1개');
      await expect(
        preview.getByRole('button', { name: '이 사진 전체를 양품으로 가져오기' }),
      ).toHaveCount(0);
      await preview.getByText(/양품과 불량 폴더에 모두 속한 사진 1장/).click();
      await expect(preview.getByText(/part2\.png/)).toBeVisible();
      if (task === 'anomaly') {
        await expect(preview).toContainText('양품 1장, 불량 1장');
      } else {
        await expect(preview).toContainText('전체를 양품으로 지정할 수 없습니다');
      }
      await preview
        .getByRole('button', {
          name: task === 'anomaly' ? '폴더대로 나누어 가져오기' : '가져오기',
          exact: true,
        })
        .click();
      const photos = async () => (await api<Listed>(`/projects/${id}/photos`)).items;
      await expect.poll(async () => (await photos()).length).toBe(4);
      const rows = await photos();
      if (task === 'anomaly') {
        expect(rows.map((p) => [p.name, p.label]).sort()).toEqual([
          ['part1.png', 'good'],
          ['part2.png', null],
          ['part3.png', 'defect'],
          ['part4.png', null],
        ]);
      } else {
        expect(rows.every((p) => p.reviewed === false)).toBe(true);
      }
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
  });
}

test('양품 폴더만 있는 이상 영역 프로젝트에서는 사진 전체를 양품으로 가져오는 동작이 하나다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { name: '모두 양품', task: 'anomaly' });
  const work = mkdtempSync(join(tmpdir(), 'only-good-'));
  const dir = join(work, '양품');
  try {
    mkdirSync(dir);
    writeFileSync(join(dir, 'one.png'), detectionImage(6, false).buffer);
    await page.goto(`/p/${id}/data`);
    const choose = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택', exact: true }).first().click();
    await (await choose).setFiles(dir);
    const preview = page.getByRole('dialog', { name: '사진 가져오기 미리 보기' });
    await expect(preview).toContainText('모두 양품인지 확인한 뒤 가져오십시오.');
    await expect(preview.getByRole('button', { name: '폴더대로 나누어 가져오기' })).toHaveCount(0);
    await preview.getByRole('button', { name: '이 사진 전체를 양품으로 가져오기' }).click();
    await expect
      .poll(async () => (await api<Listed>(`/projects/${id}/photos`)).items.map((p) => p.label))
      .toEqual(['good']);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('이상 영역에서 이름표 없는 원본 때문에 불량을 지우지 않고 확인한 중복만 정리한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '중복과 불량 이름표',
    task: 'anomaly',
  });
  const picture = (path: string, i: number) => ({
    name: path.split('/').at(-1)!,
    path,
    buffer: detectionImage(i, i === 60).buffer,
  });
  const good = Array.from({ length: 12 }, (_, i) => picture('good/양품-' + i + '.png', 80 + i));
  await upload(id, [picture('확인전.png', 60), ...good]);
  await upload(id, [
    picture('NG/불량.png', 60),
    ...good.map((_, i) => picture('good/사본-' + i + '.png', 80 + i)),
  ]);
  const photos = async () => (await api<Listed>(`/projects/${id}/photos`)).items;
  await page.goto(`/p/${id}/data`);
  await expect(page.getByText('중복 사진 13쌍', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 1366, height: 768 });
  const shortcut = page.locator('.footdock').getByRole('button', { name: '중복 확인' });
  await expect(page.locator('.footdock')).toContainText('중복 13쌍');
  await expect(shortcut).toBeInViewport({ ratio: 1 });
  await shortcut.click();
  const dialog = page.getByRole('dialog', { name: '중복 사진 확인' });
  const confirm = page.getByRole('alertdialog');
  await expect(dialog).toContainText('전체 13쌍 · 이름표가 다른 사진 1쌍');
  await expect(dialog.getByRole('button', { name: '사본 12장 삭제' })).toBeVisible();
  expect(await photos()).toHaveLength(26);
  await dialog.getByRole('button', { name: '다음', exact: true }).click();
  await expect(dialog).toContainText('11–13 / 13쌍');
  const lastRow = dialog.getByRole('listitem').last();
  await expect(lastRow).toBeVisible();
  expect(await lastRow.evaluate((row) => getComputedStyle(row, '::before').whiteSpace)).toBe(
    'nowrap',
  );
  await dialog.getByRole('searchbox').fill('양품-11.png');
  await dialog.getByRole('button', { name: '사본 1장 삭제' }).click();
  await expect(confirm).toContainText('검색 결과에서 사본 1장');
  await expect(confirm).toContainText('사본-11.png');
  await confirm.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toContainText('전체 12쌍');
  let rows = await photos();
  expect(rows).toHaveLength(25);
  expect(rows.some((p) => p.name === '사본-11.png')).toBe(false);
  await expect(dialog.getByRole('searchbox')).toHaveValue('양품-11.png');
  await expect(dialog.getByRole('button', { name: '사본 11장 삭제' })).toHaveCount(0);
  await dialog.getByRole('searchbox').fill('');
  await dialog.getByRole('button', { name: '사본 11장 삭제' }).click();
  await confirm.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toContainText('전체 1쌍');
  await expect(dialog.getByRole('button', { name: /사본 .*장 삭제/ })).toHaveCount(0);
  const choose = dialog.getByRole('button', { name: /불량.*맞습니다/ });
  await choose.click();
  await expect(confirm).toContainText('확인전.png');
  await expect(confirm.getByRole('heading')).toHaveText('‘불량’ 사진을 남기시겠습니까?');
  await expect(confirm).toContainText('복구할 수 없습니다');
  await confirm.getByRole('button', { name: '취소' }).click();
  expect(await photos()).toHaveLength(14);
  // 다른 작업자가 이름표를 바꾸면 방금 읽은 쌍도 다시 확인한다.
  const first = rows.find((p) => p.name === '확인전.png')!;
  expect(Number.isInteger(first.revision)).toBe(true);
  await api(`/projects/${id}/photos/move`, {
    ids: [first.id],
    label: 'good',
    revisions: { [first.id]: first.revision },
  });
  await choose.click();
  await confirm.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog.getByRole('alert')).toContainText('사진이나 이름표가 바뀌었습니다');
  expect(await photos()).toHaveLength(14);
  await dialog.getByRole('button', { name: '목록 다시 불러오기' }).click();
  await expect(dialog.getByRole('button', { name: /양품.*맞습니다/ })).toBeVisible();
  await choose.click();
  await confirm.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toHaveCount(0);
  rows = await photos();
  expect(rows).toHaveLength(13);
  expect(rows.some((p) => p.name === '불량.png' && p.label === 'defect')).toBe(true);
  expect(rows.some((p) => p.name === '확인전.png')).toBe(false);
});
