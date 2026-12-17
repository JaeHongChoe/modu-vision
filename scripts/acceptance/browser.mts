import { createRequire } from 'node:module';
import { copyFileSync, mkdirSync, readFileSync, writeFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { partImage, writeSegmentationSet } from '../../web/e2e-http/images.ts';

const requireWeb = createRequire(new URL('../../web/package.json', import.meta.url));
const { chromium, expect } = requireWeb('@playwright/test');
const root = process.env.MV_DATA!;
const baseURL = process.env.MV_TEAM_URL ?? 'https://localhost:28443';
const out = process.env.MV_ACCEPTANCE_SHOTS ?? join(root, 'tmp', 'screenshots');
mkdirSync(out, { recursive: true });
const scratch = join(root, 'tmp', randomBytes(4).toString('hex'));
mkdirSync(scratch, { recursive: true });
const browser = await chromium.launch({ downloadsPath: scratch });
const adminPassword = readFileSync(join(root, 'admin-password'), 'utf8').trim();
const password = randomBytes(20).toString('hex');
const admin = await browser.newPage({ baseURL, ignoreHTTPSErrors: true });
let page = admin;
let modelPage = '';
let project = '';
let inspection = '';
let run = '';
const failures: string[] = [];
const role = (name: string | RegExp, type = 'button') => page.getByRole(type, { name, exact: typeof name === 'string' });
const label = (name: string) => page.getByLabel(name, { exact: true });
async function step(id: string, action: () => Promise<unknown>) {
  const start = performance.now();
  let status = '완료';
  let detail: unknown;
  try { detail = await action(); } catch (error) {
    status = '미완료';
    failures.push(id);
    detail = String(error).split('Call log:')[0].slice(0, 1200);
  }
  const ms = Math.round(performance.now() - start);
  const screenshot = `${out}/${id}.png`;
  await page.screenshot({
    path: screenshot,
    mask: [label('키'), label('서명 암호'), label('비밀번호')],
    timeout: 5000,
  }).catch(() => {});
  console.log(JSON.stringify({ id, status, ms, screenshot, detail }));
}
async function login(user: string, secret: string) {
  await page.goto('/');
  await label('사용자 이름').fill(user);
  await label('비밀번호').fill(secret);
  await role('로그인').click();
  await role('오늘', 'heading').waitFor();
}
async function management(name: string) {
  const current = new URL(page.url()).pathname;
  if (!current.startsWith('/admin/')) {
    await page.getByLabel(/계정 메뉴/).click();
    await page.getByRole('link', { name: '관리', exact: true }).click();
  }
  await role(name, 'link').click();
}
async function create(name: string, type = '양품/불량 분류') {
  await page.goto('/');
  await page.getByText(type, { exact: true }).click();
  await label('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await page.waitForURL(/\/data$/);
  return /\/p\/([^/]+)/.exec(page.url())![1];
}
async function choose(button: string, files: string | string[]) {
  const [input] = await Promise.all([
    page.waitForEvent('filechooser'), role(button).click(),
  ]);
  await input.setFiles(files);
}
function dataset(path: string, good: number, bad: number) {
  for (const [name, count, badPhoto] of [['양품', good, false], ['불량', bad, true]] as const) {
    const dir = join(path, name);
    mkdirSync(dir, { recursive: true });
    for (let i = 0; i < count; i++) {
      writeFileSync(join(dir, `photo-${i}.png`), partImage((badPhoto ? 10000 : 100) + i, badPhoto));
    }
  }
}
async function get(path: string) {
  const response = await page.request.get('/api/v2' + path);
  if (!response.ok()) throw Error(`GET ${path}: ${response.status()}`);
  return response.json();
}
async function paint(xRatio: number, yRatio: number) {
  const stage = page.getByLabel(/마스크 편집 영역/);
  await stage.scrollIntoViewIfNeeded();
  const box = await stage.boundingBox();
  if (!box) throw Error('Mask area unavailable');
  const x = box.x + box.width * xRatio;
  const y = box.y + box.height * yRatio;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 25, y + 12, { steps: 8 });
  await page.mouse.up();
  await page.getByText(/저장 전 1획/).waitFor();
}
const train = () => role('학습 시작').click();
const result = () => page.waitForURL(/\/result$/, { timeout: 260_000 });
page.setDefaultTimeout(6500);

try {
  const mode = process.argv[2] ?? 'main';
  await page.goto('/');
  await step(mode + '-01-login', () => login('admin', adminPassword));
  if (mode === 'home') {
    await step('61-home-before', async () => {
      const response = await page.request.get('/api/v2/home');
      return { status: response.status(), body: await response.json() };
    });
    await step('62-home-after', async () => {
      const folder = join(scratch, 'one-photo');
      mkdirSync(folder);
      writeFileSync(join(folder, 'sample.png'), partImage(123, true));
      await create('신규 검출 프로젝트', '불량 위치 검출');
      await choose('사진 더 넣기', [join(folder, 'sample.png')]);
      await page.getByText(/사진 1장을 가져왔습니다/).waitFor();
      await page.goto('/');
      const response = await page.request.get('/api/v2/home');
      const text = await response.text();
      await page.waitForTimeout(1500);
      return { status: response.status(), result: text.slice(0, 130), visible: (await page.locator('#main').innerText()).slice(0, 700) };
    });
  }
  if (mode === 'restored' || mode === 'upgraded' || mode === 'same-path') {
    const saved = JSON.parse(readFileSync(join(root, 'tmp', 'classification.json'), 'utf8'));
    project = saved.project;
    await step(mode + '-photos', async () => {
      await page.goto('/p/' + project + '/data');
      const img = page.locator('.thumb img').first();
      const src = await img.getAttribute('src');
      const response = await page.request.get(src);
      if (!response.ok()) throw Error('Thumbnail status ' + response.status());
      return { status: response.status() };
    });
    await step(mode + '-predict', async () => {
      await page.goto('/p/' + project + '/result');
      const single = join(scratch, 'recovery.png');
      writeFileSync(single, partImage(90001, true));
      await choose('사진 선택', single);
      await page.getByText(/^(합격|불합격|재검)$/).last().waitFor();
    });
    await step(mode + '-records', async () => {
      const runs = await get('/projects/' + project + '/inspections');
      const entries = Array.isArray(runs) ? runs : runs.items;
      if (!entries?.length) throw Error('No inspection runs after recovery');
      await page.goto('/p/' + project + '/result/inspect/' + entries[0].id);
      return { runs: entries.length, status: entries[0].state, inspected: entries[0].processed };
    });
  }
  if (mode === 'ops-extra') {
    ({ project, modelPage } = JSON.parse(readFileSync(join(root, 'tmp', 'classification.json'), 'utf8')));
    await step('63-single-folder', async () => {
      await page.goto('/p/' + project + '/result');
      await role('폴더 검사 시작').click();
      await page.getByText('서버 폴더', { exact: true }).click();
      await label('서버에 등록된 입력 폴더').selectOption('인수 입력');
      await role('검사 시작').click();
      await page.waitForURL(/\/inspect\/[a-f0-9]{32}$/);
      run = '/projects/' + project + '/inspections/' + page.url().split('/').pop();
      await expect.poll(async () => (await get(run)).state, { timeout: 55_000 }).toBe('completed');
      const snapshot = await get(run);
      return { processed: snapshot.processed, counts: snapshot.counts };
    });
    if (process.argv[3] !== 'single-only') {
      await step('64-watch-pause-resume', async () => {
        const runs = await get('/projects/' + project + '/inspections');
        const active = (Array.isArray(runs) ? runs : runs.items).find(item => item.state === 'running' && item.watch);
        if (!active) throw Error('No live watch');
        run = '/projects/' + project + '/inspections/' + active.id;
        await page.goto('/p/' + project + '/result/inspect/' + active.id);
        await role('일시 정지').click();
        await expect.poll(async () => (await get(run)).state).toBe('paused');
        const before = (await get(run)).processed;
        const suffix = randomBytes(2).toString('hex');
        for (const i of [0, 1]) {
          const path = join(root, 'incoming', `during-pause-${suffix}-${i}.png`);
          writeFileSync(path + '.tmp', partImage(parseInt(suffix, 16) + i + 200000, i === 0));
          renameSync(path + '.tmp', path);
        }
        await page.waitForTimeout(2400);
        const paused = await get(run);
        await role('다시 시작').click();
        await expect.poll(async () => (await get(run)).processed, { timeout: 25000 }).toBe(before + 2);
        return { before, paused: paused.processed, resumed: (await get(run)).processed };
      });
      await step('65-watch-stop', async () => {
        await role('감시 중지').click();
        await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
        await expect.poll(async () => (await get(run)).state).toBe('aborted');
        return (await get(run)).state;
      });
      await step('66-decisions-date-csv', async () => {
        const saved = await get('/projects/' + project + '/decisions?limit=1000');
        if (!saved.items.length) throw Error('No decisions found');
        const day = saved.items[0].time.slice(0, 10);
        await page.goto('/admin/decisions');
        await page.getByRole('combobox').selectOption(project);
        await label('시작일').fill(day);
        await label('종료일').fill(day);
        await role('조회').click();
        await page.getByRole('table').locator('tbody tr').first().waitFor();
        const [download] = await Promise.all([
          page.waitForEvent('download', { timeout: 10000 }), role('CSV로 내려받기').click(),
        ]);
        const csv = readFileSync(await download.path(), 'utf8').trim();
        return { date: day, recorded: saved.items.length, csvRecords: csv.split('\n').length - 1 };
      });
    }
  }
  if (mode === 'main') {
    const data = join(scratch, 'classification');
    dataset(data, 60, 12);
    await step('02-admin-users', async () => {
      await management('사용자');
      for (const user of ['quality-at', 'inspector-at', 'viewer-at']) {
        if (await page.getByText(user, { exact: true }).count()) continue;
        await label('사용자 이름').fill(user);
        await label('비밀번호').fill(password);
        await role('사용자 추가').click();
        await page.getByText(user, { exact: true }).waitFor();
      }
    });
    await step('03-admin-gpu', async () => {
      await management('GPU');
      return get('/server/gpus');
    });
    await step('04-admin-storage', () => management('저장 공간'));
    await step('05-admin-folder', async () => {
      await management('감시 폴더');
      await label('이름').fill('인수 입력');
      await label('입력 폴더 경로').fill(join(root, 'incoming'));
      await page.getByLabel(/판정별 복사 폴더 경로/).fill(join(root, 'sorted'));
      await role('등록').click();
      await page.getByText('인수 입력', { exact: true }).waitFor();
    });
    const qualityContext = await browser.newContext({ baseURL, ignoreHTTPSErrors: true });
    const quality = await qualityContext.newPage();
    quality.setDefaultTimeout(6500);
    page = quality;
    await step('06-quality-login', () => login('quality-at', password));
    if (await label('사용자 이름').count()) page = admin;
    await step('07-classification-create', async () => { project = await create('인수 분류 60+12'); });
    await step('08-classification-import', async () => {
      await choose('폴더 선택', data);
      await page.getByText(/사진 72장을 가져왔습니다/).waitFor({ timeout: 35_000 });
      return project;
    });
    await step('09-training-ready', () => role(/다음: 학습/).click());
    await step('10-training-submit', async () => {
      const sent = page.waitForResponse(r => r.url().endsWith('/training') && r.request().method() === 'POST', { timeout: 15000 });
      await train();
      const response = await sent;
      return { status: response.status(), body: await response.json() };
    });
    await step('11-training-browser-closed', async () => {
      const context = page.context();
      const url = page.url();
      await page.close();
      await new Promise(resolve => setTimeout(resolve, 1500));
      page = await context.newPage();
      page.setDefaultTimeout(6500);
      await page.goto(url);
      await result();
      modelPage = page.url();
      const state = await get('/projects/' + project);
      const filename = join(root, 'tmp', 'classification.json');
      writeFileSync(filename, JSON.stringify({ project, model: state.latestModelId, modelPage }), { mode: 0o600 });
      return { project, model: state.latestModelId, job: await get('/projects/' + project + '/jobs/' + state.latestModelId) };
    });
  }
  if (mode === 'resume') {
    project = process.argv[3];
    await step('11b-training-resume', async () => {
      const state = await get('/projects/' + project);
      if (!state.latestModelId) throw Error('No persisted model');
      modelPage = baseURL + '/p/' + project + '/result';
      await page.goto(modelPage);
      await role('폴더 검사 시작').waitFor();
      writeFileSync(join(root, 'tmp', 'classification.json'), JSON.stringify({
        project, model: state.latestModelId, modelPage,
      }), { mode: 0o600 });
      return { project, model: state.latestModelId };
    });
  }
  if (mode === 'gpu' || mode === 'active-edit') {
    const activeEdit = mode === 'active-edit';
    const folder = join(scratch, 'classification');
    dataset(folder, 60, 12);
    await step(activeEdit ? '46-cpu-import' : '41-gpu-import', async () => {
      project = await create(activeEdit ? '인수 연산 중 이름표 편집' : '인수 GPU 분류 60+12');
      await choose('폴더 선택', folder);
      await page.getByText(/사진 72장을 가져왔습니다/).waitFor();
      await role(/다음: 학습/).click();
    });
    let job;
    const started = performance.now();
    await step(activeEdit ? '47-cpu-submit' : '42-gpu-submit', async () => {
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith('/training') && r.request().method() === 'POST', { timeout: 15000 }),
        train(),
      ]);
      if (response.status() !== 202) throw Error('Training ' + response.status());
      job = (await response.json()).id;
      return job;
    });
    if (job) {
      if (!activeEdit) await step('43-gpu-second-training', async () => {
        const path = '/api/v2/projects/' + project + '/training';
        const response = await page.evaluate(async (url) => {
          const csrf = document.cookie.split('; ').find((c) => c.startsWith('__Host-mv-csrf=')).split('=')[1];
          const reply = await fetch(url, {
            method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
            body: JSON.stringify({ speed: 'fast' }),
          });
          return { status: reply.status, body: await reply.json() };
        }, path);
        return response;
      });
      await step(activeEdit ? '48-active-label' : '44-gpu-label-during-training', async () => {
        const jobUrl = '/projects/' + project + '/jobs/' + job;
        if (activeEdit) await expect.poll(async () => (await get(jobUrl)).stage, { timeout: 25_000 }).toBe('training');
        await page.goto('/p/' + project + '/data');
        const jobBefore = await get(jobUrl);
        const first = page.locator('.thumb').first();
        await first.click();
        await role(/→ 양품/).click();
        await page.getByText(/1장을 '양품'\(으\)로 이동했습니다/).waitFor();
        const jobAfter = await get(jobUrl);
        return { before: jobBefore.stage, after: jobAfter.stage, manifestUnchanged: jobBefore.manifestDigest === jobAfter.manifestDigest };
      });
      await step(activeEdit ? '49-cpu-result' : '45-gpu-result', async () => {
        await expect.poll(async () => (await get('/projects/' + project + '/jobs/' + job)).state,
          { timeout: 220000 }).toBe('done');
        const state = await get('/projects/' + project);
        await page.goto('/p/' + project + '/result');
        return {
          project, model: state.latestModelId, totalMs: Math.round(performance.now() - started),
          job: await get('/projects/' + project + '/jobs/' + job),
        };
      });
    }
  }
  if (mode === 'editor') {
    project = process.argv[3];
    const url = '/p/' + project + '/data';
    const colleague = 'labeler-' + randomBytes(3).toString('hex');
    let other;
    await step('51-edit-concurrent', async () => {
      await management('사용자');
      await label('사용자 이름').fill(colleague);
      await label('비밀번호').fill(password);
      await role('사용자 추가').click();
      await page.getByText(colleague, { exact: true }).waitFor();
      await page.goto('/p/' + project + '/settings');
      await label(colleague + ' 역할').selectOption({ label: '라벨러' });
      await page.goto(url);
      await role(/^s08\.png/).click();
      await paint(0.5, 0.5);
      other = await browser.newPage({ baseURL, ignoreHTTPSErrors: true });
      other.setDefaultTimeout(6500);
      page = other;
      await login(colleague, password);
      await page.goto(url);
      await role(/^s08\.png/).click();
      await paint(0.57, 0.5);
      const save = async () => {
        const [response] = await Promise.all([
          page.waitForResponse(r => r.url().endsWith('/mask') && r.request().method() === 'PUT'),
          role('저장').click(),
        ]);
        return response.status();
      };
      page = admin;
      const first = await save();
      page = other;
      const second = await save();
      await page.getByText(/다른 곳에서 이 사진의 마스크를 먼저 수정했습니다/).waitFor();
      return { first, second };
    });
    if (other) await step('52-edit-expired', async () => {
      page = other;
      await page.goto(url);
      await role(/^s09\.png/).click();
      await paint(0.52, 0.47);
      const token = (await page.context().cookies()).find(c => c.name === '__Host-mv-session');
      if (!token) throw Error('Session cookie missing');
      const hash = createHash('sha256').update(token.value).digest('hex');
      execFileSync('.team-backend/bin/python', [
        '-c', 'import sqlite3,sys; con=sqlite3.connect(sys.argv[1]); con.execute("UPDATE sessions SET expires=0 WHERE token_hash=?", (sys.stdin.read(),)); con.commit()',
        join(root, 'accounts', 'accounts.sqlite'),
      ], { input: hash });
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith('/mask') && r.request().method() === 'PUT'),
        role('저장').click(),
      ]);
      await role('로그인', 'heading').waitFor();
      return { status: response.status() };
    });
  }
  if (mode === 'operate') {
    ({ project, modelPage } = JSON.parse(readFileSync(join(root, 'tmp', 'classification.json'), 'utf8')));
    await page.goto(modelPage);
    const single = join(scratch, 'holdout.png');
    writeFileSync(single, partImage(90001, true));
    await step('12-single-check', async () => {
      await choose('사진 선택', single);
      await page.getByText(/^(합격|불합격|재검)$/).last().waitFor();
    });
    if (!process.env.ACCEPTANCE_SKIP_WATCH) await step('13-live-start', async () => {
      await role('폴더 검사 시작').click();
      await role('실시간 검사 시작하기').click();
      await role(/이름 바꾸기/, 'radio').check();
      await label('서버에 등록된 입력 폴더').selectOption('인수 입력');
      await role('실시간 검사 시작').click();
      await page.waitForURL(/\/inspect\/[a-f0-9]{32}$/);
      inspection = page.url();
      run = '/projects/' + project + '/inspections/' + inspection.split('/').pop();
    });
    if (run) {
      await step('14-live-throughput', async () => {
        for (let i = 0; i < 25; i++) {
          const path = join(root, 'incoming', `live-${i}.png`);
          writeFileSync(path + '.tmp', i === 0 ? Buffer.from('broken') : partImage(96000 + i, i % 2 === 0));
          renameSync(path + '.tmp', path);
        }
        await expect.poll(async () => (await get(run)).processed, { timeout: 70_000 }).toBeGreaterThanOrEqual(25);
        return get(run);
      });
      await step('15-live-restart', async () => {
        execFileSync('bash', ['scripts/acceptance/service.sh', 'restart'], { timeout: 100_000 });
        const fresh = await browser.newContext({ baseURL, ignoreHTTPSErrors: true });
        page = await fresh.newPage();
        page.setDefaultTimeout(6500);
        await login('admin', adminPassword);
        await page.goto(inspection);
        const path = join(root, 'incoming', 'after-restart.png');
        copyFileSync(single, path + '.tmp');
        renameSync(path + '.tmp', path);
        await new Promise(resolve => setTimeout(resolve, 4000));
        return get(run);
      });
    }
    await step('16-line-sdk', async () => {
      await page.goto('/admin/line-keys');
      await page.getByRole('combobox').selectOption(project);
      await role('키 발급').click();
      const shown = page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
      const key = await shown.getByLabel('키', { exact: true }).inputValue();
      await shown.getByRole('button', { name: '복사했습니다. 닫기' }).click();
      const { model } = JSON.parse(readFileSync(join(root, 'tmp', 'classification.json'), 'utf8'));
      const url = baseURL + '/api/v2/projects/' + project + '/models/' + model + '/infer';
      return execFileSync('.team-backend/bin/python', ['scripts/acceptance/line.py', root, url, single], {
        input: key, encoding: 'utf8', timeout: 25000,
        env: { ...process.env, PYTHONPATH: 'integrations/python' },
      }).trim();
    });
    await step('16b-webhook-local-policy', async () => {
      await label('수신 주소').fill('https://127.0.0.1:28445/acceptance');
      await role('저장').click();
      await page.getByText(/HTTPS 주소를 입력하십시오/).waitFor();
      return 'Loopback rejected in the browser';
    });
    await step('17-decisions-view', async () => {
      await management('결정 기록');
      await page.getByRole('combobox').selectOption(project);
      const day = new Date().toISOString().slice(0, 10);
      await label('시작일').fill(day);
      await label('종료일').fill(day);
      await role('조회').click();
      const download = page.waitForEvent('download', { timeout: 9000 });
      await role('CSV로 내려받기').click();
      const path = await (await download).path();
      return { csvLines: readFileSync(path, 'utf8').trim().split('\n').length };
    });
    const inspector = 'inspector-' + randomBytes(3).toString('hex');
    const viewer = 'viewer-' + randomBytes(3).toString('hex');
    await step('18-project-roles', async () => {
      await management('사용자');
      for (const user of [inspector, viewer]) {
        await label('사용자 이름').fill(user);
        await label('비밀번호').fill(password);
        await role('사용자 추가').click();
        await page.getByText(user, { exact: true }).waitFor();
      }
      await page.goto('/p/' + project + '/settings');
      await label(inspector + ' 역할').selectOption({ label: '검사자' });
      await label(viewer + ' 역할').selectOption({ label: '보기 전용' });
    });
    await step('19-viewer-training', async () => {
      page = await browser.newPage({ baseURL, ignoreHTTPSErrors: true });
      page.setDefaultTimeout(6500);
      await login(viewer, password);
      await page.goto('/p/' + project + '/train');
      await page.getByText('학습은 담당자와 팀원이 시작합니다', { exact: true }).waitFor();
      if (await role('학습 시작').count()) throw Error('Training visible to viewer');
    });
    await step('20-inspector-queue', async () => {
      page = await browser.newPage({ baseURL, ignoreHTTPSErrors: true });
      page.setDefaultTimeout(6500);
      await login(inspector, password);
      await role(/인수 분류 60\+12.*재검 맡고 확인 시작/).first().click();
      await role(/불합격으로 확정/).first().waitFor();
      await page.keyboard.press('f');
      await page.getByText(/불합격으로 확정해 서버에 기록했습니다/).first().waitFor();
      await page.keyboard.press('z');
      const confirmed = page.getByText(/확정함: 불합격/).first();
      const zCleared = await confirmed.waitFor({ state: 'hidden', timeout: 2000 }).then(() => true, () => false);
      let buttonCleared = null;
      if (!zCleared) {
        await role('확정 되돌리기').first().click();
        buttonCleared = await confirmed.waitFor({ state: 'hidden', timeout: 3500 }).then(() => true, () => false);
      }
      return { zCleared, buttonCleared };
    });
  }
  if (mode === 'scale') {
    const data = join(scratch, 'bulk');
    dataset(data, 1000, 1000);
    await step('31-scale-create', async () => { project = await create('인수 대량 2000'); });
    await step('32-scale-import', async () => {
      await choose('폴더 선택', data);
      await page.getByText(/사진 2,?000장을 가져왔습니다/).waitFor({ timeout: 150_000 });
      return project;
    });
    const corner = join(scratch, 'corner');
    dataset(corner, 2, 2);
    copyFileSync(join(corner, '양품', 'photo-0.png'), join(corner, '불량', 'duplicate.png'));
    writeFileSync(join(corner, '불량', 'broken.png'), 'not an image');
    writeFileSync(join(corner, 'README.txt'), 'generated text');
    await step('33-corner-create', () => create('인수 중복 손상'));
    await step('34-corner-import', async () => {
      await choose('폴더 선택', corner);
      await page.getByText(/가져왔습니다/).first().waitFor();
      return (await page.locator('#main').innerText()).slice(0, 2400);
    });
  }
  if (mode === 'spatial') {
    const data = join(scratch, 'yolo');
    mkdirSync(data);
    writeFileSync(join(data, 'classes.txt'), 'scratch\n');
    for (let i = 0; i < 12; i++) {
      writeFileSync(join(data, `yo-${i}.png`), partImage(32000 + i, true));
      writeFileSync(join(data, `yo-${i}.txt`), '0 0.5 0.55 0.65 0.65\n');
    }
    await step('21-yolo-create', () => create('인수 YOLO', '불량 위치 검출'));
    await step('22-yolo-preview', async () => {
      const direct = role('박스가 있는 폴더 가져오기');
      if (await direct.count()) await direct.click();
      else {
        await role('도구').click();
        await role(/^이름표 가져오기/, 'menuitem').click();
      }
      await page.getByText('YOLO', { exact: true }).click();
      await choose('폴더 고르기', data);
      await page.getByText('확인한 이름표로 가져오기', { exact: true }).click();
      await role('미리보기').click();
      await page.getByRole('group', { name: '미리보기 결과' }).waitFor({ timeout: 35_000 });
    });
    await step('23-yolo-import', async () => {
      await role('가져오기').click();
      await page.getByText(/사진 12장을 확인한 이름표로 가져왔습니다/).waitFor();
      await page.keyboard.press('Escape');
    });
    await step('24-yolo-readiness', async () => {
      await role(/다음: 학습/).click();
      return (await page.locator('#main').innerText()).slice(0, 2600);
    });
    await step('24b-yolo-training', async () => {
      await train();
      await result();
    });
  }
  if (mode === 'spatial' || mode === 'seg') {
    const generated = writeSegmentationSet(scratch, 12, 8);
    const seg = join(scratch, 'png-only');
    mkdirSync(seg);
    for (let i = 0; i < 12; i++) {
      const name = `s${String(i).padStart(2, '0')}.png`;
      copyFileSync(join(generated, name), join(seg, name));
    }
    await step('25-seg-create', () => create('인수 수동 마스크', '불량 영역 분할'));
    await step('26-seg-photos', async () => {
      await choose('폴더 선택', seg);
      await page.getByText(/사진 12장을 가져왔습니다/).waitFor();
    });
    await step('27-seg-masks', async () => {
      const noDefect = role(/^불량 없음으로 저장/);
      const stage = page.getByLabel(/마스크 편집 영역/);
      const saveMask = async (action: () => Promise<void>) => {
        const [response] = await Promise.all([
          page.waitForResponse(r => r.url().endsWith('/mask') && r.request().method() === 'PUT',
            { timeout: 12000 }),
          action(),
        ]);
        if (!response.ok()) throw Error('Mask save ' + response.status());
      };
      const pick = async (i: number) => {
        const name = `s${String(i).padStart(2, '0')}.png`;
        await role(new RegExp('^' + name)).click();
        await expect(stage).toHaveAttribute('aria-label', name + ' 마스크 편집 영역');
      };
      await role('불량 종류 추가').click();
      await label('불량 종류 이름').fill('pit');
      await role('저장').filter({ visible: true }).first().click();
      for (let i = 0; i < 8; i++) {
        await pick(i);
        await saveMask(() => noDefect.click());
      }
      for (let i = 8; i < 12; i++) {
        await pick(i);
        await paint((30 + i * 2) / 96, (31 + i % 10) / 96);
        await saveMask(() => role('저장').click());
      }
      await page.getByText(/확인한 사진 12 \/ 12장/).waitFor();
    });
    await step('28-seg-training', async () => {
      await role(/다음: 학습/).click();
      await train();
      await result();
    });
  }
} finally {
  console.log(JSON.stringify({ failures }));
  await browser.close();
}
