import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import {
  api,
  detectionImage,
  seedDetection,
  SHORT_DETECTOR,
  trainFast,
  until,
} from './site-helpers';
import { confirmKey } from '../e2e/confirm';

const inputDir = () => process.env.MV_E2E_INSPECT_IN as string;
type Run = { id: string; state: string; reviewCount: number };

/**
 * 확정 보호(사진이 다 그려져 보인 지 0.4초, 키를 뗀 뒤의 누름만 받음)가 사람의 속도를 막지 않는다:
 * 1초에 한 장씩 100장을 합격·불합격으로 번갈아 확정하면 100건이 모두 서버에 저장된다.
 */
test('사람 속도(1초에 한 장)로 100장을 확정하면 확정 보호에 막히지 않고 100건이 모두 저장된다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('e2e 사람 속도 확인', 40, 28);
  const modelId = await trainFast(id, SHORT_DETECTOR);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });
  for (let i = 0; i < 220; i++)
    writeFileSync(
      join(inputDir(), `h${String(i).padStart(3, '0')}.png`),
      new Uint8Array(detectionImage(500 + i, i % 3 === 0).buffer),
    );
  const folders = await api<{ input: string[] }>(`/projects/${id}/inspection-folders`);
  const { id: run } = await api<{ id: string }>(
    `/projects/${id}/models/${modelId}/inspections/folder`,
    { folder: folders.input[0] },
  );
  const done = await until(
    '검사',
    () => api<Run>(`/projects/${id}/inspections/${run}`),
    (r) => r.state === 'completed' || r.state === 'needs_review',
    300_000,
  );
  expect(done.reviewCount).toBeGreaterThan(105);

  await page.goto(`/p/${id}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review = page.getByLabel('한 장씩 확인');
  await expect(review).toBeVisible();
  const reject = review.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 20 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  const start = (await api<Run>(`/projects/${id}/inspections/${run}`)).reviewCount;

  const saved: { status: number; ms: number }[] = [];
  page.on('requestfinished', async (r) => {
    if (r.method() !== 'POST' || !new URL(r.url()).pathname.endsWith('/decision')) return;
    const response = await r.response();
    saved.push({ status: response?.status() ?? 0, ms: r.timing().responseEnd });
  });
  page.on('requestfailed', (r) => {
    if (r.method() === 'POST' && new URL(r.url()).pathname.endsWith('/decision'))
      saved.push({ status: 0, ms: -1 });
  });

  const count = 100;
  const number = review.getByRole('heading').locator('.mono');
  let refused = 0;
  let twoPress = 0;
  let next = Date.now();
  for (let i = 0; i < count; i++) {
    const wait = next - Date.now();
    if (wait > 0) await page.waitForTimeout(wait);
    next = Date.now() + 1000;
    const before = await number.innerText();
    await confirmKey(page, i % 2 === 0 ? 'f' : 'p');
    // 모델이 양품으로 보지 않은 사진의 합격은 안내가 뜬 뒤 한 번 더 누른다 (규칙은 그대로)
    if (i % 2 === 1 && (await review.locator('.decide-armed').isVisible())) {
      twoPress += 1;
      await page.waitForTimeout(250);
      await confirmKey(page, 'Enter');
    }
    await expect(number).not.toHaveText(before, { timeout: 5_000 });
    if (await review.getByText('사진이 화면에 나온 직후의 누름은 받지 않았습니다').isVisible())
      refused += 1;
  }
  await expect.poll(() => saved.length, { timeout: 60_000 }).toBe(count);
  expect(saved.filter((s) => s.status !== 200)).toEqual([]);
  await expect
    .poll(async () => (await api<Run>(`/projects/${id}/inspections/${run}`)).reviewCount, {
      timeout: 60_000,
    })
    .toBe(start - count);
  expect(refused).toBe(0);
  const times = saved.map((s) => s.ms).sort((a, b) => a - b);
  test.info().annotations.push({
    type: 'pace',
    description: `저장 ${saved.length}건, 두 번 누른 합격 ${twoPress}건, 응답 중앙값 ${Math.round(times[49] ?? 0)} ms, 최대 ${Math.round(times[times.length - 1] ?? 0)} ms`,
  });
  expect(errors).toEqual([]);
});
