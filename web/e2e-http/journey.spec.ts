import { resultInspection } from '../e2e/result-actions';
import type { ModelResultsResponse, ModelsResponse, RoutingForecast } from '../src/api/generated';
import type { SearchJob } from '../src/api/training';
import type { TrainingCurves } from '../src/api/trainingInsight';
import type { AnomalyResults } from '../src/api/anomaly';
import { spawnSync } from 'node:child_process';
import {
  existsSync,
  statSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import type {
  DetectionEvaluation,
  DetectionJudgment,
  DetectionPhoto,
  DetectionCounts,
} from '../src/api/http/serverTypes';
import { expect, test, type Page } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { partImage, png, writeFolder } from './images';
import { waitForMarks, waitForSeen } from './label-photos';
import { chooseTask, openMoreTasks } from '../e2e/home';
import {
  answerNormal,
  call,
  confirmScratchStart,
  pickStrength,
  resultWhileMoving,
} from './site-helpers';

/**
 * 진짜 백엔드(/api/v2)와 HTTP 어댑터로 걷는 네 화면.
 * 학습은 백엔드 스모크와 같은 작은 CPU 설정이다 (global-setup.ts 머리말 참고).
 */
const DOCS = resolve(fileURLToPath(new URL('../docs', import.meta.url)));
const backend = () => process.env.MV_E2E_BACKEND_URL as string;
const token = () => process.env.MV_E2E_BACKEND_TOKEN as string;

const api = async <T>(path: string): Promise<T> => {
  const res = await fetch(`${backend()}/api/v2${path}`, { headers: { 'X-Vision-Token': token() } });
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return (await res.json()) as T;
};

/** 같은 화면을 밝게·어둡게 한 장씩 저장한다 (docs/http-<이름>-light|dark.png). */
const shot = async (page: Page, name: string, fullPage = true) => {
  // 붙어 있는 머리글이 중간에 찍히지 않게 맨 위에서 찍는다 (대화박스는 그대로 둔다).
  if (fullPage) await page.evaluate(() => window.scrollTo(0, 0));
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({
      path: join(DOCS, `http-${name}-${scheme}.png`),
      fullPage,
      animations: 'disabled',
    });
  }
  await page.emulateMedia({ colorScheme: 'light' });
};

const bin = (page: Page, label: string) => page.locator(`[id="bin-l:${label}"]`);
/** 오늘 화면의 이어하기 줄. 운영 중인 프로젝트가 먼저이므로 다른 시험이 만든 것이 많으면 목록을 모두 편다. */
const resumeRow = async (page: Page, name: string) => {
  const row = page.locator('.recent-row', { hasText: name });
  const all = page.getByRole('button', { name: /^프로젝트 모두 보기/ });
  await expect(row.or(all).first()).toBeVisible();
  if (!(await row.isVisible())) await all.click();
  await expect(row).toBeVisible();
  return row;
};
/** 사진 묶음 업로드 요청 (작업 번호를 쿼리로 붙인다) */
const isImport = (url: URL) => /\/api\/v2\/projects\/[^/]+\/imports$/.test(url.pathname);

let work: string;
test.beforeAll(() => {
  mkdirSync(DOCS, { recursive: true });
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-images-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

/** 브라우저가 서버 토큰을 알면 안 된다: 요청 헤더에도, 내려받은 번들에도 없어야 한다. */
function watchForToken(page: Page) {
  const leaks: string[] = [];
  page.on('request', (r) => {
    if (r.url().includes('/api/') && 'x-vision-token' in r.headers()) leaks.push(r.url());
  });
  return leaks;
}

async function startProject(page: Page, name: string, task = '양품/불량 분류') {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await chooseTask(page, task);
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  return /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
}

/** 새 사진 한 장을 판정 칸에 끌어다 놓는다. */
async function dropImage(page: Page, seed: number, defect: boolean) {
  await dropPhoto(page, partImage(seed, defect));
}

async function dropPhoto(page: Page, image: Buffer) {
  const bytes = image.toString('base64');
  await page.locator('#testdrop').evaluate((el, b64) => {
    const file = new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], 'new-part.png', {
      type: 'image/png',
    });
    const dt = new DataTransfer();
    dt.items.add(file);
    el.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
  }, bytes);
}

async function pickFolder(page: Page, folder: string) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(folder);
}

/** 사전 학습 파일 없이 시작한 분류 학습은 100단계를 채울 때까지 이어진다 (R161). CPU에서 몇 분 걸린다. */
const SCRATCH_MS = 480_000;

test('양품/불량 분류: 폴더를 올려 모델을 학습하고 결과를 보고 새 사진을 판정한다', async ({
  page,
  request,
}) => {
  test.setTimeout(4 * SCRATCH_MS + 300_000);
  const leaks = watchForToken(page);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 1. 시작 — 서버에 없는 것은 준비 중으로 막혀 있다
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await expect(page.getByRole('radio', { name: /불량 위치 검출/ })).toBeEnabled();
  // 이 서버는 샘플 사진과 학습 환경이 있어 샘플을 알린다 (샘플 여정은 contracts.spec.ts)
  await expect(page.getByRole('button', { name: '샘플로 시작' })).toBeVisible();
  await shot(page, '1-start');
  const projectId = await startProject(page, 'e2e 나사 분류');

  // 2. 사진과 이름표 — 실제 폴더(이름표 폴더 둘 + 사진이 아닌 파일 하나)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await pickFolder(page, writeFolder(work, 8));
  await expect(page.getByText(/사진 16장을 가져왔습니다\. \(가져오지 않은 파일 1개\)/)).toBeVisible(
    {
      timeout: 60_000,
    },
  );
  await expect(bin(page, '정상').getByText('8장', { exact: true })).toBeVisible();
  await expect(bin(page, '불량').getByText('8장', { exact: true })).toBeVisible();
  // 폴더 이름 '정상'은 제안일 뿐이다. 사람이 확인해야 저장하고 학습으로 넘어간다.
  await answerNormal(page, '정상');
  await expect(page.getByText(/^양품은 ‘정상’, 불량은 ‘불량’입니다\./)).toBeVisible();
  // 서버가 준 썸네일이 프록시를 거쳐 실제로 그려진다
  await expect
    .poll(() =>
      page.evaluate(() =>
        Array.from(document.querySelectorAll<HTMLImageElement>('.thumb img')).every(
          (i) => i.complete && i.naturalWidth > 0,
        ),
      ),
    )
    .toBe(true);
  const server = await api<{ counts: { train: number; val: number; test: number } }>(
    `/projects/${projectId}/photos?limit=1`,
  );
  expect(server.counts.train + server.counts.val + server.counts.test).toBe(16);

  // 사진 한 장을 좋음 → 나쁨으로 옮긴다 (서버가 실제로 옮긴다)
  await bin(page, '정상').locator('.thumb').first().click();
  await expect(page.getByRole('region', { name: '선택한 사진' })).toContainText('1장 선택');
  await expect(page.getByRole('button', { name: '삭제', exact: true })).toBeEnabled();
  // 여러 장 옮기기는 서버의 한 번의 이동 요청이다 (사진마다 PATCH하지 않는다)
  const moveRequest = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith('/photos/move'),
  );
  await page.getByRole('button', { name: '→ 불량' }).click();
  expect((await moveRequest).postDataJSON()).toMatchObject({ label: '불량' });
  await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 1장')).toBeVisible();
  await expect(bin(page, '정상').getByText('7장', { exact: true })).toBeVisible();
  await expect(bin(page, '불량').getByText('9장', { exact: true })).toBeVisible();
  const moved = await api<{ counts: { labels: Record<string, number> } }>(
    `/projects/${projectId}/photos?limit=1`,
  );
  expect(moved.counts.labels).toEqual({ 정상: 7, 불량: 9 });
  await expect(page.getByText('+ 이름표 추가')).toBeVisible();
  await shot(page, '2-data');

  // 새로고침해도 사진과 이름표가 서버에서 다시 온다
  await page.reload();
  await expect(bin(page, '불량').getByText('9장', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /다음: 학습/ }).click();

  // 3. 만들기 — 가장 빠른 설정
  await expect(page).toHaveURL(/\/train$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
  const chosen = await pickStrength(page, '빠르게');
  await expect(page.locator('.recap')).not.toContainText('개 전체');
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await expect(page.getByText('수 분 이상 걸릴 수 있습니다')).toBeVisible(); // 긴 학습 안내
  await shot(page, '3-train');
  await resultWhileMoving(page, SCRATCH_MS);
  await expect(page).toHaveURL(/\/result$/);

  // 4. 결과 확인 — 서버의 평가와 같은 숫자
  const project = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const ev = await api<{
    correct: number;
    total: number;
    usedForSelection: boolean;
    mistakes: unknown[];
    evaluationFacts: { defects: number; missed: number; misclassifiedDefects?: number } | null;
  }>(`/projects/${projectId}/models/${project.latestModelId}/results`);
  expect(ev.total).toBeGreaterThan(0);
  const h1 = page.locator('.result-figures .lead');
  // 기준을 적용하기 전의 문장은 놓친 불량이 먼저다. 양품과 불량을 가르는 기준이 없을 때만 정답 수를 쓴다.
  const headline = ev.evaluationFacts?.defects
    ? `검증 불량 ${ev.evaluationFacts.defects}장 중 ${ev.evaluationFacts.missed}장 놓침`
    : `검증 사진 ${ev.total}장 중 ${ev.correct}장 정답`;
  await expect(h1).toContainText(headline);
  const { modelUse } = await api<RoutingForecast>(
    `/projects/${projectId}/models/${project.latestModelId}/routing-forecast`,
  );
  // 작은 평가의 정확도는 감춘다.
  const score = page.locator('.score');
  expect(await score.textContent()).not.toContain('%');
  await expect(score).toContainText(`${ev.correct} / ${ev.total}`);
  if (ev.usedForSelection)
    await expect(page.locator('.advice')).toContainText('시험 성적이 아닙니다');
  await expect(page.locator('.wrong')).toHaveCount(ev.mistakes.length);
  await expect(page.getByText('이름표 의심')).toHaveCount(0);
  await expect(page.locator('.wrong .ph svg')).toHaveCount(0); // 사진 위의 빨간 표시는 없다
  if (modelUse?.code === 'not_usable') {
    const bar = page.locator('.usebar');
    await expect(bar.getByRole('button', { name: '고급 학습으로 다시 학습' })).toBeEnabled();
  } else await expect(await resultInspection(page)).toBeEnabled();

  // 새 사진 한 장 판정 (끌어다 놓기)
  await dropImage(page, 9001, true);
  await expect(page.locator('.vbadge')).toHaveText(/합격|불합격|재검/, { timeout: 30_000 });
  await expect(page.locator('#testres')).toContainText('확신도');
  await shot(page, '4-result');

  // 틀린 사진을 id로 처리: 서버에서 이름표가 옮겨진다. 결과는 학습할 때 고정한 자료의 값이라 숫자는 그대로이고
  // (model-manifests.md), 화면은 숫자가 학습 때 기록이라는 것과 바뀐 것은 다음 학습부터라는 것을 말한다.
  // 놓친 불량은 다른 사람이 확정해야 바뀌므로 과검출 사진이 있을 때만 확인한다 (label-confirmation.spec.ts).
  const relabel = page.getByRole('button', { name: '이름표 바꾸기' }).first();
  if (await relabel.count()) {
    await relabel.click();
    await expect(page.locator('.wrong.fixed')).toHaveCount(1);
    await expect(page.locator('.wrong.fixed')).toContainText('다음 학습에 반영');
    await expect(page.locator('.model-record')).toContainText(
      '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
    );
    await expect(h1).toContainText(headline);
    const after = await api<{ correct: number; total: number }>(
      `/projects/${projectId}/models/${project.latestModelId}/results`,
    );
    expect([after.correct, after.total]).toEqual([ev.correct, ev.total]);
    await shot(page, '4-result-stale');
  }

  // 같은 조건으로 끝난 학습이 생겼으므로, 다시 학습할 때는 서버의 실측으로 예상 시간을 보인다
  // 자동 학습의 예상 시간이 도착하면 위쪽 요약이 한 줄 늘어 아래의 단추가 밀린다. 도착한 뒤에 누른다.
  const whole = chosen
    ? page.waitForResponse((r) => r.url().includes('/training/estimate?automaticRuns='))
    : undefined;
  await page.goto(`/p/${projectId}/train`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습된 모델이 있습니다');
  if (chosen) {
    await whole;
    await page.getByText('학습 방식').click();
    await expect(page.getByRole('radio', { name: '보통' })).toBeChecked();
    // 한 후보만 돌린 '빠르게'의 기록을 후보 둘을 비교하는 '보통'의 시간으로 쓰지 않는다.
    // (앞선 시험이 같은 조건의 후보 둘을 모두 기록했으면 '후보 2개 전체'는 보일 수 있다.)
    await expect(page.locator('.recap')).toContainText(/기록이 없습니다|후보 2개 전체/);
    await expect(async () => {
      await page.getByRole('radio', { name: '빠르게' }).check({ force: true, timeout: 5_000 });
    }).toPass({ timeout: 30_000 });
  }
  await expect(page.locator('.recap')).toContainText(/예상 시간.*[0-9]+(초|분)/);
  await expect(page.locator('.train-details')).toContainText(
    '같은 조건(사진 수·사진 크기·속도·장치)으로 끝난 학습 1번',
  );
  await shot(page, '3-train-estimate');
  await page.goto(`/p/${projectId}/result`);

  // 새로고침과 시작 화면의 "최근 프로젝트"로 되돌아와도 결과 화면이 열린다
  await page.reload();
  await expect(h1).toContainText(headline);
  await page.goto('/');
  const recent = (await resumeRow(page, 'e2e 나사 분류')).locator('.recent-open');
  await expect(recent).toContainText('모델 완성');
  await shot(page, '1-start-with-recent');
  await recent.click();
  await expect(page).toHaveURL(/\/result$/);

  // 서버가 직접 받는 요청에는 토큰이 필요하고, 브라우저는 토큰을 보내지도 받지도 않았다
  expect((await request.get(`${backend()}/api/v2/projects`)).status()).toBe(401);
  expect(leaks).toEqual([]);
  const dist = process.env.MV_E2E_WEB_DIST as string;
  for (const f of readdirSync(join(dist, 'assets')))
    expect(readFileSync(join(dist, 'assets', f), 'utf8').includes(token())).toBe(false);
  expect(errors).toEqual([]);
});

test('만들기를 멈추면 서버가 확인할 때까지 "학습을 중지하는 중"이고, 그다음에 "학습을 중지했습니다"가 된다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const projectId = await startProject(page, 'e2e 멈추기');
  await pickFolder(page, writeFolder(work, 8));
  await expect(bin(page, '불량').getByText('8장', { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await answerNormal(page, '정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();

  // 꼼꼼하게는 최대 네 후보를 비교한다. 실제 후보가 학습 중일 때 탐색을 멈춘다.
  const chosen = await pickStrength(page, '꼼꼼하게');
  const accepted = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/training'),
  );
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const search = (await (await accepted).json()) as SearchJob;
  expect(search).toMatchObject({ automatic: true, maxRuns: chosen ? 4 : 2 });
  const searchPath = `/projects/${projectId}/jobs/${search.id}`;
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await expect
    .poll(
      async () =>
        (await api<SearchJob>(searchPath)).candidates.some(
          (c) => c.state === 'training' && c.progress?.state === 'running',
        ),
      { timeout: 60_000 },
    )
    .toBe(true);

  // 서버가 잰 지난 시간이 보인다 (남은 시간은 서버에 없어 말하지 않는다)
  await expect(page.locator('.timer')).toContainText('경과 시간');
  await expect(page.locator('.timer')).not.toContainText('남음');

  // 새로고침해도 서버의 진행 상태로 같은 화면에 돌아온다
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await shot(page, '3-train-running');

  await page.getByRole('button', { name: '학습 중지' }).click();
  const cancelled = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith(searchPath + '/cancel'),
  );
  await page.getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    /학습을 중지하는 중|학습을 중지했습니다/,
  );
  if (await page.getByRole('heading', { level: 1, name: /학습을 중지하는 중/ }).isVisible()) {
    await expect(page.getByRole('button', { name: '중지하는 중…' })).toBeDisabled();
    await shot(page, '3-train-stopping');
  }
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다', {
    timeout: 60_000,
  });
  // 진행 중 마지막으로 받아 둔 후보의 '대기'나 '학습 중'을 종료 기록으로 재사용하지 않는다.
  // 그릴 회차가 없으면 빈 곡선 칸을 두지 않는다.
  const { series } = await api<TrainingCurves>(
    `/projects/${projectId}/trainings/${search.id}/curves`,
  );
  const panel = page.locator('.curves-panel').first();
  if (series.some((s) => s.points.length > 0 || s.method === 'single_fit')) {
    await expect(panel).toBeVisible();
    if (!series.some((s) => s.points.length > 0)) await panel.locator('summary').first().click();
    const curves = page.getByTestId('training-curves');
    await expect(curves).toBeVisible();
    await expect(curves).not.toContainText(/아직 학습을 시작하지|학습 중에는|기록을 기다리는 중/);
  } else await expect(panel).toHaveCount(0);
  await expect(page.locator('#main')).not.toContainText(/아직 학습을 시작하지|기록을 기다리는 중/);
  await shot(page, '3-train-stopped');

  const response = await cancelled;
  expect(response.ok()).toBe(true);
  expect(await response.json()).toMatchObject({ id: search.id, kind: 'search', state: 'stopping' });
  const stopped = await api<SearchJob>(searchPath);
  expect(stopped.state).toBe('stopped');
  const child = stopped.candidates.find((c) => c.jobId && c.state === 'cancelled');
  expect(child?.progress).toMatchObject({
    state: 'stopped',
    cancel: { exitConfirmed: true, reservationReleased: true },
  });
  expect(stopped.candidates.filter((c) => !c.jobId).every((c) => c.state === 'cancelled')).toBe(
    true,
  );

  // 새로고침해도 멈춘 상태이고 다시 만들 수 있다
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다');
  await expect(page.getByRole('button', { name: '다시 학습' })).toBeEnabled();
  await expect(page.getByText(/이 기능을 도입하기 전에 끝난 학습/)).toHaveCount(0);
  const again = page.getByRole('button', { name: '다시 학습', exact: true });
  await page.route(/\/training(?:\/search)?$/, (route) => route.abort('connectionreset'), {
    times: 4,
  });
  await again.click();
  await expect(page.getByText(/시작되었는지 확인하고 있습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '시작하는 중…', exact: true })).toBeDisabled();
  await expect(
    page.getByRole('alert').filter({ hasText: '접수 여부를 확인하지 못했습니다' }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.getByText('학습을 시작하지 못했습니다', { exact: false })).toHaveCount(0);
  await expect(again).toBeEnabled();
  expect(errors).toEqual([]);
});

/** 폴더를 올려 가장 빠르게 학습하고 결과 화면까지 간다. */
async function trainFast(page: Page, folder: string, normal?: string) {
  test.setTimeout(4 * SCRATCH_MS + 300_000);
  await pickFolder(page, folder);
  await expect(page.getByText(/사진 \d+장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  // 양품/불량 분류는 학습 전에 한 번 묻는다 (빈 값은 종류만 분류)
  if (normal !== undefined) await answerNormal(page, normal);
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, SCRATCH_MS);
  await expect(page).toHaveURL(/\/result$/);
}

/** 서버가 정상으로 아는 이름표가 없으면 합격/불합격 없이 예측한 이름표와 확신도만 보여 준다. */
async function judgeWithoutVerdict(page: Page, projectId: string, labels: string[]) {
  await expect(page.getByTestId('threshold-preview')).toContainText(
    '합격과 불합격은 판정하지 않습니다.',
  );
  await expect(page.getByTestId('threshold-preview')).toContainText(
    '폴더 검사와 실시간 검사에서는 확신도가 60% 미만인 사진을 재검합니다.',
  );
  await expect(page.getByTestId('threshold-preview')).toContainText(
    '단일 사진 판정에서는 재검 기준을 적용하지 않고 예측한 종류와 확신도를 보여 줍니다.',
  );
  await expect(page.locator('.usebar')).not.toContainText('합격 후보도 사람이 확인');
  await dropImage(page, 9101, false);
  await expect(page.locator('.vbadge')).toHaveText(new RegExp(`^(${labels.join('|')})$`), {
    timeout: 30_000,
  });
  await expect(page.locator('#testres')).toContainText('확신도');
  await expect(page.locator('#testres')).not.toContainText(/합격|재검/);
  const project = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const form = new FormData();
  form.append(
    'file',
    new Blob([new Uint8Array(partImage(9101, false))], { type: 'image/png' }),
    'n.png',
  );
  const res = await fetch(
    `${backend()}/api/v2/projects/${projectId}/models/${project.latestModelId}/predict`,
    {
      method: 'POST',
      headers: { 'X-Vision-Token': token() },
      body: form,
    },
  );
  const judged = (await res.json()) as { prediction: string; verdict: string | null };
  expect(res.status).toBe(200);
  expect(judged.verdict).toBeNull();
  expect(labels).toContain(judged.prediction);
}

test('종류 분류: 이름표 셋으로 학습하고, 판정은 예측한 이름표만 보여 준다', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const kinds = ['나사', '너트', '와셔'];
  const projectId = await startProject(page, 'e2e 종류 분류', '종류 분류');
  await trainFast(page, writeFolder(join(work, 'kinds'), 6, kinds));
  await expect(page.locator('.score')).toContainText('/');
  expect((await api<{ variant: string }>(`/projects/${projectId}`)).variant).toBe('kinds');
  await judgeWithoutVerdict(page, projectId, kinds);
  await shot(page, '4-result-kinds');
  await page.goto(`/p/${projectId}/operate/model/package`);
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  const contract = page.getByTestId('package-contract');
  await expect(contract).toContainText('실행 예제는 고른 종류와 확신도를 표시합니다.');
  await expect(contract).not.toContainText(/불량 종류|확신도 기준|자동 합격/);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(`/p/${projectId}/result`);
  const preview = page.getByTestId('threshold-preview');
  await expect(preview).toContainText('합격과 불합격은 판정하지 않습니다.');
  await expect(preview).toHaveCSS('display', 'flex');
  await preview.getByRole('link', { name: '사진과 이름표에서 양품 이름표 확인' }).click();
  const select = page.getByLabel('양품 이름표', { exact: true });
  await expect(select).toBeFocused();
  await select.selectOption({ label: '나사' });
  await page.getByRole('button', { name: '양품 이름표 변경', exact: true }).click();
  await expect(select).toHaveValue('나사');
  await expect(page.locator('#main .eyebrow').first()).toHaveText('양품/불량 분류');
  // 결과 화면은 유형을 따로 적지 않는다. 이제 불량을 놓쳤는지로 판단하고, 종류만 고른다는 안내가 없다.
  await page.goto(`/p/${projectId}/result`);
  await expect(page.getByTestId('decision-strip')).toContainText(
    /놓쳤습니다|놓친 사진이 없습니다|사진이 적어 판단할 수 없습니다/,
  );
  // 판정 기준은 접혀 있다
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  await expect(preview).toBeVisible();
  await expect(preview).not.toContainText('합격과 불합격은 판정하지 않습니다.');
  expect(errors).toEqual([]);
});

test('좋음/나쁨 폴더 이름: 학습·판정이 되고, 판정은 합격/불합격을 말하지 않는다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const projectId = await startProject(page, 'e2e 좋음나쁨 폴더');
  await expect(page.locator('.eyebrow').first()).toHaveText('양품/불량 분류');
  await trainFast(page, writeFolder(join(work, 'goodbad'), 8, ['좋음', '나쁨']), '');
  expect((await api<{ variant: string }>(`/projects/${projectId}`)).variant).toBe('goodbad');
  await judgeWithoutVerdict(page, projectId, ['좋음', '나쁨']);
  await shot(page, '4-result-goodbad-names');
  // 최초 선택은 양품/불량 분류다. 양품 이름표가 없으면 실제 판정은 종류 분류다.
  const current = () =>
    api<{ variant: string; normalLabel: string | null; classificationMode: string }>(
      `/projects/${projectId}`,
    );
  expect(await current()).toMatchObject({
    variant: 'goodbad',
    normalLabel: null,
    classificationMode: 'sorting',
  });
  await page.goto('/');
  const recent = (await resumeRow(page, 'e2e 좋음나쁨 폴더')).locator('.recent-open');
  await expect(recent).toContainText('종류 분류');
  await expect(recent).not.toContainText('양품/불량 분류');
  await page.goto(`/p/${projectId}/data`);
  const select = page.getByLabel('양품 이름표', { exact: true });
  await select.selectOption('좋음');
  const dialog = page.getByRole('alertdialog', { name: '양품 이름표를 변경하시겠습니까?' });
  await expect(dialog).toContainText('지정 안 함에서');
  expect((await current()).normalLabel).toBeNull();
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(select).toHaveValue('');
  await select.selectOption('좋음');
  await dialog.getByRole('button', { name: '양품 이름표 변경', exact: true }).click();
  await expect(select).toHaveValue('좋음');
  expect((await current()).normalLabel).toBe('좋음');
  expect(errors).toEqual([]);
});

test('사진 빼기·중복 정리·이름표 만들기·이름 바꾸기·지우기가 서버에 반영된다', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const projectId = await startProject(page, 'e2e 사진 관리');
  await pickFolder(page, writeFolder(join(work, 'manage'), 6, ['정상', '불량'], true));
  await expect(page.getByText(/사진 13장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  const counts = () =>
    api<{ counts: { total: number; labels: Record<string, number> } }>(
      `/projects/${projectId}/photos?limit=1`,
    ).then((r) => r.counts);

  // 중복: 같은 바이트의 사진은 "중복"으로 표시되고, 한꺼번에 하나만 남길 수 있다
  await expect(page.getByText('중복 사진 1쌍')).toBeVisible();
  await expect(bin(page, '정상').getByText('7장', { exact: true })).toBeVisible();
  await shot(page, '2-data-duplicates');
  await page.setViewportSize({ width: 1366, height: 768 });
  const shortcut = page.locator('.footdock').getByRole('button', { name: '중복 확인' });
  await expect(page.locator('.footdock')).toContainText('중복 1쌍');
  await expect(shortcut).toBeInViewport({ ratio: 1 });
  await shortcut.click();
  await page.getByRole('button', { name: '사본 1장 삭제' }).click();
  const duplicateDialog = page.getByRole('alertdialog');
  await expect(duplicateDialog).toContainText('복구할 수 없습니다');
  await duplicateDialog.getByRole('button', { name: '취소' }).click();
  expect((await counts()).labels).toEqual({ 정상: 7, 불량: 6 });
  await page.getByRole('button', { name: '사본 1장 삭제' }).click();
  await duplicateDialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(page.getByText('중복 사진 1장을 삭제했습니다.')).toBeVisible();
  await expect(bin(page, '정상').getByText('6장', { exact: true })).toBeVisible();
  expect((await counts()).labels).toEqual({ 정상: 6, 불량: 6 });

  // 사진 한 장 빼기
  await bin(page, '불량').locator('.thumb').first().click();
  await page.getByRole('button', { name: '삭제', exact: true }).click();
  // 서버에서 영구히 지우므로 먼저 묻는다
  const removeDialog = page.getByRole('alertdialog');
  await expect(removeDialog).toContainText('복구할 수 없습니다');
  await removeDialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(page.getByText('사진 1장을 삭제했습니다.')).toBeVisible();
  await expect(bin(page, '불량').getByText('5장', { exact: true })).toBeVisible();
  expect(await counts()).toMatchObject({ total: 11, labels: { 정상: 6, 불량: 5 } });

  // 빈 이름표 만들기 → 이름 바꾸기 → 같은 이름은 거절 → 지우기
  await page.getByText('+ 이름표 추가').click();
  await page.getByLabel('새 이름표 이름').fill('재검');
  await page.getByRole('button', { name: '추가', exact: true }).click();
  await expect(bin(page, '재검')).toBeVisible();
  expect((await counts()).labels).toEqual({ 정상: 6, 불량: 5, 재검: 0 });
  await page.getByRole('button', { name: "'재검' 이름 변경" }).click();
  await page.getByLabel("'재검'의 새 이름").fill('정상');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText(/이미 있|같은 이름/).first()).toBeVisible();
  await page.getByLabel("'재검'의 새 이름").fill('보류');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText("'재검' 이름표를 '보류'로 변경했습니다.")).toBeVisible();
  await expect(bin(page, '보류')).toBeVisible();
  // 사진이 있는 이름표도 이름을 바꿀 수 있고 사진은 그대로다
  await page.getByRole('button', { name: "'불량' 이름 변경" }).click();
  await page.getByLabel("'불량'의 새 이름").fill('결함');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(bin(page, '결함').getByText('5장', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: "'결함' 삭제" })).toHaveCount(0); // 사진이 있으면 지울 수 없다
  await shot(page, '2-data-labels');
  await page.getByRole('button', { name: "'보류' 삭제" }).click();
  await expect(page.getByText("'보류' 이름표를 삭제했습니다.")).toBeVisible();
  await expect(bin(page, '보류')).toHaveCount(0);
  expect((await counts()).labels).toEqual({ 정상: 6, 결함: 5 });

  // 새로고침해도 서버의 상태다
  await page.reload();
  await expect(bin(page, '결함').getByText('5장', { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test('양품 이름표를 저장하는 동안 학습으로 넘어가지 않고 다른 창의 설정을 덮어쓰지 않는다', async ({
  page,
  request,
}) => {
  const project = await startProject(page, '양품 이름표 동시 설정');
  const path = '/api/v2/projects/' + project;
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  let attempts = 0;
  await page.route('**' + path, async (route) => {
    if (route.request().method() === 'PATCH') {
      attempts += 1;
      await delayed;
    }
    await route.continue();
  });
  const saving = page.waitForRequest((r) => r.method() === 'PATCH' && r.url().endsWith(path));
  const next = page.getByRole('button', { name: '다음: 학습' });
  const question = page.getByRole('group', { name: /^어느 이름표가 양품입니까/ });
  try {
    await pickFolder(page, writeFolder(join(work, 'normal-conflict'), 6));
    await question.getByRole('button', { name: '정상 · 6장' }).click();
    const first = await saving;
    expect(first.postDataJSON()).toMatchObject({ normalLabel: '정상' });
    await expect(next).toBeDisabled();
    await expect(page.getByText('양품 이름표를 저장하고 있습니다.')).toBeVisible();
    // 다른 창은 자기가 읽은 설정 번호로 저장한다. 번호가 없는 저장은 서버가 거절한다.
    const blind = await request.patch(path, { data: { normalLabel: '불량' } });
    expect(blind.status()).toBe(409);
    const seen = (await request.get(path)).headers()['etag']!;
    const other = await request.patch(path, {
      data: { normalLabel: '불량' },
      headers: { 'If-Match': seen },
    });
    expect(other.ok()).toBe(true);
  } finally {
    release();
  }
  await expect(
    page.getByRole('alert').filter({
      hasText: '다른 곳에서 프로젝트 설정을 변경했습니다. 양품 이름표를 다시 확인하십시오.',
    }),
  ).toBeVisible();
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('불량');
  await expect(next).toBeEnabled();
  expect(attempts).toBe(1);
  expect(await api('/projects/' + project)).toMatchObject({ normalLabel: '불량' });
});

test('양품 이름표: 이름은 제안만 하고, 확인하면 저장하며, 바꾸거나 지울 수 있다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 양품 이름표');
  // 가져오기 직후 막대가 뒤늦게 나타나는 첫 프레임도 확인한다.
  const gaps = await page.evaluateHandle(() => {
    const samples: number[] = [];
    const end = performance.now() + 60_000;
    function read() {
      const toast = document.querySelector('.toast')?.getBoundingClientRect();
      const dock = document.querySelector('.footdock')?.getBoundingClientRect();
      if (toast && dock && dock.bottom >= window.innerHeight - 4)
        samples.push(dock.top - toast.bottom);
      if (samples.length < 8 && performance.now() < end) requestAnimationFrame(read);
    }
    requestAnimationFrame(read);
    return samples;
  });
  await pickFolder(page, writeFolder(join(work, 'normal'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await expect.poll(() => gaps.evaluate((list) => list.length)).toBe(8);
  expect(await gaps.evaluate((list) => Math.min(...list))).toBeGreaterThanOrEqual(8);
  const normalOf = async () =>
    (await api<{ normalLabel: string | null }>(`/projects/${projectId}`)).normalLabel;

  // 폴더 이름 '정상'을 제안하지만 확인하기 전에는 저장하지 않는다
  const select = page.getByLabel('양품 이름표', { exact: true });
  await expect(page.getByText(/이름으로 보아 ‘정상’을 제안합니다/)).toBeVisible();
  await expect(select).toHaveCount(0);
  expect(await normalOf()).toBeNull();
  await answerNormal(page, '정상');
  await expect(select).toHaveValue('정상');
  await expect.poll(normalOf).toBe('정상');
  // 답한 뒤에는 묻는 말과 제안이 없어지고 이름표를 바꾸는 한 줄만 남는다
  await expect(page.locator('.normalbox.answered').getByLabel('양품 이름표')).toHaveValue('정상');
  await expect(page.getByText(/이름으로 보아|어느 이름표가 양품입니까/)).toHaveCount(0);
  await openFind(page);
  await expect(page.getByLabel('사진 이름 검색')).toHaveAttribute('placeholder', '사진 이름 일부');
  // 양품 이름표가 있으니 이름표에 의미 색이 적용된다
  await expect(bin(page, '정상').locator('.tag.ok')).toBeVisible();
  await expect(bin(page, '불량').locator('.tag.bad')).toBeVisible();
  await shot(page, '2-data-normal-label');

  // 다른 이름표로 바꾼다
  await select.selectOption('불량');
  await expect.poll(normalOf).toBe('불량');
  await expect(select).toHaveValue('불량');
  await expect(bin(page, '불량').locator('.tag.ok')).toBeVisible();
  await expect(bin(page, '정상').locator('.tag.bad')).toBeVisible();

  // 지정 안 함: 색이 사라지고, 새로고침해도 자동으로 다시 지정하지 않는다
  await select.selectOption('');
  await expect.poll(normalOf).toBeNull();
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('');
  expect(await normalOf()).toBeNull();
});

test('종류 분류: 양품 이름표를 묻지 않고 이름표에 색을 쓰지 않는다', async ({ page }) => {
  const id = await startProject(page, 'e2e 색 없음', '종류 분류');
  await pickFolder(page, writeFolder(join(work, 'nocolor'), 6, ['나사', '너트']));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveCount(0);
  await expect(bin(page, '나사').locator('.tag')).toBeVisible();
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
  await page.goto(`/p/${id}/settings`);
  await page.getByText('양품·불량 분류를 위한 기준 설정').click();
  await expect(page.getByText(/아래 기준을 바꿔도 종류 분류는 그대로입니다/)).toBeVisible();
  await page.getByRole('link', { name: '사진과 이름표에서 양품 이름표 확인' }).click();
  const select = page.getByLabel('양품 이름표', { exact: true });
  await expect(select).toBeFocused();
  await expect(select).toHaveValue('');
  await select.selectOption({ label: '너트' });
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('다른 종류는 모두 불량으로 봅니다');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(select).toHaveValue('');
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
  await select.selectOption({ label: '너트' });
  await dialog.getByRole('button', { name: '양품 이름표 변경' }).click();
  await expect(select).toHaveValue('너트');
  await page.goto(`/p/${id}/data`);
  await expect(select).toHaveValue('너트');
  await expect(bin(page, '나사').locator('.tag.bad')).toBeVisible();
  await expect(bin(page, '너트').locator('.tag.ok')).toBeVisible();
  await select.selectOption('');
  await dialog.getByRole('button', { name: '양품 이름표 변경' }).click();
  await expect(select).toHaveCount(0);
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
});

test('프로젝트 이름 바꾸기와 삭제: 삭제는 영구 삭제를 분명히 말하고 서버에서 지운다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 지울 프로젝트');
  await pickFolder(page, writeFolder(join(work, 'delete'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await page.goto('/');
  const row = await resumeRow(page, 'e2e 지울 프로젝트');

  // 이름 바꾸기
  await row.getByRole('button', { name: "'e2e 지울 프로젝트' 더보기" }).click();
  await page.getByRole('menuitem', { name: '이름 변경' }).click();
  await page.getByLabel("'e2e 지울 프로젝트'의 새 이름").fill('e2e 새 이름');
  // 오늘의 확인 줄 단추는 프로젝트 이름을 담는다: 다른 시험의 '저장 되돌리기' 프로젝트가 있어도 이 단추만 고른다
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText("프로젝트 이름을 'e2e 새 이름'으로 변경했습니다.")).toBeVisible();
  expect((await api<{ name: string }>(`/projects/${projectId}`)).name).toBe('e2e 새 이름');

  // 삭제: 확인 대화박스가 사진과 모델이 영구히 지워진다고 말한다. 취소하면 그대로다.
  await page.getByRole('button', { name: "'e2e 새 이름' 더보기" }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(
    '사진과 모델이 서버에서 영구적으로 삭제되며 복구할 수 없습니다',
  );
  await shot(page, '1-start-delete-confirm');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(dialog).toHaveCount(0);
  expect((await api<{ name: string }>(`/projects/${projectId}`)).name).toBe('e2e 새 이름');

  await page.getByRole('button', { name: "'e2e 새 이름' 더보기" }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(
    page.getByText("프로젝트 'e2e 새 이름'을 삭제했습니다. (사진 12장, 모델 0개)"),
  ).toBeVisible();
  await expect(page.locator('.recent-row', { hasText: 'e2e 새 이름' })).toHaveCount(0);
  const gone = await fetch(`${backend()}/api/v2/projects/${projectId}`, {
    headers: { 'X-Vision-Token': token() },
  });
  expect(gone.status).toBe(404);
});

// route.fetch()로 경로에서 읽은 파일을 중계하면 본문이 달라져 서버가 422로 거절할 수 있다.
// 브라우저가 그대로 보내고, 서버에서 실제로 응답한 뒤에만 연결을 끊는다.
async function loseImportResponse(page: Page, loseReceipt: boolean) {
  const projectId = await startProject(page, 'e2e 재전송');
  const prefix = `/api/v2/projects/${projectId}`;
  const session = await page.context().newCDPSession(page);
  const keys: string[] = [];
  const lost: number[] = [];
  let jobId: string | null = null;
  page.on('request', (request) => {
    if (isImport(new URL(request.url()))) keys.push(request.headers()['idempotency-key'] ?? '');
  });
  session.on('Fetch.requestPaused', async ({ request, requestId, responseStatusCode }) => {
    const url = new URL(request.url);
    const upload = isImport(url) && !lost.length;
    const receipt = loseReceipt && lost.length === 1 && url.pathname === `${prefix}/jobs/${jobId}`;
    if (upload || receipt) {
      if (upload) jobId = url.searchParams.get('jobId');
      lost.push(responseStatusCode ?? 0);
      await session.send('Fetch.failRequest', { requestId, errorReason: 'ConnectionReset' });
    } else {
      await session.send('Fetch.continueResponse', { requestId });
    }
  });
  try {
    await session.send('Fetch.enable', {
      patterns: ['imports?jobId=*', 'jobs/*'].map((path) => ({
        urlPattern: `*${prefix}/${path}`,
        requestStage: 'Response' as const,
      })),
    });
    const [replay] = await Promise.all([
      loseReceipt ? page.waitForResponse((res) => isImport(new URL(res.url()))) : undefined,
      pickFolder(page, writeFolder(join(work, 'idem'), 6)),
      expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 }),
    ]);
    expect(jobId).toBeTruthy();
    expect(lost).toEqual(loseReceipt ? [202, 200] : [202]);
    if (replay) {
      expect(replay.status()).toBe(202);
      expect(await replay.json()).toMatchObject({ id: jobId, idempotentReplay: true });
    }
  } finally {
    await session.detach();
  }
  const server = await api<{ counts: { total: number }; duplicateCount: number }>(
    `/projects/${projectId}/photos?limit=1`,
  );
  expect(server.counts.total).toBe(12);
  expect(server.duplicateCount).toBe(0);
  return keys;
}

test('가져오기: 드롭 한 번에 키 하나, 응답을 못 받아 다시 보내도 사진이 두 번 들어가지 않는다', async ({
  page,
}) => {
  const keys = await loseImportResponse(page, true);
  expect(keys).toHaveLength(2);
  expect(keys[0]).toMatch(/^imp-/);
  expect(keys[1]).toBe(keys[0]);
});

test('가져오기: 응답이 끊겨도 서버에서 완료를 확인하면 사진을 다시 보내지 않는다', async ({
  page,
}) => {
  const keys = await loseImportResponse(page, false);
  expect(keys).toHaveLength(1);
  expect(keys[0]).toMatch(/^imp-/);
});

test('큰 폴더: 묶음으로 나눠 올리며 진행을 보이고, 실패한 묶음만 다시 보내며, 칸은 나눠 그린다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 큰 폴더');
  const folder = writeFolder(join(work, 'big'), 65); // 130장 → 25장씩 6묶음
  const keys: string[] = [];
  let failures = 0;
  await page.route(isImport, async (route) => {
    const key = route.request().headers()['idempotency-key'] ?? '';
    keys.push(key);
    // 두 번째 묶음은 재시도까지 모두 연결이 끊긴다 → 그 25장만 실패로 남는다
    if (key.endsWith('.1') && failures < 3) {
      failures += 1;
      await route.abort('failed');
      return;
    }
    await route.continue();
  });
  await pickFolder(page, folder);
  const panel = page.getByRole('region', { name: '사진 업로드' });
  await expect(panel).toContainText(/\d+ \/ 130장/);
  await expect(page.getByText('105장 추가 완료 · 25장 전송 실패')).toBeVisible({ timeout: 60_000 });
  // 다시 보내기는 결과 한 줄 바로 아래, 파일마다의 이유는 '실패한 파일 보기'를 펼치면 보인다
  const failedList = page.locator('details', { hasText: '실패한 파일 보기' });
  await expect(failedList.locator('.upload-list li').first()).toBeHidden();
  await failedList.locator('summary').click();
  await expect(failedList.locator('.upload-list li').first()).toBeVisible();
  await expect(page.getByText('사진 105장을 가져왔습니다.')).toHaveCount(0);
  await expect(failedList.locator('.upload-list li').nth(9)).toBeInViewport({ ratio: 1 });
  await failedList.getByRole('button', { name: '마지막', exact: true }).click();
  await expect(failedList).toContainText('21–25 / 25개');
  await expect(failedList.locator('.upload-list li')).toHaveCount(5);
  await failedList.getByRole('button', { name: '처음', exact: true }).click();
  await expect(failedList).toContainText('1–10 / 25개');
  const batches = new Set(keys.map((k) => k.replace(/\.\d+$/, '')));
  expect(batches.size).toBe(1); // 드롭 하나에 키 하나
  expect(new Set(keys.map((k) => /\.(\d+)$/.exec(k)?.[1]))).toEqual(
    new Set(['0', '1', '2', '3', '4', '5']),
  );
  await page.getByRole('button', { name: '실패한 25장 다시 보내기' }).click();
  await expect(page.getByText(/사진 25장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  const server = await api<{ counts: { total: number; labels: Record<string, number> } }>(
    `/projects/${projectId}/photos?limit=1`,
  );
  expect(server.counts.total).toBe(130);
  expect(server.counts.labels).toEqual({ 정상: 65, 불량: 65 }); // 다시 보낸 파일도 처음 이름표로

  // 칸은 처음 60장만 그리고, 수는 언제나 보인다
  await expect(bin(page, '정상').locator('.count')).toHaveText('65장');
  await expect(bin(page, '정상').locator('button.thumb')).toHaveCount(60);
  await expect(bin(page, '정상')).toContainText('65장 중 60장 표시');
  await bin(page, '정상').getByRole('button', { name: '5장 더 보기' }).click();
  await expect(bin(page, '정상').locator('button.thumb')).toHaveCount(65);
  // 칸 전체 선택은 그리지 않은 사진까지 고른다, 이동은 진행을 보인다
  await page.getByRole('button', { name: "'불량' 칸 사진 전체 선택" }).click();
  await expect(page.getByRole('region', { name: '선택한 사진' })).toContainText('65장 선택');
  await page.getByRole('button', { name: '선택 해제', exact: true }).last().click();
  await expect(page.getByRole('region', { name: '선택한 사진' })).toHaveCount(0);
});

for (const beforeBoard of [false, true]) {
  test(`전송 실패 목록을 연 채 사진 칸을 ${beforeBoard ? '읽는 중에' : '읽은 뒤에'} 실패한 묶음만 다시 보낸다`, async ({
    page,
  }) => {
    const projectId = await startProject(page, '폴더 전송 결과');
    const folder = writeFolder(join(work, beforeBoard ? 'early' : 'late'), 30);
    const sent: string[] = [];
    await page.route(isImport, async (route) => {
      const key = route.request().headers()['idempotency-key'] ?? '';
      if (key.endsWith('.1')) return route.abort('failed');
      sent.push(key);
      await route.continue();
    });
    let release!: () => void;
    const hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    const photos = (url: URL) => url.pathname.endsWith(`/${projectId}/photos`);
    await page.route(photos, async (route) => {
      await hold;
      await route.continue().catch(() => undefined);
    });
    const result = page.getByText('35장 추가 완료 · 25장 전송 실패');
    const list = page.locator('details', { hasText: '실패한 파일 보기' });
    const retry = page.getByRole('button', { name: '실패한 25장 다시 보내기' });
    try {
      const loading = page.waitForRequest((request) => photos(new URL(request.url())));
      await pickFolder(page, folder);
      await expect(result).toBeVisible({ timeout: 60_000 });
      await loading;
      await expect(bin(page, '정상')).toHaveCount(0);
      await list.locator('summary').click();
      await list.getByRole('button', { name: '마지막', exact: true }).click();
      const first = list.getByRole('button', { name: '처음', exact: true });
      await first.focus();
      await expect(list).toContainText('21–25 / 25개');
      if (!beforeBoard) {
        const position = await first.boundingBox();
        expect(position).not.toBeNull();
        release();
        await expect(bin(page, '정상')).toBeVisible();
        await expect(result).toBeVisible();
        await expect(first).toBeFocused();
        expect(await first.boundingBox()).toEqual(position);
        await expect(list.locator('li')).toHaveCount(5);
        await page.keyboard.press('Enter');
        await expect(list).toContainText('1–10 / 25개');
      }
      await retry.click();
      await expect(page.getByText(/사진 25장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    } finally {
      release();
    }
    await expect(list).toHaveCount(0);
    await expect(retry).toHaveCount(0);
    expect(sent).toHaveLength(3);
    expect(sent[2]).toMatch(/\.0$/);
    expect(sent[2]).not.toBe(sent[0]);
    for (const label of ['정상', '불량'])
      await expect(bin(page, label).locator('.count')).toHaveText('30장');
    const { counts } = await api<{ counts: { total: number; labels: Record<string, number> } }>(
      `/projects/${projectId}/photos?limit=1`,
    );
    expect(counts.total).toBe(60);
    expect(counts.labels).toEqual({ 정상: 30, 불량: 30 });
  });
}

test('업로드 취소: 지금 묶음을 끊고, 이미 들어간 사진 수를 서버 기준으로 말한다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 업로드 취소');
  let posts = 0;
  const cancels: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/cancel')) cancels.push(r.url());
  });
  await page.route(isImport, async (route) => {
    posts += 1;
    if (posts === 2) await new Promise((r) => setTimeout(r, 4000)); // 두 번째 묶음은 느리다
    await route.continue().catch(() => undefined);
  });
  await pickFolder(page, writeFolder(join(work, 'cancel'), 40));
  const panel = page.getByRole('region', { name: '사진 업로드' });
  await expect(panel).toContainText(/2[5-9] \/ 80장|[3-4]\d \/ 80장/, { timeout: 30_000 });
  await panel.getByRole('button', { name: '업로드 취소' }).click();
  await expect(page.getByText('업로드를 취소했습니다.')).toBeVisible({ timeout: 30_000 });
  const server = await api<{ counts: { total: number } }>(`/projects/${projectId}/photos?limit=1`);
  await expect(
    page.getByText(`취소 전에 올라간 사진 ${server.counts.total}장은 프로젝트에 남아 있습니다.`),
  ).toBeVisible();
  expect(server.counts.total).toBeLessThan(80);
  // 서버에 지금 묶음의 중지를 요청했다 (브라우저가 사진 수 차이로 짐작하지 않는다)
  expect(cancels.length).toBeGreaterThan(0);
});

test('엔진이 설정되지 않은 서버의 503은 관리자에게 문의하라는 문장으로 보여 준다', async ({
  page,
}) => {
  // 이 서버는 엔진이 있으므로 같은 상태 코드와 본문 모양으로 응답을 대신한다 (백엔드 시험이 실제 문장을 확인한다).
  const message = '서버에 학습 환경(MODU_GETITUNE_PYTHON)을 설정하십시오.';
  await startProject(page, 'e2e 엔진 없음');
  await pickFolder(page, writeFolder(join(work, 'noengine'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await answerNormal(page, '정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.route('**/api/v2/projects/*/training', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ code: 'engine_unavailable', message }),
    }),
  );
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('학습을 시작하지 못했습니다');
  await expect(alert).toContainText(
    '서버에 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
  );
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
});

test('불량 위치 검출: 사진 올리기에 섞인 박스 파일은 건너뛰고, 박스를 가져오는 길을 알린다', async ({
  page,
}) => {
  // 이름표가 있는 폴더를 고른 뒤 사진만 선택하면 이름표 파일은 제외하고 원래 안내를 보인다.
  const folder = mkdtempSync(join(tmpdir(), 'mv-det-labelme-'));
  for (const i of [0, 1]) {
    writeFileSync(join(folder, `box-${i}.png`), partImage(i, true));
    writeFileSync(
      join(folder, `box-${i}.json`),
      JSON.stringify({ imagePath: `box-${i}.png`, shapes: [] }),
    );
  }
  await startProject(page, 'e2e 박스 파일 안내', '불량 위치 검출');
  await pickFolder(page, folder);
  await expect(page.getByRole('radio', { name: 'LabelMe', exact: true })).toBeChecked();
  await page.getByRole('button', { name: '사진만 가져오기', exact: true }).click();
  const notice = page.locator('.upload.warn');
  await expect(notice).toContainText('가져오지 않은 파일 2개');
  await expect(notice).toContainText(
    '도구 → 이름표 가져오기에서 같은 폴더를 골라 사진과 박스를 함께 가져오십시오.',
  );
  await page.getByRole('button', { name: '도구', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: '이름표 가져오기' })).toBeVisible();
  rmSync(folder, { recursive: true, force: true });
});

test('불량 위치 검출: 실제 사진의 박스와 충돌을 확인하고 학습·검증·판정한다', async ({
  page,
  request,
}) => {
  // 학습은 210초 안에 끝나야 하고, 바쁜 서버에서 진행 중일 때만 그 4배까지 기다린다 (resultWhileMoving).
  test.setTimeout(1_020_000);
  await page.goto('/');
  await chooseTask(page, '불량 위치 검출');
  await shot(page, 'detection-1-start');
  const id = await startProject(page, 'e2e 불량 위치', '불량 위치 검출');
  const read = () =>
    api<{ items: DetectionPhoto[]; counts: DetectionCounts }>(`/projects/${id}/photos`);
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const samples = Array.from({ length: 12 }, (_, i) => ({
    name: `part-${String(i).padStart(2, '0')}.png`,
    mimeType: 'image/png',
    buffer: png(
      320 + i,
      (x, y) => {
        if (i < 8 && x > 80 && x < 145 && y > 45 && y < 67) return [55, 43, 40];
        const n = (x * 7 + y * 11 + i * 13) % 12;
        return Math.hypot(x - 145, y - 80) < 72
          ? [150 + n, 155 + n, 157 + n]
          : [224 + n, 225 + n, 223 + n];
      },
      160,
    ),
  }));

  // 박스가 있는 폴더(COCO·YOLO·LabelMe)는 이름표 가져오기로 들어온다: 빈 화면에 입구 단추 하나, 형식 이름은 누른 뒤에
  await expect(button('박스가 있는 폴더 가져오기')).toBeVisible();
  await expect(page.getByText(/제공하지 않습니다/)).toHaveCount(0);
  await expect(
    page.getByText(/10장 이상 확인하고 그중 한 장 이상에 불량 박스를 그려야 합니다/),
  ).toBeVisible();
  await shot(page, 'detection-2-empty');
  const files = page.waitForEvent('filechooser');
  await button('사진 선택').click();
  await (await files).setFiles(samples);
  await expect(page.getByText('학습하려면 사진을 10장 이상 확인해야 합니다.')).toBeVisible();
  const stage = page.locator('.stage');
  const strip = page.locator('.strip .thumb');
  await expect(strip).toHaveCount(12);
  await expect(strip.first().locator('img')).toHaveAttribute('src', /thumbnail/);
  // 편집기의 사진은 사진 보기(확대) 층에 있다: 섬네일이 아니라 서버의 원본이나 긴 변 2048 미리 보기다
  await expect(page.locator('.zs-content img.zs-photo').first()).toHaveAttribute(
    'src',
    /\/(original|preview\?size=2048)/,
  );
  const addClass = async (name: string) => {
    await button('불량 종류 추가').click();
    await page.getByLabel('불량 종류 이름').fill(name);
    await button('저장').click();
    await expect(button(name)).toBeVisible();
  };
  // 불량 종류가 없으면 끌어도 박스가 생기지 않으므로, 먼저 불량 종류를 만들라고 말한다
  const boxHint = page.locator('li.dashed');
  await expect(boxHint).toContainText("먼저 '불량 종류 추가'로 불량 종류를 만드십시오.");
  await addClass('임시');
  await expect(boxHint).toContainText('사진 위에서 끌어 박스를 그리거나');
  await button('불량 종류 이름 바꾸기').click();
  await page.getByLabel('불량 종류 이름').fill('긁힘');
  await button('저장').click();
  await expect(button('긁힘')).toBeVisible();
  await addClass('찍힘');
  await button('찍힘').click();
  await button('불량 종류 삭제').click();
  await expect(button('찍힘')).toHaveCount(0);

  for (let i = 0; i < 10; i++) {
    // 사진이 화면에 나온 뒤 0.4초가 지나기 전의 누름과 0.5초 안의 두 번째 클릭은 받지 않는다.
    await expect(stage).toHaveAccessibleName(new RegExp('^' + samples[i]!.name));
    await expect(stage).toHaveAttribute('aria-busy', 'false');
    await page.waitForTimeout(800);
    await button('불량 없음').click();
    await expect(page.getByText(`확인한 사진 ${i + 1} / 12`)).toBeVisible();
  }
  await expect(
    page.getByText('학습하려면 확인한 사진 중 불량 박스가 있는 사진이 한 장 이상 필요합니다.'),
  ).toBeVisible();
  await expect(button('다음: 학습')).toBeDisabled();
  await expect(button('학습')).toBeDisabled();

  await expect(
    page.getByText('10번 사진을 불량 없음으로 표시했습니다.', { exact: true }),
  ).toBeVisible();
  const draw = async (index: number) => {
    const name = samples[index]!.name;
    await page.getByRole('button', { name: new RegExp('^' + name) }).click();
    await expect(stage).toHaveAccessibleName(new RegExp('^' + name));
    // 편집기는 사진을 불러오는 동안 끌기를 받지 않는다
    await expect(stage).toHaveAttribute('aria-busy', 'false');
    await stage.scrollIntoViewIfNeeded();
    const b = (await stage.boundingBox())!;
    await page.mouse.move(b.x + b.width * 0.24, b.y + b.height * 0.26);
    await page.mouse.down();
    await page.mouse.move(b.x + b.width * 0.47, b.y + b.height * 0.44, { steps: 6 });
    await page.mouse.up();
    await expect(page.locator('.boxlist')).toContainText('1. 긁힘');
    // 저장은 마지막 변경 뒤 잠시 뒤에 묶어 보낸다: 저장됨이 보일 때까지 기다린다
    await expect(page.locator('.save-line')).toContainText('저장됨');
  };
  await draw(0);
  await expect(button('학습')).toBeEnabled();
  const first = (await read()).items.find((p) => p.name === samples[0]!.name)!;
  expect(first.boxes[0]!.x).toBeCloseTo(first.width * 0.24, 0);

  // Another client commits a different rectangle against the same revision.
  const original = first.boxes[0]!;
  const conflict = await request.put(
    `${backend()}/api/v2/projects/${id}/photos/${first.id}/annotation`,
    {
      headers: { 'X-Vision-Token': token() },
      data: { revision: first.revision, reviewed: true, boxes: [{ ...original, x: 16 }] },
    },
  );
  expect(conflict.ok()).toBeTruthy();
  await stage.getByRole('button', { name: /긁힘 박스/ }).click();
  await stage.getByRole('button', { name: /긁힘 박스/ }).press('ArrowRight');
  await expect(page.getByRole('alert')).toContainText('최신 박스를 불러왔습니다');
  const originalStageWidth = (await stage.boundingBox())!.width;
  await page.setViewportSize({ width: 1090, height: 820 });
  const box = stage.getByRole('button', { name: /긁힘 박스/ });
  await expect(box).toHaveCSS('left', /px/);
  // 화면이 바뀐 뒤에 무대와 박스를 같은 그림에서 잰다. 따로 읽으면 이전 무대의 좌표를 새 너비로 나눌 수 있다.
  await expect.poll(async () => (await stage.boundingBox())!.width).not.toBe(originalStageWidth);
  const { offset, shown } = await box.evaluate((el) => {
    const image = el.closest('.stage')!.getBoundingClientRect();
    return { offset: el.getBoundingClientRect().x - image.x, shown: image.width };
  });
  expect(offset / shown).toBeCloseTo(16 / first.width, 2);
  // 화살표 한 번은 화면 1 px (원본 픽셀로는 사진 너비 / 화면 너비)
  await box.press('ArrowRight');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect
    .poll(async () => (await read()).items.find((p) => p.id === first.id)!.boxes[0]!.x)
    .toBeCloseTo(16 + first.width / shown, 1);
  const drag = async (from: { x: number; y: number }, dx: number, dy: number) => {
    const saved = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().endsWith('/annotation'),
    );
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(from.x + dx, from.y + dy, { steps: 4 });
    await page.mouse.up();
    expect((await saved).ok()).toBeTruthy();
    await expect(page.locator('.save-line')).toContainText('저장됨');
  };
  const beforeMove = (await box.boundingBox())!;
  await drag(
    { x: beforeMove.x + beforeMove.width / 2, y: beforeMove.y + beforeMove.height / 2 },
    25,
    10,
  );
  const afterMove = (await box.boundingBox())!;
  expect(afterMove.x - beforeMove.x).toBeCloseTo(25, 0);
  expect(afterMove.y - beforeMove.y).toBeCloseTo(10, 0);
  const handle = (await box.locator('.resize-handle').boundingBox())!;
  await drag({ x: handle.x + handle.width / 2, y: handle.y + handle.height / 2 }, 15, 8);
  const afterResize = (await box.boundingBox())!;
  expect(afterResize.width - afterMove.width).toBeCloseTo(15, 0);
  expect(afterResize.height - afterMove.height).toBeCloseTo(8, 0);
  await page.setViewportSize({ width: 1280, height: 860 });

  for (let i = 1; i < 8; i++) await draw(i);
  for (const name of samples.slice(10).map((s) => s.name)) {
    await page.getByRole('button', { name, exact: true }).click();
    await expect(stage).toHaveAccessibleName(new RegExp('^' + name));
    await expect(stage).toHaveAttribute('aria-busy', 'false');
    await waitForMarks(page); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
    await waitForSeen(page);
    await button('불량 없음').click();
    await expect(page.getByRole('button', { name: `${name}, 확인됨`, exact: true })).toBeVisible();
  }
  await page.getByRole('button', { name: /part-02.png/ }).click();
  await addClass('찍힘');
  await stage.getByRole('button', { name: /긁힘 박스/ }).click();
  await button('찍힘').click();
  await expect(page.locator('.boxlist')).toContainText('1. 찍힘');
  await button('긁힘').click();
  await expect(page.locator('.boxlist')).toContainText('1. 긁힘');
  await stage.click({ position: { x: 5, y: 5 } });
  await button('찍힘').click();
  await button('불량 종류 삭제').click();
  await expect(button('찍힘')).toHaveCount(0);
  await expect(page.getByText('확인한 사진 12장으로 학습할 수 있습니다.')).toBeVisible();
  await expect(
    page.getByText('긁힘 종류에서 확인한 박스가 8개입니다. 15개 이상을 권장합니다.'),
  ).toBeVisible();
  await shot(page, 'detection-2-data');
  await button('다음: 학습').click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
  await expect(page.locator('.location-notice')).toContainText('긁힘 8장');
  await expect(page.getByText(/서버 실행 설정에서 사전 학습을 켠 뒤/).first()).toBeVisible();
  await shot(page, 'detection-3-train');
  await confirmScratchStart(page);
  await button('학습 시작').click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await shot(page, 'detection-3-progress');
  await resultWhileMoving(page, 210_000);

  const { latestModelId } = await api<{ latestModelId: string }>(`/projects/${id}`);
  const ev = await api<DetectionEvaluation & ModelResultsResponse>(
    `/projects/${id}/models/${latestModelId}/results`,
  );
  expect(ev.pretrainedWeights).toEqual({ used: false, reason: 'server_disabled' });
  const models = await api<ModelsResponse>(`/projects/${id}/models`);
  expect(models.items.find((m) => m.id === latestModelId)?.pretrainedWeights).toEqual(
    ev.pretrainedWeights,
  );
  expect(ev.totalPhotos).toBeGreaterThan(0);
  const counts = ev.perClass!['긁힘']!;
  const objects = counts.found + counts.missed;
  expect(ev.validationRecall?.object).toEqual({
    hit: counts.found,
    total: objects,
    rate: objects ? counts.found / objects : null,
  });
  expect(ev.validationRecall?.photo).toMatchObject({
    hit: ev.photosWithMatchedDefect,
    total: ev.defectivePhotos,
  });
  // 10초 읽기: 믿을 수 있는 것 / 믿기 어려운 것과 사전 학습 기록, 종류별 숫자는 접힘 안
  await expect(page.getByTestId('dense-reading')).toContainText(
    `불량 ${objects}곳 중 ${counts.found}곳`,
  );
  // 위치를 놓친 경고가 제목을 차지할 때만 학습 방식을 아래에 따로 표시한다. 서버가 찾은 위치가 적다고 한 때(few_located)이고,
  // 찾은 사진의 비율만 낮은 때(few_photos)에는 제목이 학습 방식을 말한다. operatingEvidence.reason은 둘을 나누지 않는다.
  const heading = page.locator('.result-figures .lead');
  await page.locator('.result-figures > summary').click();
  const trainingCause = '서버 설정에서 사전 학습이 꺼져 있어 처음부터 학습';
  const reading = page.getByTestId('dense-reading');
  if ((objects > 0 && counts.found === 0) || ev.inspectionRefusal?.reason === 'few_located') {
    await expect(heading).toHaveText(
      counts.found === 0
        ? `모델이 검증 사진의 불량 ${objects}곳 중 하나도 찾지 못했습니다`
        : `모델이 검증 사진의 불량 ${objects}곳 중 ${counts.found}곳만 찾았습니다`,
    );
    await expect(reading.getByText(trainingCause + '했습니다.', { exact: true })).toBeVisible();
  } else {
    await expect(heading).toHaveText(trainingCause + '한 모델입니다');
    await expect(heading).toBeVisible();
    await expect(reading).not.toContainText(trainingCause);
  }
  await expect(
    page.getByText(
      `'긁힘': 검출 ${counts.found}곳 · 놓침 ${counts.missed}곳 · 잘못 검출 ${counts.false}곳`,
    ),
  ).toBeVisible();
  await expect(page.getByText(/모델을 고르는 데도 사용했습니다/)).toBeVisible();
  await expect(page.locator('.result-figures')).toContainText('비운영 검사는 제외합니다.');
  // 점수만 비교한 선별 결과는 판정 기준이 아니므로 결과 제목과 접히지 않은 머리 영역에는 쓰지 않고,
  // 접힌 "자세히" 안(이 화면에서는 머리 영역 안에 있다)에서만 말한다.
  const scoreOnly = '저장한 판정 기준과 별도로 점수만 비교한 결과입니다.';
  const hero = page.getByTestId('decision-strip');
  await expect(hero).not.toContainText('모두 재검 또는 불합격으로 보내는 기준');
  await expect(heading).not.toContainText(scoreOnly);
  await expect(hero).not.toContainText(scoreOnly);
  if (ev.recallFirstSorting?.good)
    await expect(page.locator('.result-figures')).toContainText(scoreOnly);
  expect(ev.mistakes.length).toBeGreaterThan(0);
  await expect(page.getByText('놓친 정답 (파선)')).toBeVisible();
  // 놓치거나 잘못 검출한 사진은 썸네일 격자(한 쪽 24장)로 보이고 누르면 크게 본다
  expect(ev.mistakes.length).toBeLessThanOrEqual(24);
  const grid = page.getByTestId('detection-mistakes');
  await expect(grid.locator('.dm-grid .photo-original')).toHaveCount(ev.mistakes.length);
  expect(ev.mistakes.every((m) => Array.isArray(m.truthBoxes))).toBe(true);
  await expect(grid.locator('.dm-grid .photo-original img').first()).toHaveAttribute(
    'src',
    /\/evidence\/photos\/[^/]+\/thumbnail/,
  );
  await expect(page.getByTestId('dense-reading').locator('.weak-next')).toContainText(
    '서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오.',
  );
  await expect(page.locator('.usebar')).not.toContainText('파일을 등록');
  // 사전 학습 없이 만든 모델은 위치 검증 숫자에 관계없이 운영 검사에 사용할 수 없다.
  await expect(button('폴더 검사 시작')).toHaveCount(0);
  await expect(page.locator('.usebar')).toContainText(
    '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다.',
  );

  const prediction = page.waitForResponse((r) => r.url().endsWith('/predict'));
  const newPhoto = png(
    240,
    (x, y) => (x > 55 && x < 100 && y > 20 && y < 39 ? [65, 60, 56] : [185, 189, 191]),
    120,
  );
  await dropPhoto(page, newPhoto);
  const predicted = await prediction;
  expect(predicted.ok()).toBeTruthy();
  const judgment: DetectionJudgment = await predicted.json();
  expect([judgment.width, judgment.height]).toEqual([240, 120]);
  const verdict = { OK: '합격', NG: '불합격', REVIEW: '재검' }[judgment.verdict];
  await expect(page.locator('#testres').getByText(verdict, { exact: true })).toBeVisible();
  await expect(page.locator('#testres')).toContainText('비운영 검사 · 현장 판정 아님');
  const trialMark = page.locator('#testres').getByText('비운영 검사 · 현장 판정 아님');
  await expect(trialMark).toBeVisible();
  const markBox = (await trialMark.boundingBox())!;
  const photoBox = (await page.locator('#testres .ph').boundingBox())!;
  expect(markBox.y).toBeGreaterThan(64);
  expect(markBox.y + markBox.height).toBeLessThanOrEqual(photoBox.y);
  expect(photoBox.x).toBeGreaterThan((await page.locator('#testdrop').boundingBox())!.x);
  await expect(page.locator('#testres .photo-box-caption')).toHaveCount(judgment.boxes.length);
  await expect(page.locator('#testres .judged-name')).toHaveText('new-part.png');
  const enlarge = page.locator('#testres').getByRole('button', { name: 'new-part.png 크게 보기' });
  await enlarge.click();
  const single = page.getByRole('dialog');
  await expect(single).toContainText('비운영 검사 · 현장 판정 아님');
  await expect(single.locator('.zs-coord')).toHaveAttribute('title', /원본 240 × 120 px/);
  await single.getByRole('button', { name: '100%', exact: true }).click();
  if (judgment.boxes.length) {
    await expect(single.locator('.photo-marks')).toBeVisible();
    await single.getByRole('checkbox', { name: '검출한 후보 표시' }).uncheck();
    await expect(single.locator('.photo-marks')).toHaveCount(0);
  }
  await page.keyboard.press('Escape');
  await expect(enlarge).toBeFocused();
  await expect(grid.locator('.dm-grid rect[stroke-dasharray="1 4"]')).toHaveCount(
    ev.mistakes.reduce((total, m) => total + m.false.length, 0),
  );
  await page.getByRole('checkbox', { name: '잘못 검출 (점선)' }).uncheck();
  await expect(grid.locator('.dm-grid rect[stroke-dasharray="1 4"]')).toHaveCount(0);
  await shot(page, 'detection-4-result');
  await page.getByRole('checkbox', { name: '잘못 검출 (점선)' }).check();
  await shot(page, 'detection-4-false-boxes');
  // 작은 화면에서도 세로 사진 전체와 첫 후보의 확신도를 볼 수 있다.
  await page.setViewportSize({ width: 1366, height: 768 });
  const portraitResponse = page.waitForResponse((r) => r.url().endsWith('/predict'));
  await dropPhoto(
    page,
    png(
      200,
      (x, y) => (x > 65 && x < 105 && y > 115 && y < 152 ? [65, 50, 40] : [195, 195, 195]),
      270,
    ),
  );
  const response = await portraitResponse;
  expect(response.ok()).toBeTruthy();
  const portrait: DetectionJudgment = await response.json();
  expect([portrait.width, portrait.height]).toEqual([200, 270]);
  const result = page.locator('#testres');
  const captions = result.locator('.photo-box-caption');
  await expect(captions).toHaveCount(portrait.boxes.length);
  await expect(async () => {
    const bounds = (await result.locator('.photo-original').boundingBox())!;
    expect(bounds.width / bounds.height).toBeCloseTo(200 / 270, 2);
    expect(bounds.y).toBeGreaterThan(64);
    expect(bounds.y + bounds.height).toBeLessThanOrEqual(768);
    if (portrait.boxes.length) {
      expect(await captions.first().innerText()).toContain('확신도');
      const first = (await captions.first().boundingBox())!;
      expect(first.y).toBeGreaterThanOrEqual(bounds.y + bounds.height - 1);
      expect(first.y + first.height).toBeLessThanOrEqual(768);
    }
  }).toPass({ timeout: 5000 });
  await enlarge.click();
  await expect(single.locator('.zs-coord')).toHaveAttribute('title', /원본 200 × 270 px/);
  await single.getByRole('button', { name: '100%', exact: true }).click();
  await page.keyboard.press('Escape');
  await expect(enlarge).toBeFocused();
  await page.goto(`/p/${id}/result/enhancement`);
  await expect(page.getByText(/시험 사진 0장으로는 비교할 수 없습니다/)).toBeVisible();
  await expect(page.getByText(/첫 학습 뒤에는 비율을 바꿀 수 없습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '검사 영향 확인 실행' })).toHaveCount(0);
});

test('이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 예외 허용', async ({
  page,
}) => {
  const available = [process.env.MODU_ANOMALY_PYTHON, process.env.MODU_ANOMALY_WEIGHTS].every(
    (path) => path && existsSync(path) && statSync(path).isFile(),
  );
  test.skip(
    !available,
    'MODU_ANOMALY_PYTHON and MODU_ANOMALY_WEIGHTS must point to the Anomalib interpreter and pinned weights',
  );
  // 특징 엔진만 있는 서버도 같은 변수로 실행기를 지정한다. 파일이 있는지가 아니라 실행기에 패키지가 있는지를 묻는다.
  const asked = spawnSync(process.env.MODU_ANOMALY_PYTHON!, ['-I', '-c', 'import anomalib'], {
    stdio: 'ignore',
    timeout: 30_000,
  });
  // 실행하지 못했거나 답이 늦으면 패키지가 없다고 단정하지 않고 실패로 알린다
  if (asked.error) throw asked.error;
  test.skip(asked.status !== 0, 'the interpreter in MODU_ANOMALY_PYTHON has no anomalib');
  test.setTimeout(1_500_000); // 학습 두 번, 바쁜 서버에서 진행 중일 때만 170초의 4배까지
  const leaks = watchForToken(page);
  await page.goto('/');
  await openMoreTasks(page);
  await expect(page.getByRole('radio', { name: /양품 사진으로 이상 영역 찾기/ })).toBeEnabled();
  await shot(page, 'anomaly-start', false);
  const projectId = await startProject(page, 'e2e 양품 참조', '양품 사진으로 이상 영역 찾기');
  const path = `/projects/${projectId}`;
  const results = async () => {
    const project = await api<{ latestModelId: string }>(path);
    return api<AnomalyResults>(`${path}/models/${project.latestModelId}/results`);
  };
  const next = page.getByRole('button', { name: '다음: 학습' });
  await expect(next).toBeDisabled();
  await expect(
    page.getByText(/학습용과 기준 설정용으로 나눌 양품 사진이 부족합니다/),
  ).toBeVisible();
  async function uploadRole(role: 'good' | 'defect', count: number) {
    const chooser = page.waitForEvent('filechooser');
    const panel = page.locator(`#bin-${role}`);
    await panel.getByRole('button', { name: '추가', exact: true }).click();
    await (
      await chooser
    ).setFiles(
      Array.from({ length: count }, (_, index) => ({
        name: `${role}-${index}.png`,
        mimeType: 'image/png',
        buffer: partImage(role === 'good' ? index + 1 : index + 100, role === 'defect'),
      })),
    );
    await expect(panel.getByText(`${count}장`, { exact: true })).toBeVisible();
  }

  await uploadRole('good', 30);
  await expect(
    page.getByText(/불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다/),
  ).toBeVisible();
  await page.locator('#bin-good .thumb').first().dblclick();
  const groupDialog = page.getByRole('dialog');
  await groupDialog.getByLabel('부품 묶음').fill('part-1');
  await groupDialog.getByRole('button', { name: '저장', exact: true }).click();
  await expect
    .poll(async () =>
      (await api<{ items: { groupKey: string }[] }>(path + '/photos')).items.some(
        (item) => item.groupKey === 'part-1',
      ),
    )
    .toBe(true);
  await page.keyboard.press('Escape');
  await shot(page, 'anomaly-data');
  await next.click();
  await page.locator('summary').filter({ hasText: '학습 방식' }).click();
  const strength = page.getByRole('radiogroup', { name: '학습 강도' });
  await expect(strength.getByRole('radio', { name: '보통' })).toBeChecked();
  await strength.getByRole('radio', { name: '빠르게' }).check();
  await expect(page.locator('.recap')).toContainText('기준 설정용 양품');
  await expect(
    page.getByText(/놓친 불량이 있는지 확인하려면 불량 사진을 추가하십시오/),
  ).toBeVisible();
  await expect(page.getByText(/불량 사진이 없어 판정 기준을/)).toHaveCount(0);
  await shot(page, 'anomaly-train');
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 170_000);
  // 현장 근거 계약: 양품만으로 시작한 모델은 기본(검증될 때까지 보류)으로 보류이고, 검증된 것처럼 보이지 않는다
  const passBox = page.getByRole('region', { name: '자동 합격' });
  await expect(passBox.getByText('보류', { exact: true })).toBeVisible();
  await passBox.getByRole('button', { name: /근거 보기/ }).click();
  // 자동 합격을 열지 않는 버전은 여는 데 필요한 현장 확인으로 보내지 않고 잠금 문장을 말한다. 그 길은 e2e/evidence가 본다
  await expect(passBox).toContainText(
    '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.',
  );
  await expect(passBox.getByRole('link', { name: '검사 결과 확인' })).toHaveCount(0);
  await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
  await expect(page.locator('.anomaly-review .verdict-hero h3')).toContainText('불량 검증 없음');
  await expect(
    page.getByText(/시험 사진에 불량이 없어 불량을 놓치는지 확인하지 못했습니다/),
  ).toBeVisible();
  await expect(page.locator('.anomaly-review')).toContainText(
    '불량 검증 없음: 이 모델이 불량을 얼마나 놓치는지는 확인하지 않았습니다',
  );
  expect((await results()).independent.defects).toBe(0);
  const summary = page.locator('.anomaly-review .verdict-hero');
  await expect(summary.locator('td.hit').filter({ hasText: /^0/ })).toHaveCount(0);
  await expect(summary.locator('.cm tbody tr').last().locator('td')).toHaveText(['0', '0']);
  await expect(summary).not.toContainText('시험에 불량 사진이 없으므로');
  await shot(page, 'anomaly-good-only');
  const goodOnlyPreview = page.locator('.threshold-card');
  await expect(goodOnlyPreview).toContainText(
    '시험 불량 점수가 없어 놓친 불량 수는 알 수 없습니다.',
  );
  await goodOnlyPreview.getByRole('spinbutton').fill('0');
  const goodTest = (await results()).independent.good;
  await expect(goodOnlyPreview).toContainText(
    `시험 양품 ${goodTest}장 중 ${goodTest}장이 기준 이상입니다.`,
  );
  await expect(goodOnlyPreview).not.toContainText('불합격으로 판정');

  await page.goto(`/p/${projectId}/data`);
  await uploadRole('defect', 4);
  await next.click();
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await resultWhileMoving(page, 170_000);
  const calibrated = await results();
  expect(calibrated.calibration.defects).toBe(2);
  expect(calibrated.independent.defects).toBe(2);
  // 머리말은 시험 불량 중 검출한 수, 불확실성은 평이한 문장으로 (원시 상한 백분율을 그대로 쓰지 않는다)
  expect(calibrated.reason).toBe('miss_bound_exceeded');
  const caught = calibrated.independent.defects - calibrated.independent.missedDefects;
  // 결과 사진과 기준 적용 전 문장은 사진별 판정과 판정 기준 접힘 안에 있다
  await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
  await expect(page.locator('.anomaly-review .verdict-hero h3')).toHaveText(
    `시험 불량 2장 중 ${caught}장 검출`,
  );
  await expect(page.getByText(/신뢰 상한은/)).toHaveCount(0);
  await expect(page.getByText(/시험한 불량 부품이 2개뿐이어서|시험한 불량 부품 2개/)).toBeVisible();
  // 점수는 반올림해서 표시한다. 원래 값은 판정 기준의 접힘을 직접 열어야 보인다.
  const longScores = page.getByText(/\d\.\d{5,}/);
  await expect(longScores.filter({ visible: true })).toHaveCount(0);
  await expect(page.locator('.anomaly-review .ph-zoom img').first()).toBeVisible();
  const splits = (photos: typeof calibrated.photos) =>
    `시험 ${photos.filter((p) => p.split === 'test').length}장 · 검증 ${photos.filter((p) => p.split === 'val').length}장`;
  await expect(page.getByRole('heading', { name: /확인할 사진/ })).toContainText(
    splits(calibrated.photos),
  );
  const falseAlarms = calibrated.photos.filter(
    (p) => p.label === 'good' && p.score != null && p.score >= calibrated.threshold,
  );
  if (falseAlarms.length) {
    await expect(page.locator('.wrong-group.falseAlarm h3')).toContainText(splits(falseAlarms));
  }
  const correct = calibrated.photos.filter(
    (p) => p.score != null && (p.label === 'good') === p.score < calibrated.threshold,
  );
  await expect(page.locator('.wrong-group.correct h3')).toContainText(splits(correct));

  const thresholdPanel = page.locator('.threshold-card');
  expect(calibrated.policyVersion).toBe(3);
  await expect(thresholdPanel).toContainText('학습할 때 기준을 고정했습니다');
  await expect(thresholdPanel).toContainText('불합격 후보');
  const precision = thresholdPanel.locator('details', { hasText: '반올림 전 판정 기준 보기' });
  await expect(longScores).toHaveCount(1);
  await expect(longScores).toBeHidden();
  await precision.locator('summary').click();
  await expect(longScores.and(precision.locator('p'))).toBeVisible();
  await expect(precision.locator('.body')).toContainText(String(calibrated.threshold));
  if (calibrated.failThreshold != null)
    await expect(precision.locator('.body')).toContainText(String(calibrated.failThreshold));
  await precision.locator('summary').click();
  await expect(longScores.filter({ visible: true })).toHaveCount(0);
  await expect(thresholdPanel.getByRole('button', { name: '기준 적용' })).toHaveCount(0);
  await expect(thresholdPanel).not.toContainText('직접 정한 값');
  await expect(page.locator('.anomaly-review .cm')).toContainText('기준 이상');
  // 운영 기준이 고정되어 있어도 이진 판정을 미리 볼 수 있다.
  const editThreshold = page.getByRole('spinbutton', { name: '판정 기준 값' });
  await editThreshold.fill('1');
  await expect(page.locator('.threshold-preview')).toContainText(
    '시험 불량 2장 중 0장이 기준 이상입니다.',
  );
  await expect(thresholdPanel).toContainText('시험 불량 2장을 놓칩니다');
  await editThreshold.press('Enter');
  await expect(page.getByText('판정 기준을 적용했습니다.')).toHaveCount(0);
  await thresholdPanel.getByRole('button', { name: '미리 보기 초기화' }).click();
  await expect(editThreshold).not.toHaveValue('1');
  expect((await results()).threshold).toBe(calibrated.threshold);
  // 독립 불량으로 심사한 모델의 실제 합격선은 학습 시점에 고정한다.
  await editThreshold.fill(String(calibrated.threshold));
  await expect(editThreshold).toHaveValue(String(calibrated.threshold));
  expect(
    await editThreshold.evaluate(
      (input: HTMLInputElement) => input.checkValidity() && input.scrollWidth <= input.clientWidth,
    ),
  ).toBe(true);
  await shot(page, 'anomaly-results');

  // 사진을 누르면 이상 영역이 겹쳐진 크게 보기가 열린다 (점수 옆 기준은 결과의 기준)
  await page.locator('.anomaly-review .ph-zoom').first().click();
  const zoom = page.getByRole('dialog');
  await expect(zoom.getByText(/이상 점수 \d\.\d{3,4} \(기준 \d\.\d+\)/)).toBeVisible();
  const overlay = zoom.getByRole('img', { name: '이상 영역 표시' });
  await expect
    .poll(() => overlay.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  // 기준 이상 영역의 경계는 원본 해상도(64×64) 그대로 겹친다 (w1b-layout)
  const outline = zoom.locator('img.heat-outline');
  await expect
    .poll(() =>
      outline.evaluate((i: HTMLImageElement) =>
        i.complete ? `${i.naturalWidth}x${i.naturalHeight}` : '',
      ),
    )
    .toBe('64x64');
  await zoom.getByRole('checkbox', { name: '이상 영역 표시' }).uncheck();
  await expect(overlay).toHaveCount(0);
  await expect(outline).toHaveCount(0);
  await zoom.getByRole('checkbox', { name: '이상 영역 표시' }).check();
  await zoom.getByRole('slider', { name: '표시 진하기' }).fill('40');
  await expect(overlay).toHaveCSS('opacity', '0.4');
  await shot(page, 'anomaly-overlay', false);
  await page.keyboard.press('Escape');

  const good = calibrated.photos.find(
    (photo) => photo.label === 'good' && photo.score !== null && photo.score < calibrated.threshold,
  );
  if (!good) throw new Error('고정한 합격선 아래의 양품 시험 사진이 없습니다.');
  const seed = Number(/good-(\d+)/.exec(good.name)?.[1]) + 1;
  await dropImage(page, seed, false);
  await expect(page.locator('.anomaly-judgment').getByText('재검', { exact: true })).toBeVisible();
  // 이상 탐지에는 담당자 예외가 없다: 결과 화면과 설정 어디에도 먼저 허용이 없고, 서버도 거절한다
  const evidence = page.getByRole('region', { name: '자동 합격' });
  await expect(evidence.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await evidence.getByRole('button', { name: /근거 보기/ }).click();
  await evidence.getByRole('link', { name: /자동 합격 기준/ }).click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const passCard = page.getByRole('region', { name: '자동 합격 기준' });
  await expect(passCard.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await expect(passCard.getByRole('radio', { name: /불량 검증 없음/ })).toHaveCount(0);
  const project = await api<{ latestModelId: string; latestSearchId: string }>(path);
  const search = await api<SearchJob>(path + '/jobs/' + project.latestSearchId);
  expect(search.selectedModelId).toBe(project.latestModelId);
  const refused = await call<{ code: string }>(`${path}/models/${search.selectedModelId}/auto-ok`, {
    method: 'PUT',
    json: {
      enabled: true,
      writtenReason: '평가 기록을 검토했습니다.',
      reason: calibrated.reason,
      threshold: calibrated.threshold,
    },
  });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('exception_unavailable');
  expect(await api(path)).toMatchObject({ validationPolicy: { autoOkOverride: null } });
  await page.locator('.page-over').getByRole('link', { name: '결과 확인' }).click();
  await shot(page, 'anomaly-no-exception');
  // 같은 사진은 운영 모델로 지정한 뒤에도 합격 후보이므로 재검이다
  await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
  await dropImage(page, seed, false);
  await expect(page.locator('.anomaly-judgment').getByText('재검', { exact: true })).toBeVisible();
  expect(leaks).toEqual([]);
});
