import { execFile } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { expect, type Page, type Route } from '@playwright/test';
import { sbStart } from '../src/messages.sbStart';
import { partImage, png } from './images';
import { OPENED_ENV } from './opened';

/** 실제 백엔드로 도는 사이트 기능 시험의 공통 도구. 사진은 모두 시험이 만든 합성 PNG다. */
export const DOCS = resolve(fileURLToPath(new URL('../docs', import.meta.url)));
export const backend = () => process.env.MV_E2E_BACKEND_URL as string;
export const token = () => process.env.MV_E2E_BACKEND_TOKEN as string;

const run = promisify(execFile);

/**
 * 같은 주소의 응답을 바꿔 가며 화면을 다시 열 때 사용한다. 마지막 경로를 해제하면
 * Playwright가 fetch 중인 요청도 서버로 보내 뒤따르는 fulfill과 충돌할 수 있다.
 * 한 번 등록하고 새 요청에 적용할 처리기만 바꾼다. 인수 없이 호출하면 원래 요청을 보낸다.
 */
export async function switchableRoute(page: Page, url: string) {
  type Handler = (route: Route) => Promise<void>;
  let current: Handler | undefined;
  await page.route(url, (route) => (current ? current(route) : route.fallback()));
  return (handler?: Handler) => {
    current = handler;
  };
}

/** 평가 결과의 응답을 붙잡아 둔다. 돌려준 함수를 부르면 붙잡은 요청과 그 뒤의 요청을 그대로 보낸다. */
export async function holdResults(page: Page) {
  let release!: () => void;
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(/\/models\/[^/]+\/results(\?|$)/, async (route) => {
    await released;
    await route.fallback();
  });
  return release;
}

/**
 * 걸어 둔 가로채기를 모두 푼다. 실행 중인 처리기는 끝까지 기다린다.
 *
 * page.unrouteAll({ behavior: 'wait' })만 부르면 처리기 둘이 함께 실행 중일 때 하나를 잃는다. Playwright 1.63은 경로
 * 목록을 먼저 비우고 기다리는데, 먼저 끝난 처리기가 빈 목록을 보고 서버의 가로채기를 없앤다. 그러면 아직 실행 중인
 * 처리기의 요청은 그대로 서버로 나가고, 그 처리기의 fulfill이 'Route is already handled!'로 실패한다.
 * 기다리는 동안 어떤 요청과도 맞지 않는 경로를 하나 두어 목록이 비지 않게 한다.
 */
export async function unrouteSettled(page: Page) {
  const none = () => false;
  const settled = page.unrouteAll({ behavior: 'wait' });
  await page.route(none, (route) => route.fallback());
  await settled;
  await page.unroute(none);
}

/**
 * 시험 자료를 만드는 Python 모듈(web/e2e-http/*_fixture.py)을 돌리고 표준 출력을 돌려준다.
 *
 * execFileSync로 돌리면 안 된다. 그동안 Node가 멈춰 fetch가 다시 쓰려고 둔 연결이 닫힌 것을 알지 못한다.
 * 모듈이 5초(서버가 쉬는 연결을 닫는 시간) 넘게 걸리면 바로 다음 fetch가 닫힌 연결로 나가
 * 'fetch failed (other side closed)'로 실패한다. 서버가 바쁠 때만 5초를 넘으므로 가끔만 실패했다.
 */
export async function fixture(module: string, ...args: string[]): Promise<string> {
  const { stdout } = await run(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    [
      '-m',
      // 두 잠금을 연 서버의 자료는 같은 값으로 연 프로세스가 쓴다.
      ...(process.env.MV_E2E_TMP === process.env[OPENED_ENV + 'MV_E2E_TMP']
        ? ['web.e2e-line.serve_opened', module]
        : ['web.e2e-http.' + module]),
      join(process.env.MV_E2E_TMP!, 'projects'),
      ...args,
    ],
    { cwd: resolve('..'), encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 },
  );
  return stdout;
}

export async function call<T = unknown>(
  path: string,
  init: RequestInit & { json?: unknown } = {},
): Promise<{ status: number; body: T; headers: Headers }> {
  const { json, ...rest } = init;
  const res = await fetch(`${backend()}/api/v2${path}`, {
    ...rest,
    ...(json === undefined ? {} : { body: JSON.stringify(json) }),
    headers: {
      ...(path.startsWith('/server/inspection-folders')
        ? (JSON.parse(process.env.MV_E2E_FOLDER_HEADERS!) as Record<string, string>)
        : { 'X-Vision-Token': token() }),
      ...(json === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(rest.headers as Record<string, string> | undefined),
    },
  });
  const text = await res.text();
  let body: unknown = text;
  try {
    body = JSON.parse(text);
  } catch {
    /* 본문이 JSON이 아니다 */
  }
  return { status: res.status, body: body as T, headers: res.headers };
}

const isHeld = (r: { status: number; body: unknown }) =>
  r.status === 503 && (r.body as { code?: string } | null)?.code === 'record_file_in_use';

export async function api<T = unknown>(path: string, json?: unknown, method?: string): Promise<T> {
  // 양품 이름표는 화면이 본 설정 번호와 함께만 저장된다. 시험 자료를 만들 때는 바로 앞에서 읽은 번호를 쓴다.
  const seen =
    method === 'PATCH' && json !== null && typeof json === 'object' && 'normalLabel' in json
      ? (await call(path)).headers.get('etag')
      : null;
  const send = () =>
    call<T>(path, {
      ...(json === undefined ? {} : { json }),
      ...(seen ? { headers: { 'If-Match': seen } } : {}),
      ...(method ? { method } : json === undefined ? {} : { method: 'POST' }),
    });
  let r = await send();
  // 디스크가 잠시 멈추면 서버는 기록 파일을 5초까지 기다린 뒤 다시 물으라고 답한다(503, Retry-After: 5).
  // 읽기만 하는 요청은 그 말대로 다시 묻는다. 이 답 자체를 보는 시험은 call을 쓴다.
  const reads = json === undefined && (method ?? 'GET') === 'GET';
  for (let left = 6; reads && left > 0 && isHeld(r); left--) {
    await sleep(1000);
    r = await send();
  }
  if (r.status >= 400)
    throw new Error(
      `${method ?? (json === undefined ? 'GET' : 'POST')} ${path} → ${r.status} ${JSON.stringify(r.body)}`,
    );
  return r.body;
}

export const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 합격을 API로 바로 보내기 전에 사진을 연다: 서버는 이 계정에 사진을 보낸 지 0.4초가 지난 합격만 받는다. */
export async function openPhotos(run: string, ids: readonly (number | string)[]) {
  for (const id of ids) await call(`${run}/photos/${id}/image`);
  await sleep(500);
}

export async function until<T>(
  what: string,
  read: () => Promise<T>,
  ok: (v: T) => boolean,
  ms = 120_000,
): Promise<T> {
  const end = Date.now() + ms;
  for (;;) {
    const v = await read();
    if (ok(v)) return v;
    if (Date.now() > end)
      throw new Error(`시간 안에 끝나지 않았습니다: ${what} ${JSON.stringify(v).slice(0, 300)}`);
    await sleep(500);
  }
}

/**
 * 시험의 `finally`에서 입력 폴더의 등록을 지운다. 본문이 도중에 실패했으면(run이 있다) 실시간 검사가 아직 폴더를 쓰므로,
 * 멈추고 끝나기를 기다린 뒤에 지운다. 그때 난 정리 오류는 적기만 한다: 던지면 본문의 오류 대신 "사용 중인 폴더"가 남는다.
 */
export async function releaseFolder(folder: string, run = '') {
  try {
    if (run) {
      const state = async () => (await api<{ state: string }>(run)).state;
      if (['accepted', 'running', 'paused'].includes(await state())) await api(`${run}/cancel`, {});
      const ended = ['aborted', 'completed', 'failed', 'needs_review'];
      await until('실시간 검사의 끝', state, (s) => ended.includes(s), 60_000);
    }
    await api(`/server/inspection-folders/${folder}`, undefined, 'DELETE');
  } catch (e) {
    if (!run) throw e;
    console.error('본문이 실패한 뒤 입력 폴더를 정리하지 못했습니다.', String(e));
  }
}

/**
 * 실제 CPU 학습을 기다린다. 학습 속도는 서버 부하를 따르므로, 기한(ms)이 지나도 작업이 2분 안에 새 상태·단계·회차·스텝을
 * 보고하는 동안에는 기한의 4배까지 더 기다린다. 멈춘 작업은 기한에 실패한다 (backend/tests의 wait(while_moving)와 같은 규칙).
 */
export async function untilWhileMoving<T>(
  what: string,
  read: () => Promise<T>,
  ok: (v: T) => boolean,
  marker: (v: T) => string,
  ms: number,
): Promise<T> {
  const start = Date.now();
  let seen: string | null = null;
  let moved = start;
  for (;;) {
    const v = await read();
    if (ok(v)) return v;
    const now = Date.now();
    const at = marker(v);
    if (at !== seen) {
      seen = at;
      moved = now;
    }
    if (now - start >= ms && !(now - moved < 120_000 && now - start < 4 * ms))
      throw new Error(`시간 안에 끝나지 않았습니다: ${what} ${JSON.stringify(v).slice(0, 300)}`);
    await sleep(500);
  }
}

/** 프로젝트에서 지금 도는 학습의 상태·단계·회차·스텝. 자동 학습이면 후보마다의 것이다. */
async function trainingMoves(projectId: string) {
  interface Moves {
    state: string;
    stage?: string | null;
    epoch?: number | null;
    step?: number | null;
  }
  const project = await api<{ latestSearchId: string | null; latestJob: { id: string } | null }>(
    `/projects/${projectId}`,
  );
  const said = (m: Moves) => [m.state, m.stage, m.epoch, m.step].join(' ');
  const moves = [];
  for (const id of [project.latestSearchId, project.latestJob?.id])
    if (id) {
      const job = await api<Moves & { candidates?: { state: string; progress?: Moves }[] }>(
        `/projects/${projectId}/jobs/${id}`,
      );
      moves.push(said(job), ...(job.candidates ?? []).map((c) => said(c.progress ?? c)));
    }
  return moves.join(' | ');
}

/**
 * 화면에서 시작한 실제 CPU 학습이 끝나 결과 화면이 열릴 때까지 기다린다. 서버가 2분 안에 새 단계·회차·스텝을 알리는 동안에는
 * 기한의 4배까지 더 기다리고, 멈춘 학습은 기한에 실패한다. 화면의 막대로는 알 수 없다: 처음부터 학습하는 모델은 첫 단계의
 * 길이를 몰라 회차만 말하고 막대에 값을 두지 않는다 (4코어 CPU에서 53초부터 692초까지였고, 학습은 952초에 끝났다).
 */
export async function resultWhileMoving(page: Page, ms: number) {
  const projectId = /\/p\/([^/]+)/.exec(page.url())?.[1] as string;
  await untilWhileMoving(
    '학습 뒤 결과 화면',
    async () => ({ url: page.url(), progress: await trainingMoves(projectId) }),
    (v) => /\/result$/.test(new URL(v.url).pathname),
    (v) => v.progress,
    ms,
  );
}

/** 같은 화면을 밝게·어둡게 한 장씩 저장한다 (docs/http-<이름>-light|dark.png). 합성 데이터만 담긴다. */
export async function shot(page: Page, name: string, fullPage = true) {
  mkdirSync(DOCS, { recursive: true });
  if (fullPage) await page.evaluate(() => window.scrollTo(0, 0));
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({
      path: join(DOCS, `http-${name}-${scheme}.png`),
      // 한 번만 표시하는 라인 키와 통보 서명 암호는 화면 점검 자료에도 남기지 않는다.
      mask: [page.locator('[role="alert"] input[readonly], input[type="password"]')],
      maskColor: '#64748b',
      fullPage,
      animations: 'disabled',
    });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

export async function upload(
  projectId: string,
  files: { name: string; buffer: Buffer; path?: string }[],
  query = '',
) {
  const { id } = await api<{ id: string }>(`/projects/${projectId}/imports/reserve`, {});
  const form = new FormData();
  for (const f of files) form.append('files', new Blob([new Uint8Array(f.buffer)]), f.name);
  for (const f of files) form.append('relativePaths', f.path ?? f.name);
  const res = await fetch(
    `${backend()}/api/v2/projects/${projectId}/imports?jobId=${encodeURIComponent(id)}${query}`,
    { method: 'POST', headers: { 'X-Vision-Token': token() }, body: form },
  );
  if (!res.ok) throw new Error(`업로드 ${res.status} ${await res.text()}`);
  const job = (await res.json()) as { id: string };
  await until(
    '사진 가져오기',
    () => api<{ state: string }>(`/projects/${projectId}/jobs/${job.id}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
  );
}

/** 밝은 바탕, 둥근 부품, 불량이면 어두운 긁힘 사각형. 위치는 사진마다 조금씩 다르다. */
export function detectionImage(i: number, defect: boolean, backgroundOffset = 0) {
  const w = 160;
  const h = 96;
  const x0 = 40 + (i % 5) * 6;
  const y0 = 30 + (i % 4) * 4;
  const rect = { x: x0, y: y0, w: 40, h: 14 };
  const buffer = png(
    w,
    (x, y) => {
      const n = (x * 7 + y * 11 + i * 13) % 12;
      if (defect && x >= rect.x && x < rect.x + rect.w && y >= rect.y && y < rect.y + rect.h)
        return [55, 43, 40];
      return Math.hypot(x - 80, y - 48) < 40
        ? [150 + n, 155 + n, 157 + n]
        : [224 + n + backgroundOffset, 225 + n, 223 + n];
    },
    h,
  );
  return { buffer, rect, width: w, height: h };
}

/**
 * 검출 프로젝트를 만들고 사진 count장(앞의 defects장은 불량 박스)을 올려 확인한 상태로 만든다.
 * 같은 사진은 어느 프로젝트에서나 같은 학습 입력이 된다. 다른 사진이 필요하면 바탕의 밝기 shade를 바꾼다.
 */
export async function seedDetection(name: string, count = 160, defects = 112, shade = 0) {
  const { id } = await api<{ id: string }>('/projects', { name, task: 'detection' });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  const items = Array.from({ length: count }, (_, i) => ({
    name: `part-${String(i).padStart(3, '0')}.png`,
    ...detectionImage(i, i < defects, shade),
    defect: i < defects,
  }));
  for (let s = 0; s < items.length; s += 40)
    await upload(
      id,
      items.slice(s, s + 40).map((it) => ({ name: it.name, buffer: it.buffer })),
    );
  const page = await api<{ items: { id: string; name: string; revision: number }[] }>(
    `/projects/${id}/photos?limit=500`,
  );
  const byName = new Map(page.items.map((p) => [p.name, p]));
  for (const it of items) {
    const photo = byName.get(it.name);
    if (!photo) throw new Error(`올린 사진이 없습니다: ${it.name}`);
    await api(
      `/projects/${id}/photos/${photo.id}/annotation`,
      {
        revision: photo.revision,
        reviewed: true,
        boxes: it.defect ? [{ id: `b-${it.name}`, cls: '긁힘', ...it.rect }] : [],
      },
      'PUT',
    );
  }
  return { id, items };
}

/**
 * 학습 전의 `어느 이름표가 양품입니까?`에 답한다. 양품처럼 보이는 이름도 제안일 뿐이라 한 번은 눌러야 저장된다.
 * 빈 값은 종류만 분류. 답한 뒤에는 `다음: 학습`이 열린다.
 */
export async function answerNormal(page: Page, label: string) {
  const question = page.getByRole('group', { name: /^어느 이름표가 양품입니까/ });
  if (label) await question.getByRole('button', { name: new RegExp(`^${label} · `) }).click();
  else {
    await page.getByRole('button', { name: '종류 분류로 변경…' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '양품 이름표 변경' }).click();
  }
  await expect(question).toHaveCount(0);
  await expect(page.getByRole('button', { name: '다음: 학습', exact: true })).toBeEnabled();
}

/**
 * 학습 강도를 고른다. 사전 학습 파일 없이 시작하는 분류 학습은 길이가 하나라 고를 것이 없다 (R161).
 * 그때는 안내가 있고 강도 칸이 없는 것을 확인하고 false를 돌려준다.
 */
export async function pickStrength(page: Page, name: '빠르게' | '보통' | '꼼꼼하게') {
  await expect(page.locator('.recap')).toBeVisible();
  // 세 줄이 다 찬 뒤에 접힌 안내를 읽는다
  await expect(page.locator('.recap')).not.toContainText('확인하는 중');
  if (await page.getByTestId('scratch-note').count()) {
    await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toHaveCount(0);
    return false;
  }
  // 다른 후보만 처음부터 시작하게 되는 서버에서도 모델은 하나다 (R283). 여기서는 문장 하나가 까닭을 말한다.
  if (await page.getByText(sbStart.defaultStrength('보통')).count()) {
    await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toHaveCount(0);
    return false;
  }
  const radio = page.getByRole('radio', { name });
  if (!(await radio.isVisible())) await page.getByText('학습 방식').click();
  await radio.check({ force: true });
  return true;
}

/**
 * 승인된 사전 학습 파일 없이 검출·분할을 처음부터 학습할 때 시작 전 점검이 요구하는 확인을 체크한다.
 * 그 확인이 없는 화면(분류, 이상 탐지 등)에서는 아무것도 하지 않는다.
 */
export async function confirmScratchStart(page: Page, waitMs = 15_000) {
  // 주소가 먼저 바뀌어도 이전 화면의 확인 상자나 시작 단추를 사용하지 않는다.
  await page.waitForURL(/\/train(?:\/advanced\/[^/?#]+)?(?:[?#].*)?$/, { timeout: waitMs });
  const advanced = new URL(page.url()).pathname.includes('/train/advanced/');
  const screen = advanced
    ? page.locator('.adv-screen').filter({
        hasNot: page.getByText('현재 사진 수와 학습 조건을 확인하고 있습니다.'),
      })
    : // 세 줄의 자리는 읽는 동안에도 있다. 학습 조건을 다 읽은 뒤에야 확인란이 있는지 알 수 있다.
      page.locator('.s3:not(.adv-screen):has(.recap[aria-busy="false"])');
  const selector = '.start-confirm input[type=checkbox]';
  const required = await screen.evaluate((el, css) => !!el.querySelector(css), selector, {
    timeout: waitMs,
  });
  if (required) await screen.locator(selector).check({ timeout: waitMs });
  // 고급 화면에서는 일부러 시작할 수 없는 설정과 진행 중인 후보도 검사한다.
  const start = screen.getByRole('button', { name: '학습 시작', exact: true });
  if (!advanced && (await start.count())) await expect(start).toBeEnabled({ timeout: waitMs });
}

/**
 * 분류 모델이 사진 한 장을 두고 하는 말을 읽는 시험의 학습 사진. 이 사진으로 학습하면 언제나 같은 모델이 나온다.
 * 서버는 새로 들어온 사진을 무작위 사진 번호의 순서로 학습·검증·시험에 나눈다. 한 번에 모두 올리면 학습하는 사진이 매번
 * 달라져 확신도와 합격 기준도 달라지므로, 이름표마다 한 장씩 올려 나누는 순서를 정한다.
 * 모두 30장이 안 되면(each가 15보다 작으면) 서버는 시험 몫을 두지 않고 검증 사진으로 평가한다.
 */
export async function uploadGoodAndBad(id: string, good = '양품', bad = '불량', each = 20) {
  for (let i = 0; i < each; i++)
    await upload(
      id,
      [false, true].map((defect) => {
        const n = defect ? each + i : i;
        return {
          name: `${n}.png`,
          path: `${defect ? bad : good}/${n}.png`,
          buffer: partImage(500 + n, defect),
        };
      }),
    );
}

/**
 * 전제 확인: 모델이 이 양품 사진들을 합격 후보로 보는가. 후보가 아니면 재검이 아니라 불합격이거나 확신도가 낮아 재검이므로,
 * 그 뒤에 읽는 재검 장수와 사유는 시험하려는 것에 대해 아무것도 말하지 않는다.
 */
export async function requirePassCandidates(
  id: string,
  modelId: string,
  photos: Record<string, Buffer>,
  good = '양품',
) {
  for (const [what, photo] of Object.entries(photos)) {
    const form = new FormData();
    form.append('file', new Blob([new Uint8Array(photo)]), 'candidate.png');
    const response = await fetch(`${backend()}/api/v2/projects/${id}/models/${modelId}/predict`, {
      method: 'POST',
      headers: { 'X-Vision-Token': token() },
      body: form,
    });
    const answer = (await response.json()) as Record<string, unknown>;
    expect(
      answer,
      `시험의 전제가 서지 않았습니다: 학습한 모델이 ${what} 사진을 합격 후보로 보지 않습니다 (확신도 ${String(answer.confidence)}).`,
    ).toMatchObject({ prediction: good, heldModelGood: true });
  }
}

/**
 * 합성 사진 몇십 장으로도 흠집을 배우는 검출 설정. 사전 학습 없이 시작한 검출기는 처음 여러 회차의 검증 점수가 0이다.
 * 기본 설정은 10회차 동안 나아지지 않으면 멈추므로, 배우기 전에 끝나 서버가 그 모델을 거절하는 일이 잦다.
 * 거절은 제품의 옳은 답이므로 시험의 학습을 고친다: 정한 회차를 끝까지 돈다.
 */
export const SHORT_DETECTOR = {
  model: 'yolox_tiny',
  inputSize: 320,
  batchSize: 4,
  epochs: 50,
  patience: 50,
  seed: 472,
  learningRate: 0.001,
  augmentation: 'none',
};

type TrainingEnd = {
  id: string;
  state: string;
  stage?: string | null;
  epoch?: number | null;
  step?: number | null;
  error?: string | null;
  failure?: { code: string } | null;
};

/** 빠른 학습 한 번을 끝까지 기다려 서버가 말한 끝(완료, 실패 코드)을 그대로 돌려준다. */
export async function endOfFast(projectId: string, advanced?: object): Promise<TrainingEnd> {
  const job = await api<{ id: string }>(`/projects/${projectId}/training`, {
    speed: 'fast',
    confirmations: ['pretrained_required'],
    ...(advanced ? { advanced } : {}),
  });
  const ended = await untilWhileMoving(
    '학습',
    () => api<TrainingEnd>(`/projects/${projectId}/jobs/${job.id}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    600_000,
  );
  if (ended.state === 'done')
    await until(
      '학습한 모델이 최근 모델이 됨',
      () => api<{ latestModelId: string | null }>(`/projects/${projectId}`),
      (project) => project.latestModelId === job.id,
      60_000,
    );
  return { ...ended, id: job.id };
}

/**
 * 학습을 시작하고, 그 학습이 완료되어 프로젝트의 최근 모델이 될 때까지 기다린다. 그 모델의 id를 돌려준다.
 * 실패하거나 중지된 학습은 상태와 이유를 적어 실패시킨다. 그때 프로젝트의 최근 모델은 이전 학습의 것이다.
 */
export async function trainFast(projectId: string, advanced?: object): Promise<string> {
  const ended = await endOfFast(projectId, advanced);
  if (ended.state !== 'done')
    throw new Error(
      `학습이 완료되지 않았습니다: ${ended.id} ${ended.state} ${ended.failure?.code ?? ''} ${ended.error ?? ''}`,
    );
  return ended.id;
}

/** 회전한 긴 막대 하나가 있는 128×128 합성 부품 사진. 막대의 정답 회전 박스를 함께 돌려준다. */
export function barImage(i: number) {
  const size = 128;
  const angle = ((i * 37) % 160) - 80;
  const cx = 56 + ((i * 7) % 16);
  const cy = 56 + ((i * 5) % 16);
  const width = 64 + ((i * 3) % 14);
  const height = 14 + (i % 4);
  const t = (angle * Math.PI) / 180;
  const buffer = png(size, (x, y) => {
    const dx = x + 0.5 - cx;
    const dy = y + 0.5 - cy;
    const u = dx * Math.cos(t) + dy * Math.sin(t);
    const v = -dx * Math.sin(t) + dy * Math.cos(t);
    const n = (x * 7 + y * 11 + i * 13) % 10;
    return Math.abs(u) <= width / 2 && Math.abs(v) <= height / 2
      ? [45 + n, 40 + n, 38 + n]
      : [225 + n, 226 + n, 224 + n];
  });
  const r = { cx, cy, width, height, angle };
  const half = (Math.abs(Math.cos(t)) * width + Math.abs(Math.sin(t)) * height) / 2;
  const halfY = (Math.abs(Math.sin(t)) * width + Math.abs(Math.cos(t)) * height) / 2;
  return {
    buffer,
    size,
    rotated: r,
    envelope: { x: cx - half, y: cy - halfY, w: half * 2, h: halfY * 2 },
  };
}

/** 전체 기간의 결정 기록에 프로젝트, 검색 여부, 저장 시각과 파일 형식이 모두 있어야 한다. */
export function expectLedgerName(filename: string, project: string, ext: string, search = false) {
  const prefix = project + (search ? '_결정 기록 검색' : '_결정 기록');
  expect(filename.slice(0, prefix.length)).toBe(prefix);
  const title = filename.slice(prefix.length);
  expect(title).toMatch(/^ 전체 기간_\d{4}-\d{2}-\d{2}_\d{4}\.(csv|jsonl)$/);
  expect(title.endsWith(`.${ext}`)).toBe(true);
}
