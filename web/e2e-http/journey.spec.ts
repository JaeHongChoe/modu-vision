import type { ModelResultsResponse, ModelsResponse } from '../src/api/generated';
import type { AnomalyResults } from '../src/api/anomaly';
import {
  existsSync,
  statSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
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
import { partImage, png, writeFolder } from './images';
import { chooseTask, openMoreTasks } from '../e2e/home';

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
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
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

test('양품/불량 분류: 폴더를 올려 모델을 학습하고 결과를 보고 새 사진을 판정한다', async ({
  page,
  request,
}) => {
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
  await expect(page.getByText('사진 16장 · 이름표 2개로 학습할 수 있습니다.')).toBeVisible();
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
  await expect(page.getByText("1장을 '불량'(으)로 이동했습니다.")).toBeVisible();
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
  await expect(page.getByText('예상 시간')).toHaveCount(0); // 서버가 모르는 숫자는 보여 주지 않는다
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await expect(page.getByText('수 분 이상 걸릴 수 있습니다')).toBeVisible(); // 긴 학습 안내
  await shot(page, '3-train');
  await expect(page).toHaveURL(/\/result$/, { timeout: 180_000 });

  // 4. 확인하고 쓰기 — 서버의 평가와 같은 숫자
  const project = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const ev = await api<{
    correct: number;
    total: number;
    usedForSelection: boolean;
    mistakes: unknown[];
  }>(`/projects/${projectId}/models/${project.latestModelId}/results`);
  expect(ev.total).toBeGreaterThan(0);
  const h1 = page.getByRole('heading', { level: 1 });
  await expect(h1).toContainText(`검증 사진 ${ev.total}장 중 ${ev.correct}장 정답`);
  await expect(page.locator('.score')).toContainText(`${ev.correct} / ${ev.total}`);
  if (ev.usedForSelection)
    await expect(page.locator('.advice')).toContainText('시험 성적이 아닙니다');
  await expect(page.locator('.wrong')).toHaveCount(ev.mistakes.length);
  await expect(page.getByText('이름표 의심')).toHaveCount(0);
  await expect(page.locator('.wrong .ph svg')).toHaveCount(0); // 사진 위의 빨간 표시는 없다
  await expect(page.getByRole('button', { name: '폴더 검사 시작' })).toBeEnabled();

  // 새 사진 한 장 판정 (끌어다 놓기)
  await dropImage(page, 9001, true);
  await expect(page.locator('.vbadge')).toHaveText(/합격|불합격|재검/, { timeout: 30_000 });
  await expect(page.locator('#testres')).toContainText('확신도');
  await shot(page, '4-result');

  // 틀린 사진을 id로 처리: 서버에서 이름표가 옮겨진다. 결과는 학습할 때 고정한 자료의 값이라 숫자는 그대로이고
  // (model-manifests.md), 화면은 숫자가 학습 때 기록이라는 것과 바뀐 것은 다음 학습부터라는 것을 말한다.
  if (ev.mistakes.length > 0) {
    await page.getByRole('button', { name: '이름표 바꾸기' }).first().click();
    await expect(page.locator('.wrong.fixed')).toHaveCount(1);
    await expect(page.locator('.wrong.fixed')).toContainText('다음 학습에 반영');
    await expect(page.locator('.usebar')).toContainText(
      '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
    );
    await expect(h1).toContainText(`검증 사진 ${ev.total}장 중 ${ev.correct}장 정답`);
    const after = await api<{ correct: number; total: number }>(
      `/projects/${projectId}/models/${project.latestModelId}/results`,
    );
    expect([after.correct, after.total]).toEqual([ev.correct, ev.total]);
    await shot(page, '4-result-stale');
  }

  // 같은 조건으로 끝난 학습이 생겼으므로, 다시 학습할 때는 서버의 실측으로 예상 시간을 보인다
  await page.goto(`/p/${projectId}/train`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습된 모델이 있습니다');
  await expect(page.locator('.recap')).toContainText('예상 시간');
  await expect(page.locator('.recap')).toContainText(
    '같은 조건(사진 수·속도·장치)으로 끝난 학습 1번',
  );
  await shot(page, '3-train-estimate');
  await page.goto(`/p/${projectId}/result`);

  // 새로고침과 시작 화면의 "최근 프로젝트"로 되돌아와도 결과 화면이 열린다
  await page.reload();
  await expect(h1).toContainText(`검증 사진 ${ev.total}장 중 ${ev.correct}장 정답`);
  await page.goto('/');
  const recent = page.locator('.recent-open', { hasText: 'e2e 나사 분류' });
  await expect(recent).toContainText('모델 완성');
  await shot(page, '1-start-with-recent');
  await recent.click();
  await expect(page).toHaveURL(/\/result$/);

  // 서버가 직접 받는 요청에는 토큰이 필요하고, 브라우저는 토큰을 보내지도 받지도 않았다
  expect((await request.get(`${backend()}/api/v2/projects`)).status()).toBe(401);
  expect(leaks).toEqual([]);
  const dist = process.env.MV_E2E_WEB_DIST as string;
  for (const f of readdirSync(join(dist, 'assets')))
    expect(readFileSync(join(dist, 'assets', f), 'utf8')).not.toContain(token());
  expect(errors).toEqual([]);
});

test('만들기를 멈추면 서버가 확인할 때까지 "학습을 중지하는 중"이고, 그다음에 "학습을 중지했습니다"가 된다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const states: string[] = [];
  page.on('response', async (r) => {
    if (!/\/jobs\/[^/]+(\/cancel)?$/.test(r.url()) || !r.ok()) return;
    const j = (await r.json().catch(() => null)) as { kind?: string; state?: string } | null;
    if (j?.kind === 'training' && j.state) states.push(`${r.request().method()}:${j.state}`);
  });

  const projectId = await startProject(page, 'e2e 멈추기');
  await pickFolder(page, writeFolder(work, 8));
  await expect(bin(page, '불량').getByText('8장', { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await page.getByRole('button', { name: /다음: 학습/ }).click();

  // 꼼꼼하게(100번 보기)로 시작해 오래 도는 동안 멈춘다
  await page.getByText('학습 방식').click();
  await page
    .getByRole('radio', { name: '꼼꼼하게' })
    .check({ force: true })
    .catch(async () => {
      await page.getByText('꼼꼼하게', { exact: true }).first().click();
    });
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await expect
    .poll(() => states.filter((s) => s === 'GET:running').length, { timeout: 60_000 })
    .toBeGreaterThan(1);

  // 서버가 잰 지난 시간이 보인다 (남은 시간은 서버에 없어 말하지 않는다)
  await expect(page.locator('.timer')).toContainText('경과 시간');
  await expect(page.locator('.timer')).not.toContainText('남음');

  // 새로고침해도 서버의 진행 상태로 같은 화면에 돌아온다
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await shot(page, '3-train-running');

  await page.getByRole('button', { name: '학습 중지' }).click();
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
  await shot(page, '3-train-stopped');

  // 서버의 사실: 멈추기 요청은 stopping으로 답했고, stopped는 stopping 다음에만, 되돌아가지 않았다
  const cancelAt = states.indexOf('POST:stopping');
  expect(cancelAt).toBeGreaterThan(-1);
  const after = states.slice(cancelAt).map((s) => s.split(':')[1]);
  expect(after.at(-1)).toBe('stopped');
  expect(after.slice(0, after.indexOf('stopped')).every((s) => s === 'stopping')).toBe(true);
  expect(after.slice(after.indexOf('stopped')).every((s) => s === 'stopped')).toBe(true);
  const job = await api<{
    state: string;
    cancel: { exitConfirmed: boolean; reservationReleased: boolean };
  }>(`/projects/${projectId}`).then(async (p) => {
    const latest = (p as unknown as { latestJob: { id: string } }).latestJob;
    return api<{ state: string; cancel: { exitConfirmed: boolean; reservationReleased: boolean } }>(
      `/projects/${projectId}/jobs/${latest.id}`,
    );
  });
  expect(job.state).toBe('stopped');
  expect(job.cancel).toMatchObject({ exitConfirmed: true, reservationReleased: true });

  // 새로고침해도 멈춘 상태이고 다시 만들 수 있다
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다');
  await expect(page.getByRole('button', { name: '다시 학습' })).toBeEnabled();
  expect(errors).toEqual([]);
});

/** 폴더를 올려 가장 빠르게 학습하고 결과 화면까지 간다. */
async function trainFast(page: Page, folder: string) {
  await pickFolder(page, folder);
  await expect(page.getByText(/사진 \d+장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 180_000 });
}

/** 서버가 정상으로 아는 이름표가 없으면 합격/불합격 없이 예측한 이름표와 확신도만 보여 준다. */
async function judgeWithoutVerdict(page: Page, projectId: string, labels: string[]) {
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
  expect(errors).toEqual([]);
});

test('좋음/나쁨 폴더 이름: 학습·판정이 되고, 판정은 합격/불합격을 말하지 않는다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const projectId = await startProject(page, 'e2e 좋음나쁨 폴더');
  await trainFast(page, writeFolder(join(work, 'goodbad'), 8, ['좋음', '나쁨']));
  expect((await api<{ variant: string }>(`/projects/${projectId}`)).variant).toBe('goodbad');
  await judgeWithoutVerdict(page, projectId, ['좋음', '나쁨']);
  await shot(page, '4-result-goodbad-names');
  // 새로고침해도 좋음/나쁨 프로젝트로 돌아온다 (서버의 variant)
  await page.goto('/');
  await expect(page.locator('.recent-open', { hasText: 'e2e 좋음나쁨 폴더' })).toContainText(
    '양품/불량 분류',
  );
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
  await page.getByRole('button', { name: '중복 사진 삭제' }).click();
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
  await expect(page.getByText("'재검' 이름표를 '보류'(으)로 변경했습니다.")).toBeVisible();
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

test('정상 이름표: 이름으로 알아보면 지정해 두고, 바꾸거나 지울 수 있으며 서버에 저장된다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 정상 이름표');
  await pickFolder(page, writeFolder(join(work, 'normal'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  const normalOf = async () =>
    (await api<{ normalLabel: string | null }>(`/projects/${projectId}`)).normalLabel;

  // 폴더 이름 '정상'을 알아보고 사용자가 묻기 전에 지정한다
  const select = page.getByLabel('정상 이름표');
  await expect(select).toHaveValue('정상');
  await expect.poll(normalOf).toBe('정상');
  // 정상 이름표가 있으니 이름표에 의미 색이 적용된다
  await expect(bin(page, '정상').locator('.tag.ok')).toBeVisible();
  await expect(bin(page, '불량').locator('.tag.bad')).toBeVisible();
  await shot(page, '2-data-normal-label');

  // 다른 이름표로 바꾼다
  await select.selectOption('불량');
  await expect.poll(normalOf).toBe('불량');
  await expect(bin(page, '불량').locator('.tag.ok')).toBeVisible();
  await expect(bin(page, '정상').locator('.tag.bad')).toBeVisible();

  // 지정 안 함: 색이 사라지고, 새로고침해도 자동으로 다시 지정하지 않는다
  await select.selectOption('');
  await expect.poll(normalOf).toBeNull();
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel('정상 이름표')).toHaveValue('');
  expect(await normalOf()).toBeNull();
});

test('종류 분류: 정상 이름표를 묻지 않고 이름표에 색을 쓰지 않는다', async ({ page }) => {
  await startProject(page, 'e2e 색 없음', '종류 분류');
  await pickFolder(page, writeFolder(join(work, 'nocolor'), 6, ['나사', '너트']));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel('정상 이름표')).toHaveCount(0);
  await expect(bin(page, '나사').locator('.tag')).toBeVisible();
  await expect(page.locator('.tag.ok, .tag.bad')).toHaveCount(0);
});

test('프로젝트 이름 바꾸기와 삭제: 삭제는 영구 삭제를 분명히 말하고 서버에서 지운다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 지울 프로젝트');
  await pickFolder(page, writeFolder(join(work, 'delete'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await page.goto('/');
  const row = page.locator('.recent-row', { hasText: 'e2e 지울 프로젝트' });
  await expect(row).toBeVisible();

  // 이름 바꾸기
  await row.getByRole('button', { name: "'e2e 지울 프로젝트' 더보기" }).click();
  await page.getByRole('menuitem', { name: '이름 변경' }).click();
  await page.getByLabel("'e2e 지울 프로젝트'의 새 이름").fill('e2e 새 이름');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText("프로젝트 이름을 'e2e 새 이름'(으)로 변경했습니다.")).toBeVisible();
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
    page.getByText("프로젝트 'e2e 새 이름'을(를) 삭제했습니다. (사진 12장, 모델 0개)"),
  ).toBeVisible();
  await expect(page.locator('.recent-row', { hasText: 'e2e 새 이름' })).toHaveCount(0);
  const gone = await fetch(`${backend()}/api/v2/projects/${projectId}`, {
    headers: { 'X-Vision-Token': token() },
  });
  expect(gone.status).toBe(404);
});

test('가져오기: 드롭 한 번에 키 하나, 응답을 못 받아 다시 보내도 사진이 두 번 들어가지 않는다', async ({
  page,
}) => {
  const projectId = await startProject(page, 'e2e 재전송');
  const keys: string[] = [];
  let first = true;
  await page.route(isImport, async (route) => {
    keys.push(route.request().headers()['idempotency-key'] ?? '');
    if (first) {
      first = false;
      await route.fetch(); // 서버는 사진을 받아 들였지만
      await route.abort('failed'); // 브라우저는 응답을 받지 못했다
      return;
    }
    await route.continue();
  });
  await pickFolder(page, writeFolder(join(work, 'idem'), 6));
  await expect(page.getByText(/사진 12장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  expect(keys).toHaveLength(2);
  expect(keys[0]).toMatch(/^imp-/);
  expect(keys[1]).toBe(keys[0]);
  const server = await api<{ counts: { total: number }; duplicateCount: number }>(
    `/projects/${projectId}/photos?limit=1`,
  );
  expect(server.counts.total).toBe(12);
  expect(server.duplicateCount).toBe(0);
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
  await expect(page.getByText('25개 파일을 보내지 못했습니다.')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/나머지 사진 105장은 추가되었습니다/)).toBeVisible();
  const batches = new Set(keys.map((k) => k.replace(/\.\d+$/, '')));
  expect(batches.size).toBe(1); // 드롭 하나에 키 하나
  expect(new Set(keys.map((k) => /\.(\d+)$/.exec(k)?.[1]))).toEqual(
    new Set(['0', '1', '2', '3', '4', '5']),
  );
  await page.getByRole('button', { name: '실패한 25개 다시 보내기' }).click();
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
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.route('**/api/v2/projects/*/training', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ code: 'engine_unavailable', message }),
    }),
  );
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('학습을 시작하지 못했습니다');
  await expect(alert).toContainText(
    '서버에 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
  );
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
});

test('불량 위치 검출: 실제 사진의 박스와 충돌을 확인하고 학습·검증·판정한다', async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  await page.goto('/');
  await page.getByText('불량 위치 검출', { exact: true }).click();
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
  await shot(page, 'detection-2-empty');
  const files = page.waitForEvent('filechooser');
  await button('사진 더 넣기').click();
  await (await files).setFiles(samples);
  await expect(page.getByText('학습하려면 사진을 10장 이상 확인해야 합니다.')).toBeVisible();
  const stage = page.locator('.stage');
  const strip = page.locator('.strip .thumb');
  await expect(strip).toHaveCount(12);
  await expect(strip.first().locator('img')).toHaveAttribute('src', /thumbnail/);
  await expect(stage.locator('img')).toHaveAttribute('src', /original/);
  const addClass = async (name: string) => {
    await button('불량 종류 추가').click();
    await page.getByLabel('불량 종류 이름').fill(name);
    await button('저장').click();
    await expect(button(name)).toBeVisible();
  };
  await addClass('임시');
  await button('불량 종류 이름 바꾸기').click();
  await page.getByLabel('불량 종류 이름').fill('긁힘');
  await button('저장').click();
  await expect(button('긁힘')).toBeVisible();
  await addClass('찍힘');
  await button('찍힘').click();
  await button('불량 종류 삭제').click();
  await expect(button('찍힘')).toHaveCount(0);

  for (let i = 0; i < 10; i++) {
    await button('불량 없음').click();
    await expect(page.getByText(`확인한 사진 ${i + 1} / 12`)).toBeVisible();
  }
  await expect(
    page.getByText('학습하려면 확인한 사진 중 불량 박스가 있는 사진이 한 장 이상 필요합니다.'),
  ).toBeVisible();
  await expect(button('다음: 학습')).toBeDisabled();

  const draw = async (index: number) => {
    const name = samples[index]!.name;
    await page.getByRole('button', { name: new RegExp('^' + name) }).click();
    await expect(stage).toHaveAccessibleName(new RegExp('^' + name));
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
  await stage.getByRole('button', { name: /긁힘 박스/ }).press('ArrowRight');
  await expect(page.getByRole('alert')).toContainText('최신 박스를 불러왔습니다');
  await page.setViewportSize({ width: 1090, height: 820 });
  const box = stage.getByRole('button', { name: /긁힘 박스/ });
  await expect(box).toHaveCSS('left', /px/);
  expect(
    ((await box.boundingBox())!.x - (await stage.boundingBox())!.x) /
      (await stage.boundingBox())!.width,
  ).toBeCloseTo(16 / first.width, 2);
  // 화살표 한 번은 화면 1 px (원본 픽셀로는 사진 너비 / 화면 너비)
  const shown = (await stage.boundingBox())!.width;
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
    await button('불량 없음').click();
    await expect(page.getByRole('button', { name: `${name}, 확인됨`, exact: true })).toBeVisible();
  }
  await page.getByRole('button', { name: /part-02.png/ }).click();
  await addClass('찍힘');
  await stage.getByRole('button', { name: /긁힘 박스/ }).focus();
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
  await shot(page, 'detection-3-train');
  await button('학습 시작').click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await shot(page, 'detection-3-progress');
  await expect(page).toHaveURL(/\/result$/, { timeout: 210_000 });

  const { latestModelId } = await api<{ latestModelId: string }>(`/projects/${id}`);
  const ev = await api<DetectionEvaluation & ModelResultsResponse>(
    `/projects/${id}/models/${latestModelId}/results`,
  );
  expect(ev.pretrainedWeights).toEqual({ used: false, reason: 'disabled' });
  const models = await api<ModelsResponse>(`/projects/${id}/models`);
  expect(models.items.find((m) => m.id === latestModelId)?.pretrainedWeights).toEqual(
    ev.pretrainedWeights,
  );
  expect(ev.totalPhotos).toBeGreaterThan(0);
  const counts = ev.perClass['긁힘']!;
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
    `결함 ${objects}곳 중 ${counts.found}곳`,
  );
  await expect(page.getByTestId('dense-reading')).toContainText(
    '학습 설정에서 사전 학습을 꺼서 처음부터 학습했습니다.',
  );
  await page.getByText('종류별 숫자와 검증 방식').click();
  await expect(
    page.getByText(
      `'긁힘': 검출 ${counts.found}곳 · 놓침 ${counts.missed}곳 · 잘못 검출 ${counts.false}곳`,
    ),
  ).toBeVisible();
  await expect(page.getByText(/모델을 고르는 데도 사용했습니다/)).toBeVisible();
  expect(ev.mistakes.length).toBeGreaterThan(0);
  await expect(page.getByText('놓친 정답 (파선)')).toBeVisible();
  await expect(page.locator('.wrongs .photo-original')).toHaveCount(ev.mistakes.length);
  await expect(button('폴더 검사 시작')).toBeEnabled();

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
  await expect(page.locator('#testres .photo-box-caption')).toHaveCount(judgment.boxes.length);
  await expect(page.locator('.wrongs rect[stroke-dasharray="1 4"]')).toHaveCount(
    ev.mistakes.reduce((total, m) => total + m.false.length, 0),
  );
  await page.getByRole('checkbox', { name: '잘못 검출 (점선)' }).uncheck();
  await expect(page.locator('.wrongs rect[stroke-dasharray="1 4"]')).toHaveCount(0);
  await shot(page, 'detection-4-result');
  await page.getByRole('checkbox', { name: '잘못 검출 (점선)' }).check();
  await shot(page, 'detection-4-false-boxes');
});

test('이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 허용', async ({
  page,
}) => {
  const available = [process.env.MODU_ANOMALY_PYTHON, process.env.MODU_ANOMALY_WEIGHTS].every(
    (path) => path && existsSync(path) && statSync(path).isFile(),
  );
  test.skip(
    !available,
    'MODU_ANOMALY_PYTHON and MODU_ANOMALY_WEIGHTS must point to the Anomalib interpreter and pinned weights',
  );
  test.setTimeout(360_000);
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
  await expect(page.getByText('학습 강도')).toHaveCount(0);
  await expect(page.getByText('기준 설정용 양품')).toBeVisible();
  await shot(page, 'anomaly-train');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 170_000 });
  // 현장 근거 계약: 양품만으로 시작한 모델은 기본(미검증 상태에서 합격 허용)으로 열려 있다 (docs/rebuild/api-v2.md)
  await expect(page.getByText('불량 미검증 · 합격 허용', { exact: true })).toBeVisible();
  await expect(
    page.getByText(/시험 사진에 불량이 없어 불량을 놓치는지 확인하지 못했습니다/),
  ).toBeVisible();
  await expect(
    page.getByText(/양품 사진만으로 시작해, 불량을 놓치는지 확인하기 전부터/),
  ).toBeVisible();
  expect((await results()).independent.defects).toBe(0);
  await shot(page, 'anomaly-good-only');

  await page.goto(`/p/${projectId}/data`);
  await uploadRole('defect', 4);
  await next.click();
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 170_000 });
  const calibrated = await results();
  expect(calibrated.calibration.defects).toBe(2);
  expect(calibrated.independent.defects).toBe(2);
  // 머리말은 시험 불량 중 검출한 수, 불확실성은 평이한 문장으로 (원시 상한 백분율을 그대로 쓰지 않는다)
  expect(calibrated.reason).toBe('miss_bound_exceeded');
  const caught = calibrated.independent.defects - calibrated.independent.missedDefects;
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    `시험 불량 2장 중 ${caught}장 검출`,
  );
  await expect(page.getByText(/신뢰 상한은/)).toHaveCount(0);
  await expect(page.getByText(/시험한 불량 부품이 2개뿐이어서|시험한 불량 부품 2개/)).toBeVisible();
  // 점수는 소수 셋째·넷째 자리로 반올림한다
  await expect(page.getByText(/\d\.\d{5,}/)).toHaveCount(0);
  // 결과 사진은 섬네일로 보인다
  await expect(page.locator('.anomaly-review .ph-zoom img').first()).toBeVisible();

  // 기준 하나, 미리 보기 하나
  const editThreshold = page.getByRole('spinbutton', { name: '판정 기준 값' });
  await editThreshold.fill('1');
  await expect(page.locator('.threshold-preview')).toContainText(
    '이 기준을 시험 사진에 적용하면 불량 2장 중 0장을 불합격으로 판정하고',
  );
  expect((await results()).threshold).toBe(calibrated.threshold);
  // 독립 불량으로 심사한 모델의 실제 합격선은 학습 시점에 고정한다.
  await editThreshold.fill(String(calibrated.threshold));
  await shot(page, 'anomaly-results');

  // 사진을 누르면 이상 영역이 겹쳐진 크게 보기가 열린다 (점수 옆 기준은 결과의 기준)
  await page.locator('.anomaly-review .ph-zoom').first().click();
  const zoom = page.getByRole('dialog');
  await expect(zoom.getByText(/이상 점수 \d\.\d{3,4} \(기준 \d\.\d+\)/)).toBeVisible();
  const overlay = zoom.getByRole('img', { name: '이상 영역 표시' });
  await expect
    .poll(() => overlay.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  await zoom.getByRole('checkbox', { name: '이상 영역 표시' }).uncheck();
  await expect(overlay).toHaveCount(0);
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
  // 먼저 허용은 결과 화면에 없고, 근거 보기에서 프로젝트 설정의 자동 합격 기준으로 간다
  const evidence = page.getByRole('region', { name: '자동 합격' });
  await expect(evidence.getByRole('button', { name: /먼저 허용/ })).toHaveCount(0);
  await evidence.getByRole('button', { name: /근거 보기/ }).click();
  await evidence.getByRole('link', { name: /자동 합격 기준/ }).click();
  await expect(page).toHaveURL(/\/settings#pass-targets$/);
  const passCard = page.getByRole('region', { name: '자동 합격 기준' });
  await passCard.getByRole('button', { name: /먼저 허용/ }).click();
  const confirmation = page.getByRole('alertdialog');
  await expect(confirmation).toContainText('불량이 그대로 통과할 수 있습니다');
  expect((await results()).autoOkOverride).toBeNull();
  await shot(page, 'anomaly-confirm', false);
  await confirmation.getByRole('textbox').fill('자동 합격 허용');
  await confirmation.getByRole('button', { name: '허용', exact: true }).click();
  await expect(confirmation).toBeHidden();
  await expect(passCard).toContainText('계정이');
  await page.getByRole('link', { name: '확인하고 쓰기로 돌아가기' }).click();
  await expect(evidence.getByText('담당자 허용', { exact: true })).toBeVisible();
  // 허용 기록은 지금 기준의 판정 근거(프로젝트 상세)에 있다. 결과는 학습 때 기준으로 고정된다.
  const record = (
    await api<{ validationPolicy: { autoOkOverride: Record<string, unknown> | null } }>(
      `/projects/${projectId}`,
    )
  ).validationPolicy.autoOkOverride as { actor: string; at: number } | null;
  expect(record).toMatchObject({
    actor: 'process-token',
    enabled: true,
    threshold: calibrated.threshold,
  });
  expect(record?.at).toBeGreaterThan(0);
  await dropImage(page, seed, false);
  await expect(page.locator('.anomaly-judgment').getByText('합격', { exact: true })).toBeVisible();
  await expect(page.locator('.anomaly-judgment').getByText(/process-token 계정이/)).toBeVisible();
  await expect(
    page.locator('.anomaly-judgment').getByRole('img', { name: '이상 영역 표시' }),
  ).toBeVisible();
  await shot(page, 'anomaly-prediction');
  expect(leaks).toEqual([]);
});
