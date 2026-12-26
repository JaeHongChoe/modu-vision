import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page, type Route } from '@playwright/test';
import type { ModelList } from '../src/api/training';
import type { MeasuredTimes, ModelTimingStatus } from '../src/api/trainingInsight';
import { inspectScreen } from './sb-screen';
import { colourImage, writeFolder } from './images';
import { answerNormal, confirmScratchStart, resultWhileMoving } from './site-helpers';

/**
 * 진짜 백엔드의 학습 대기와 처리 시간 표시 (화면 고침 T2).
 * - 한 프로젝트에서 학습한 모델을 서버가 재면, 학습한 적 없는 다른 프로젝트의 모델 목록도 그 값을 잰 조건과 함께 보인다.
 * - 대기와 장치 확인은 이 시험의 서버에서 때를 맞출 수 없으므로, 작업 응답의 그 칸만 바꾸어 화면을 본다.
 * 사진은 모두 시험이 만든 합성 PNG다. MV_CAPTURE_DIR을 주면 화면을 저장소 밖 폴더에 남긴다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const api = async <T>(path: string): Promise<T> => {
  const res = await fetch(`${process.env.MV_E2E_BACKEND_URL}/api/v2${path}`, {
    headers: { 'X-Vision-Token': process.env.MV_E2E_BACKEND_TOKEN as string },
  });
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return (await res.json()) as T;
};

async function capture(page: Page, name: string) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(CAPTURE, `${name}-${width}.png`) });
  }
}

let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-sf-train-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

async function project(page: Page, name: string, seed: number) {
  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const id = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (
    await chooser
  ).setFiles(writeFolder(work, 160, ['정상', '불량'], false, seed, colourImage));
  await expect(page.getByText(/사진 320장을 가져왔습니다/)).toBeVisible({ timeout: 120_000 });
  await answerNormal(page, '정상');
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('정상');
  return id;
}

/** 사전 학습 파일 없이도 서버의 CPU로 학습하는 모델. 배운 것이 없으면 모델이 남지 않으므로 5회차를 학습한다. */
const card = (page: Page) => page.locator('.model-card[title*="efficientnet_b0"]');
async function trainOnce(page: Page) {
  const main = page.locator('#main');
  await confirmScratchStart(page);
  await card(page).click();
  await main.getByText('학습 설정 바꾸기').click();
  await main.getByLabel('최대 회차').fill('5');
  await main.getByLabel('입력 크기', { exact: true }).selectOption('128');
  await main.getByLabel('한 번에 보는 사진 수').fill('4');
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
}

test('다른 프로젝트에서 잰 처리 시간, 앞선 학습의 수, 확인 중인 장치를 학습 화면이 말한다', async ({
  page,
}) => {
  test.setTimeout(4_080_000);
  const main = page.locator('#main');

  // 1) 첫 프로젝트: 재기 전에는 카탈로그 값뿐이고, 학습이 끝나면 서버가 잰다
  const first = await project(page, 'e2e 측정한 프로젝트', 510);
  await page.goto(`/p/${first}/train/advanced/settings`);
  await expect(card(page)).toBeVisible();
  await trainOnce(page);
  await resultWhileMoving(page, 480_000);
  await expect(page).toHaveURL(/\/result$/);
  const model = (await api<ModelList>(`/projects/${first}/models`)).items[0]!.id;
  await expect
    .poll(
      async () =>
        (await api<ModelTimingStatus>(`/projects/${first}/models/${model}/timing`)).timing !== null,
      { timeout: 120_000 },
    )
    .toBe(true);
  await page.goto(`/p/${first}/operate/model`);
  await page.getByRole('button', { name: '기록된 설정 보기' }).first().click();
  const median = main.getByTestId('model-timing').locator('dd').first();
  await expect(median).toContainText('실제 검사에서는 이보다 오래 걸립니다.');
  await median.scrollIntoViewIfNeeded();
  await capture(page, 'timing-http');

  // 2) 학습한 적 없는 둘째 프로젝트: 같은 종류의 모델은 이 서버에서 잰 값과 조건을 보인다
  const second = await project(page, 'e2e 처음 학습하는 프로젝트', 530);
  const { measuredTimes } = await api<{ measuredTimes: MeasuredTimes }>(
    `/projects/${second}/training/estimate?measuredTimes=true`,
  );
  const record = measuredTimes.efficientnet_b0!;
  expect(record.medianMs).toBeGreaterThan(0);
  await page.goto(`/p/${second}/train/advanced/settings`);
  await expect(card(page)).toContainText('이 서버에서 측정한 판정 시간');
  await expect(card(page)).toContainText(`${record.photos}장의 중앙값`);
  await expect(card(page)).toContainText(
    `사진 ${record.photoSize.width}×${record.photoSize.height}`,
  );
  // 이 폴더의 어떤 시험도 학습하지 않는 모델: 잰 기록이 없으므로 카탈로그의 참고 값과 그 조건을 보인다
  expect(measuredTimes.efficientnet_b3).toBeUndefined();
  const catalogueCard = page.locator('.model-card[title*="efficientnet_b3"]');
  await expect(catalogueCard).toContainText('참고 속도 4.18ms/장');
  await expect(catalogueCard).toContainText('CPU · 생성 사진 96×96 · 입력 128픽셀');
  await card(page).scrollIntoViewIfNeeded();
  await capture(page, 'settings-http');

  // 3) 대기: 앞선 학습의 수만, 잰 시간이 있을 때만 시간. 시작하면 장치를 확인한 뒤에만 장치를 말한다
  let change: Record<string, unknown> = {
    state: 'queued',
    stage: 'waiting',
    waitReason: 'device_reserved',
    trainingsAhead: 2,
    trainingsAheadSeconds: 840,
  };
  const jobs = `**/projects/${second}/jobs/*`;
  const answer = async (route: Route) => {
    const response = await route.fetch();
    const body = (await response.json()) as Record<string, unknown>;
    await route.fulfill({ response, json: { ...body, modelId: null, ...change } });
  };
  await page.route(jobs, answer);
  await trainOnce(page);
  await expect(main.getByText(/이 서버의 앞선 학습 2건 다음 순서로 대기 중입니다/)).toBeVisible();
  await expect(main.getByText(/끝나기까지 약 14분 걸릴 것으로/)).toBeVisible();
  await expect(main.getByText('30초에서 몇 분 안에 끝납니다')).toHaveCount(0);
  await expect(main.locator('.wait-note')).toContainText('앞선 학습 2건 다음 순서');
  await expect(main).not.toContainText('앞선 작업이 장치를 사용 중일 수 있습니다');
  await inspectScreen(page, 'waiting');
  await capture(page, 'waiting-http');
  change = { state: 'running', stage: 'training', device: null };
  await expect(main.getByText('이 학습이 사용하는 장치를 확인하고 있습니다.')).toBeVisible();
  await capture(page, 'device-unknown-http');
  change = { state: 'running', stage: 'training', device: 'cuda:0' };
  await expect(main.getByText('서버 지정 장치: GPU (작업 내 번호 0)')).toBeVisible();
  await capture(page, 'device-http');
  await page.unroute(jobs, answer);
  await resultWhileMoving(page, 480_000);
  await expect(page).toHaveURL(/\/result$/);
});
