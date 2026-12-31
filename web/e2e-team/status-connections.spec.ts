import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { Agent, createServer, request } from 'node:https';
import type { AddressInfo, Socket } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { partImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';

/**
 * 브라우저는 서버 하나에 연결을 여섯까지만 연다(HTTP/1.1). 운영 현황의 답만 느린 서버에서 그 조회가 연결을 다 차지하지
 * 않는지 실제 연결로 잰다. 화면의 요청을 가로채면 연결을 쓰지 않으므로, 진짜 팀 서버 앞에 중계 서버를 두고 거기에서
 * 운영 현황의 답만 붙든다.
 */
test.skip(!process.env.MV_TEAM_DATA, 'Requires the team server and its data folder.');
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

const PHOTOS = 40;
type Times = { list: number; photo: number; decision: number; many: number };

async function relay(work: string) {
  const [key, cert] = [join(work, 'key.pem'), join(work, 'cert.pem')];
  execFileSync('openssl', [
    ...['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=localhost'],
    ...['-addext', 'subjectAltName=DNS:localhost', '-keyout', key, '-out', cert],
  ]);
  const real = new URL(process.env.MV_TEAM_URL!);
  const agent = new Agent({ keepAlive: true, rejectUnauthorized: false });
  const state = { hold: false, open: 0, most: 0, sockets: 0, waiting: new Set<() => void>() };
  const server = createServer(
    { key: readFileSync(key), cert: readFileSync(cert) },
    async (from, to) => {
      const status = from.url!.endsWith('/operations-status');
      if (status) {
        state.most = Math.max(state.most, ++state.open);
        to.on('close', () => state.open--);
        if (state.hold)
          await new Promise<void>((done) => {
            state.waiting.add(done);
            to.on('close', done);
          });
        if (to.destroyed) return;
      }
      const headers = { ...from.headers, host: real.host };
      if (headers.origin) headers.origin = real.origin;
      if (headers.referer) headers.referer = real.origin + '/';
      const up = request(
        {
          hostname: real.hostname,
          port: real.port,
          agent,
          path: from.url,
          method: from.method,
          headers,
        },
        (answer) => {
          to.writeHead(answer.statusCode!, answer.headers);
          answer.pipe(to);
        },
      );
      up.on('error', () => to.destroy());
      to.on('close', () => up.destroy());
      from.pipe(up);
    },
  );
  const sockets = new Set<Socket>();
  server.on('secureConnection', (socket) => {
    sockets.add(socket);
    state.sockets = Math.max(state.sockets, sockets.size);
    socket.on('error', () => undefined);
    socket.on('close', () => sockets.delete(socket));
  });
  await new Promise<void>((done) => server.listen(0, 'localhost', done));
  return {
    state,
    origin: `https://localhost:${(server.address() as AddressInfo).port}`,
    release: () => {
      state.hold = false;
      for (const go of state.waiting) go();
      state.waiting.clear();
    },
    close: () => {
      for (const socket of sockets) socket.destroy();
      agent.destroy();
      server.close();
    },
  };
}

const comeBack = (page: Page) =>
  page.evaluate(() => {
    for (const value of ['hidden', 'visible']) {
      Object.defineProperty(document, 'visibilityState', { value, configurable: true });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }
  });

const middle = (all: number[]) => [...all].sort((a, b) => a - b)[Math.floor(all.length / 2)]!;

test('운영 현황의 답만 느려도 조회는 연결을 둘까지만 쓰고, 사진 목록과 확정은 평소처럼 끝난다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = realpathSync(mkdtempSync(join(tmpdir(), 'status-connections-')));
  const input = join(work, 'input');
  mkdirSync(input);
  const password = process.env.MV_TEAM_TEST_PASSWORD!;
  const tag = randomBytes(3).toString('hex');
  const registry = '/server/inspection-folders';
  const between = await relay(work);
  const context = await browser.newContext({
    baseURL: between.origin,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
  });
  try {
    await login(page, 'admin', password);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const created = await send(page, '/projects', 'POST', {
      name: `연결 ${tag}`,
      task: 'classification',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    for (const [from, defect, label] of [
      [6100, false, '양품'],
      [6500, true, '불량'],
    ] as const)
      await importPhotos(
        page,
        id,
        Array.from({ length: 20 }, (_, i) => ({
          name: `p-${from + i}.png`,
          data: partImage(from + i, defect),
        })),
        label,
      );
    expect((await saveGoodLabel(page, project, '양품')).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    execFileSync(
      process.env.MV_TEAM_PYTHON!,
      ['-m', 'web.e2e-team.settled_model_fixture', process.env.MV_TEAM_DATA!, id, model],
      { cwd: resolve('..'), env: { ...process.env, CUDA_VISIBLE_DEVICES: '' } },
    );
    for (let i = 0; i < PHOTOS; i++)
      writeFileSync(join(input, `p-${7100 + i}.png`), partImage(7100 + i, false));
    for (const [path, body] of [
      ['/review/settings', { secondCheckPercent: 0, secondCheckBlind: false }],
      [`/models/${model}/active`, { reason: '연결 시험' }],
    ] as const)
      expect((await send(page, project + path, 'PUT', body)).status, path).toBe(200);
    const allowed = await send(page, `${registry}/roots`, 'POST', {
      path: work,
      password,
      orderRevision: (await send(page, registry)).value.orderRevision,
    });
    expect(allowed.status, JSON.stringify(allowed.value)).toBe(201);
    const name = `연결 ${tag}`;
    const registered = await send(page, registry, 'POST', { name, input });
    expect(registered.status, JSON.stringify(registered.value)).toBe(201);
    await page.goto(`/p/${id}/operate/inspect`);
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption(name);
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    const run = new URL(page.url()).pathname.split('/').at(-1)!;
    await expect
      .poll(async () => (await send(page, `${project}/inspections/${run}`)).value?.state, {
        timeout: 180_000,
      })
      .toMatch(/^(completed|needs_review)$/);
    await page.goto('/');

    const seen = await context.newPage();
    await login(seen, 'admin', password);
    await expect(seen.getByRole('heading', { name: '오늘' })).toBeVisible();
    const records = `/p/${id}/operate/records`;
    const go = (to: string) =>
      seen.evaluate((path) => {
        history.pushState({}, '', path);
        dispatchEvent(new PopStateEvent('popstate'));
      }, to);
    let photo = 0;
    /** 같은 창에서 검사를 열어 사진 목록이 보일 때까지, 한 장을 열어 확정할 수 있을 때까지, 확정의 답이 올 때까지, 사진 24장을 한꺼번에 받을 때까지의 시간(ms) */
    const once = async (): Promise<Times> => {
      await go(records);
      await expect(seen.locator('[data-inspection-row]')).toHaveCount(0);
      // 앞에서 받은 사진을 다시 쓰지 않게 한다.
      const cdp = await context.newCDPSession(seen);
      await cdp.send('Network.clearBrowserCache');
      await cdp.detach();
      const listed = seen.waitForResponse((r) => /\/photos\?/.test(r.url()));
      const began = Date.now();
      await go(`/p/${id}/operate/inspect/${run}`);
      await (await listed).finished();
      await expect(seen.locator('[data-inspection-row]').first()).toBeVisible();
      const list = Date.now() - began;
      photo++;
      const opened = Date.now();
      await seen.locator(`[data-inspection-row="${photo}"]`).getByRole('button').first().click();
      const reject = seen
        .locator('.review')
        .getByRole('button', { name: '불합격으로 확정', exact: true });
      // 사진이 다 그려져야 확정 단추가 켜진다.
      await expect(reject).toBeEnabled();
      const drawn = Date.now() - opened;
      const answered = seen.waitForResponse((r) => r.url().endsWith(`/photos/${photo}/decision`));
      const pressed = Date.now();
      await reject.click();
      const response = await answered;
      expect(response.status()).toBe(200);
      await response.finished();
      const decision = Date.now() - pressed;
      await seen.keyboard.press('Escape');
      const many = await seen.evaluate(async (url) => {
        const start = performance.now();
        await Promise.all(
          Array.from({ length: 24 }, async (_, i) => {
            const got = await fetch(`${url}/${i + 1}/image`, { cache: 'no-store' });
            if (!got.ok) throw new Error(String(got.status));
            await got.arrayBuffer();
          }),
        );
        return Math.round(performance.now() - start);
      }, `/api/v2${project}/inspections/${run}/photos`);
      return { list, photo: drawn, decision, many };
    };
    await seen.goto(records);
    await expect(seen.locator('.withdrawal-wait')).toHaveCount(0);
    await once();
    const usual: Times[] = [];
    for (let n = 0; n < 5; n++) usual.push(await once());

    between.state.hold = true;
    // 돌아올 때마다 새로 묻고, 30초의 시계도 묻는다. 브라우저가 같은 주소의 요청을 늦춰 보내기도 하므로 넉넉히 기다린다.
    for (let n = 0; n < 70; n++) {
      await comeBack(seen);
      await seen.waitForTimeout(1_000);
    }
    const held = between.state.open;
    const slow: Times[] = [];
    for (let n = 0; n < 5; n++) slow.push(await once());
    const still = between.state.open;
    const line = (what: keyof Times) =>
      `${what} usual ${usual.map((one) => one[what])} held ${slow.map((one) => one[what])}`;
    console.log(
      `connections: status ${held} then ${still}, most ${between.state.most}, all ${between.state.sockets}`,
    );
    console.log(line('list'));
    console.log(line('photo'));
    console.log(line('decision'));
    console.log(line('many'));
    expect(held).toBe(2);
    expect(still).toBe(2);
    expect(between.state.most).toBe(2);
    for (const what of ['list', 'photo', 'decision', 'many'] as const)
      expect(middle(slow.map((one) => one[what])), line(what)).toBeLessThan(
        2 * middle(usual.map((one) => one[what])) + 500,
      );
    between.release();
    await expect.poll(() => between.state.open).toBe(0);
  } finally {
    between.release();
    await context.close();
    between.close();
    rmSync(work, { recursive: true, force: true });
  }
});
