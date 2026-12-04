import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { call, api, detectionImage, shot } from './site-helpers';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { openMoreTasks } from '../e2e/home';

/**
 * 진짜 백엔드의 문자 읽기. 이 개발 서버에는 PP-OCR 모델 파일(MODU_OCR_WEIGHTS)이 설치되어 있지 않다.
 * 그래서 사진 올리기, 영역·규칙 편집, 임시 보관, 엔진이 없을 때의 거절 이유까지를 서버 값과 맞춰 보고,
 * 리더 만들기·읽기·전사·추가 학습은 가짜 어댑터 시험(e2e/reading.spec.ts)이 확인한다. 사진은 시험이 만든 합성 PNG다.
 */
let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-reading-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

test('문자 읽기 프로젝트: 사진을 올리고 영역과 규칙을 정하며, 엔진이 없는 서버의 거절 이유를 말한다', async ({
  page,
}) => {
  // 가중치가 있는 서버에서는 엔진이 없는 경우를 볼 수 없다 (ocr.spec.ts가 실제 엔진을 시험한다)
  test.skip(Boolean(process.env.MV_E2E_OCR_WEIGHTS), 'PP-OCR 가중치가 설치된 서버');
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 1200 });
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  const folder = join(work, 'lots');
  mkdirSync(folder, { recursive: true });
  for (let i = 0; i < 8; i++)
    writeFileSync(
      join(folder, `lot-${i}.png`),
      new Uint8Array(detectionImage(300 + i, i % 2 === 0).buffer),
    );
  writeFileSync(join(folder, '메모.txt'), '사진이 아닌 파일');

  // 시작: 새 검사 유형
  await page.goto('/');
  await openMoreTasks(page);
  const card = page.getByRole('radio', { name: /^문자 읽기/ });
  await expect(card).toBeEnabled();
  await card.check({ force: true });
  await page.getByLabel('프로젝트 이름').fill('e2e 문자 읽기');
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const id = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  expect((await api<{ task: string }>(`/projects/${id}`)).task).toBe('text_reading');
  await shot(page, 'reading-1-start-data');

  // 사진 올리기
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await (await chooser).setFiles(folder);
  await expect(page.getByText('사진 (8장)')).toBeVisible({ timeout: 90_000 });
  const photos = await api<{
    items: { id: string; width: number; height: number; name: string }[];
  }>(`/projects/${id}/photos?limit=100`);
  expect(photos.items).toHaveLength(8);
  const first = photos.items[0] as { width: number; height: number };
  expect([first.width, first.height]).toEqual([160, 96]);
  // 참조 사진이 서버의 원본으로 보인다
  await expect
    .poll(() =>
      page.locator('.region-stage img').evaluate((el) => (el as HTMLImageElement).naturalWidth),
    )
    .toBe(160);

  // 영역 그리기와 규칙
  const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
  const box = (await stage.boundingBox()) as {
    x: number;
    y: number;
    width: number;
    height: number;
  };
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.25);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.6, { steps: 6 });
  await page.mouse.up();
  const region = page.getByRole('button', { name: /^영역 1 왼쪽/ });
  await expect(region).toBeVisible();
  const label = (await region.getAttribute('aria-label')) as string;
  const [l, t, r, b] = (label.match(/\d+/g) ?? []).slice(1).map(Number) as number[];
  // 좌표는 참조 사진의 픽셀이며 오른쪽·아래가 왼쪽·위보다 크고 사진 안이다
  expect(l).toBeLessThan(r as number);
  expect(t).toBeLessThan(b as number);
  expect(r).toBeLessThanOrEqual(160);
  expect(b).toBeLessThanOrEqual(96);
  await region.focus();
  await page.keyboard.press('Shift+ArrowLeft');
  expect(await region.getAttribute('aria-label')).not.toBe(label);
  await page.getByLabel('형식', { exact: true }).fill('KA-######');

  // 자동 검출 제안: 엔진이 없으면 이유를 말한다 (서버 409)
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '서버에 문자 읽기 모델이 설치되어 있지 않아' }),
  ).toBeVisible();
  const proposals = await call<{ code: string }>(
    `/projects/${id}/photos/${photos.items[0]?.id}/ocr-proposals`,
  );
  expect(proposals.status).toBe(409);
  // 서버는 엔진마다 다른 code를 준다: 문자 읽기는 ocr_engine_unavailable
  expect(proposals.body.code).toBe('ocr_engine_unavailable');
  await shot(page, 'reading-2-regions');

  // 만들기: 엔진이 없으면 리더를 만들 수 없다고 말한다. 서버도 같은 이유로 거절한다.
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '설치되기 전에는 리더를 만들 수 없습니다' }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '리더 만들기' })).toBeDisabled();
  const refused = await call<{ code: string }>(`/projects/${id}/ocr/readers`, {
    method: 'POST',
    json: {
      referencePhotoId: photos.items[0]?.id,
      regions: [{ box: [10, 10, 100, 50], rule: { pattern: 'KA-######' } }],
      calibration: [{ photoId: photos.items[0]?.id, texts: ['KA-123456'] }],
    },
  });
  expect(refused.status).toBe(409);
  await shot(page, 'reading-3-train-engine-missing');

  // 영역과 규칙은 화면을 오가거나 새로 고쳐도 남는다
  await page.reload();
  await page.getByRole('button', { name: '사진과 이름표' }).click();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible();
  await expect(page.getByLabel('형식', { exact: true })).toHaveValue('KA-######');
  expect(errors).toEqual([]);
});
