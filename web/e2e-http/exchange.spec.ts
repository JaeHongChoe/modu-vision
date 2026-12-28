import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { listZip } from '../src/domain/zip';
import { detectionImage, api, call, backend, token, shot } from './site-helpers';
import { openTool } from '../e2e/home';

/** 진짜 백엔드의 이름표 가져오기·내보내기. 사진과 이름표는 모두 시험이 만든 합성 값이다. */
test('YOLO 이름표를 미리보기로 점검하고 이름을 합쳐 가져온 뒤 COCO·YOLO로 내보낸다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const work = mkdtempSync(join(tmpdir(), 'mv-http-exchange-'));
  try {
    const dir = join(work, 'yolo');
    mkdirSync(dir);
    const count = 6;
    for (let i = 0; i < count; i++) {
      const img = detectionImage(i, true);
      writeFileSync(join(dir, `p${i}.png`), img.buffer);
      const cx = (img.rect.x + img.rect.w / 2) / img.width;
      const cy = (img.rect.y + img.rect.h / 2) / img.height;
      writeFileSync(
        join(dir, `p${i}.txt`),
        `${i % 2} ${cx} ${cy} ${img.rect.w / img.width} ${img.rect.h / img.height}\n`,
      );
    }
    writeFileSync(join(dir, 'classes.txt'), 'scratch\ndent\n');

    const { id } = await api<{ id: string }>('/projects', {
      name: 'e2e 이름표 교환',
      task: 'detection',
    });
    await page.goto(`/p/${id}/data`);
    // 사진이 없는 프로젝트는 먼저 비어 있는 화면이다: 사진 하나를 올려 편집기를 연다
    await page.goto(`/p/${id}/data`);
    const seed = detectionImage(99, false);
    const form = new FormData();
    form.append('files', new Blob([new Uint8Array(seed.buffer)]), 'seed.png');
    form.append('relativePaths', 'seed.png');
    const reserved = await api<{ id: string }>(`/projects/${id}/imports/reserve`, {});
    const up = await fetch(`${backend()}/api/v2/projects/${id}/imports?jobId=${reserved.id}`, {
      method: 'POST',
      headers: { 'X-Vision-Token': token() },
      body: form,
    });
    expect(up.ok).toBeTruthy();
    await page.reload();
    // 올린 파일은 서버가 보관하므로 파일 업로드는 미리보기마다 한 번이고, 가져오기는 토큰만 보낸다
    const uploads: string[] = [];
    const applies: string[] = [];
    page.on('request', (r) => {
      if (r.method() !== 'POST') return;
      const path = new URL(r.url()).pathname;
      if (path.endsWith('/label-imports')) uploads.push(path);
      if (path.endsWith('/label-imports/apply')) applies.push(path);
    });
    await openTool(page, '이름표 가져오기');

    await page.getByRole('radio', { name: 'YOLO', exact: true }).check({ force: true });
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 고르기' }).click();
    await (await chooser).setFiles(dir);
    await page.getByRole('button', { name: '미리보기', exact: true }).click();
    const report = page.getByRole('group', { name: '미리보기 결과' });
    await expect(report).toContainText('사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.', {
      timeout: 60_000,
    });
    await expect(report).toContainText(`사진 ${count + 0}장`);
    // 원본을 임시 보관해도 프로젝트의 사진 수는 그대로다
    const before = await api<{ items: unknown[] }>(`/projects/${id}/photos?limit=500`);
    expect(before.items.length).toBe(1);
    await expect(report.getByLabel('scratch의 새 이름')).toBeVisible();
    await shot(page, 'exchange-1-preview');

    await page.getByLabel('dent의 새 이름').fill('scratch');
    await page.getByRole('button', { name: '매핑을 적용해 다시 미리보기' }).click();
    await expect(report.getByText(/scratch · 6개/)).toBeVisible({ timeout: 60_000 });
    await page.getByRole('button', { name: '가져오기', exact: true }).click();
    await expect(page.getByText(/사진 6장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    // 미리보기 두 번(처음, 이름 합친 뒤) = 업로드 두 번, 가져오기는 업로드 없이 적용 한 번
    await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
    await expect(
      page.getByText('사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.'),
    ).toHaveCount(0);
    expect(uploads).toHaveLength(2);
    expect(applies).toHaveLength(1);
    await shot(page, 'exchange-2-imported');

    const after = await api<{
      items: { id: string; name: string; reviewed: boolean; boxes: { cls: string }[] }[];
    }>(`/projects/${id}/photos?limit=500`);
    expect(after.items.length).toBe(count + 1);
    const imported = after.items.filter((p) => p.name.startsWith('p'));
    expect(imported.every((p) => p.reviewed === false)).toBe(true);
    expect(new Set(imported.flatMap((p) => p.boxes.map((b) => b.cls)))).toEqual(
      new Set(['scratch']),
    );

    const exported = await call<string>(`/projects/${id}/label-exports/coco`);
    expect(exported.status).toBe(200);
    await page.keyboard.press('Escape');
    await openTool(page, '이름표 내보내기');
    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('button', { name: 'COCO로 내보내기' }).click();
    const file = await (await downloadPromise).path();
    expect(file).toBeTruthy();
    const entries = listZip(new Uint8Array(readFileSync(file))) ?? [];
    expect(entries.map((e) => e.name).sort()).toEqual(['annotations.json', 'photos.json']);
    await shot(page, 'exchange-3-exported');
    const saved = page.getByText('‘labels-coco.zip’ 파일 내려받기를 시작했습니다.');
    await expect(saved).toBeVisible();
    await page.route('**/label-exports/yolo', (route) => route.abort('connectionreset'), {
      times: 1,
    });
    await page.getByRole('button', { name: 'YOLO로 내보내기' }).click();
    await expect(page.getByRole('alert')).toContainText('서버에 연결하지 못했습니다.');
    await expect(saved).toHaveCount(0);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
