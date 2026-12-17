import { expect, test } from '@playwright/test';
import { api, backend, shot, token, upload } from './site-helpers';

/**
 * 실제 PP-OCR 엔진으로 문자 읽기: 생성한 코드 사진에서 리더를 만들고 읽는다.
 * MV_E2E_OCR_WEIGHTS(PP-OCR 가중치 폴더, 읽기만 함)가 있을 때만 돈다:
 *   MV_E2E_OCR_WEIGHTS=/path/to/weights/ppocr-v5-ko npx playwright test -c playwright.http.config.ts e2e-http/ocr.spec.ts
 * 사진은 시험이 브라우저 캔버스로 그린 합성 코드 사진이다.
 */
const CODES = [
  'KA-387614',
  'KA-102938',
  'KA-557120',
  'KA-840061',
  'KA-261735',
  'KA-913407',
  'KA-678254',
  'KA-049516',
];

test('실제 엔진: 생성한 코드 사진으로 리더를 만들고 영역을 읽는다', async ({ page }) => {
  test.skip(!process.env.MV_E2E_OCR_WEIGHTS, 'PP-OCR 가중치(MV_E2E_OCR_WEIGHTS)가 필요합니다');
  test.setTimeout(600_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 캔버스에 코드 문자열을 그려 PNG로 만든다
  await page.goto('/');
  const files = await page.evaluate(async (codes) => {
    const out: { name: string; base64: string }[] = [];
    for (const [i, code] of codes.entries()) {
      const c = document.createElement('canvas');
      c.width = 360;
      c.height = 96;
      const g = c.getContext('2d')!;
      g.fillStyle = '#f4f4ef';
      g.fillRect(0, 0, 360, 96);
      g.fillStyle = '#1b1b1b';
      g.font = 'bold 46px "DejaVu Sans", Arial, sans-serif';
      g.textBaseline = 'middle';
      g.fillText(code, 20 + (i % 3) * 4, 48 + (i % 2) * 2);
      out.push({
        name: `code-${i === codes.length - 1 ? 10 : i}.png`,
        base64: c.toDataURL('image/png').split(',')[1] as string,
      });
    }
    return out;
  }, CODES);
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 실제 문자 읽기',
    task: 'text_reading',
  });
  await upload(
    id,
    files.map((f) => ({ name: f.name, buffer: Buffer.from(f.base64, 'base64') })),
  );
  const photos = (
    await api<{ items: { id: string; name: string; width: number; height: number }[] }>(
      `/projects/${id}/photos?limit=50`,
    )
  ).items.sort((a, b) => a.name.localeCompare(b.name, 'ko', { numeric: true }));
  expect(photos).toHaveLength(8);

  // 카탈로그: 엔진이 설치되어 있다
  const catalogue = await api<{ models: { engineAvailable: boolean }[] }>(
    `/projects/${id}/training/catalogue`,
  );
  expect(catalogue.models.some((m) => m.engineAvailable)).toBe(true);

  // 자동 검출 제안: 이제 409가 아니라 실제 제안이다
  const proposals = await api<{ proposals: { text: string; box: number[] }[] }>(
    `/projects/${id}/photos/${photos[0]?.id}/ocr-proposals`,
  );
  expect(proposals.proposals.length).toBeGreaterThan(0);
  const read = proposals.proposals[0]!;

  // 리더 만들기: 정답은 직접 입력(모든 사진의 영역 하나)
  const created = await fetch(`${backend()}/api/v2/projects/${id}/ocr/readers`, {
    method: 'POST',
    headers: { 'X-Vision-Token': token(), 'Content-Type': 'application/json' },
    body: JSON.stringify({
      referencePhotoId: photos[0]?.id,
      detector: 'mobile',
      recognizer: 'mobile',
      enhanced: true,
      regions: [{ box: [0, 0, 360, 96], rule: { pattern: 'KA-######' } }],
      calibration: photos.map((p, i) => ({ photoId: p.id, texts: [CODES[i]] })),
    }),
  });
  const body = (await created.json()) as { modelId?: string; code?: string; message?: string };
  expect(created.status, JSON.stringify(body)).toBe(201);
  const modelId = body.modelId as string;

  // 서버가 읽은 값
  const form = new FormData();
  const raw = Buffer.from(files[2]?.base64 ?? '', 'base64');
  form.append('file', new Blob([new Uint8Array(raw)]), 'code-2.png');
  const predicted = await fetch(`${backend()}/api/v2/projects/${id}/models/${modelId}/predict`, {
    method: 'POST',
    headers: { 'X-Vision-Token': token() },
    body: form,
  });
  expect(predicted.status).toBe(200);
  const serverRead = (await predicted.json()) as {
    verdict: string;
    readings: { text: string }[];
  };
  expect(serverRead.readings[0]?.text).toBe(CODES[2]);

  // 화면: 읽기 결과와 제안이 서버의 값과 같다
  await page.goto(`/p/${id}/result`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel('영역 1 전사')).toHaveValue(CODES[0]!);
  await shot(page, 'ocr-1-result');
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('.photo-strip button span')).toHaveText([
    '✓ code-0.png',
    ...files.slice(1).map((f) => f.name),
  ]);
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).click();
  await expect(page.getByText(read.text, { exact: false }).first()).toBeVisible({
    timeout: 60_000,
  });
  await shot(page, 'ocr-2-proposals');
  expect(errors).toEqual([]);
});
