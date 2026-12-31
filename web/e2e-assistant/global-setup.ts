import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';

/**
 * 진짜 팀 서버(로그인·CSRF·HTTPS)를 네 개 띄운다. e2e-assistant/serve.py 가 백엔드의 모의 공급자(FakeProvider)로
 * 장면을 고른다. 하나는 공급자가 연결된 서버, 하나는 키가 없는(도우미 미설정) 서버, 하나는 사내 설치 모델 시험용으로
 * 모의 공급자 없이 띄운 서버다. 넷째는 이번 버전이 닫아 두는 라인 연동과 자동 합격을 연 시험용 서버(공급자 연결)이며,
 * 라인 기록이 필요한 시험만 쓴다(web/e2e-line/serve_opened.py). 나가는 값 그대로인 서버에는 라인 기록을 쓰지 않는다. 사내 설치 모델은 이 기계의 루프백에 띄운 OpenAI 호환 시험 서버
 * (backend/tests/openai_compatible_stub.py)이며 외부로는 연결하지 않는다.
 * 웹은 팀 로그인과 HTTP 어댑터로 빌드한다. 끝나면 프로세스와 임시 폴더를 정리한다.
 */
const WEB = resolve(fileURLToPath(new URL('..', import.meta.url)));
const REPO = resolve(WEB, '..');
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

const children: ChildProcess[] = [];
let tmp = '';

function python(): string {
  const py = process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON;
  if (!py || !existsSync(py))
    throw new Error('MV_E2E_PYTHON(또는 VISION_AI_PYTHON)을 지정하십시오.');
  return py;
}

async function teardown() {
  for (const c of children) if (c.pid && c.exitCode === null) c.kill('SIGTERM');
  await Promise.race([
    Promise.all(children.map((c) => new Promise((r) => c.once('exit', r)))),
    sleep(20_000),
  ]);
  for (const c of children) if (c.pid && c.exitCode === null) c.kill('SIGKILL');
  if (tmp) rmSync(tmp, { recursive: true, force: true });
}

async function waitUp(url: string, log: () => string) {
  const end = Date.now() + 120_000;
  while (Date.now() < end) {
    try {
      const r = await fetch(`${url}/api/session/me`, {
        // 자체 서명 인증서: 이 요청만 검증을 끈다
        dispatcher: undefined,
      } as RequestInit);
      if (r.status === 401) return;
    } catch {
      /* 아직 */
    }
    await sleep(300);
  }
  throw new Error(`서버가 뜨지 않았습니다:\n${log().slice(-3000)}`);
}

export default async function globalSetup() {
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';
  tmp = mkdtempSync(join(tmpdir(), 'mv-web-assistant-'));
  try {
    const py = python();
    const cert = join(tmp, 'cert.pem');
    const key = join(tmp, 'key.pem');
    const ssl = spawnSync(
      'openssl',
      [
        'req',
        '-x509',
        '-newkey',
        'rsa:2048',
        '-nodes',
        '-days',
        '1',
        '-subj',
        '/CN=localhost',
        '-addext',
        'subjectAltName=DNS:localhost',
        '-keyout',
        key,
        '-out',
        cert,
      ],
      { encoding: 'utf8' },
    );
    if (ssl.status !== 0) throw new Error(`openssl 실패:\n${ssl.stderr}`);

    process.env.VITE_API = 'http';
    process.env.VITE_TEAM_AUTH = '1';
    const dist = join(tmp, 'web-dist');
    await build({ root: WEB, logLevel: 'warn', build: { outDir: dist, emptyOutDir: true } });

    const base = Number(process.env.MV_E2E_ASSISTANT_PORT ?? 8461);
    const stubPort = base + 3;
    const closedPort = stubPort + 7;
    const stubKey = 'site-model-key-e2e';
    const stubLog = join(tmp, 'stub.jsonl');
    const stub = spawn(
      py,
      [
        '-m',
        'backend.tests.openai_compatible_stub',
        '--port',
        String(stubPort),
        '--closed-port',
        String(closedPort),
        '--key',
        stubKey,
        '--log',
        stubLog,
      ],
      {
        cwd: REPO,
        env: {
          ...process.env,
          PYTHONPATH: [REPO, process.env.PYTHONPATH].filter(Boolean).join(':'),
        },
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    );
    let stubOut = '';
    stub.stderr?.on('data', (b: Buffer) => (stubOut += b.toString()));
    children.push(stub);
    const stubUrl = `http://127.0.0.1:${stubPort}/v1`;
    for (let up = false, end = Date.now() + 30_000; !up;) {
      if (Date.now() > end) throw new Error(`시험 모델 서버가 뜨지 않았습니다:\n${stubOut}`);
      up = await fetch(`${stubUrl}/models`, {
        headers: { Authorization: `Bearer ${stubKey}` },
      }).then(
        (r) => r.status === 200,
        () => false,
      );
      if (!up) await sleep(200);
    }
    Object.assign(process.env, {
      MV_E2E_STUB_URL: stubUrl,
      MV_E2E_STUB_CLOSED_PORT: String(closedPort),
      MV_E2E_STUB_KEY: stubKey,
      MV_E2E_STUB_LOG: stubLog,
    });
    for (const [name, port, extra] of [
      ['main', base, []],
      ['nokey', base + 1, ['--no-provider']],
      ['local', base + 2, ['--no-provider']],
    ] as const) {
      const data = join(tmp, `data-${name}`);
      mkdirSync(data, { recursive: true });
      const origin = `https://localhost:${port}`;
      const child = spawn(
        py,
        [
          join(WEB, 'e2e-assistant/serve.py'),
          '--data',
          data,
          '--dist',
          dist,
          '--port',
          String(port),
          '--origin',
          origin,
          '--cert',
          cert,
          '--key',
          key,
          ...extra,
        ],
        {
          cwd: REPO,
          env: {
            ...process.env,
            CUDA_VISIBLE_DEVICES: '',
            OMP_NUM_THREADS: '1',
            PYTHONDONTWRITEBYTECODE: '1',
            PYTHONUNBUFFERED: '1',
            PYTHONPATH: [REPO, process.env.PYTHONPATH].filter(Boolean).join(':'),
          },
          stdio: ['ignore', 'pipe', 'pipe'],
        },
      );
      let log = '';
      child.stdout?.on('data', (b: Buffer) => (log += b.toString()));
      child.stderr?.on('data', (b: Buffer) => (log += b.toString()));
      children.push(child);
      await waitUp(origin, () => log);
      process.env[
        name === 'main'
          ? 'MV_E2E_ASSISTANT_URL'
          : name === 'nokey'
            ? 'MV_E2E_NOKEY_URL'
            : 'MV_E2E_LOCAL_URL'
      ] = origin;
    }
    // 시험용 시작 코드는 데이터 폴더를 스스로 만들고 지운다. 나머지는 표준 입력으로 받는다.
    const opened = spawn(py, ['-m', 'web.e2e-line.serve_opened'], {
      cwd: REPO,
      env: {
        ...process.env,
        CUDA_VISIBLE_DEVICES: '',
        OMP_NUM_THREADS: '1',
        PYTHONDONTWRITEBYTECODE: '1',
        PYTHONUNBUFFERED: '1',
        PYTHONPATH: [REPO, process.env.PYTHONPATH].filter(Boolean).join(':'),
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    let openedLog = '';
    opened.stdout.on('data', (b: Buffer) => (openedLog += b.toString()));
    opened.stderr.on('data', (b: Buffer) => (openedLog += b.toString()));
    children.push(opened);
    const team = { dist, port: base + 4, cert, key, provider: true };
    opened.stdin.end(JSON.stringify({ team }) + '\n');
    process.env.MV_E2E_OPENED_ASSISTANT_URL = `https://localhost:${team.port}`;
    await waitUp(process.env.MV_E2E_OPENED_ASSISTANT_URL, () => openedLog);
    process.env.MV_E2E_TMP = tmp;
  } catch (e) {
    await teardown();
    throw e;
  }
  return teardown;
}
