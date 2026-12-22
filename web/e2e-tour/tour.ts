import { execFile } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import {
  appendFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { expect, type Browser, type BrowserContext, type Page } from '@playwright/test';

/**
 * 화면 순회의 공통 도구. 한 화면이 실패해도 순회는 계속한다: 실패를 기록하고 그때의 화면도 찍는다.
 * 계정과 비밀번호는 실행할 때 만들어 자료 폴더의 state.json에만 둔다.
 */
export const DATA = process.env.MV_TOUR_DATA as string;
export const OUT = process.env.MV_TOUR_OUT as string;
const STATE = join(DATA, 'state.json');

export type Role = 'admin' | 'manager' | 'labeller' | 'inspector' | 'viewer';
export const ROLES: Role[] = ['admin', 'manager', 'labeller', 'inspector', 'viewer'];
type Person = { username: string; password: string; name: string; id?: string };
export type State = {
  people: Partial<Record<Role, Person>>;
  /** 뒤 부분이 쓰는 프로젝트·모델·검사 번호 */
  ids: Record<string, string>;
};

export const SIZES = [
  [1366, 768],
  [1920, 1080],
] as const;
/** 이보다 긴 설명서 쪽은 한 장에 담지 않는다. 브라우저가 그림을 만들지 못한다. */
const TALLEST = 12_000;
const THEMES = ['light', 'dark'] as const;

export type ShotOptions = {
  /** 머리글 아래로 이어지는 부분도 한 장에 담는다 (기본: 화면보다 길면 담는다) */
  full?: boolean;
  /** 큰 화면과 어두운 화면을 뺀다 (같은 화면의 다른 상태를 이어서 찍을 때) */
  brief?: boolean;
};

const run = promisify(execFile);

export class Tour {
  readonly state: State;
  private windows = new Map<Role, { context: BrowserContext; page: Page }>();
  private browser: Browser;

  constructor(browser: Browser) {
    this.browser = browser;
    this.state = existsSync(STATE)
      ? (JSON.parse(readFileSync(STATE, 'utf8')) as State)
      : { people: {}, ids: {} };
    this.state.people.admin ??= {
      username: 'admin',
      name: 'admin',
      password: readFileSync(join(DATA, 'run/admin-password'), 'utf8').trim(),
    };
  }

  save() {
    writeFileSync(STATE, JSON.stringify(this.state, null, 1), { mode: 0o600 });
  }

  id(name: string) {
    const value = this.state.ids[name];
    if (!value) throw new Error(`앞 부분에서 만들지 못한 자료입니다: ${name}`);
    return value;
  }

  remember(name: string, value: string) {
    this.state.ids[name] = value;
    this.save();
    return value;
  }

  /** 그 역할의 창. 처음 부르면 로그인한다. 로그인한 창은 부분이 끝날 때까지 쓴다. */
  async as(role: Role): Promise<Page> {
    const open = this.windows.get(role);
    if (open) return open.page;
    const person = this.state.people[role];
    if (!person) throw new Error(`아직 만들지 않은 계정입니다: ${role}`);
    const page = await this.window();
    this.windows.set(role, { context: page.context(), page });
    await signIn(page, person);
    await page.getByLabel(/계정 메뉴/).waitFor({ timeout: 60_000 });
    return page;
  }

  /** 로그인하지 않은 새 창 */
  async window(): Promise<Page> {
    const context = await this.browser.newContext({
      baseURL: process.env.MV_TOUR_URL as string,
      ignoreHTTPSErrors: true,
      viewport: { width: 1366, height: 768 },
      locale: 'ko-KR',
      timezoneId: 'Asia/Seoul',
      colorScheme: 'light',
      acceptDownloads: true,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(30_000);
    page.on('pageerror', (error) => this.log('pageerror', page.url(), error.message));
    page.on('response', (response) => {
      if (response.status() >= 500)
        this.log('server', `${response.status()} ${response.request().method()}`, response.url());
    });
    return page;
  }

  /** 창에 그 사람을 묶는다 (첫 비밀번호를 바꾼 창을 그대로 쓸 때) */
  adopt(role: Role, page: Page) {
    this.windows.set(role, { context: page.context(), page });
  }

  async close() {
    for (const { context } of this.windows.values()) await context.close();
    this.windows.clear();
  }

  log(kind: string, name: string, detail: string) {
    const at = new Date().toISOString();
    appendFileSync(join(OUT, 'log.txt'), `${at} ${kind} ${name} ${detail.replace(/\s+/g, ' ')}\n`);
  }

  /**
   * 한 화면. 준비하는 일이 실패해도 멈추지 않는다: 실패를 적고 그때의 화면을 `실패-`로 찍는다.
   * 찍힌 이름은 역할-이름-너비-밝기다. 반환: 준비가 끝났는가.
   */
  async stop(
    role: Role | Page,
    name: string,
    prepare: (page: Page) => Promise<unknown>,
    o: ShotOptions = {},
  ) {
    let page: Page | undefined;
    try {
      page = typeof role === 'string' ? await this.as(role) : role;
      await prepare(page);
      await this.shot(page, `${typeof role === 'string' ? role : 'guest'}-${name}`, o);
      return true;
    } catch (error) {
      this.log('stop', name, String((error as Error).message ?? error).slice(0, 700));
      const seen = await page
        ?.screenshot({ path: join(OUT, `fail-${name}.png`), timeout: 20_000 })
        .catch(() => null);
      // 그림조차 찍지 못하면 창이 멈춘 것이다. 버리고 다음 화면에서 새로 연다.
      if (page && !seen && typeof role === 'string') {
        this.windows.delete(role);
        await Promise.race([page.context().close(), new Promise((r) => setTimeout(r, 5_000))]);
      }
      return false;
    }
  }

  /** 화면을 찍지 않는 준비. 실패를 적고 계속한다. */
  async step(name: string, work: () => Promise<unknown>) {
    try {
      await work();
      return true;
    } catch (error) {
      this.log('step', name, String((error as Error).stack ?? error).slice(0, 1200));
      return false;
    }
  }

  async shot(page: Page, name: string, o: ShotOptions = {}) {
    await settle(page);
    const file = (part: string) => join(OUT, `${name}-${part}.png`);
    const sizes = o.brief ? SIZES.slice(0, 1) : SIZES;
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height });
      await page.waitForTimeout(250);
      for (const theme of o.brief ? THEMES.slice(0, 1) : THEMES) {
        await page.emulateMedia({ colorScheme: theme });
        await page.screenshot({ path: file(`${width}-${theme}`), animations: 'disabled' });
      }
      await page.emulateMedia({ colorScheme: 'light' });
      const facts = await page.evaluate(() => ({
        height: document.documentElement.scrollHeight,
        wide: document.documentElement.scrollWidth - innerWidth,
      }));
      if (facts.wide > 0) this.log('wide', name, `${width}에서 가로로 ${facts.wide}px 넘칩니다`);
      if (width !== 1366) continue;
      // 앞서 찍은 긴 그림이 다른 때의 것으로 남지 않게 한다
      rmSync(file('full'), { force: true });
      if (facts.height > TALLEST)
        this.log('long', name, `${facts.height}px라 한 장에 담지 않습니다`);
      else if (o.full !== false && facts.height > height + 40) {
        // 머리글이 붙어 다니므로 맨 위로 옮긴 뒤 찍고 보던 자리로 돌아온다
        const y = await page.evaluate(() => scrollY);
        await page.evaluate(() => scrollTo(0, 0));
        await page.screenshot({ path: file('full'), fullPage: true, animations: 'disabled' });
        await page.evaluate((top) => scrollTo(0, top), y);
      }
    }
    await page.setViewportSize({ width: 1366, height: 768 });
    this.log('shot', name, new URL(page.url()).pathname);
  }

  /** 시험 자료를 만드는 Python 모듈(web/e2e-http/*_fixture.py)을 이 서버의 프로젝트 폴더에 돌린다. */
  async fixture(module: string, ...args: string[]) {
    const { stdout } = await run(
      process.env.MV_E2E_PYTHON as string,
      [
        '-m',
        module.includes('.') ? module : 'web.e2e-http.' + module,
        join(DATA, 'team/projects'),
        ...args,
      ],
      { cwd: resolve('..'), encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 },
    ).catch((e: { stderr?: string }) => {
      throw new Error(`${module}: ${(e.stderr ?? String(e)).trim().slice(-900)}`);
    });
    return stdout;
  }

  folder(...parts: string[]) {
    const path = join(DATA, 'photos', ...parts);
    mkdirSync(path, { recursive: true });
    return path;
  }
}

/** 화면이 읽는 일을 마칠 때까지. 계속 묻는 화면이 있으므로 끝까지 기다리지는 않는다. */
export async function settle(page: Page) {
  await page.waitForLoadState('networkidle', { timeout: 6_000 }).catch(() => {});
  await page
    .waitForFunction(
      () => [...document.images].every((i) => i.complete || i.getBoundingClientRect().top > 1200),
      undefined,
      { timeout: 8_000 },
    )
    .catch(() => {});
}

export async function signIn(page: Page, person: { username: string; password: string }) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(person.username);
  await page.getByLabel('비밀번호', { exact: true }).fill(person.password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

export const newPassword = () => 'lantern ' + randomBytes(10).toString('hex');

/** 로그인한 창에서 API를 부른다. 화면으로 하면 오래 걸리는 준비에만 쓴다. */
export async function send<T = any>( // eslint-disable-line @typescript-eslint/no-explicit-any
  page: Page,
  path: string,
  method = 'GET',
  body?: object,
  headers: Record<string, string> = {},
): Promise<{ status: number; value: T; etag: string | null }> {
  return page.evaluate(
    async ({ path, method, body, headers }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
          ...headers,
        },
        ...(body ? { body: JSON.stringify(body) } : {}),
      });
      return {
        status: response.status,
        value: await response.json().catch(() => null),
        etag: response.headers.get('etag'),
      };
    },
    { path, method, body, headers },
  );
}

/** 거절되면 이유와 함께 실패한다 */
export async function must<T = any>( // eslint-disable-line @typescript-eslint/no-explicit-any
  page: Page,
  path: string,
  method = 'GET',
  body?: object,
  headers: Record<string, string> = {},
): Promise<T> {
  const r = await send<T>(page, path, method, body, headers);
  if (r.status >= 400)
    throw new Error(`${method} ${path} → ${r.status} ${JSON.stringify(r.value)}`);
  return r.value;
}

export type Photo = { name: string; data: Buffer; path?: string };

export async function upload(page: Page, project: string, photos: Photo[]) {
  for (let i = 0; i < photos.length; i += 20) {
    const job = await sendPhotos(page, `/projects/${project}/imports`, photos.slice(i, i + 20));
    if (job.status === 202) await jobDone(page, project, job.value.id);
    else if (job.status !== 200) throw new Error('가져오기 ' + JSON.stringify(job));
  }
}

export async function sendPhotos(page: Page, path: string, photos: Photo[]) {
  return page.evaluate(
    async ({ path, photos }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      for (const { name, data } of photos) {
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), name);
      }
      if (photos.some((p) => p.path))
        for (const p of photos) form.append('relativePaths', p.path ?? p.name);
      const response = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, photos: photos.map((p) => ({ ...p, data: p.data.toString('base64') })) },
  );
}

/** 작업이 끝날 때까지. 바쁜 서버의 CPU 학습은 오래 걸린다. */
export async function jobDone(page: Page, project: string, job: string, minutes = 40) {
  let last = '';
  await expect
    .poll(
      async () => {
        const v = (await send(page, `/projects/${project}/jobs/${job}`)).value;
        last = JSON.stringify(v).slice(0, 400);
        return ['done', 'failed', 'stopped'].includes(v?.state) ? v.state : 'busy';
      },
      { timeout: minutes * 60_000, intervals: [2_000] },
    )
    .not.toBe('busy');
  return last;
}

export async function runDone(page: Page, project: string, inspection: string, minutes = 20) {
  await expect
    .poll(
      async () => (await send(page, `/projects/${project}/inspections/${inspection}`)).value?.state,
      {
        timeout: minutes * 60_000,
        intervals: [2_000],
      },
    )
    .toMatch(/^(completed|needs_review|failed|stopped)$/);
}

export const main = (page: Page) => page.locator('#main');
export const button = (page: Page, name: string | RegExp) =>
  main(page).getByRole('button', typeof name === 'string' ? { name, exact: true } : { name });

export async function pick(page: Page, trigger: string | RegExp, files: string | string[]) {
  const chooser = page.waitForEvent('filechooser');
  await button(page, trigger).first().click();
  await (await chooser).setFiles(files);
}

/** 접힌 곳을 모두 편다 */
export const unfold = (page: Page) =>
  page.evaluate(() =>
    document
      .querySelectorAll('#main details')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );

/** 처음 온 사람에게 보이는 안내를 읽었다고 누른다 */
export async function dismissGuide(page: Page) {
  const guide = page.getByRole('button', { name: '확인했습니다' });
  if (await guide.count()) await guide.first().click();
}
