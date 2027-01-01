import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, rmSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build, preview, type PreviewServer } from 'vite';
import { OPENED_ENV } from './opened';

/**
 * 진짜 백엔드를 이 워크트리에서 띄우고(CPU, 임시 데이터 폴더), 그 앞에 HTTP 어댑터로 빌드한 웹을 세운다.
 * 시험이 끝나면 프로세스를 모두 끄고 임시 폴더를 지운다.
 *
 * 서버는 둘이다. 하나는 제품이 나가는 값 그대로이고, 하나는 이번 버전이 닫아 두는 라인 연동과 자동 합격을 연 시험용
 * 서버다(web/e2e-line/serve_opened.py). 어느 시험이 뒤의 것을 쓰는지는 opened.ts에 있다.
 *
 * 학습은 실제 엔진(GetiTune EfficientNet-B0, CPU)이다. 엔진 환경은 `MV_E2E_ENGINE_PYTHON`(또는 MODU_GETITUNE_PYTHON)이
 * 가리키는 인터프리터이며 읽기만 한다 (설치는 docs/rebuild/engine-getitune.md). 사전학습 가중치는 받지 않는다.
 * 분류를 처음부터 학습하면 강도와 관계없이 100단계를 채울 때까지 이어진다 (backend/api/v2/scratch_recipe.py).
 */
const WEB = resolve(fileURLToPath(new URL('..', import.meta.url)));
const REPO = resolve(WEB, '..');

export const WEB_PORT = Number(process.env.MV_E2E_WEB_PORT ?? 4175);
export const OPENED_WEB_PORT = Number(process.env.MV_E2E_OPENED_WEB_PORT ?? WEB_PORT + 1);

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

async function waitFor(what: string, ok: () => Promise<boolean> | boolean, ms: number) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await ok()) return;
    await sleep(250);
  }
  throw new Error(`시간 안에 준비되지 않았어요: ${what}`);
}

function enginePython(): string {
  const py = process.env.MV_E2E_ENGINE_PYTHON ?? process.env.MODU_GETITUNE_PYTHON;
  if (!py || !existsSync(py))
    throw new Error(
      'MV_E2E_ENGINE_PYTHON(또는 MODU_GETITUNE_PYTHON)에 GetiTune 엔진 환경의 파이썬 경로를 지정하십시오 (docs/rebuild/engine-getitune.md).',
    );
  return py;
}

function python(): string {
  const py = process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON;
  if (!py) throw new Error('MV_E2E_PYTHON(또는 VISION_AI_PYTHON)에 파이썬 경로를 지정하십시오.');
  return py;
}

/** 이 파이썬에 opentelemetry가 없으면 고정 버전을 임시 폴더에만 설치해 PYTHONPATH로 얹는다 (venv는 건드리지 않는다). */
function otelOverlay(py: string, tmp: string): string | undefined {
  if (spawnSync(py, ['-c', 'import opentelemetry.sdk'], { stdio: 'ignore' }).status === 0)
    return undefined;
  const cached = process.env.MV_E2E_OTEL_DEPS;
  if (cached && existsSync(cached)) return cached;
  const target = cached ?? join(tmp, 'deps');
  const r = spawnSync(
    py,
    ['-m', 'pip', 'install', '--quiet', '--target', target, 'opentelemetry-sdk==1.45.2'],
    {
      encoding: 'utf8',
    },
  );
  if (r.status !== 0) throw new Error(`opentelemetry-sdk 설치 실패:\n${r.stderr}`);
  return target;
}

/**
 * 파일 없이 처음부터 학습한 검출 모델은 시험이 쓸 수 있는 시간 안에 아무것도 배우지 못하고, 제품은 그런 모델을 남기지 않는다
 * (backend/engine/finished_model.py). 모델이 있어야 시작하는 시험은 학습 뒤의 화면을 보므로 이 서버의 학습 프로세스는
 * 검출 모델만 그 점검에서 뺀다. 분류의 점검은 그대로 돌고, 검출의 점검은 backend/tests/test_finished_model.py가 본다.
 */
const KEEP_UNLEARNED_DETECTORS = `
import os
if os.environ.get("MODU_VISION_LOCAL_WORKER_TOKEN"):
    try:
        import backend.engine.finished_model as finished
    except ImportError:
        pass  # the separate interpreter of the engine
    else:
        check = finished.require_learned
        finished.require_learned = lambda root, task, *args, **kwargs: (
            None if task == "detection" else check(root, task, *args, **kwargs))
`;

type Site = { backend?: ChildProcess; web?: PreviewServer; tmp: string; sharedRoot: string };
const sites: Site[] = [];

function killGroup(backend: ChildProcess | undefined, signal: NodeJS.Signals) {
  if (!backend?.pid) return;
  try {
    process.kill(-backend.pid, signal);
  } catch {
    /* 이미 끝남 */
  }
}

async function end({ backend, web, tmp, sharedRoot }: Site) {
  await web?.close();
  if (backend?.pid && backend.exitCode === null) {
    killGroup(backend, 'SIGTERM');
    await Promise.race([new Promise((r) => backend.once('exit', r)), sleep(15_000)]);
    killGroup(backend, 'SIGKILL');
  }
  if (sharedRoot) rmSync(sharedRoot, { recursive: true, force: true });
  if (tmp) rmSync(tmp, { recursive: true, force: true });
}

async function teardown() {
  await Promise.all(sites.splice(0).map(end));
}

/** 두 서버가 같은 화면 파일을 쓴다. 작은 시험 폴더로도 여러 묶음 업로드를 걷도록 묶음을 25장으로 줄인다. */
async function buildWeb(outDir: string) {
  process.env.VITE_API = 'http';
  process.env.VITE_UPLOAD_BATCH_FILES = '25';
  await build({ root: WEB, logLevel: 'warn', build: { outDir, emptyOutDir: true } });
}

export default async function globalSetup() {
  // 서버는 제 프로세스 그룹에서 돈다. 실행이 신호로 끝나면(timeout 명령, 닫힌 연결) Playwright가 정리를 부르지 않아 서버만 남는다.
  for (const [signal, code] of [
    ['SIGTERM', 143],
    ['SIGHUP', 129],
  ] as const)
    process.once(signal, () => void teardown().finally(() => process.exit(code)));
  const outDir = mkdtempSync(join(tmpdir(), 'mv-web-dist-'));
  sites.push({ tmp: outDir, sharedRoot: '' });
  try {
    await buildWeb(outDir);
    const started = await Promise.allSettled([start(false, outDir), start(true, outDir)]);
    for (const one of started) if (one.status === 'rejected') throw one.reason;
  } catch (e) {
    await teardown();
    throw e;
  }
  return teardown;
}

/** 시험용 시작 코드는 데이터 폴더를 스스로 만들고 그 자리를 알린 뒤, 나머지 환경을 표준 입력으로 받아 시작한다. */
async function startOpened(py: string, pythonPath: string) {
  const child = spawn(py, ['-m', 'web.e2e-line.serve_opened'], {
    cwd: REPO,
    env: { ...process.env, PYTHONPATH: pythonPath, PYTHONUNBUFFERED: '1' },
    detached: true,
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let log = '';
  let dir = '';
  const read = (b: Buffer) => {
    log += b.toString();
    dir = /MV_OPENED_DIR=(.+)\n/.exec(log)?.[1] ?? '';
  };
  child.stdout.on('data', read);
  child.stderr.on('data', read);
  await waitFor('시험용 서버의 폴더', () => dir !== '' || child.exitCode !== null, 60_000);
  child.stdout.off('data', read);
  child.stderr.off('data', read);
  if (!dir) throw new Error(`시험용 서버가 시작하지 못했어요:\n${log.slice(-3000)}`);
  return { child, dir };
}

async function start(opened: boolean, outDir: string) {
  const site: Site = { tmp: '', sharedRoot: '' };
  sites.push(site);
  const py = python();
  const mine = opened ? await startOpened(py, REPO) : undefined;
  site.backend = mine?.child;
  const tmp = (site.tmp = mine?.dir ?? mkdtempSync(join(tmpdir(), 'mv-web-http-')));
  const publish = (values: Record<string, string>) => {
    for (const [name, value] of Object.entries(values))
      process.env[(opened ? OPENED_ENV : '') + name] = value;
  };
  const token = randomBytes(32).toString('hex');
  const data = join(tmp, 'data');
  mkdirSync(join(tmp, 'projects'), { recursive: true });
  const overlay = otelOverlay(py, tmp);

  const env: NodeJS.ProcessEnv = {
    ...process.env,
    MV_RECEIVER_DIR: tmp,
    PRETRAINED_WEIGHTS_CACHE_DIR: join(tmp, 'fixture-weights'),
    MODU_WEBHOOK_ALLOWLIST: '',
    VISION_AI_STUDIO_USER_DATA_DIR: data,
    MODU_FLOW_TEMPLATE_DIR: join(tmp, 'flow'),
    MODU_SPLIT_MANIFEST_DIR: join(tmp, 'splits'),
    MODU_THUMBNAIL_CACHE_DIR: join(tmp, 'thumb'),
    VISION_AI_STUDIO_API_TOKEN: token,
    MODU_GETITUNE_PYTHON: enginePython(),
    MODU_GETITUNE_PRETRAINED: '0',
    // 폴더 시험용 계정 저장소 때문에 팀 설치로 보이지만 계정도 예약 백업도 없는 서버다.
    // 끄지 않으면 첫 백업이 없다는 운영 알림이 모든 시험 프로젝트에 끼어든다.
    MODU_BACKUP_MAX_AGE_SECONDS: '0',
    // 사진 쌍 복원 학습 환경: 엔진 환경(torch·onnxruntime가 있다)을 그대로 쓴다. 따로 지정하면 그 환경.
    MODU_ENHANCEMENT_PYTHON:
      process.env.MV_E2E_ENHANCEMENT_PYTHON ??
      process.env.MODU_ENHANCEMENT_PYTHON ??
      enginePython(),
    // 문자 읽기 실제 엔진 시험: PP-OCR 가중치 폴더(읽기만 한다). 없으면 엔진이 없는 서버로 돈다.
    ...(process.env.MV_E2E_OCR_WEIGHTS ? { MODU_OCR_WEIGHTS: process.env.MV_E2E_OCR_WEIGHTS } : {}),
    CUDA_VISIBLE_DEVICES: '',
    OMP_NUM_THREADS: '1',
    OPENBLAS_NUM_THREADS: '1',
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONUNBUFFERED: '1',
  };
  // 폴더 검사: 관리자가 서버에 등록한 입력·보관 폴더 (시험이 입력 폴더에 사진을 쓰고 보관 폴더를 읽는다)
  const share = join(tmp, '..', 'share-' + randomBytes(12).toString('hex'));
  const sharedRoot = (site.sharedRoot = resolve(share));
  const inspectIn = join(sharedRoot, 'inspect-in');
  const inspectOut = join(sharedRoot, 'inspect-out');
  mkdirSync(join(inspectIn, '라인 1'), { recursive: true });
  mkdirSync(join(inspectOut, '검사 보관'), { recursive: true });
  const folderConfig = join(tmp, 'inspection-folders.json');
  writeFileSync(
    folderConfig,
    JSON.stringify({
      input: { '라인 1 입고': join(inspectIn, '라인 1') },
      output: { '검사 보관': join(inspectOut, '검사 보관') },
    }),
  );
  env.MODU_INSPECTION_FOLDERS = folderConfig;
  // 관리의 서버 폴더 화면이 새 폴더를 등록할 수 있는 뿌리 (시험 임시 폴더 안)
  env.MODU_INSPECTION_ROOTS = sharedRoot;

  // 폴더 관리 요청만 별도 관리자 세션으로 보낸다. 프로세스 키만으로는 변경할 수 없다.
  const password = randomBytes(24).toString('hex');
  const session = spawnSync(
    py,
    [
      '-c',
      `
import json, os
from pathlib import Path
from backend import backup_schedule
from backend.engine.shared_accounts import AccountStore
root = Path(os.environ["MV_RECEIVER_DIR"])
store = AccountStore(root / "accounts/accounts.sqlite")
password = os.environ["MV_FOLDER_PASSWORD"]
store.bootstrap("admin", password)
# The core has no team startup hook, but its adjacent account store enables team backup alerts.
backup_schedule.begin_count(root)
auth = store.login("admin", password, transport="cookie")
print(json.dumps({"Cookie":"__Host-mv-session=" + auth["token"],"X-CSRF-Token":auth["csrf_token"],"Origin":"https://localhost"}))
`,
    ],
    { cwd: REPO, env: { ...env, MV_FOLDER_PASSWORD: password }, encoding: 'utf8' },
  );
  if (session.status !== 0) throw new Error('폴더 시험용 로그인 실패');
  const folderHeaders = JSON.parse(session.stdout) as Record<string, string>;
  publish({
    MV_E2E_FOLDER_HEADERS: JSON.stringify(folderHeaders),
    MV_E2E_FOLDER_PASSWORD: password,
  });
  delete env.VISION_RESOURCE_LEASE_DB;
  delete env.MODU_V2_TRAINING_PROFILE; // smoke 프리셋이 아니라 제품 기본(GetiTune)으로 학습한다
  const custom = join(tmp, 'site');
  mkdirSync(custom);
  writeFileSync(join(custom, 'sitecustomize.py'), KEEP_UNLEARNED_DETECTORS);
  env.PYTHONPATH = [custom, REPO, overlay, process.env.PYTHONPATH].filter(Boolean).join(':');

  const args = [
    '-m',
    'web.e2e-http.receiver_backend',
    '--project-dir',
    join(tmp, 'projects'),
    '--device',
    'cpu',
    '--port',
    '0',
  ];
  // macOS에서는 GPU 접근을 실제로 막은 채 같은 서버를 띄운다 (api-journey.md와 같은 방식).
  const [cmd, argv] =
    process.platform === 'darwin'
      ? ['sandbox-exec', ['-p', '(version 1)(allow default)(deny iokit-open)', py, ...args]]
      : [py, args];
  const backend = (site.backend ??= spawn(cmd, argv, {
    cwd: REPO,
    env,
    detached: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  }));
  let log = '';
  let port = 0;
  const onData = (b: Buffer) => {
    log += b.toString();
    const m = /VISION_AI_STUDIO_PORT=(\d+)/.exec(log);
    if (m) port = Number(m[1]);
  };
  backend.stdout?.on('data', onData);
  backend.stderr?.on('data', onData);
  backend.once('exit', (code) => {
    if (!port) log += `\n[백엔드가 코드 ${code}로 먼저 끝남]`;
  });
  mine?.child.stdin.end(JSON.stringify({ env }) + '\n');
  await waitFor('백엔드 포트', () => port > 0 || backend.exitCode != null, 120_000);
  if (!port) throw new Error(`백엔드가 시작하지 못했어요:\n${log.slice(-3000)}`);
  publish({
    MV_E2E_RECEIVER: readFileSync(join(tmp, 'receiver-url'), 'utf8'),
    MV_E2E_MAIL_DIR: join(tmp, 'mail'),
  });
  const backendUrl = `http://127.0.0.1:${port}`;
  await waitFor(
    '백엔드 /health',
    async () => {
      try {
        return (await fetch(`${backendUrl}/health`)).ok;
      } catch {
        return false;
      }
    },
    120_000,
  );

  // 설치 설정에서 이관한 복사 폴더는 관리자가 한 번 확인해야 사본을 넣는다 (업데이트 뒤의 첫 순서)
  const registry = `${backendUrl}/api/v2/server/inspection-folders`;
  const listed = await fetch(registry, { headers: folderHeaders });
  const { items } = (await listed.json()) as { items: { id: string; output: string | null }[] };
  for (const { id } of items.filter((f) => f.output)) {
    const done = await fetch(`${registry}/${id}/confirm-output`, {
      method: 'POST',
      headers: folderHeaders,
    });
    if (!done.ok) throw new Error(`복사 폴더를 확인하지 못했습니다: ${await done.text()}`);
  }

  // 웹: 토큰을 붙여 주는 개발 프록시로 서빙한다.
  site.web = await preview({
    root: WEB,
    logLevel: 'warn',
    build: { outDir },
    preview: {
      host: new URL(backendUrl).hostname,
      port: opened ? OPENED_WEB_PORT : WEB_PORT,
      strictPort: true,
      proxy: {
        '/api': {
          target: backendUrl,
          changeOrigin: true,
          configure(proxy) {
            proxy.on('proxyReq', (req) => {
              if (req.path.startsWith('/api/v2/server/inspection-folders')) {
                req.removeHeader('X-Vision-Token');
                for (const [name, value] of Object.entries(folderHeaders))
                  req.setHeader(name, value);
              } else req.setHeader('X-Vision-Token', token);
            });
          },
        },
      },
    },
  });

  publish({
    MV_E2E_BACKEND_URL: backendUrl,
    MV_E2E_BACKEND_TOKEN: token,
    MV_E2E_WEB_DIST: outDir,
    MV_E2E_TMP: tmp,
    MV_E2E_INSPECT_IN: join(inspectIn, '라인 1'),
    MV_E2E_INSPECT_OUT: join(inspectOut, '검사 보관'),
  });
}
