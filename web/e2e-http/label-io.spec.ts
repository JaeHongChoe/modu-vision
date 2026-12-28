import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { openTool } from '../e2e/home';
import { listZip, readEntry } from '../src/domain/zip';
import { api, backend, call, detectionImage, token, upload } from './site-helpers';

// 진짜 백엔드와 1366x768 화면: 내보낸 이름표를 되읽기, 이미 있는 사진에 이름표 넣기, 모르는 이름 묻기,
// 읽을 수 없는 줄, 진행 문장의 자리. 사진과 이름표는 모두 시험이 만든 합성 값이다.

test.use({ viewport: { width: 1366, height: 768 } });

type Photo = {
  id: string;
  name: string;
  revision: number;
  reviewed: boolean;
  boxes: { cls: string; x: number; y: number; w: number; h: number }[];
};

const list = async (id: string) => (await api<{ items: Photo[] }>(`/projects/${id}/photos`)).items;

/** 한글과 빈칸이 있는 이름의 사진 */
const picture = (n: number, name = `부품 사진 ${n}.png`) => ({
  name,
  path: name,
  buffer: detectionImage(200 + n, true).buffer,
});

async function detection(name: string) {
  return (await api<{ id: string }>('/projects', { name, task: 'detection' })).id;
}

const coco = (marks: Record<string, [string, number[]][]>) => {
  const names = [...new Set(Object.values(marks).flatMap((m) => m.map(([cls]) => cls)))];
  const files = Object.keys(marks);
  return JSON.stringify({
    images: files.map((file_name, id) => ({ id, file_name, width: 160, height: 96 })),
    categories: names.map((name, id) => ({ id, name })),
    annotations: files.flatMap((file, image_id) =>
      marks[file]!.map(([cls, bbox]) => ({ image_id, category_id: names.indexOf(cls), bbox })),
    ),
  });
};

async function draw(id: string, photo: Photo, boxes: [string, number[]][]) {
  for (const [cls] of boxes)
    await call(`/projects/${id}/labels`, { method: 'POST', json: { name: cls } });
  const saved = await call(`/projects/${id}/photos/${photo.id}/annotation`, {
    method: 'PUT',
    json: {
      revision: photo.revision,
      reviewed: true,
      boxes: boxes.map(([cls, [x, y, w, h]], i) => ({ id: `b${i}`, cls, x, y, w, h })),
    },
  });
  expect(saved.status).toBe(200);
}

async function openPreview(page: Page, id: string, dir: string, format: string, confirmed = true) {
  await page.goto(`/p/${id}/data`);
  await openTool(page, '이름표 가져오기');
  const dialog = page.getByRole('dialog', { name: '이름표 가져오기' });
  await dialog.getByRole('radio', { name: format, exact: true }).check({ force: true });
  if (confirmed) await dialog.getByRole('radio', { name: /^확인한 이름표로 가져오기/ }).check();
  const chooser = page.waitForEvent('filechooser');
  await dialog.getByRole('button', { name: '폴더 고르기' }).click();
  await (await chooser).setFiles(dir);
  await dialog.getByRole('button', { name: '미리보기', exact: true }).click();
  const report = dialog.getByRole('group', { name: '미리보기 결과' });
  await expect(report).toBeVisible({ timeout: 60_000 });
  return { dialog, report };
}

function folder(files: Record<string, string | Uint8Array>) {
  const work = mkdtempSync(join(tmpdir(), 'mv-label-io-'));
  const dir = join(work, '이름표 자료 1');
  for (const [name, data] of Object.entries(files)) {
    const path = join(dir, name);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, data);
  }
  return { dir, remove: () => rmSync(work, { recursive: true, force: true }) };
}

async function exported(id: string) {
  const answer = await fetch(`${backend()}/api/v2/projects/${id}/label-exports/coco`, {
    headers: { 'X-Vision-Token': token() },
  });
  const zip = new Uint8Array(await answer.arrayBuffer());
  const files: Record<string, Uint8Array> = {};
  for (const entry of listZip(zip) ?? []) files[entry.name] = await readEntry(zip, entry);
  return files;
}

async function inside(page: Page, line: Locator) {
  const box = (await line.boundingBox())!;
  const drawer = (await page.getByRole('dialog', { name: '이름표 가져오기' }).boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(drawer.x);
  expect(box.x + box.width).toBeLessThanOrEqual(drawer.x + drawer.width);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(768);
}

test('내보낸 이름표를 같은 프로젝트로 되읽으면 사진을 더하지 않고 지금 이름표를 그대로 둔다', async ({
  page,
}) => {
  const id = await detection('되읽기');
  await upload(id, [picture(1), picture(2), picture(3)]);
  const before = await list(id);
  await draw(id, before[0]!, [['긁힘 큰 것', [40, 30, 40, 14]]]);
  await draw(id, before[1]!, []);
  const files = await exported(id);
  expect(Object.keys(files).sort()).toEqual(['annotations.json', 'photos.json']);
  const source = folder(files);
  try {
    const { report } = await openPreview(page, id, source.dir, 'COCO');
    await expect(report).toContainText('이 프로그램에서 내보낸 이름표입니다.');
    await expect(report).toContainText('이 프로젝트에 있는 사진에서 3장의 짝을 찾았습니다.');
    await expect(report).toContainText('이 프로젝트에 이미 있는 사진 3장');
    await expect(report).toContainText('새로 추가하거나 바꿀 것이 없습니다.');
    await expect(report).toContainText('그대로 두는 사진: 확인 2장 · 미확인 0장');
    await expect(
      report.getByRole('checkbox', { name: '이미 있는 이름표를 파일의 이름표로 바꾸기' }),
    ).not.toBeChecked();
    await expect(report.getByRole('checkbox', { name: /사람이 확인한 이름표도/ })).toHaveCount(0);
    await expect(report.getByRole('button', { name: '가져오기', exact: true })).toBeDisabled();
    expect(await list(id)).toHaveLength(3);
  } finally {
    source.remove();
  }
});

test('이미 있는 사진에 이름표를 넣고, 확인된 불량 없음과 진행 문장을 창 안에서 알린다', async ({
  page,
}) => {
  const id = await detection('있는 사진에 이름표');
  const photos = [picture(11), picture(12), picture(13)];
  await upload(id, photos);
  const before = await list(id);
  const marks: Record<string, [string, number[]][]> = {
    // 이름이 달라도 내용이 같으면 같은 사진이다
    '다른 이름 1.png': [['긁힘 큰 것', [40, 30, 40, 14]]],
    [photos[1]!.name]: [['찍힘', [10, 12, 20, 9]]],
    [photos[2]!.name]: [],
  };
  const source = folder({
    '사진 모음/다른 이름 1.png': photos[0]!.buffer,
    [`사진 모음/${photos[1]!.name}`]: photos[1]!.buffer,
    [`사진 모음/${photos[2]!.name}`]: photos[2]!.buffer,
    'annotations.json': coco(marks),
  });
  try {
    const { dialog, report } = await openPreview(page, id, source.dir, 'COCO');
    await expect(report.getByRole('radio', { name: /이름표 넣기 \(권장\)/ })).toBeChecked();
    await expect(report).toContainText('이름표를 넣을 기존 사진 2장 · 새로 추가할 사진 0장');
    // 다른 도구의 파일에서 표시가 없는 사진은 확인한 것으로 되지 않는다
    await expect(report).toContainText('파일에 표시가 없는 사진은 모두 1장입니다.');
    await expect(report).toContainText('미확인으로 둡니다.');
    await expect(report).toContainText('확인 2장 · 미확인 0장');
    await expect(report).toContainText('가져온 사람이 표시하거나 확인한 작업으로는 세지 않습니다.');

    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/label-imports/apply', async (route) => {
      await gate;
      await route.continue();
    });
    await report.getByRole('button', { name: '이름표만 가져오기' }).click();
    const progress = dialog.getByRole('status').filter({ hasText: '가져오는 중입니다.' });
    await expect(progress).toBeVisible();
    await inside(page, progress);
    // 창의 처음으로 되돌아가도 진행 문장은 창 안에 남는다
    await dialog.getByText('파일 형식', { exact: true }).scrollIntoViewIfNeeded();
    await inside(page, progress);
    release();
    const done = dialog.getByRole('status', { name: '가져오기를 마쳤습니다' });
    await expect(done).toContainText(
      '기존 사진 2장에 이름표를 저장했습니다. 새로 추가한 사진은 없습니다.',
    );
    const after = await list(id);
    expect(after.map((p) => p.id).sort()).toEqual(before.map((p) => p.id).sort());
    const named = new Map(after.map((p) => [p.name, p]));
    expect(named.get(photos[0]!.name)!.boxes).toMatchObject([
      { cls: '긁힘 큰 것', x: 40, y: 30, w: 40, h: 14 },
    ]);
    expect(named.get(photos[1]!.name)!.boxes).toMatchObject([
      { cls: '찍힘', x: 10, y: 12, w: 20, h: 9 },
    ]);
    expect(named.get(photos[2]!.name)!.reviewed).toBe(false);
    await done.getByRole('button', { name: '다음: 학습' }).click();
    await expect(page).toHaveURL(/\/train$/);
  } finally {
    source.remove();
  }
});

test('이미 있는 이름표를 바꾸는 선택은 꺼져 있고, 확인한 이름표는 따로 한 번 더 고른다', async ({
  page,
}) => {
  const id = await detection('바꾸기');
  const photo = picture(21);
  await upload(id, [photo]);
  await draw(id, (await list(id))[0]!, [['긁힘', [5, 5, 20, 20]]]);
  const source = folder({
    [photo.name]: photo.buffer,
    'annotations.json': coco({ [photo.name]: [['긁힘', [60, 40, 30, 12]]] }),
  });
  try {
    const { report } = await openPreview(page, id, source.dir, 'COCO');
    const again = report.getByRole('button', { name: '설정을 적용해 다시 미리보기' });
    await report.getByRole('checkbox', { name: '이미 있는 이름표를 파일의' }).check();
    await again.click();
    await expect(report).toContainText('그대로 두는 사진: 확인 1장 · 미확인 0장');
    await report.getByRole('checkbox', { name: '사람이 확인한 이름표도 바꾸기' }).check();
    await again.click();
    await expect(report).toContainText('이름표를 바꿀 사진 1장 (그중 확인한 사진 1장)');
    await report.getByRole('button', { name: '이름표만 가져오기' }).click();
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
    const [after] = await list(id);
    expect(after!.boxes).toHaveLength(1);
    expect(after!.boxes[0]).toMatchObject({ x: 60, y: 40, w: 30, h: 12 });
  } finally {
    source.remove();
  }
});

test('프로젝트에 없는 이름은 있는 종류 옆에서 하나씩 묻고, 정하기 전에는 가져오지 않는다', async ({
  page,
}) => {
  const id = await detection('이름 묻기');
  await upload(id, [picture(31)]);
  await draw(id, (await list(id))[0]!, [['긁힘 큰 것', [5, 5, 20, 20]]]);
  const photo = picture(32);
  const source = folder({
    [photo.name]: photo.buffer,
    'annotations.json': coco({
      [photo.name]: [
        ['긁힘 큰 것', [10, 10, 20, 10]],
        ['big scratch', [60, 10, 20, 10]],
        ['이물 검정', [100, 40, 20, 10]],
      ],
    }),
  });
  try {
    const { report } = await openPreview(page, id, source.dir, 'COCO');
    const alert = report.getByRole('alert');
    await expect(alert).toContainText('이 프로젝트에 없는 이름이 2개 있습니다.');
    await expect(alert).toContainText('이 프로젝트의 종류: 긁힘 큰 것');
    const start = report.getByRole('button', { name: '가져오기', exact: true });
    await expect(start).toBeDisabled();
    await expect(report.getByText('가져온 뒤의 이름표')).toHaveCount(0);
    const same = report.getByRole('combobox', { name: 'big·scratch의 종류' });
    const fresh = report.getByRole('combobox', { name: '이물·검정의 종류' });
    await expect(same.getByRole('option')).toHaveText([
      '정하십시오',
      '새 종류로 추가',
      '‘긁힘 큰 것’와(과) 같은 종류',
    ]);
    await same.selectOption('same:긁힘 큰 것');
    await fresh.selectOption('new');
    await expect(report.getByRole('textbox', { name: '이물·검정의 새 이름' })).toHaveValue(
      '이물 검정',
    );
    await report.getByRole('button', { name: '매핑을 적용해 다시 미리보기' }).click();
    await expect(report.getByText('긁힘 큰 것 · 2개')).toBeVisible();
    await expect(report.getByText('이물 검정 · 1개')).toBeVisible();
    expect(await list(id)).toHaveLength(1);
    await start.click();
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
    const added = (await list(id)).find((p) => p.name === photo.name)!;
    expect(added.boxes.map((b) => b.cls)).toEqual(['긁힘 큰 것', '긁힘 큰 것', '이물 검정']);
  } finally {
    source.remove();
  }
});

test('읽을 수 없는 YOLO 줄은 모두 보이고, 고른 뒤에만 나머지를 가져온다', async ({ page }) => {
  const id = await detection('읽을 수 없는 줄');
  await upload(id, [picture(41)]);
  const files: Record<string, string | Uint8Array> = { 'classes.txt': '긁힘' };
  const texts = ['0 0.5 0.5 0.2', '9 0.5 0.5 0.2 0.2', '0 0.5 x 0.2 0.2', '0 0.5 0.5 0.2 0.2'];
  texts.forEach((text, i) => {
    files[`images/사진 ${i}.png`] = picture(42 + i).buffer;
    files[`labels/사진 ${i}.txt`] = text;
  });
  const source = folder(files);
  try {
    const { report } = await openPreview(page, id, source.dir, 'YOLO');
    const alert = report.getByRole('alert');
    await expect(alert).toContainText('읽을 수 없는 줄이 3개 있습니다 (이름표 파일 3개).');
    await expect(alert.getByRole('listitem')).toHaveCount(3);
    await expect(alert).toContainText('labels/사진 1.txt · 1번째 줄 · 이름 목록에 없는');
    await expect(report.getByRole('button', { name: '가져오기', exact: true })).toBeDisabled();
    await alert.getByRole('button', { name: '이 파일 3개를 빼고 다시 미리보기' }).click();
    await expect(report).toContainText('읽을 수 없는 이름표 파일 3개와 그 사진은 뺍니다.');
    await report.getByRole('button', { name: '가져오기', exact: true }).click();
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
    expect((await list(id)).map((p) => p.name).sort()).toEqual(
      ['부품 사진 41.png', '사진 3.png'].sort(),
    );
  } finally {
    source.remove();
  }
});

test('내보낸 불량 없음 확인이 지금 표시를 지우는 사진은 따로 세고, 확인하지 않았던 사진은 미확인으로 둔다', async ({
  page,
}) => {
  const id = await detection('표시 지우기');
  await upload(id, [picture(51), picture(52), picture(53)]);
  const [first, second] = await list(id);
  await draw(id, first!, []);
  const source = folder(await exported(id));
  try {
    // 내보낸 뒤에 첫 사진에서 불량을 찾아 표시했다
    await draw(
      id,
      (await list(id)).find((p) => p.id === first!.id)!,
      [['긁힘', [40, 30, 40, 14]]],
    );
    const { report } = await openPreview(page, id, source.dir, 'COCO');
    await expect(report).toContainText('파일에 표시가 없는 사진은 모두 3장입니다.');
    await expect(report).toContainText(
      '그중 2장은 내보낼 때 확인하지 않았던 사진이어서 미확인으로 둡니다.',
    );
    // 이 프로그램이 확인 여부를 적은 사진에는 불량 없음을 따로 고르게 하지 않는다
    await expect(report.getByRole('checkbox', { name: /불량 없음/ })).toHaveCount(0);
    await expect(report).not.toContainText('지금 있는 표시를 지우고');
    const again = report.getByRole('button', { name: '설정을 적용해 다시 미리보기' });
    await report.getByRole('checkbox', { name: '이미 있는 이름표를 파일의' }).check();
    await again.click();
    await expect(report).toContainText('그대로 두는 사진: 확인 1장');
    await report.getByRole('checkbox', { name: '사람이 확인한 이름표도 바꾸기' }).check();
    await again.click();
    await expect(report).toContainText('이름표를 바꿀 사진 1장 (그중 확인한 사진 1장)');
    const line = report.getByText('그중 1장은 지금 있는 표시를 지우고 불량 없음으로 저장합니다.');
    await line.scrollIntoViewIfNeeded();
    await inside(page, line);
    await report.getByRole('button', { name: '이름표만 가져오기' }).click();
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toContainText(
      '그중 1장은 있던 표시를 지우고 불량 없음으로 저장했습니다.',
    );
    const after = new Map((await list(id)).map((p) => [p.id, p]));
    expect(after.get(first!.id)).toMatchObject({ reviewed: true, boxes: [] });
    expect(after.get(second!.id)!.reviewed).toBe(false);
  } finally {
    source.remove();
  }
});

for (const cut of [false, true])
  test(`새 사진만 저장된 가져오기는 남은 이름표를 말하고 다시 미리 보게 한다 (${cut ? '응답이 끊긴 때' : '서버가 답한 때'})`, async ({
    page,
  }) => {
    const id = await detection(`반만 저장 ${cut}`);
    const photo = picture(cut ? 62 : 61);
    await upload(id, [photo]);
    const source = folder({
      [photo.name]: photo.buffer,
      'annotations.json': coco({ [photo.name]: [['긁힘', [40, 30, 40, 14]]] }),
    });
    const sentence =
      '새 사진 2장은 추가했지만 이미 있는 사진 1장의 이름표는 저장하지 못했으니, 같은 자료로 미리보기부터 다시 실행해 나머지를 저장하십시오.';
    try {
      const { dialog, report } = await openPreview(page, id, source.dir, 'COCO');
      await page.route('**/label-imports/apply', (route) =>
        cut
          ? route.abort()
          : route.fulfill({
              status: 500,
              json: { code: 'label_import_incomplete', message: sentence, details: {} },
            }),
      );
      await page.route('**/jobs/*', (route) =>
        route.fulfill({
          json: {
            id: new URL(route.request().url()).pathname.split('/').pop(),
            kind: 'import',
            state: 'done',
            stage: 'done',
            import: { added: 2, skipped: [{ name: photo.name, reason: 'labels_not_stored' }] },
          },
        }),
      );
      await report.getByRole('button', { name: '이름표만 가져오기' }).click();
      const alert = dialog.getByRole('alert').filter({ hasText: sentence });
      await expect(alert).toBeVisible();
      await expect(dialog).not.toContainText('아직 등록하지 않았습니다');
      await expect(dialog.getByRole('status', { name: '가져오기를 마쳤습니다' })).toHaveCount(0);
      await expect(report.getByRole('button', { name: '이름표만 가져오기' })).toBeDisabled();
      await page.unroute('**/label-imports/apply');
      await page.unroute('**/jobs/*');
      await report.getByRole('button', { name: '다시 미리보기', exact: true }).click();
      await expect(alert).toHaveCount(0);
      await report.getByRole('button', { name: '이름표만 가져오기' }).click();
      await expect(dialog.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
      const [after, ...others] = await list(id);
      expect(others).toHaveLength(0);
      expect(after!.boxes).toMatchObject([{ cls: '긁힘', x: 40, y: 30, w: 40, h: 14 }]);
    } finally {
      source.remove();
    }
  });
