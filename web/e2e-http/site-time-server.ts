import { execFile, spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { preview, type PreviewServer } from 'vite';
import { sleep } from './site-helpers';

/**
 * 시간대가 다른 서버를 따로 띄운다. global-setup의 서버는 시험을 돌리는 컴퓨터의 시간대 하나로만 돈다.
 * 웹은 global-setup이 빌드한 것을 그대로 쓰고, 자료는 그 임시 폴더 안에 두어 함께 지워지게 한다.
 */
const REPO = resolve('..');
const MODULE = 'web.e2e-http.site_time_fixture';
const python = () => (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!;

export interface Seeded {
  project: string;
  run: string;
  model: string;
}

export class SiteServer {
  private backend?: ChildProcess;
  private web?: PreviewServer;
  url = '';

  private constructor(
    private readonly env: NodeJS.ProcessEnv,
    private readonly projects: string,
  ) {}

  /** hostZone은 서버 컴퓨터의 시계, siteZone은 MV_TIMEZONE (null이면 정하지 않는다) */
  static create(hostZone: string, siteZone: string | null): SiteServer {
    const tmp = mkdtempSync(join(process.env.MV_E2E_TMP!, 'site-time-'));
    const projects = join(tmp, 'projects');
    mkdirSync(projects);
    const deps = [process.env.MV_E2E_OTEL_DEPS, join(process.env.MV_E2E_TMP!, 'deps')];
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      TZ: hostZone,
      VISION_AI_STUDIO_USER_DATA_DIR: join(tmp, 'data'),
      VISION_AI_STUDIO_API_TOKEN: randomBytes(32).toString('hex'),
      PRETRAINED_WEIGHTS_CACHE_DIR: join(tmp, 'weights'),
      MODU_FLOW_TEMPLATE_DIR: join(tmp, 'flow'),
      MODU_SPLIT_MANIFEST_DIR: join(tmp, 'splits'),
      MODU_THUMBNAIL_CACHE_DIR: join(tmp, 'thumb'),
      MODU_GETITUNE_PRETRAINED: '0',
      CUDA_VISIBLE_DEVICES: '',
      OMP_NUM_THREADS: '1',
      PYTHONDONTWRITEBYTECODE: '1',
      PYTHONUNBUFFERED: '1',
      PYTHONPATH: [...deps.filter((d) => d && existsSync(d)), process.env.PYTHONPATH]
        .filter(Boolean)
        .join(':'),
    };
    delete env.MV_TIMEZONE;
    delete env.VISION_RESOURCE_LEASE_DB;
    if (siteZone !== null) env.MV_TIMEZONE = siteZone;
    return new SiteServer(env, projects);
  }

  async seed(): Promise<Seeded> {
    const { stdout } = await promisify(execFile)(python(), ['-m', MODULE, 'seed', this.projects], {
      cwd: REPO,
      env: this.env,
      encoding: 'utf8',
      maxBuffer: 16 * 1024 * 1024,
    });
    return JSON.parse(stdout.trim().split('\n').at(-1)!) as Seeded;
  }

  /** 서버의 기록. 시간대를 읽지 못하면 여기에 오류가 남는다. */
  log = '';

  async start(): Promise<void> {
    const backend = spawn(
      python(),
      ['-m', MODULE, '--project-dir', this.projects, '--device', 'cpu', '--port', '0'],
      { cwd: REPO, env: this.env, stdio: ['ignore', 'pipe', 'pipe'] },
    );
    this.backend = backend;
    const read = (b: Buffer) => (this.log += b.toString());
    backend.stdout.on('data', read);
    backend.stderr.on('data', read);
    const port = () => /VISION_AI_STUDIO_PORT=(\d+)/.exec(this.log)?.[1];
    const target = () => `http://127.0.0.1:${port()}`;
    const ready = async () => {
      try {
        return !!port() && (await fetch(target() + '/health')).ok;
      } catch {
        return false;
      }
    };
    const end = Date.now() + 120_000;
    while (!(await ready())) {
      if (backend.exitCode !== null || Date.now() > end)
        throw new Error('서버가 시작하지 못했습니다:\n' + this.log.slice(-3000));
      await sleep(250);
    }
    const token = this.env.VISION_AI_STUDIO_API_TOKEN!;
    this.web = await preview({
      root: resolve('.'),
      logLevel: 'warn',
      build: { outDir: process.env.MV_E2E_WEB_DIST! },
      preview: {
        host: '127.0.0.1',
        port: 0,
        proxy: {
          '/api': {
            target: target(),
            changeOrigin: true,
            configure: (proxy) => {
              proxy.on('proxyReq', (req) => req.setHeader('X-Vision-Token', token));
            },
          },
        },
      },
    });
    const address = this.web.httpServer.address();
    if (!address || typeof address === 'string')
      throw new Error('웹 서버의 포트를 알 수 없습니다.');
    this.url = `http://127.0.0.1:${address.port}`;
  }

  async stop(): Promise<void> {
    await this.web?.close();
    const backend = this.backend;
    if (!backend || backend.exitCode !== null) return;
    const gone = new Promise((r) => backend.once('exit', r));
    backend.kill('SIGTERM');
    await Promise.race([gone, sleep(15_000)]);
    if (backend.exitCode === null) backend.kill('SIGKILL');
  }
}
