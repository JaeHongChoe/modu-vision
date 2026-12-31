import {
  expect,
  test,
  type Browser,
  type BrowserContext,
  type Locator,
  type Page,
} from '@playwright/test';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder, writeSegmentationSet } from '../e2e-http/images';
import { checkProjectHeader } from '../e2e/project-header-check';

/**
 * 도우미 패널을 진짜 팀 서버(로그인·CSRF·HTTPS)와 백엔드의 모의 공급자로 걷는다.
 * 모의 공급자는 e2e-assistant/serve.py 가 사용자의 문장 속 표지([여정], [사진 삭제] 등)로 장면을 고른다.
 * 학습은 백엔드의 smoke 프로필(작은 ResNet-18, CPU)이다.
 */
const PASSWORD = 'fixture-password-123';
const MAIN = () => process.env.MV_E2E_ASSISTANT_URL!;
const NOKEY = () => process.env.MV_E2E_NOKEY_URL!;
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `docs/assistant-http-${name}-light.png` });

async function newContext(browser: Browser, baseURL: string) {
  const ctx = await browser.newContext({
    baseURL,
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 900 },
    colorScheme: 'light',
  });
  await ctx.addInitScript(() => {
    try {
      localStorage.setItem('mv-assistant-open', '1');
    } catch {
      /* 무시 */
    }
  });
  return ctx;
}

async function login(page: Page, user: string) {
  await page.getByLabel('로그인 아이디').fill(user);
  await page.getByLabel('비밀번호').fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel(`계정 메뉴 (${user})`, { exact: true })).toBeVisible();
}

/** 계정 메뉴 → 관리 → 도우미 설정 */
async function openAssistantSettings(page: Page, user: string) {
  await page.getByLabel(`계정 메뉴 (${user})`, { exact: true }).click();
  await page.locator('.account-options').getByRole('link', { name: '관리', exact: true }).click();
  await page
    .getByRole('navigation', { name: '관리 구역' })
    .getByRole('link', { name: '도우미 설정' })
    .click();
  await expect(page.getByRole('heading', { level: 1, name: '도우미 설정' })).toBeVisible();
}

/** 연결되지 않은 도우미는 머리글에도 패널에도 없다 */
async function expectAssistantHidden(page: Page) {
  await expect(page.getByRole('button', { name: /^도우미 (열기|접기)/ })).toHaveCount(0);
  await expect(page.locator('[data-assistant-panel]')).toHaveCount(0);
}

const panelOf = (page: Page) => page.locator('[data-assistant-panel]');

/** 머리글 오른쪽 단추들이 실제로 차지한 가로 범위 (칸의 너비가 아니다) */
async function toolsSpan(page: Page): Promise<[number, number]> {
  return page.locator('header.top .top-tools > *').evaluateAll((els) => {
    const boxes = els.map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0);
    return [Math.min(...boxes.map((r) => r.left)), Math.max(...boxes.map((r) => r.right))];
  });
}

// Every assistant action that changes stored data waits for a card listing exactly what it will write.
/**
 * 사람처럼 승인 단추를 화면에 두고 누른다. 단추 줄이 화면에 나온 뒤 0.4초가 지나야 켜지는데,
 * Playwright의 click은 켜지기를 먼저 기다리고 그다음에 스크롤하므로 화면 밖의 단추를 끝없이 기다린다.
 */
async function pressApprove(card: Locator) {
  const button = card.getByRole('button', { name: '승인하고 실행' });
  await showEnd(card);
  await button.scrollIntoViewIfNeeded({ timeout: 30000 });
  await button.click({ timeout: 30000 });
}

/** 창보다 긴 카드는 내용의 끝을 본 뒤에 승인을 받는다. 사람처럼 끝까지 내린다. */
const showEnd = (card: Locator) => card.evaluate((el) => el.scrollIntoView({ block: 'end' }));

/**
 * `승인 내용 더 보기`를 끝까지 누른다. 몇 번인지는 글꼴과 창의 높이에 달려 있어 세지 않는다. 누를 때마다 앞으로 나아가고,
 * 단추 줄 바로 뒤에 있던 첫 줄이 창 안에 남는다: 읽지 않은 줄을 건너뛰지 않는다.
 */
async function readToEnd(panel: Locator, card: Locator) {
  const more = panel.getByRole('button', { name: '승인 내용 더 보기' });
  const first = panel.getByRole('button', { name: '승인 내용 처음 보기' });
  /** 카드의 위 끝에서 잰, 지금 보이는 내용의 위와 아래 */
  const seen = () =>
    card.evaluate((el) => {
      const top = el.getBoundingClientRect().top;
      const body = el.closest('.ap-body')!.getBoundingClientRect();
      const bar = el.querySelector('.tl-actbar')!.getBoundingClientRect();
      return { from: body.top - top, to: Math.min(body.bottom, bar.top) - top };
    });
  /** 남은 거리가 글이 보이는 높이 안이면 한 번에 끝에 닿는다 */
  const near = () =>
    card.evaluate((el) => {
      const area = el.closest('.ap-body')!;
      const end = area.getBoundingClientRect().top + area.clientHeight;
      return el.getBoundingClientRect().bottom - end + 8 <= area.clientHeight;
    });
  let last = false;
  for (let presses = 0; presses < 12; presses += 1) {
    await expect(more.or(first)).toBeInViewport({ ratio: 1 });
    if (last) await expect(first).toBeVisible();
    if (await first.isVisible()) return;
    last = await near();
    const before = await seen();
    await more.click({ timeout: 5000 });
    await expect.poll(async () => (await seen()).from).toBeGreaterThan(before.from);
    expect((await seen()).from).toBeLessThanOrEqual(before.to + 1);
  }
  await expect(first).toBeVisible();
}

async function approveWrite(panel: Locator, line: string | RegExp) {
  const card = panel.locator('[data-approval]').filter({ hasText: line }).last();
  await expect(card).toBeVisible({ timeout: 90000 });
  // 앞 승인의 자리에 다음 카드의 단추가 와 있으면, 포인터를 옮기기 전의 누름은 받지 않는다
  await panel.page().mouse.move(0, 0);
  await pressApprove(card);
}

async function approveTraining(panel: Locator, speed: '빠르게' | '정밀하게') {
  const card = panel.locator('[data-approval]').filter({
    hasText: '모델 학습 작업을 승인하시겠습니까?',
  });
  await expect(card).toBeVisible({ timeout: 30000 });
  // 기본값과 같은 학습 방식은 나머지 설정에 있다
  if (speed === '빠르게') await card.locator('[data-approval-rest] > summary').click();
  const values = card.locator(
    speed === '빠르게' ? '[data-approval-rest]' : '[data-approval-values]',
  );
  await expect(values.getByText('학습 방식', { exact: true })).toBeVisible({ timeout: 30000 });
  const value = values.locator('dl > div').filter({ hasText: '학습 방식' }).locator('bdi');
  await expect(value).toBeVisible();
  await expect(value).toHaveText(speed === '빠르게' ? speed : '기본값 빠르게 → ' + speed);
  // 앞 승인의 자리에 다음 카드의 단추가 와 있으면, 포인터를 옮기기 전의 누름은 받지 않는다
  await panel.page().mouse.move(0, 0);
  await pressApprove(card);
}

/** 1366px까지는 도우미가 늘 닫힌 채 열린다. 요청하려는 사람이 연다. */
async function showPanel(page: Page) {
  const toggle = page.locator('.assistant-toggle');
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  await expect(panelOf(page)).toBeVisible();
}

async function ask(page: Page, text: string) {
  const panel = panelOf(page);
  await panel.getByLabel('도우미에게 요청').fill(text);
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
}

const projectId = (page: Page) => /\/p\/([^/]+)/.exec(page.url())![1] as string;

test('한 문장으로 모델을 만들고 사진을 판정하기까지, 승인·거절·취소·세션 만료 포함', async ({
  browser,
}) => {
  const work = mkdtempSync(join(tmpdir(), 'assistant-test-'));
  const errors: string[] = [];
  let ctx: BrowserContext | undefined;
  try {
    ctx = await newContext(browser, MAIN());
    const page = await ctx.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const panel = panelOf(page);

    await test.step('관리자가 회사 키를 저장하고(다시 보이지 않음) 연결을 시험한다', async () => {
      await page.goto('/');
      await login(page, 'admin');
      // 키가 없으면 도우미는 머리글에 없다. 관리자는 관리의 도우미 설정에서 연결한다
      await expectAssistantHidden(page);
      await openAssistantSettings(page, 'admin');
      await expect(page.getByText('키가 설정되어 있지 않습니다.')).toBeVisible();
      const endpoint = '**/assistant/settings';
      await page.route(endpoint, (route) => route.abort('connectionreset'));
      await page.reload();
      await expect(page.getByRole('alert')).toContainText('설정을 불러오지 못했습니다.');
      await expect(page.locator('.as-status')).toHaveCount(0);
      await expect(page.getByText('요청을 접수하는 중입니다…')).toHaveCount(0);
      await page.unroute(endpoint);
      await page.getByRole('button', { name: '다시 시도' }).click();
      await expect(page.getByLabel('새 API 키')).toBeVisible();
      const secret = 'sk-test-this-is-only-a-placeholder';
      const keyField = page.getByLabel('새 API 키');
      await keyField.fill(secret);
      await page.getByRole('button', { name: '설정 저장' }).click();
      await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
      await expect.poll(async () => (await keyField.inputValue()) === '').toBe(true);
      await expect(page.getByText('키가 설정되어 있습니다.')).toBeVisible();
      await expect(page.locator('.as-status')).toContainText(
        '개인 구독 연결이 허용되고 사용자가 구독을 연결한 경우 해당 구독으로 요청합니다.',
      );
      await expect(page.locator('.as-status')).not.toContainText('모든 사용자가 위의 회사 키');
      await page.reload();
      await expect.poll(async () => (await keyField.inputValue()) === '').toBe(true);
      expect((await page.content()).includes(secret)).toBe(false);
      // 모델은 서버가 허용한 목록에서만 고른다
      await expect(page.getByLabel('사용할 모델').locator('option')).toHaveText([
        'gpt-4.1-mini',
        'gpt-4.1',
      ]);
      await page.getByLabel('최대 토큰 수').fill('90000');
      await page.getByRole('button', { name: '설정 저장' }).click();
      await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
      const testPath = '**/assistant/settings/test';
      let release!: () => void;
      const delayed = new Promise<void>((resolve) => {
        release = resolve;
      });
      await page.route(testPath, async (route) => {
        const response = await route.fetch();
        await delayed;
        await route.fulfill({ response });
      });
      await page.getByRole('button', { name: '연결 시험' }).click();
      try {
        await expect(page.getByLabel('최대 토큰 수')).toBeDisabled();
        await expect(page.getByLabel('새 API 키')).toBeDisabled();
        await expect(page.getByRole('radio', { name: /^사내 설치 모델/ })).toBeDisabled();
      } finally {
        release();
      }
      await expect(page.getByLabel('최대 토큰 수')).toBeEnabled();
      await page.unroute(testPath);
      // 서버의 연결 시험 경로가 공급자의 실제 답과 사용 토큰을 돌려준다 (실행 기록을 만들지 않는다)
      await expect(
        page.getByText('연결되었습니다. 모델(gpt-4.1-mini)의 응답: "확인" (토큰 12개)', {
          exact: true,
        }),
      ).toBeVisible({ timeout: 30000 });
      // 긴 설정 화면을 기록할 때 고정 머리글이 가운데 입력 칸을 덮지 않게 한다.
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: 'docs/assistant-http-settings-light.png', fullPage: true });
      // 연결되면 머리글에 도우미가 생긴다 (첫 화면에서는 아이콘만)
      await page.goto('/');
      await expect(panel).toBeVisible();
      await expect(
        page.getByRole('banner').getByRole('button', { name: '도우미 접기' }),
      ).toHaveClass(/compact/);
      // 예시 요청은 프로젝트 안에서만 보인다
      await expect(panel.locator('.cmp-starters')).toHaveCount(0);
    });

    await test.step('한 문장 + 폴더 → 질문에 답하면 학습과 검증까지 진행한다', async () => {
      await expect(
        panel.getByRole('heading', { name: '도우미가 아직 설정되지 않았습니다' }),
      ).toHaveCount(0);
      await expect(panel.getByRole('heading', { name: '도우미 연결이 필요합니다' })).toHaveCount(0);
      // 사진을 미리 고르지 않아도 보낼 수 있다. 도우미가 실행 도중 사진을 요청하면 그 자리에서 첨부한다.
      await panel
        .getByLabel('도우미에게 요청')
        .fill('[여정] 이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.');
      await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeEnabled();
      await panel.getByLabel(/단계가 끝날 때마다 해당 화면으로 안내/).check();
      await panel.getByRole('button', { name: '보내기', exact: true }).click();
      await approveWrite(panel, '새 프로젝트 ‘도우미 검사’를 만듭니다.');
      await expect(panel.getByRole('heading', { name: '사진이 필요합니다' })).toBeVisible({
        timeout: 90000,
      });
      const request = panel.locator('[data-files]');
      await expect(request).toContainText('프로젝트에 넣을 사진을 요청했습니다');
      await shot(page, 'files-request');
      const chooser = page.waitForEvent('filechooser');
      await request.getByRole('button', { name: '폴더 선택' }).click();
      await (await chooser).setFiles(writeFolder(work, 8));
      const bytes = Array.from(
        { length: 8 },
        (_, i) => partImage(100 + i, false).length + partImage(500 + i, true).length,
      ).reduce((a, b) => a + b, 0);
      const summary = request.getByText(`사진 16장 · ${Math.round(bytes / 1024)} KiB 첨부`, {
        exact: true,
      });
      await expect(summary).toBeVisible();
      await expect(summary).toHaveAttribute('title', bytes.toLocaleString('ko-KR') + '바이트');
      await expect(request.getByText('제외한 파일 1개')).toBeVisible();
      await request.getByRole('button', { name: '첨부하고 계속' }).click();
      await expect(request).toContainText('사진 묶음 1개를 첨부했습니다.', { timeout: 60000 });
      const photos = panel.locator('[data-approval-files]');
      await expect(photos.locator('summary')).toContainText('첨부 파일 16개');
      await photos.locator('summary').click();
      await expect(photos.locator('bdi')).toHaveCount(16);
      await expect(photos).toContainText('정상/p0-1.png');
      await expect(photos).toContainText('불량/p1-8.png');
      await expect(photos).not.toContainText('메모.txt');
      await approveWrite(panel, '첨부한 사진 16장을 프로젝트에 넣습니다.');
      await expect(photos).toHaveCount(0);

      // 질문: 도우미는 어느 이름표가 정상인지 묻는다. 이름표 버튼은 실제 이름이다.
      await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' })).toBeVisible({
        timeout: 90000,
      });
      const steps = panel.getByRole('list', { name: '도우미가 한 일' });
      await expect(steps.getByText('프로젝트 만들기', { exact: true })).toBeVisible();
      await expect(steps.getByText('사진 가져오기', { exact: true })).toBeVisible();
      await expect(
        panel
          .getByRole('list', { name: '도우미가 한 일' })
          .last()
          .getByText(/사진 16장 · 이름표 없는 사진 0장/),
      ).toBeVisible();
      await expect(panel.getByRole('button', { name: '정상', exact: true })).toBeVisible();
      await expect(panel.getByRole('button', { name: '불량', exact: true })).toBeVisible();
      // 안내를 요청했고 사용자는 패널 안에서만 조작했으므로 사진 화면으로 옮겨져 있다
      await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
      // 화면이 도우미가 한 일을 그대로 보여 준다 (새로고침 없이)
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await shot(page, 'question');
      await panel.getByRole('button', { name: '정상', exact: true }).click();

      // A label choice answers the question. Changing the verdict policy and starting
      // a training job each require their own approval before the server acts.
      await approveWrite(panel, '승인하면 프로젝트 설정 변경 작업을 실행합니다.');
      await approveTraining(panel, '빠르게');

      await expect(panel.getByRole('heading', { name: '도우미의 답변' })).toBeVisible({
        timeout: 280000,
      });
      const projectView = await page.request.get(`/api/v2/projects/${projectId(page)}`);
      expect(projectView.ok()).toBeTruthy();
      const model = await projectView.json();
      expect(model.normalLabel).toBe('정상');
      const results = await page.request.get(
        `/api/v2/projects/${projectId(page)}/models/${model.latestModelId}/results`,
      );
      expect(results.status()).toBe(200);
      const { evaluationFacts: facts, correct, total } = await results.json();
      expect(facts).toMatchObject({ split: 'val', defects: 2, total: 4 });
      expect(facts.missed).toBeGreaterThanOrEqual(0);
      expect(facts.missed).toBeLessThanOrEqual(facts.defects);
      const missed = panel.getByText(
        `검증 불량 사진 ${facts.defects}장 중 놓친 불량 ${facts.missed}장`,
        { exact: true },
      );
      await expect(missed).toBeVisible();
      if (facts.missed > 0) await expect(missed).toHaveClass(/as-warn/);
      await expect(
        panel
          .getByRole('list', { name: '도우미가 한 일' })
          .last()
          .getByText(/검증 사진 \d+장 중 \d+장을 맞혔습니다/),
      ).toBeVisible();
      await expect(page).toHaveURL(/\/p\/[^/]+\/result$/);
      // 맞힌 장수는 접힌 `기준 적용 전 판정과 상세 수치`에 있다
      await page.locator('.result-figures > summary').click();
      await expect(page.locator('.score').first()).toBeVisible();
      await expect(page.locator('.score').first()).toContainText(`${correct} / ${total}`);
      await shot(page, 'done');
    });

    const project = projectId(page);

    await test.step('역할별로 허용된 사진 첨부만 제안한다', async () => {
      const headers = {
        'X-CSRF-Token': (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!
          .value,
        Origin: new URL(page.url()).origin,
      };
      const users = await (await page.request.get('/api/session/users')).json();
      const userId = users.users.find(
        (user: { username: string }) => user.username === 'member',
      ).id;
      for (const role of ['viewer', 'inspector', 'labeller', 'manager']) {
        const memberContext = await newContext(browser, MAIN());
        try {
          const member = await memberContext.newPage();
          await member.goto('/');
          await login(member, 'member');
          const assigned = await page.request.put(`/api/v2/projects/${project}/access/assignment`, {
            headers,
            data: { userId, role },
          });
          expect(assigned.status()).toBe(200);
          const dock = panelOf(member);
          if (role !== 'manager') {
            await member.goto('/');
            await ask(member, '[한장] 시험 판정할 사진을 요청해 주십시오.');
            await expect(dock).toContainText('이 계정으로는 새 검사를 만들 수 없습니다.');
            await expect(dock.locator('[data-files]')).toHaveCount(0);
            await expect(dock.locator('.ap-jump')).toHaveCount(0);
            await expect(dock.getByLabel('도우미에게 요청')).toBeEnabled();
          }
          await member.goto(`/p/${project}/operate`);
          await expect(dock.getByLabel('도우미에게 요청')).toBeEnabled();
          const clip = dock.getByRole('button', { name: '사진 첨부', exact: true });
          if (role !== 'manager')
            await expect(dock).toContainText('허용된 작업만 요청할 수 있습니다.');
          if (role === 'inspector' || role === 'viewer') {
            await expect(clip).toBeDisabled();
            await ask(member, '[프로젝트 삭제] 프로젝트를 삭제하십시오.');
            await expect(dock.getByText('허용되지 않는 작업입니다')).toBeVisible();
            await expect(dock.getByRole('button', { name: '승인하고 실행' })).toHaveCount(0);
          } else {
            await expect(clip).toBeEnabled();
            await clip.click();
            await expect(dock.getByRole('button', { name: '폴더 선택' })).toBeVisible();
            if (role === 'labeller') {
              await expect(dock).toContainText('프로젝트에 넣을 사진만 첨부할 수 있습니다.');
              await expect(dock.getByRole('button', { name: '판정할 사진 한 장' })).toHaveCount(0);
            } else {
              const assign = async (next: 'viewer' | 'manager') => {
                const response = await page.request.put(
                  `/api/v2/projects/${project}/access/assignment`,
                  {
                    headers,
                    data: { userId, role: next },
                  },
                );
                expect(response.status()).toBe(200);
              };
              const prompt = '이 사진을 등록해 주십시오.';
              const request = dock.getByLabel('도우미에게 요청');
              for (const pending of [false, true]) {
                if (pending) {
                  await member.reload();
                  await expect(clip).toBeEnabled();
                  await ask(member, '[여정] ' + prompt);
                }
                const area = pending ? dock.locator('[data-files]').last() : dock;
                const chooser = member.waitForEvent('filechooser');
                await area.getByRole('button', { name: '사진 선택' }).click();
                await (
                  await chooser
                ).setFiles({
                  name: '검사.png',
                  mimeType: 'image/png',
                  buffer: partImage(270, true),
                });
                await expect(area).toContainText('사진 1장');
                if (!pending) await request.fill(prompt);
                // 권한 자동 갱신과 경합하지 않게 전송 직후, 서버가 실제 요청을 받기 전에 변경한다.
                await member.route(
                  '**/assistant/uploads?*',
                  async (route) => {
                    await assign('viewer');
                    await route.continue();
                  },
                  { times: 1 },
                );
                const upload = member.waitForResponse((r) =>
                  r.url().includes('/assistant/uploads?'),
                );
                const send = area.getByRole('button', {
                  name: pending ? '첨부하고 계속' : '보내기',
                  exact: true,
                });
                await send.click();
                expect((await upload).status()).toBe(403);
                await expect(area).toContainText('첨부 권한');
                await expect(send).toBeDisabled();
                if (pending) {
                  await dock.locator('.ap-jump').click();
                  await expect(area.getByRole('alert')).toBeFocused();
                  await dock.getByRole('button', { name: '도우미 멈추기' }).click();
                  await expect(request).toBeEnabled();
                } else {
                  await expect(request).toHaveValue(prompt);
                  await dock.getByRole('button', { name: '첨부 지우기' }).click();
                }
                await expect(clip).toBeDisabled();
                await assign('manager');
              }
            }
          }
        } finally {
          await memberContext.close();
        }
      }
    });

    await test.step('파일 요청에 맞는 자료만 첨부하고 확인한 목록을 바꾸면 다시 확인한다', async () => {
      const memberContext = await newContext(browser, MAIN());
      try {
        const member = await memberContext.newPage();
        await member.goto('/');
        await login(member, 'member');
        await member.goto(`/p/${project}/operate`);
        const dock = panelOf(member);
        const photo = { name: '표본.png', mimeType: 'image/png', buffer: partImage(503, true) };
        const other = { ...photo, name: '두번째.png', buffer: partImage(502, false) };
        const mask = {
          name: '표본.json',
          mimeType: 'application/json',
          buffer: Buffer.from('{"version":"5","shapes":[],"imagePath":"표본.png"}'),
        };
        for (const [word, purpose, lead, receipt] of [
          ['묶음', 'inspect_uploaded', '묶음 검사', '사진 묶음 1개를 첨부했습니다.'],
          ['맞춤', 'crop', '축 정렬', '사진을 첨부했습니다.'],
          [
            '이름표',
            'import_labels',
            '이름표를 미리 볼',
            '사진과 이름표 자료 1묶음을 첨부했습니다.',
          ],
          ['한장', 'predict', '판정할 사진', '사진을 첨부했습니다.'],
        ] as const) {
          await ask(member, `[${word}] 필요한 자료를 요청해 주십시오.`);
          const card = dock.locator('[data-files]').last();
          const send = card.getByRole('button', { name: '첨부하고 계속' });
          await expect(send).toBeVisible();
          await expect(send).toBeDisabled();
          await expect(card).toContainText(lead);
          const labels = purpose === 'import_labels';
          const batch = purpose === 'inspect_uploaded';
          await expect(card.getByRole('button', { name: '폴더 선택' })).toHaveCount(
            labels || batch ? 1 : 0,
          );
          const choose = async () => {
            const pending = member.waitForEvent('filechooser');
            await card.getByRole('button', { name: labels ? '파일 선택' : '사진 선택' }).click();
            const chooser = await pending;
            expect(chooser.isMultiple()).toBe(labels || batch);
            await chooser.setFiles(labels ? [photo, mask] : batch ? [photo, other] : [photo]);
          };
          await choose();
          await expect(card).toContainText(batch ? '사진 2장' : '사진 1장');
          if (labels) {
            await expect(card).toContainText('이름표 파일 1개');
            const confirm = card.getByRole('checkbox', {
              name: '사진과 이름표 파일 목록을 확인했습니다.',
            });
            await expect(send).toBeDisabled();
            await confirm.check();
            await expect(send).toBeEnabled();
            await choose();
            await expect(confirm).not.toBeChecked();
            await expect(send).toBeDisabled();
            await confirm.check();
          }
          const upload = member.waitForResponse((r) => r.url().includes('/assistant/uploads?'));
          await send.click();
          const response = await upload;
          expect(response.status()).toBe(200);
          const params = new URL(response.url()).searchParams;
          expect(params.get('purpose')).toBe(purpose);
          expect(params.get('project')).toBe(project);
          await expect(card).toContainText(receipt);
          await expect(dock.getByLabel('도우미에게 요청')).toBeEnabled();
          await expect(dock).toContainText('첨부를 확인했습니다.');
        }
        await test.step('프로젝트 자료와 검사할 첨부를 구분하고 승인한 검사 한 건을 연다', async () => {
          const base = `/api/v2/projects/${project}`;
          const view = await member.request.get(base);
          expect(view.ok()).toBe(true);
          const meta = await view.json();
          expect(meta.photoCount).toBe(16);
          expect(meta.activeModelId).toBeNull();
          const inspections = async () => {
            const response = await member.request.get(base + '/inspections');
            expect(response.status()).toBe(200);
            return (await response.json()).items;
          };
          await ask(
            member,
            '[사진 검사] 첨부한 두 장을 묶음 번호 오전 확인으로 비운영 검사해 주십시오.',
          );
          const card = dock.locator('[data-files]').last();
          const chooser = member.waitForEvent('filechooser');
          await card.getByRole('button', { name: '사진 선택' }).click();
          await (await chooser).setFiles([photo, other]);
          await card.getByRole('button', { name: '첨부하고 계속' }).click();
          const approval = dock.locator('[data-approval]').last();
          await expect(approval).toContainText('검사할 사진 2장');
          await expect(approval).toContainText('묶음 번호 · 오전 확인');
          await expect(approval.locator('[data-approval-files] bdi')).toHaveText([
            photo.name,
            other.name,
          ]);
          await expect(approval).toContainText('학습 시작 ');
          await expect(approval).not.toContainText('모델 번호');
          await expect(approval).toContainText(
            '비운영 검사입니다. 결과는 자동 합격 근거가 되지 않습니다.',
          );
          await expect(approval).not.toContainText(/\b[a-f0-9]{32,}\b/);
          expect(await inspections()).toHaveLength(0);
          await expect(approval.getByRole('button', { name: '승인하고 실행' })).toBeInViewport({
            ratio: 1,
          });
          const stopNote = dock.locator('.ap-stop .small.muted');
          await expect(stopNote).toContainText('진행 중인 검사');
          await expect(stopNote).not.toContainText('학습');
          await expect(stopNote).toBeInViewport({ ratio: 1 });
          await shot(member, 'inspection-approval');
          await pressApprove(approval);
          await expect(dock.getByLabel('도우미에게 요청')).toBeEnabled({ timeout: 60000 });
          await expect(approval.locator('[data-approval-files]')).toHaveCount(0);
          const rows = await inspections();
          expect(rows).toHaveLength(1);
          const row = rows[0];
          expect(row).toMatchObject({
            modelId: meta.latestModelId,
            trial: true,
            total: 2,
            processed: 2,
            state: 'completed',
          });
          await expect(dock).toContainText('2장 중 2장 처리');
          const receipt = dock.locator('.tl-step').filter({ hasText: '첨부 사진 검사' });
          await expect(receipt.locator('.tl-status')).toHaveText('접수됨');
          await expect(receipt.locator('.tl-mark')).not.toHaveText('✓');
          await expect(receipt).toContainText('검사 시작 요청을 접수했습니다.');
          await expect(receipt).toContainText('비운영 검사입니다.');
          await receipt.scrollIntoViewIfNeeded();
          await shot(member, 'inspection-accepted');
          const progress = dock.locator('.tl-step').filter({ hasText: '검사 진행 확인' });
          await expect(progress).toContainText('사진 처리 완료 · 2장 중 2장 처리');
          await expect(progress).toContainText('조회 당시');
          await expect(progress).toContainText('사진 업로드 검사 · ');
          await expect(
            progress.getByRole('progressbar', { name: '사진 처리 진행률' }),
          ).toHaveAttribute('aria-valuenow', '100');
          if (row.reviewCount > 0) {
            await expect(dock).toContainText(`확인 대기 ${row.reviewCount}장`);
            await expect(progress.locator('.tl-status.attention')).toHaveText('확인 대기');
            await expect(progress).toContainText(
              '사람이 판정을 확정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
            );
            await expect(dock.locator('.tl-card.final .tl-reply')).toContainText(
              `확인 대기 ${row.reviewCount}장`,
            );
          } else {
            await expect(progress).toContainText('재검으로 남은 사진이 없습니다.');
            await expect(progress).toContainText('조회 당시 재검으로 남은 사진이 없습니다.');
            await expect(dock.locator('.tl-card.final .tl-reply')).toContainText(
              '검사 기록에서 최신',
            );
          }
          await expect(dock).not.toContainText('학습 진행 보기');
          const link = dock.getByRole('link', { name: '검사 보기', exact: true });
          const path = `/p/${project}/operate/inspect/${row.id}`;
          await expect(link).toHaveAttribute('href', path);
          await link.click();
          await expect.poll(() => new URL(member.url()).pathname).toBe(path);
          await expect(member.getByRole('heading', { name: /검사|묶음/ }).first()).toBeVisible();
          await expect(member.getByText('올린 사진 2장', { exact: true })).toBeVisible();
          await expect(
            member.getByRole('button', { name: '검사 목록', exact: true }),
          ).toBeVisible();
          if (row.reviewCount > 0)
            await expect(
              member.getByRole('button', { name: '확인 시작', exact: true }),
            ).toBeEnabled();
          await shot(member, 'inspection-result');
        });
      } finally {
        await memberContext.close();
      }
    });

    await test.step('영역 분할 자료를 미리 본 뒤 승인해야만 미확인 상태로 사진 다섯 장이 추가된다', async () => {
      const headers = {
        'X-CSRF-Token': (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!
          .value,
        Origin: new URL(page.url()).origin,
      };
      const created = await page.request.post('/api/v2/projects', {
        headers,
        data: { name: '이름표 확인', task: 'segmentation' },
      });
      expect(created.status()).toBe(201);
      const pid = (await created.json()).id;
      const preview = await page.context().newPage();
      try {
        await preview.goto(`/p/${pid}/operate`);
        const dock = panelOf(preview);
        const folder = writeSegmentationSet(work, 5, 2);
        const photos = async () => {
          const response = await preview.request.get(`/api/v2/projects/${pid}/photos`);
          expect(response.status()).toBe(200);
          return (await response.json()).items;
        };
        for (const choice of ['changed', 'decline', 'approve']) {
          const alreadyReviewed = choice === 'decline';
          await ask(
            preview,
            choice === 'changed'
              ? '[이름표 미리보기] [변경] 확인 상태를 다르게 적용하지 마십시오.'
              : alreadyReviewed
                ? '[이름표 미리보기] [검토 완료] 확인한 자료를 가져오십시오.'
                : '[이름표 미리보기] 확인하지 않은 이름표로 가져오십시오.',
          );
          const card = dock.locator('[data-files]').last();
          const chooser = preview.waitForEvent('filechooser');
          await card.getByRole('button', { name: '폴더 선택' }).click();
          await (await chooser).setFiles(folder);
          await expect(card).toContainText('사진 5장');
          await expect(card).toContainText('이름표 파일 5개');
          await expect(dock).toContainText('확인한 사진 0장 / 0장');
          await expect(dock).not.toContainText('학습용 양품');
          await card.getByRole('checkbox').check();
          await card.getByRole('button', { name: '첨부하고 계속' }).click();
          if (choice === 'changed') {
            await expect(
              dock.getByRole('heading', { name: '미리 본 이름표를 적용하지 않았습니다' }),
            ).toBeVisible();
            await expect(dock.locator('[data-approval]')).toHaveCount(0);
            expect(await photos()).toHaveLength(0);
            await shot(preview, 'labels-changed');
            continue;
          }
          const approval = dock.locator('[data-approval]').last();
          await expect(approval).toContainText('파일 형식 · LabelMe');
          await expect(approval).toContainText('사진 5장 중 이름표 자료와 연결된 사진 5장');
          await expect(approval).toContainText('이름표가 없는 사진 2장');
          await expect(approval).toContainText(
            '그중 2장은 파일이 연결됐지만 적용할 이름표가 없습니다.',
          );
          await expect(approval).toContainText('빠진 표시가 없는지 확인하십시오.');
          await expect(approval).not.toContainText(/\b[a-f0-9]{32,}\b/);
          await expect(approval).toContainText(
            alreadyReviewed ? '확인한 이름표로 가져오기' : '확인하지 않은 이름표로 가져오기 (권장)',
          );
          expect(await photos()).toHaveLength(0);
          const decision = approval.getByRole('button', {
            name: alreadyReviewed ? '거절' : '승인하고 실행',
          });
          await expect(decision).toBeInViewport({ ratio: 1 });
          await shot(preview, alreadyReviewed ? 'labels-decline' : 'labels-approval');
          if (!alreadyReviewed) await showEnd(approval);
          await decision.click();
          await expect(dock.getByLabel('도우미에게 요청')).toBeEnabled({ timeout: 30000 });
          if (alreadyReviewed) expect(await photos()).toHaveLength(0);
        }
        await expect(dock).toContainText('가져온 사진 5장');
        const saved = await photos();
        expect(saved).toHaveLength(5);
        expect(saved.every((x: { reviewed: boolean }) => x.reviewed === false)).toBe(true);
        await ask(preview, '[사진 수] 확인하지 않은 사진이 몇 장인지 알려 주십시오.');
        await expect(dock).toContainText('확인할 사진이 5장 남았습니다.', { timeout: 30000 });
        await expect(dock).toContainText('아직 확인하지 않은 사진 5장');
        await expect(dock).toContainText('확인한 사진 0장 / 5장');
        await expect(dock).not.toContainText('학습용 양품');
        await shot(preview, 'labels-counts');
      } finally {
        await preview.close();
      }
    });

    await test.step('결과 화면에서 새 사진 한 장을 판정한다', async () => {
      const photo = join(work, 'new.png');
      writeFileSync(photo, partImage(901, true));
      // 첨부는 요청 칸 왼쪽의 클립 단추 뒤에 있다
      await panel.getByRole('button', { name: '사진 첨부' }).click();
      await panel.getByRole('button', { name: '학습용 사진' }).click();
      await panel.getByRole('button', { name: '판정할 사진 한 장' }).click();
      const chooser = page.waitForEvent('filechooser');
      await panel.getByRole('button', { name: '사진 선택' }).click();
      await (await chooser).setFiles(photo);
      const bytes = partImage(901, true).length;
      const summary = panel.getByText(`사진 1장 · ${Math.round(bytes / 1024)} KiB 첨부`, {
        exact: true,
      });
      await expect(summary).toBeVisible();
      await expect(summary).toHaveAttribute('title', bytes.toLocaleString('ko-KR') + '바이트');
      await expect(panel.getByText('new.png', { exact: true })).toBeVisible();
      await panel.getByRole('button', { name: '학습용 사진' }).click();
      await panel.getByRole('button', { name: '판정할 사진 한 장' }).click();
      await expect(panel.getByRole('button', { name: '판정할 사진 한 장' })).toHaveAttribute(
        'aria-pressed',
        'true',
      );
      const start = page.waitForResponse(
        (response) =>
          response.request().method() === 'POST' && response.url().endsWith('/assistant/runs'),
      );
      await ask(page, '[판정] 이 사진 한 장을 판정해 주십시오.');
      await expect(
        panel
          .getByRole('list', { name: '도우미가 한 일' })
          .last()
          .getByText(/판정 (합격|불합격|재검)/),
      ).toBeVisible({ timeout: 60000 });
      await expect(panel.getByRole('heading', { name: '도우미의 답변' }).last()).toBeVisible();
      const started = await start;
      expect(started.status()).toBe(202);
      const events = await page.request.get(
        started.url() + '/' + (await started.json()).id + '/events',
      );
      expect(events.ok()).toBe(true);
      const recorded = (await events.json()).events.find(
        (event: { result?: { confidence?: number } }) =>
          typeof event.result?.confidence === 'number',
      );
      const confidence = recorded.result.confidence;
      expect(confidence).toBeGreaterThanOrEqual(0);
      expect(confidence).toBeLessThanOrEqual(1);
      await expect(panel.getByRole('list', { name: '도우미가 한 일' }).last()).toContainText(
        '확신도 ' + Number((confidence * 100).toFixed(2)) + '%',
      );
      await shot(page, 'confidence');
      // 안내를 요청하지 않았으므로 화면은 그대로다
      await expect(page).toHaveURL(/\/result$/);
    });

    await test.step('파괴적 작업은 영향을 보여 주고, 키보드로 승인하면 화면이 따라온다', async () => {
      await page.goto(`/p/${project}/data`);
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await ask(page, '[사진 삭제] 불필요한 사진 2장을 삭제해 주십시오.');
      const card = panel.locator('[data-approval]').filter({ hasText: '선택 사진 삭제 작업' });
      await expect(card).toBeVisible({ timeout: 60000 });
      await expect(card).toContainText('선택한 사진 2장을 삭제합니다 (프로젝트 사진 16장 중).');
      await expect(card).toContainText('삭제한 뒤에는 복구할 수 없습니다.');
      await expect(card).not.toContainText('되돌리기 어려울 수 있습니다.');
      await expect(card).not.toContainText('이미 없는 사진');
      // 초점은 빼앗기지 않는다. 키보드 사용자는 이동 버튼으로 승인 카드에 도달한다.
      await expect(card.getByRole('button', { name: '승인하고 실행' })).not.toBeFocused();
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await shot(page, 'approval');
      const original = page.viewportSize()!;
      await page.setViewportSize({ width: 1366, height: 660 });
      const heading = card.getByRole('heading', { name: '승인이 필요합니다' });
      await card.evaluate((node) => node.scrollIntoView({ block: 'start' }));
      const more = panel.getByRole('button', { name: '승인 내용 더 보기' });
      const first = panel.getByRole('button', { name: '승인 내용 처음 보기' });
      const button = card.getByRole('button', { name: '승인하고 실행' });
      await expect(heading).toBeInViewport({ ratio: 1 });
      await expect(more).toBeInViewport({ ratio: 1 });
      await expect(button).toBeInViewport({ ratio: 1 });
      // 끝에서 한 줄 모자란 자리에서는 Enter로도 실행하지 않는다 (V12)
      await card.evaluate((el) => {
        const bar = el.querySelector('.tl-actbar')!;
        const covered = () =>
          bar.previousElementSibling!.getBoundingClientRect().bottom -
          bar.getBoundingClientRect().top;
        el.closest('.ap-body')!.scrollTop += covered() - 20;
      });
      await page.waitForTimeout(700);
      await expect(button).toHaveAttribute('aria-disabled', 'true');
      await button.evaluate((el) => el.focus({ preventScroll: true }));
      await page.keyboard.press('Enter');
      await page.waitForTimeout(700);
      await expect(button).toHaveAttribute('aria-disabled', 'true');
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await button.evaluate((el) => (el as HTMLElement).blur());
      await card.evaluate((node) => node.scrollIntoView({ block: 'start' }));
      await readToEnd(panel, card);
      await expect(button).toBeInViewport({ ratio: 1 });
      await expect(button).not.toBeFocused();
      await expect(first).toBeVisible();
      await first.click({ timeout: 5000 });
      await expect(heading).toBeInViewport({ ratio: 1 });
      await expect(card).toBeVisible();
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await page.setViewportSize(original);
      // 대상 사진의 섬네일과 파일 이름을 보이고, 화면에서 보기로 그 사진들을 선택해 보여 준다
      const targets = card.locator('[data-approval-targets] li');
      await expect(targets).toHaveCount(2);
      await expect(targets.first().locator('img')).toBeVisible();
      await expect(targets.locator('bdi')).toHaveText([/\.png$/i, /\.png$/i]);
      const warning = card.getByText('삭제한 뒤에는 복구할 수 없습니다.', { exact: true });
      const approve = card.getByRole('button', { name: '승인하고 실행' });
      // 카드가 창보다 길다. 전에는 이 문장이 떠 있는 단추 줄 밑에 가린 채로도 화면 안이라고 세었다.
      await showEnd(card);
      await expect(approve).toBeInViewport({ ratio: 1 });
      await expect(warning).toBeInViewport({ ratio: 1 });
      expect(
        await card.evaluate((el) => {
          const targets = el.querySelector('[data-approval-targets]')!;
          const lines = el.querySelector('.tl-lines.affected')!;
          return lines.getBoundingClientRect().top >= targets.getBoundingClientRect().bottom - 1;
        }),
      ).toBe(true);
      await expect(card.getByRole('button', { name: '화면에서 보기' })).toBeVisible();
      await card.getByRole('button', { name: '화면에서 보기' }).click({ timeout: 5000 });
      await expect(page.locator('.thumb[aria-pressed="true"]')).toHaveCount(2);
      await expect(
        panel.getByRole('button', { name: /확인이 필요한 항목 1건으로 이동/ }),
      ).toBeVisible();
      await panel
        .getByRole('button', { name: /확인이 필요한 항목 1건으로 이동/ })
        .click({ timeout: 5000 });
      await expect(card.getByRole('button', { name: '거절' })).toBeFocused();
      await page.keyboard.press('Tab');
      await expect(card.getByRole('button', { name: '승인하고 실행' })).toBeFocused();
      // 카드가 화면에 나온 뒤 0.4초 동안은 키보드로도 승인을 받지 않는다.
      await expect(card.getByRole('button', { name: '승인하고 실행' })).toBeEnabled();
      await page.keyboard.press('Enter');
      await expect(panel.getByRole('heading', { name: '도우미의 답변' }).last()).toBeVisible({
        timeout: 60000,
      });
      await expect(page.locator('#main').getByText('전체 14장')).toBeVisible();
    });

    await test.step('거절하면 아무것도 지우지 않고 이유를 말하며 멈춘다', async () => {
      await ask(page, '[프로젝트 삭제] 이 프로젝트를 삭제해 주십시오.');
      const card = panel.locator('[data-approval]').last();
      await expect(card).toContainText('프로젝트 전체를 삭제합니다. 사진 14장과 모델 1개');
      await card.getByRole('button', { name: '거절' }).click();
      await expect(panel.getByRole('heading', { name: '승인하지 않아 멈췄습니다' })).toBeVisible({
        timeout: 30000,
      });
      await expect(card.getByRole('heading', { name: '승인 기록' })).toBeVisible();
      await expect(card).toContainText('거절했습니다. 이 작업은 실행하지 않았습니다.');
      await expect(panel).not.toContainText('데이터는 그대로입니다.');
      await expect(panel).toContainText('앞서 완료한 작업은 유지됩니다.');
      const request = card.getByText('프로젝트 전체를 삭제합니다.', { exact: false });
      await expect(request).toBeHidden();
      await shot(page, 'rejected');
      await card.getByText('요청 내용', { exact: true }).click();
      await expect(request).toBeVisible();
      await expect(card.getByRole('button', { name: '승인하고 실행' })).toHaveCount(0);
      const res = await page.request.get(`/api/v2/projects/${project}`);
      expect(res.status()).toBe(200);
      await expect(page.locator('#main').getByText('전체 14장')).toBeVisible();
    });

    await test.step('도우미를 멈추면 취소된 기록이 남고 새 요청을 받을 수 있다', async () => {
      await ask(page, '[질문] 계속 진행해 주십시오.');
      await expect(
        panel.locator('[data-question]').getByText('계속 진행하시겠습니까?', { exact: true }),
      ).toBeVisible({ timeout: 30000 });
      await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' }).last()).toBeVisible({
        timeout: 30000,
      });
      const question = panel.locator('[data-question]').last();
      const options = question.getByRole('group', { name: '이름표에서 고르기' });
      await expect(options).toBeHidden();
      await expect(question.getByLabel('답변', { exact: true })).toBeInViewport({ ratio: 1 });
      const note = panel.locator('.ap-stop .small.muted');
      await expect(note).toContainText('해당 작업 화면');
      await expect(note).not.toContainText('학습');
      await shot(page, 'question-continue');
      await question.getByText('이름표에서 고르기', { exact: true }).click();
      await expect(options.getByRole('button', { name: '정상', exact: true })).toBeVisible();
      await question.getByText('이름표에서 고르기', { exact: true }).click();
      await expect(options).toBeHidden();
      await panel.getByRole('button', { name: '도우미 멈추기' }).click();
      await expect(panel.getByRole('heading', { name: '도우미를 멈췄습니다' })).toBeVisible({
        timeout: 30000,
      });
      await expect(panel.getByLabel('답변', { exact: true })).toHaveCount(0);
      await expect(panel.getByRole('button', { name: '답변 보내기' })).toHaveCount(0);
      await expect(panel.locator('.ap-jump')).toHaveCount(0);
      await expect(panel).toContainText('답변을 받기 전에 요청이 끝났습니다.');
      await shot(page, 'cancelled');
      await expect(panel.getByLabel('도우미에게 요청')).toBeEnabled();
    });

    await test.step('파일명 전송 설정이 바뀌면 대기하던 답변을 보존하고 도우미를 멈출 수 있다', async () => {
      const settings = await page.context().newPage();
      try {
        await settings.goto('/admin/assistant');
        const filenames = settings.getByRole('checkbox', { name: /사진 파일명을 도우미 공급자/ });
        await expect(filenames).toBeVisible();
        await expect(filenames).not.toBeChecked();
        const change = async (allow: boolean) => {
          await filenames.setChecked(allow);
          const saved = settings.waitForResponse(
            (r) => r.request().method() === 'PUT' && r.url().endsWith('/assistant/settings'),
          );
          await settings.getByRole('button', { name: '설정 저장' }).click();
          expect((await saved).ok()).toBe(true);
        };
        const question = '[질문] 계속할지 확인하십시오.';
        await ask(page, question);
        // 취소한 직전 요청에도 질문이 남습니다. 새 요청에 대한 답변만 입력합니다.
        await expect(panel.locator('.ap-ask')).toContainText(question);
        await expect(panel.getByRole('button', { name: '도우미 멈추기' })).toBeEnabled();
        await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' })).toBeVisible({
          timeout: 30000,
        });
        const answer = panel.getByLabel('답변', { exact: true });
        await answer.fill('계속하십시오.');
        const reply = panel.getByRole('button', { name: '답변 보내기', exact: true });
        await expect(reply).toBeEnabled();
        await change(true);
        await expect(reply).toBeEnabled();
        const response = page.waitForResponse((r) => r.url().endsWith('/answer'));
        await reply.click();
        expect((await response).status()).toBe(412);
        await expect(panel).toContainText('연결이 바뀌어 답변을 보내지 않았습니다.');
        await expect(panel).toContainText('이 요청을 시작할 때와 도우미 연결이 다릅니다.');
        await expect(panel.locator('[data-provider]')).toHaveCount(0);
        await expect(reply).toBeDisabled();
        await expect(answer).toHaveValue('계속하십시오.');
        await expect(panel.getByRole('button', { name: '연결 상태 다시 확인' })).toBeInViewport();
        await shot(page, 'destination-changed');
        await panel.getByRole('button', { name: '도우미 멈추기' }).click();
        await expect(panel.getByRole('heading', { name: '도우미를 멈췄습니다' })).toBeVisible();
        await expect(answer).toHaveValue('계속하십시오.');
        await expect(answer).not.toBeEditable();
        await expect(answer).toHaveAccessibleName('답변');
        await expect(reply).toBeDisabled();
        await expect(panel).toContainText('연결이 바뀌어 답변을 보내지 않았습니다.');
        await expect(panel.locator('[data-provider]')).toContainText(
          '사진 파일명을 공급자에게 보낼 수 있습니다.',
        );
        await change(false);
        await page.reload();
        await expect(panel.locator('[data-provider]')).toBeVisible();
        await expect(panel.locator('[data-provider]')).not.toContainText(
          '사진 파일명을 공급자에게 보낼 수 있습니다.',
        );
      } finally {
        await settings.close();
      }
    });

    await test.step('승인이나 첨부를 기다리던 요청을 멈추면 결정을 받지 않는다', async () => {
      for (const [request, action, notice] of [
        [
          '[프로젝트 삭제] 이 프로젝트를 삭제해 주십시오.',
          '승인하고 실행',
          '승인 요청이 끝났습니다.',
        ],
        ['[여정] 사진을 더 넣어 주십시오.', '첨부하고 계속', '첨부 요청이 끝났습니다.'],
      ] as const) {
        await ask(page, request);
        await expect(panel.getByRole('button', { name: action })).toBeVisible({ timeout: 30000 });
        const note = panel.locator('.ap-stop .small.muted');
        await expect(note).toContainText(
          action === '승인하고 실행' ? '삭제는 되돌릴 수 없습니다' : '해당 작업 화면',
        );
        await expect(note).not.toContainText('학습');
        await panel.getByRole('button', { name: '도우미 멈추기' }).click();
        await expect(panel).toContainText(notice);
        await expect(panel.getByRole('button', { name: action })).toHaveCount(0);
        await expect(panel.getByRole('button', { name: '거절', exact: true })).toHaveCount(0);
        await expect(panel.locator('.ap-jump')).toHaveCount(0);
        await expect(panel.getByLabel('도우미에게 요청')).toBeEnabled();
        await expect(page.locator('#main').getByText('전체 14장')).toBeVisible();
      }
    });

    await test.step('긴 학습 중에도 패널을 접고 열 수 있고, 학습은 따로 중지한다', async () => {
      await ask(page, '[긴 학습] 꼼꼼하게 학습해 주십시오.');
      await approveTraining(panel, '정밀하게');
      await expect(panel.getByRole('progressbar', { name: '작업 진행' }))
        .toBeVisible({ timeout: 90000 })
        .catch(() => undefined);
      const stopTraining = panel.getByRole('button', { name: '학습 중지' });
      await expect(stopTraining).toBeVisible({ timeout: 90000 });
      await expect(panel.locator('.ap-stop .small.muted')).toContainText('학습 중지');
      await shot(page, 'training');
      // 패널을 접어도 진행 중임을 머리글 버튼이 알려 주고, 다시 열면 이어서 보인다
      await panel.getByRole('button', { name: '도우미 접기' }).click();
      await expect(panel).toHaveCount(0);
      await expect(page.getByRole('button', { name: /도우미 열기 \(작업 중\)/ })).toBeVisible();
      await page.getByRole('button', { name: /도우미 열기/ }).click();
      await expect(panelOf(page).getByRole('button', { name: '학습 중지' })).toBeVisible();
      const pid = projectId(page);
      const project = await page.request.get(`/api/v2/projects/${pid}`);
      expect(project.ok()).toBeTruthy();
      const job = (await project.json()).latestJob;
      expect(job).toMatchObject({
        kind: 'training',
        state: expect.stringMatching(/^(queued|running)$/),
      });
      const path = `/api/v2/projects/${pid}/jobs/${job.id}`;
      const [receipt] = await Promise.all([
        page.waitForResponse(
          (response) =>
            response.request().method() === 'POST' &&
            new URL(response.url()).pathname === path + '/cancel',
          { timeout: 15000 },
        ),
        panelOf(page).getByRole('button', { name: '학습 중지' }).click(),
      ]);
      expect(receipt.status()).toBe(202);
      expect(await receipt.json()).toMatchObject({
        id: job.id,
        projectId: pid,
        kind: 'training',
        state: expect.stringMatching(/^(stopping|stopped)$/),
      });
      await expect(
        panelOf(page).getByRole('heading', { name: '도우미의 답변' }).last(),
      ).toBeVisible({
        timeout: 120000,
      });
      const finished = await page.request.get(path);
      expect(finished.ok()).toBeTruthy();
      expect(await finished.json()).toMatchObject({
        id: job.id,
        projectId: pid,
        kind: 'training',
        state: 'stopped',
        cancel: { requested: true, exitConfirmed: true, reservationReleased: true },
      });
      await expect(
        panelOf(page).getByText('학습을 중지하지 못했습니다.', { exact: false }),
      ).toHaveCount(0);
      const steps = panelOf(page).locator('.tl-step');
      const submitted = steps.filter({ hasText: '모델 학습 시작' });
      await expect(submitted.locator('.tl-status')).toHaveText('접수됨');
      const confirmed = steps.filter({ hasText: '모델 학습 상태' });
      await expect(confirmed.locator('.tl-status')).toHaveText('중지됨');
      await expect(confirmed.locator('.tl-mark.done')).toHaveCount(0);
      const answer = panelOf(page).locator('.tl-card.final');
      await expect(answer.locator('.tl-reply')).toHaveText(/^학습을 중지했습니다\./);
      const original = answer.locator('.tl-original blockquote');
      await expect(original).toHaveText('학습이 끝났거나 중지되었습니다.');
      await expect(original).not.toBeVisible();
      await shot(page, 'training-stopped');
    });

    await test.step('로그인이 끝나면 멈추고, 다시 로그인해도 기록이 이어 보인다', async () => {
      await ask(page, '[질문] 세션 확인');
      await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' }).last()).toBeVisible({
        timeout: 30000,
      });
      const csrf = (await ctx!.cookies()).find((c) => c.name === '__Host-mv-csrf')!.value;
      const out = await page.request.post('/api/session/logout', {
        headers: { Origin: MAIN(), 'X-CSRF-Token': csrf },
      });
      expect(out.ok()).toBeTruthy();
      await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible({ timeout: 20000 });
      await login(page, 'admin');
      // 같은 요청 기록이 질문 상태 그대로 이어진다
      await expect(
        panelOf(page).getByRole('heading', { name: '도우미가 묻습니다' }).last(),
      ).toBeVisible();
      await expect(panelOf(page).getByText('[질문] 세션 확인')).toBeVisible();
      await panelOf(page).getByLabel('답변', { exact: true }).fill('계속');
      await panelOf(page).getByRole('button', { name: '답변 보내기' }).click();
      await expect(
        panelOf(page).getByRole('heading', { name: '로그인이 끝나 도우미가 멈췄습니다' }),
      ).toBeVisible({ timeout: 30000 });
      await shot(page, 'session-expired');
    });

    await test.step('사용량은 다음 쪽의 이름을 찾고 이름과 집계 조회 실패를 구별한다', async () => {
      const usage = await ctx!.newPage();
      try {
        const report = await (await page.request.get('/api/v2/assistant/usage')).json();
        const runs = report.byUser.reduce(
          (count: number, row: { runs: number }) => count + row.runs,
          0,
        );
        const members = await (await page.request.get('/api/session/users')).json();
        const last = members.users.find(
          (row: { id: string; administrator: boolean }) =>
            !row.administrator &&
            report.byUser.some((entry: { user: string }) => entry.user === row.id),
        );
        expect(last).toBeDefined();
        const realProject = await (await page.request.get('/api/v2/projects/' + project)).json();
        const prefix = /\/api\/session\/users(?:\?.*)?$/;
        const projects = /\/api\/v2\/projects(?:\?.*)?$/;
        const endpoint = /\/api\/v2\/assistant\/usage(?:\?.*)?$/;
        let blocked = true;
        let offsetRead = false;
        await usage.route(prefix, async (route) => {
          if (blocked) return route.abort('connectionreset');
          const offset = Number(new URL(route.request().url()).searchParams.get('offset') ?? 0);
          if (offset === 100) offsetRead = true;
          const source = Array.from({ length: 100 }, (_, i) => ({
            ...last,
            id: 'entry-' + i,
            username: '기록-' + i,
          }));
          await route.fulfill({
            json: { ...members, users: [...source, last].slice(offset, offset + 100) },
          });
        });
        await usage.route(projects, (route) =>
          blocked ? route.abort('connectionreset') : route.continue(),
        );
        await usage.goto('/admin/assistant');
        const panel = usage.getByRole('region', { name: '사용량' });
        const total = '실행 ' + runs.toLocaleString('ko-KR') + '회';
        await expect(panel).toContainText(total);
        await expect(panel.getByRole('alert')).toContainText(
          '사용자와 프로젝트 이름을 불러오지 못했습니다.',
        );
        await expect(panel).not.toContainText('삭제된 프로젝트');
        await expect(panel).not.toContainText(last.id);
        await expect(panel).toContainText('조회 시각');
        const steps = usage.getByLabel('최대 단계 수');
        await steps.fill('53');
        blocked = false;
        await panel.getByRole('button', { name: '다시 시도' }).click();
        await expect(panel.getByRole('table', { name: '사용자별' })).toContainText(last.username);
        expect(offsetRead).toBe(true);
        await expect(panel.getByRole('table', { name: '프로젝트별' })).toContainText(
          realProject.name,
        );
        await expect(panel.getByRole('alert')).toHaveCount(0);
        await panel.getByText('사용량 집계 기준').click();
        await expect(panel).toContainText('서버가 토큰 수를 추정합니다.');
        await usage.route(endpoint, (r) => r.abort('connectionreset'));
        await panel.getByRole('button', { name: '사용량 새로 고침' }).click();
        await expect(panel.getByRole('alert')).toContainText('사용량을 불러오지 못했습니다.');
        await expect(panel).not.toContainText(total);
        await expect(panel.getByRole('table')).toHaveCount(0);
        await usage.unroute(endpoint);
        await panel.getByRole('button', { name: '다시 시도' }).click();
        await expect(panel).toContainText(total);
        await expect(panel.getByRole('table', { name: '사용자별' })).toContainText(last.username);
        await expect(steps).toHaveValue('53');
        await expect(usage.getByRole('button', { name: '설정 저장' })).toBeEnabled();
      } finally {
        await usage.close();
      }
    });

    await test.step('1366 폭에서 도우미와 계정 메뉴가 있어도 머리글의 단계 표시와 단추가 겹치지 않는다', async () => {
      const listed = (await (await page.request.get('/api/v2/projects')).json()) as
        { id: string }[] | { items: { id: string }[] };
      const id = (Array.isArray(listed) ? listed : listed.items)[0]!.id;
      await page.setViewportSize({ width: 1366, height: 768 });
      for (const screen of ['data', 'train', 'result', 'operate']) {
        await page.goto(`/p/${id}/${screen}`);
        const journey = page.getByRole('banner').locator('.journey');
        await expect(journey).toBeVisible();
        for (const open of [true, false]) {
          const toggle = page
            .getByRole('banner')
            .getByRole('button', { name: /^도우미 (열기|접기)/ });
          if ((await toggle.getAttribute('aria-expanded')) !== String(open)) await toggle.click();
          const j = (await journey.boundingBox())!;
          // 칸이 아니라 단추들이 실제로 차지한 곳을 잰다 (넘친 단추는 칸 왼쪽으로 삐져나온다)
          const [left, right] = await toolsSpan(page);
          expect(j.x + j.width, `${screen} 도우미 ${open ? '열림' : '닫힘'}`).toBeLessThanOrEqual(
            left,
          );
          expect(right).toBeLessThanOrEqual(1366);
        }
      }
    });
    expect(errors).toEqual([]);
  } finally {
    await ctx?.close();
    rmSync(work, { recursive: true, force: true });
  }
});

test('도우미가 설정되지 않은 서버: 관리자는 설정으로, 구성원은 관리자에게', async ({ browser }) => {
  const admin = await newContext(browser, NOKEY());
  try {
    const page = await admin.newPage();
    await page.goto('/');
    await login(page, 'admin');
    // 연결되지 않은 도우미는 보이지 않는다. 관리자는 관리의 도우미 설정에서 연결한다
    await expectAssistantHidden(page);
    await shot(page, 'not-configured-admin');
    await openAssistantSettings(page, 'admin');
    await expect(page.getByText('키가 설정되어 있지 않습니다.')).toBeVisible();
  } finally {
    await admin.close();
  }
  const member = await newContext(browser, NOKEY());
  try {
    const page = await member.newPage();
    await page.goto('/');
    await login(page, 'member');
    // 열 수 있는 프로젝트가 없으면 역할 요청과 함께 실제로 허용된 새 검사도 안내한다.
    const guide = page.getByRole('region', { name: /^처음 오셨습니다/ });
    await expect(guide).toContainText('검사 유형');
    await expect(guide).toContainText('역할을 요청');
    await expect(page.getByText('양품/불량 분류', { exact: true })).toBeVisible();
    // 구성원에게도 보이지 않고, 계정 메뉴에 관리가 없다
    await expectAssistantHidden(page);
    await page.getByLabel('계정 메뉴 (member)', { exact: true }).click();
    await expect(page.locator('.account-options').getByRole('link')).toHaveText(['비밀번호 변경']);
    await shot(page, 'not-configured-member');
    // 예전 주소로 와도 권한 없음 화면이 처음 화면으로 가는 길을 준다
    await page.goto('/assistant/settings');
    await expect(
      page.getByRole('heading', { level: 1, name: '관리자만 볼 수 있는 화면입니다' }),
    ).toBeVisible();
    await page.getByRole('link', { name: '오늘로', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
    await page.getByRole('button', { name: '샘플로 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/data$/);
    await expectAssistantHidden(page);
    const header = page.locator('header.top');
    await expect(header.locator('.project-settings-link')).toBeVisible();
    for (const width of [861, 768, 681]) {
      await page.setViewportSize({ width, height: 900 });
      const gap = await header.evaluate((el) => {
        const right = Array.from(el.querySelectorAll('.brand > :not(.proj-full)')).map(
          (e) => e.getBoundingClientRect().right,
        );
        return (
          el.querySelector('.project-settings-link')!.getBoundingClientRect().left -
          Math.max(...right)
        );
      });
      expect(gap, `${width}px에서 설정과 이름 사이의 간격`).toBeGreaterThanOrEqual(0);
    }
    await page.goto('/');
    await expect(guide.getByRole('heading')).toContainText('샘플 연습');
    const opened = member.waitForEvent('page');
    await guide.getByRole('link').click();
    const practice = await opened;
    await expect(practice.getByRole('heading', { name: '샘플로 먼저 해 보기' })).toBeFocused();
  } finally {
    await member.close();
  }
});

test('로그인 머리글은 740px까지 진행 단계를 둘째 줄에 두고 계정 메뉴는 키보드로 닫힙니다', async ({
  browser,
}) => {
  const ctx = await newContext(browser, MAIN());
  try {
    const page = await ctx.newPage();
    await page.goto('/');
    await login(page, 'admin');
    // 이 시험만 실행해도 도움말·도우미·계정이 모두 있는 상태에서 확인한다.
    if (!(await page.locator('.assistant-toggle').isVisible())) {
      await page.goto('/admin/assistant');
      await page.getByLabel('새 API 키').fill(crypto.randomUUID());
      await page.getByRole('button', { name: '설정 저장' }).click();
      await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
      await page.goto('/');
    }
    await page.getByText('양품/불량 분류', { exact: true }).click();
    await page
      .getByLabel('프로젝트 이름')
      .fill('머리글에서 줄여 표시되는 긴 부품 검사 프로젝트 이름');
    await page
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await expect(page).toHaveURL(/\/data$/);
    const top = page.locator('.top');
    const account = top.getByLabel('계정 메뉴 (admin)', { exact: true });
    const menu = top.locator('.account-options');
    await checkProjectHeader(page);
    for (const width of [2560, 1920, 1440, 1366, 1280, 1024, 861, 768, 741, 740, 710, 681]) {
      await page.setViewportSize({ width, height: 900 });
      for (const colorScheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme });
        const boxes = await Promise.all(
          ['.top-in', '.brand', '.top-in > nav', '.top-tools'].map((s) =>
            page.locator(s).boundingBox(),
          ),
        );
        const [container, brand, nav, tools] = boxes;
        if (!container || !brand || !nav || !tools) throw new Error('Header layout is missing');
        const center = (box: typeof container) => box.y + box.height / 2;
        // 단추들이 실제로 차지한 곳. 단계 표시는 가운데에 두되, 단추가 가운데 자리까지 필요하면 왼쪽으로 비킨다
        const [left, right] = await toolsSpan(page);
        const half = container.width / 2 - nav.width / 2 - 12;
        if (width <= 740 || right - left <= half - 24)
          expect(
            Math.abs(nav.x + nav.width / 2 - (container.x + container.width / 2)),
          ).toBeLessThan(2);
        // 이름을 담는 링크만 줄고 실제 표지나 글자가 설정을 덮는 경우도 검사한다.
        const gear = (await top.locator('.project-settings-link').boundingBox())!;
        const edge = await top
          .locator('.brand > :not(.proj-full)')
          .evaluateAll((elements) =>
            Math.max(...elements.map((element) => element.getBoundingClientRect().right)),
          );
        expect(edge, `${width}px 표지와 설정`).toBeLessThanOrEqual(gear.x);
        if (width <= 740) {
          // 두 줄에서는 표지·설정·도구를 첫 줄에, 모든 단계를 그 아래 한 줄에 둔다.
          expect(Math.abs(center(brand) - center(tools))).toBeLessThan(2);
          expect(Math.max(brand.x + brand.width, gear.x + gear.width)).toBeLessThanOrEqual(left);
          expect(nav.y).toBeGreaterThanOrEqual(
            Math.max(brand.y + brand.height, gear.y + gear.height, tools.y + tools.height),
          );
          expect(nav.y + nav.height).toBeLessThanOrEqual(container.y + container.height);
          const steps = await top.locator('nav button').evaluateAll((buttons) =>
            buttons.map((button) => {
              const box = button.getBoundingClientRect();
              return { center: box.y + box.height / 2, left: box.left, right: box.right };
            }),
          );
          expect(steps.length).toBeGreaterThanOrEqual(4);
          for (const [i, step] of steps.entries()) {
            expect(Math.abs(step.center - center(nav))).toBeLessThan(2);
            expect(step.left).toBeGreaterThanOrEqual(i ? steps[i - 1]!.right : nav.x);
            expect(step.right).toBeLessThanOrEqual(nav.x + nav.width);
          }
        } else {
          expect(Math.abs(center(brand) - center(nav))).toBeLessThan(2);
          expect(Math.abs(center(nav) - center(tools))).toBeLessThan(2);
          expect(brand.x + brand.width).toBeLessThanOrEqual(nav.x);
          expect(gear.x + gear.width, `${width}px 설정과 단계`).toBeLessThanOrEqual(nav.x);
          expect(nav.x + nav.width).toBeLessThanOrEqual(left);
        }
        await expect(top.locator('.help-btn')).toHaveAccessibleName(/도움말/);
        await expect(top.locator('.assistant-toggle')).toHaveAccessibleName(/도우미/);
        expect(right).toBeLessThanOrEqual(width);
        await top.screenshot({
          path: `docs/header-${width}-${colorScheme}.png`,
          animations: 'disabled',
        });
        await account.click();
        // 관리자 화면은 계정 메뉴의 관리 하나로 들어간다
        await expect(menu.getByRole('link')).toHaveText(['관리', '비밀번호 변경']);
        await expect(menu.getByRole('button', { name: '로그아웃', exact: true })).toBeVisible();
        if (width === 1440)
          await page.screenshot({
            path: `docs/header-account-${colorScheme}.png`,
            animations: 'disabled',
          });
        await menu.getByRole('link', { name: '관리', exact: true }).focus();
        await page.keyboard.press('Escape');
        await expect(menu).toBeHidden();
        await expect(account).toBeFocused();
      }
    }
    await account.click();
    await menu.getByRole('button', { name: '로그아웃', exact: true }).click();
    await expect(page.getByRole('heading', { name: '로그인', exact: true })).toBeVisible();
  } finally {
    await ctx.close();
  }
});

async function enabledAssistant(browser: Browser) {
  const ctx = await newContext(browser, MAIN());
  const page = await ctx.newPage();
  await page.goto('/');
  await login(page, 'admin');
  await openAssistantSettings(page, 'admin');
  await expect(page.getByLabel('새 API 키')).toBeVisible();
  if (await page.getByText('키가 설정되어 있지 않습니다.').isVisible()) {
    await page.getByLabel('새 API 키').fill('sk-' + crypto.randomUUID());
    await page.getByRole('button', { name: '설정 저장' }).click();
    await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
  }
  const headers = {
    'X-CSRF-Token': (await ctx.cookies()).find((c) => c.name === '__Host-mv-csrf')!.value,
    Origin: new URL(page.url()).origin,
  };
  return { ctx, page, headers, panel: panelOf(page) };
}

test('작은 화면에서 도우미에게 프로젝트 목록을 요청하면 계정과 현재 프로젝트를 구분한다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    const name = '현재 검사 대상';
    const create = async (title: string) => {
      const created = await page.request.post('/api/v2/projects', {
        headers,
        data: { name: title, task: 'classification' },
      });
      expect(created.status()).toBe(201);
      return (await created.json()).id as string;
    };
    const projectIds = async () => {
      const response = await page.request.get('/api/v2/projects');
      expect(response.status()).toBe(200);
      const { items }: { items: { id: string }[] } = await response.json();
      return items.map((p) => p.id).sort();
    };
    const id = await create(name);
    await create('별도 검사 대상');
    const before = await projectIds();
    for (const path of ['/', '/admin', `/p/${id}/data`]) {
      await page.goto(path);
      await showPanel(page);
      const request = panel.getByLabel('도우미에게 요청');
      const send = panel.getByRole('button', { name: '보내기', exact: true });
      await request.fill('[프로젝트 목록] 열 수 있는 프로젝트를 확인해 주십시오.');
      await expect(request).toBeInViewport({ ratio: 1 });
      await expect(send).toBeInViewport({ ratio: 1 });
      const accepted = page.waitForResponse(
        (r) => r.url().endsWith('/assistant/runs') && r.request().method() === 'POST',
      );
      await send.click();
      expect((await accepted).status()).toBe(202);
      await expect(request).toBeEnabled();
      await expect(panel.locator('.tl-card.final').last()).toContainText(
        '프로젝트 목록을 확인했습니다.',
      );
      const step = panel.locator('.tl-step').filter({ hasText: '프로젝트 목록 확인' }).last();
      const scoped = path.startsWith('/p/');
      await expect(step).toContainText(
        scoped ? `대상: 프로젝트 '${name}'` : '이 계정이 볼 수 있는 프로젝트',
      );
      await expect(step).toContainText(`프로젝트 ${scoped ? 1 : before.length}개를 확인했습니다.`);
      await expect(panel).not.toContainText('새로 만든 프로젝트');
    }
    expect(await projectIds()).toEqual(before);
  } finally {
    await ctx.close();
  }
});

test('도우미가 가져오기 작업의 중지 승인 전후에 같은 작업과 상태를 확인한다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '가져오기 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const base = '/api/v2/projects/' + project;
    await page.goto('/p/' + project + '/data');
    const card = panel.locator('.tl-card.approval');
    const step = panel.locator('.tl-step').filter({ hasText: '작업 중지' });
    const restart = panel.getByRole('button', { name: '새 요청', exact: true });
    for (const changed of [true, false]) {
      const reserved = await page.request.post(base + '/imports/reserve', { headers, data: {} });
      expect(reserved.status()).toBe(201);
      const job = (await reserved.json()).id;
      const path = base + '/jobs/' + job;
      const prompt = '[가져오기 중지] ' + job + ' 작업을 중지해 주십시오.';
      const status = async () => (await page.request.get(path)).json();
      try {
        await ask(page, prompt);
        await expect(card).toContainText('이 작업을 중지하시겠습니까?');
        await expect(card).toContainText('사진 가져오기 · 대기 중');
        // 작업의 종류를 알면서 이름이 없다고 말하지 않는다
        await expect(card).not.toContainText('이름을 확인할 수 없는');
        // 관리자의 접힌 기술 정보를 열기 전에는 작업 번호가 보이지 않는다
        const technical = card.locator('[data-approval-technical]');
        await expect(technical).not.toHaveAttribute('open');
        await expect(technical.getByText(job, { exact: true })).toBeHidden();
        await expect(card).not.toContainText(job, { useInnerText: true });
        await expect(card).not.toContainText('진행 중인 학습 작업');
        await expect(status()).resolves.toMatchObject({ id: job, kind: 'import', state: 'queued' });
        if (changed) {
          const other = await page.request.post(path + '/cancel', { headers });
          expect(other.status()).toBe(202);
          await expect(status()).resolves.toMatchObject({ id: job, state: 'stopped' });
        }
        await pressApprove(card);
        if (changed) {
          const stale = panel.locator('.tl-card.ending');
          await expect(stale).toContainText('프로젝트나 작업 상태가 바뀌었습니다');
          await expect(stale.getByRole('link')).toHaveAttribute('href', '/p/' + project + '/data');
          const requests: string[] = [];
          page.on('request', (req) => {
            if (new URL(req.url()).pathname.startsWith(path)) requests.push(req.method());
          });
          const verify = stale.getByRole('button', { name: '작업 상태 다시 확인', exact: true });
          const current = stale.getByRole('status');
          const warning = stale.getByRole('alert');
          const check = async () => {
            const read = page.waitForResponse(
              (r) => r.url().endsWith(path) && r.request().method() === 'GET',
            );
            await verify.click();
            expect((await read).status()).toBe(200);
            await expect(current).toContainText('최근 조회 · 사진 가져오기 · 중지됨');
            await expect(current).not.toContainText(job);
            await expect(current).toContainText('조회 시각');
            await expect(current).toBeInViewport({ ratio: 1 });
            await expect(warning).toHaveCount(0);
          };
          await check();
          await page.route(
            '**' + path,
            (r) => r.fulfill({ status: 404, json: { code: 'not_found' } }),
            { times: 1 },
          );
          await verify.click();
          await expect(warning).toContainText('승인한 작업을 찾을 수 없습니다.');
          // 예약만 한 가져오기에는 접수 시각이 없다. 안내는 화면에 있는 것만 알려 달라고 한다.
          await expect(warning.getByText('사진 가져오기', { exact: true })).toBeVisible();
          await expect(warning).not.toContainText(job);
          await expect(stale).not.toContainText('중지됨');
          await expect(current).toHaveCount(0);
          await check();
          expect(requests).toEqual(['GET', 'GET', 'GET']);
          await expect(step).toHaveCount(0);
        } else {
          await expect(step.locator('.tl-status')).toHaveText('중지됨');
          await expect(step.getByRole('link')).toHaveAttribute('href', '/p/' + project + '/data');
          await expect(panel.locator('.tl-card.final .tl-reply')).toContainText(
            '작업을 중지했습니다.',
          );
        }
        await expect(status()).resolves.toMatchObject({ id: job, state: 'stopped' });
        await restart.click();
        await ask(page, prompt);
        await expect(panel.locator('.tl-card.ending')).toContainText(
          '중지할 작업을 확인할 수 없습니다',
        );
        await expect(card).toHaveCount(0);
        await expect(step).toHaveCount(0);
        await expect(panel.getByRole('button', { name: '작업 상태 다시 확인' })).toHaveCount(0);
        await restart.click();
      } finally {
        if ((await status()).state === 'queued')
          await page.request.post(path + '/cancel', { headers });
      }
    }
  } finally {
    await ctx.close();
  }
});

test('도우미는 내려받을 때 권한과 저장 상태를 다시 확인하고 실패한 파일만 다시 받는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '결정 기록 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    await page.goto('/p/' + project + '/operate');
    const path = '/api/v2/projects/' + project + '/decisions';
    let calls = 0;
    const saved: string[] = [];
    page.on('download', (file) => saved.push(file.suggestedFilename()));
    await page.route('**' + path + '?*', (route) => {
      const req = route.request();
      const query = new URL(req.url()).searchParams;
      if (query.get('format') !== 'csv') return route.continue();
      expect(req.method()).toBe('GET');
      expect(req.headers()['x-modu-timezone']).toBeTruthy();
      expect(query.get('limit')).toBe('2');
      switch (++calls) {
        case 1:
          return route.abort('connectionreset');
        case 2:
          return route.fulfill({ status: 507 });
        case 3:
          return route.fulfill({ status: 403 });
        case 4:
          return route.fulfill({ status: 200, contentType: 'text/html', body: '<p>응답 확인</p>' });
        default:
          return route.continue();
      }
    });
    await ask(page, '[기록 파일] 결정 기록 CSV를 준비해 주십시오.');
    await expect(panel.locator('.tl-card.final')).toContainText(
      '결정 기록의 조회 범위를 확인하십시오.',
    );
    const first = panel.getByRole('button', { name: '결정 기록 CSV 내려받기', exact: true });
    const again = panel.getByRole('button', { name: '다시 시도', exact: true });
    await expect(first).toBeEnabled();
    await expect(panel).toContainText('한 쪽에 최대 2건');
    await expect(
      panel
        .locator('.tl-step')
        .filter({ has: page.getByRole('button', { name: '결정 기록 CSV 내려받기', exact: true }) })
        .locator('.tl-status'),
    ).toHaveText('준비됨');
    expect(calls).toBe(0);
    await first.click();
    await expect(panel.getByRole('alert')).toContainText('파일을 받지 못했습니다');
    await expect(panel.getByRole('alert')).toContainText('결정 기록 CSV · 1쪽');
    await again.click();
    await expect(panel.getByRole('alert')).toContainText('저장 공간이 부족');
    await expect(panel.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
      'href',
      '/admin/storage?project=' + project,
    );
    await again.click();
    await expect(panel.getByRole('alert')).toContainText('내려받을 권한이 없습니다');
    await again.click();
    await expect(panel.getByRole('alert')).toContainText('파일 형식이 일치하지 않습니다');
    expect(saved).toEqual([]);
    const waiting = page.waitForEvent('download');
    await again.click();
    const file = await waiting;
    const data = await file.createReadStream();
    const content: Buffer[] = [];
    for await (const piece of data) content.push(piece);
    expect(Buffer.concat(content).toString('utf8')).toMatch(
      /^\uFEFF판정 번호,시각,프로젝트,출처,[^\r\n]*,시각\([A-Za-z_/+-]+\),모델 생성 시각\([A-Za-z_/+-]+\)\r?\n/,
    );
    expect(await file.failure()).toBeNull();
    expect(saved).toHaveLength(1);
    expect(file.suggestedFilename()).toMatch(/결정 기록.+1쪽.+\.csv$/);
    await expect(panel.getByRole('alert')).toHaveCount(0);
    await expect(panel).toContainText('다음 쪽이 없습니다.');
    await expect(panel.getByRole('button', { name: /다음 쪽/ })).toHaveCount(0);
    expect(calls).toBe(5);
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      '**' + path + '?*',
      async (route) => {
        await gate;
        await route.continue().catch(() => {});
      },
      { times: 1 },
    );
    try {
      await panel.getByRole('button', { name: '1쪽 다시 받기', exact: true }).click();
      await expect(panel).toContainText('파일을 받는 중입니다');
      await panel.getByRole('button', { name: '내려받기 취소', exact: true }).click();
      await expect(panel).toContainText('내려받기를 취소했습니다.');
    } finally {
      release();
    }
    await expect(panel.getByRole('button', { name: '1쪽 다시 받기', exact: true })).toBeEnabled();
    expect(saved).toHaveLength(1);
  } finally {
    await ctx.close();
  }
});

test('질문을 끝내 달라고 하면 도우미는 카드 없이 오늘의 그 질문을 열고, 화면에서 적은 답을 물은 사람이 읽는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  const other = await newContext(browser, MAIN());
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '질문과 답', task: 'classification' },
    });
    const project = (await created.json()).id;
    const base = '/api/v2/projects/' + project;
    await page.request.put(base + '/access', {
      headers,
      data: { mode: 'team', defaultRole: 'labeller' },
    });
    for (const i of [1, 2]) {
      const file = {
        name: `질문-${i}.png`,
        mimeType: 'image/png',
        buffer: partImage(700 + i, false),
      };
      const sent = await page.request.post(base + '/imports', {
        headers,
        multipart: { files: file },
      });
      expect(sent.status()).toBe(202);
    }
    const photos = async () =>
      (await (await page.request.get(base + '/photos')).json()).items as { id: string }[];
    await expect.poll(async () => (await photos()).length).toBe(2);
    const member = await other.newPage();
    await member.goto('/');
    await login(member, 'member');
    const theirs = {
      'X-CSRF-Token': (await other.cookies()).find((c) => c.name === '__Host-mv-csrf')!.value,
      Origin: new URL(member.url()).origin,
    };
    for (const [i, photo] of (await photos()).entries()) {
      const data = { photoId: photo.id, reason: `${i + 1}번째 질문입니다.` };
      const flagged = await member.request.post(base + '/review/flag', { headers: theirs, data });
      expect(flagged.ok()).toBe(true);
    }
    const open = (await (await page.request.get(base + '/review')).json()).items.filter(
      (row: { kind: string }) => row.kind === 'expert',
    ) as { id: string; photoName: string; reason: string }[];
    // 오늘의 줄이 스스로 여는 첫 질문이 아닌 질문
    const asked = open[1]!;

    await page.goto(`/p/${project}/data`);
    await showPanel(page);
    const args = { project_id: project, body: { item: asked.id, action: 'resolve' } };
    await ask(page, '[호출] ' + JSON.stringify({ tool: 'review_action', args }));
    const ending = panel.locator('.tl-card.ending').last();
    await expect(ending).toContainText(`사진 ‘${asked.photoName}’에 대한 질문의 답은 사람이`, {
      timeout: 40_000,
    });
    await expect(panel.locator('[data-approval]')).toHaveCount(0);
    await ending.getByRole('link', { name: '오늘에서 질문 열기' }).click();
    const row = page.locator('.queue-row', { hasText: '질문과 답' }).filter({
      hasText: '전문가 확인',
    });
    await expect(row).toContainText(`${asked.photoName} · 요청 이유: ${asked.reason}`);
    await expect(row).toBeFocused();
    await expect(row).toBeInViewport();
    await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
    const task = page.locator('.claim-bar').first();
    await expect(task).toContainText(asked.reason);
    await task.getByLabel('답 (필수)').fill('가공 자국입니다.');
    const send = task.getByRole('button', { name: '답 보내기' });
    await expect(async () => {
      if (new URL(page.url()).pathname === '/') return;
      if (await send.isVisible()) await send.click({ timeout: 2000 });
      await expect(page).toHaveURL(new RegExp('/$'), { timeout: 2000 });
    }).toPass({ timeout: 30_000 });
    // 답한 질문은 목록에서 빠지고, 남은 질문이 그 줄에 온다
    await expect(row).toContainText(open[0]!.reason);
    await member.goto('/');
    const answers = member.locator('.asked-answers li').filter({ hasText: '질문과 답' });
    await expect(answers).toHaveCount(1);
    await expect(answers).toContainText('가공 자국입니다.');
    await expect(member.getByText('의견 없이 확인을 마쳤습니다.')).toHaveCount(0);
  } finally {
    await other.close();
    await ctx.close();
  }
});

test('도우미는 공동 수정 중 다른 사람이 바꾼 판정과 아직 읽지 않은 사진을 보호하고 목록을 다시 읽는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '공동 수정', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const base = '/api/v2/projects/' + project;
    for (const i of [1, 2]) {
      const res = await page.request.post(base + '/imports', {
        headers,
        multipart: {
          files: {
            name: 'sample-' + i + '.png',
            mimeType: 'image/png',
            buffer: partImage(500 + i, false),
          },
        },
      });
      expect(res.status()).toBe(202);
    }
    const photos = async () =>
      (await (await page.request.get(base + '/photos')).json()).items as {
        id: string;
        revision: number;
        label: string | null;
      }[];
    const original = await photos();
    expect(original).toHaveLength(2);
    const first = original[0]!;
    const unseen = original[1]!;
    await page.goto('/p/' + project + '/data');
    await ask(page, '[공동 수정] 사진의 이름표를 변경하십시오.');
    const answer = panel.getByLabel('답변', { exact: true });
    await expect(answer).toBeVisible();
    const saved = await page.request.patch(base + '/photos/' + first.id, {
      headers,
      data: { label: '다른 판정', revision: first.revision },
    });
    expect(saved.status()).toBe(200);
    let reads = 0;
    page.on('request', (request) => {
      if (request.method() === 'GET' && new URL(request.url()).pathname === base + '/photos')
        reads++;
    });
    await answer.fill('변경하십시오.');
    await panel.getByRole('button', { name: '답변 보내기' }).click();
    await expect(panel.locator('.tl-card.ending')).toContainText(
      '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
    );
    await expect.poll(() => reads).toBeGreaterThan(0);
    expect((await photos()).find((row) => row.id === first.id)).toMatchObject({
      label: '다른 판정',
      revision: first.revision + 1,
    });
    await page.goto('/p/' + project + '/operate');
    const unseenReads = reads;
    await ask(page, '[미확인 수정] 사진의 이름표를 변경하십시오. ' + unseen.id);
    await expect(panel.locator('.tl-card.ending')).toContainText(
      '화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.',
    );
    await expect.poll(() => reads).toBeGreaterThan(unseenReads);
    const dataLink = panel.getByRole('link', { name: '사진과 이름표 보기' });
    await expect(dataLink).toHaveCount(1);
    await expect(dataLink).toHaveAttribute('href', '/p/' + project + '/data');
    await expect(panel.locator('.tl-card.ending')).toContainText('사진과 이름표 보기');
    await expect(panel).not.toContainText('현재 상태에서는 이 작업을 실행할 수 없습니다.');
    await dataLink.click();
    await expect(page).toHaveURL('/p/' + project + '/data');
    expect((await photos()).find((row) => row.id === unseen.id)).toMatchObject({
      label: unseen.label,
      revision: unseen.revision,
    });
  } finally {
    await ctx.close();
  }
});

test('도우미는 분류를 바꾸기 전에 사진 수와 기존 → 새 분류를 승인받고, 조회 요청에서는 바꾸지 않는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '분류 승인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const base = '/api/v2/projects/' + project;
    const res = await page.request.post(base + '/imports', {
      headers,
      multipart: {
        files: { name: 'sample.png', mimeType: 'image/png', buffer: partImage(520, false) },
      },
    });
    expect(res.status()).toBe(202);
    const label = async () =>
      (
        (await (await page.request.get(base + '/photos')).json()).items as {
          label: string | null;
        }[]
      )[0]?.label;
    await expect.poll(label).toBeNull();
    await page.goto('/p/' + project + '/data');

    await ask(page, '[분류 카드] 사진 현황을 알려 주십시오.');
    await expect(panel.locator('.tl-card.ending')).toContainText('조회 요청이라 바꾸지 않았습니다');
    await expect(panel.locator('.tl-card.ending')).toContainText(
      '조회 요청에서는 사진, 이름표, 설정을 바꾸지 않습니다.',
    );
    await expect(panel.locator('.tl-card.approval')).toHaveCount(0);
    expect(await label()).toBeNull();

    await ask(page, '[분류 카드] 첫 사진의 이름표를 확인으로 바꾸십시오.');
    const approval = panel.locator('.tl-card.approval');
    await expect(approval).toContainText('사진 1장의 분류를 바꿉니다.');
    await expect(approval).toContainText('‘이름표 없음’ → ‘확인’ · 사진 1장');
    await expect(approval).toContainText('바뀐 분류는 다음 학습의 정답으로 쓰입니다.');
    expect(await label()).toBeNull();
    await pressApprove(approval);
    await expect(panel.locator('.tl-card.final')).toContainText('사진의 이름표를 변경했습니다.');
    expect(await label()).toBe('확인');
  } finally {
    await ctx.close();
  }
});

test('도우미는 형식 때문에 제외한 사진과 가져온 수를 알려 준다', async ({ browser }) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '형식 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    await page.goto('/p/' + project + '/operate');
    await ask(page, '[사진 형식] 사진을 가져오십시오.');
    const card = panel.locator('[data-files]').last();
    const choosing = page.waitForEvent('filechooser');
    await card.getByRole('button', { name: '사진 선택' }).click();
    await (
      await choosing
    ).setFiles([
      { name: 'usable.png', mimeType: 'image/png', buffer: partImage(50, false) },
      { name: 'other.png', mimeType: 'image/png', buffer: Buffer.from('P6\n1 1\n255\nabc') },
    ]);
    await card.getByRole('button', { name: '첨부하고 계속' }).click();
    await approveWrite(panel, /첨부한 사진 \d+장을 프로젝트에 넣습니다\./);
    await expect(panel).toContainText('가져온 사진 1장 · 가져오지 않은 파일 1개');
    await expect(
      panel.locator('.as-warn').filter({ hasText: 'PNG, JPEG, BMP, TIFF, WebP 형식이 아닙니다' }),
    ).toHaveCount(1);
    const result = await page.request.get('/api/v2/projects/' + project + '/photos');
    expect((await result.json()).items).toHaveLength(1);
  } finally {
    await ctx.close();
  }
});

test('도우미 입력란에서 F1을 누르면 패널과 그림이 늦게 열려도 절 제목이 가려지지 않는다', async ({
  browser,
}) => {
  const { ctx, page, panel } = await enabledAssistant(browser);
  try {
    await page.goto('/');
    const input = panel.getByLabel('도우미에게 요청');
    await input.fill('도움말을 확인한 뒤 보낼 요청');
    for (const scroll of [false, true]) {
      let reveal = () => {},
        fail = () => {};
      const status = new Promise<void>((resolve) => {
        reveal = resolve;
      });
      const pictures = new Promise<void>((resolve) => {
        fail = resolve;
      });
      const png = /\.png(\?.*)?$/;
      await ctx.route('**/assistant/status', async (route) => {
        await status;
        await route.continue();
      });
      await ctx.route(png, async (route) => {
        await pictures;
        await route.abort('connectionreset');
      });
      try {
        const opened = ctx.waitForEvent('page');
        await input.press('F1');
        const popup = await opened;
        // 열어 둔 도우미가 스스로 다시 열리는 가장 좁은 폭
        await popup.setViewportSize({ width: 1367, height: 768 });
        const heading = popup.locator('.help-doc h3[id="도우미"]');
        await expect(heading).toBeFocused();
        const unobstructed = async () => {
          await expect
            .poll(() =>
              heading.evaluate((node) => {
                const rect = node.getBoundingClientRect();
                const bottom = document.querySelector('header.top')!.getBoundingClientRect().bottom;
                return (
                  rect.top >= bottom + 4 &&
                  document
                    .elementFromPoint(rect.left + 8, rect.top + rect.height / 2)
                    ?.closest('h3') === node
                );
              }),
            )
            .toBe(true);
          await expect(popup.locator('.help-outline [aria-current=location]')).toHaveText('도우미');
        };
        await unobstructed();
        reveal();
        await expect(panelOf(popup)).toBeVisible();
        await unobstructed();
        if (scroll) {
          await popup.mouse.move(620, 414);
          await popup.mouse.wheel(0, 600);
          await expect(heading).not.toBeInViewport();
        }
        fail();
        await expect(popup.locator('[data-missing-image]').first()).toBeAttached();
        await popup.evaluate(
          () =>
            new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
        );
        if (scroll) await expect(heading).not.toBeInViewport();
        else await unobstructed();
        await popup.close();
      } finally {
        reveal();
        fail();
        await ctx.unroute('**/assistant/status');
        await ctx.unroute(png);
      }
    }
    await expect(input).toHaveValue('도움말을 확인한 뒤 보낼 요청');
  } finally {
    await ctx.close();
  }
});

test('도우미가 요청과 답변의 마지막 조건을 자르지 않고 길이를 확인한 뒤 보낸다', async ({
  browser,
}) => {
  const { ctx, page, panel } = await enabledAssistant(browser);
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    page.setDefaultTimeout(10000);
    await ctx.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('/');
    await showPanel(page);
    const request = panel.getByLabel('도우미에게 요청', { exact: true });
    const answer = panel.getByLabel('답변', { exact: true });
    const sent: string[] = [];
    page.on('request', (r) => {
      if (r.method() !== 'POST' || !r.url().includes('/assistant/')) return;
      if (r.url().endsWith('/runs')) sent.push(r.postDataJSON().message);
      if (r.url().endsWith('/answer')) sent.push(r.postDataJSON().answer);
    });
    const paste = async (field: typeof request, value: string) => {
      await field.focus();
      await field.press('Control+a');
      await page.evaluate((v) => navigator.clipboard.writeText(v), value);
      try {
        await field.press('Control+v');
      } finally {
        await page.evaluate(() => navigator.clipboard.writeText(''));
      }
    };
    const valid: string[] = [];
    for (const [field, name, prefix] of [
      [request, '보내기', '[질문]'],
      [answer, '답변 보내기', '대조'],
    ] as const) {
      const tail = ' 설정을 바꾸지 말고 설명만 하십시오.';
      const button = panel.getByRole('button', { name, exact: true });
      const full =
        prefix +
        '\n' +
        '확인할 조건을 대조합니다. '.repeat(300).slice(0, 3998 - prefix.length - tail.length) +
        '🟡' +
        tail;
      expect(Array.from(full)).toHaveLength(4000);
      if (field === answer) {
        await panel.locator('.ap-jump').click();
        await expect(answer).toBeFocused();
      }
      for (const value of ['\u3164\u2800', '\u0301', '\u200b', '확인\u0007']) {
        await field.fill(value);
        await expect(field).toHaveValue(value);
        await expect(field).toHaveAttribute('aria-invalid', 'true');
        await expect(field).toHaveAccessibleDescription(/읽을 수 있는 문자/);
        await expect(button).toBeDisabled();
        await field.press('Enter');
        await expect(field).toHaveValue(value);
        expect(sent).toEqual(valid);
      }
      await field.fill('검사');
      await field.press('Shift+Enter');
      await expect(field).toHaveValue('검사\n');
      expect(sent).toEqual(valid);
      const over = full + '끝';
      await paste(field, over);
      await expect(field).toHaveValue(over);
      await expect(field).toHaveAccessibleName(field === answer ? '답변' : '도우미에게 요청');
      await expect(field).toHaveAttribute('aria-invalid', 'true');
      await expect(field).toHaveAccessibleDescription(/4,001자.*4,000자/);
      await expect(panel.getByRole('alert').filter({ hasText: '4,001자' })).toBeInViewport({
        ratio: 1,
      });
      await expect(button).toBeDisabled();
      await field.press('Enter');
      await expect(field).toHaveValue(over);
      expect(sent).toEqual(valid);
      await paste(field, '  ' + full + '  ');
      await expect(field).toHaveValue('  ' + full + '  ');
      await expect(button).toBeEnabled();
      await expect(field).not.toHaveAttribute('aria-invalid', 'true');
      valid.push(full);
      await field.press('Enter');
      await expect.poll(() => sent.length).toBe(valid.length);
      expect(sent).toEqual(valid);
    }
    await expect(panel.locator('.tl-card.final')).toContainText('답변을 확인했습니다.');
    await expect(panel.locator('[data-approval],.tl-step')).toHaveCount(0);
  } finally {
    await ctx.close();
  }
});

test('도우미 연결이 바뀌면 초안을 다시 확인하고 진행 중인 요청의 답변을 보내지 않는다', async ({
  browser,
}) => {
  const { ctx, page, panel, headers } = await enabledAssistant(browser);
  const path = '/api/v2/assistant/settings';
  const prior = await (await ctx.request.get(path)).json();
  try {
    const next = async (allow: boolean) =>
      expect(
        (await ctx.request.put(path, { headers, data: { ...prior, allow_filenames: allow } })).ok(),
      ).toBe(true);
    await next(false);
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/');
    await showPanel(page);
    await expect(panel.locator('[data-provider]')).toBeVisible();
    const input = panel.getByLabel('도우미에게 요청');
    const draft = '[질문] 계속할지 확인하십시오.';
    const send = panel.getByRole('button', { name: '보내기', exact: true });
    await input.fill(draft);
    let posts = 0;
    page.on('request', (request) => {
      if (request.method() === 'POST' && request.url().endsWith('/assistant/runs')) posts++;
    });
    const attempt = async () => {
      const waiting = page.waitForResponse(
        (r) => r.url().endsWith('/assistant/runs') && r.request().method() === 'POST',
      );
      await send.click();
      return (await waiting).status();
    };
    await next(true);
    expect(await attempt()).toBe(412);
    const confirm = panel.getByRole('button', { name: '새 연결을 확인했습니다' });
    await expect(panel.locator('[data-provider]')).toContainText(
      '사진 파일명을 공급자에게 보낼 수 있습니다.',
    );
    await expect(confirm).toBeInViewport({ ratio: 1 });
    expect(
      await confirm.evaluate((button) => {
        const range = document.createRange();
        range.setStart(button.parentNode!, 0);
        range.setEndBefore(button);
        return button.getBoundingClientRect().top - range.getBoundingClientRect().bottom;
      }),
    ).toBeGreaterThan(0);
    await expect(send).toBeInViewport({ ratio: 1 });
    await expect(send).toBeDisabled();
    await input.press('Enter');
    await expect(input).toHaveValue(draft);
    await confirm.click();
    await expect(send).toBeEnabled();
    expect(posts).toBe(1);
    expect(await attempt()).toBe(202);
    const answer = panel.getByLabel('답변', { exact: true });
    await answer.fill('계속하십시오.');
    const reply = panel.getByRole('button', { name: '답변 보내기', exact: true });
    await next(false);
    const response = page.waitForResponse((r) => r.url().endsWith('/answer'));
    await reply.click();
    expect((await response).status()).toBe(412);
    await expect(panel).toContainText('연결이 바뀌어 답변을 보내지 않았습니다.');
    await expect(panel).toContainText('이 요청을 시작할 때와 도우미 연결이 다릅니다.');
    await expect(panel.locator('[data-provider]')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: '연결 상태 다시 확인' })).toBeInViewport();
    await expect(reply).toBeDisabled();
    await expect(reply).toBeInViewport({ ratio: 1 });
    await expect(answer).toHaveValue('계속하십시오.');
    await panel.getByRole('button', { name: '도우미 멈추기' }).click();
    await expect(panel.getByRole('heading', { name: '도우미를 멈췄습니다' })).toBeVisible();
    await expect(panel.locator('[data-provider]')).toBeVisible();
    await expect(panel.locator('[data-provider]')).not.toContainText(
      '사진 파일명을 공급자에게 보낼 수 있습니다.',
    );
    expect(posts).toBe(2);
  } finally {
    await ctx.request.put(path, { headers, data: prior });
    await ctx.close();
  }
});

test('도우미가 보낼 곳을 확인하지 못하면 요청을 보류하고 멈춤 실패도 알린다', async ({
  browser,
}) => {
  const { ctx, page, panel } = await enabledAssistant(browser);
  let release = () => {};
  const pause = new Promise<void>((ok) => (release = ok));
  try {
    await expect(panel.locator('[data-provider]')).toBeVisible();
    await panel.getByRole('button', { name: /^도우미 접기/ }).click();
    let sent = 0,
      stops = 0,
      invalid = 0;
    await page.route('**/assistant/status', async (route) => {
      await pause;
      return invalid
        ? route.fulfill({
            status: 200,
            json:
              invalid === 1
                ? { configured: true, provider: null, model: null }
                : invalid === 2
                  ? { configured: true, provider: 'local', model: ' ' }
                  : invalid === 3
                    ? {}
                    : { configured: false, provider: null, model: null },
          })
        : route.abort('connectionreset');
    });
    await page.route('**/assistant/runs', (route) => {
      if (route.request().method() === 'POST') sent++;
      return route.continue();
    });
    await page.getByRole('button', { name: /^도우미 열기/ }).click();
    const input = panel.getByLabel('도우미에게 요청');
    const request = '[질문] 작업을 계속할지 물어보십시오.';
    await input.fill(request);
    const send = panel.getByRole('button', { name: '보내기', exact: true });
    await expect(panel.getByText('요청을 보낼 곳을 확인하고 있습니다.')).toBeVisible();
    await expect(send).toBeDisabled();
    await expect(panel.locator('[data-provider]')).toHaveCount(0);
    release();
    const alert = panel.locator('.ap-provider').getByRole('alert');
    const retry = alert.getByRole('button', { name: '다시 시도' });
    await expect(alert).toContainText('연결 상태를 확인할 수 없습니다');
    await expect(send).toBeDisabled();
    await input.press('Enter');
    await expect(input).toHaveValue(request);
    expect(sent).toBe(0);
    for (invalid = 1; invalid <= 3; invalid++) {
      const response = page.waitForResponse(
        (r) => r.url().endsWith('/assistant/status') && r.status() === 200,
      );
      await retry.click();
      await response;
      await expect(alert).toContainText('연결 상태를 확인할 수 없습니다');
      await expect(panel.locator('[data-provider]')).toHaveCount(0);
      await expect(send).toBeDisabled();
      await expect(input).toHaveValue(request);
    }
    await retry.click();
    await expect(panel.getByRole('heading', { name: '도우미 연결이 필요합니다' })).toBeVisible();
    await expect(send).toBeDisabled();
    await expect(input).toHaveValue(request);
    await page.unroute('**/assistant/status');
    await panel.getByRole('button', { name: '연결 상태 다시 확인' }).click();
    await expect(panel.locator('[data-provider]')).toBeVisible();
    await expect(send).toBeEnabled();
    await expect(input).toHaveValue(request);
    expect(sent).toBe(0);
    await page.route('**/assistant/runs', (route) => route.fulfill({ status: 503 }), { times: 1 });
    const checked = page.waitForResponse(
      (r) => r.url().endsWith('/assistant/status') && r.status() === 200,
    );
    await send.click();
    await checked;
    await expect(panel.getByRole('alert')).toContainText('요청을 접수했는지 확인할 수 없습니다.');
    await expect(input).toHaveValue(request);
    await expect(send).toBeEnabled();
    expect(sent).toBe(0);
    await send.click();
    const answer = panel.getByLabel('답변', { exact: true });
    await expect(answer).toBeVisible();
    await answer.fill('잠시 기다리십시오.');
    const stop = panel.getByRole('button', { name: '도우미 멈추기', exact: true });
    await page.route('**/assistant/runs/*/cancel', (route) => {
      if (++stops === 1) return route.abort('connectionreset');
      if (stops === 2) return route.fulfill({ status: 507 });
      return route.continue();
    });
    const issue = panel.locator('.ap-stop').getByRole('alert');
    await stop.click();
    await expect(issue).toContainText('멈춤 요청이 전달됐는지 확인할 수 없습니다.');
    await expect(issue.getByRole('link')).toHaveCount(0);
    await expect(answer).toHaveValue('잠시 기다리십시오.');
    expect(stops).toBe(1);
    await stop.click();
    await expect(issue).toContainText('공간 확보');
    await expect(issue.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
      'target',
      '_blank',
    );
    await expect(issue).toContainText('멈춤 요청');
    await expect(answer).toHaveValue('잠시 기다리십시오.');
    expect(stops).toBe(2);
    await stop.click();
    await expect(panel.getByRole('heading', { name: '도우미를 멈췄습니다' })).toBeVisible();
    await expect(issue).toHaveCount(0);
    expect(stops).toBe(3);
    expect(sent).toBe(1);
  } finally {
    release();
    await ctx.close();
  }
});

test('도우미는 저장 공간이 부족할 때 입력한 문장을 보존하고 조회만 재시도한다', async ({
  browser,
}) => {
  const { ctx, page, panel } = await enabledAssistant(browser);
  try {
    await page.goto('/');
    let sent = 0;
    let blocked = true;
    await page.route('**/assistant/runs', (route) => {
      if (route.request().method() === 'POST' && ++sent === 1)
        return route.fulfill({ status: 507 });
      return route.continue();
    });
    await page.route('**/assistant/runs/*/events?*', (route) =>
      blocked ? route.fulfill({ status: 507 }) : route.continue(),
    );
    const prompt = '[질문] 저장 상태를 확인하십시오.';
    const text = panel.getByLabel('도우미에게 요청');
    await ask(page, prompt);
    await expect(panel.locator('.cmp-error')).toContainText('관리자에게 공간 확보를 요청하십시오.');
    const disk = panel.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
    await expect(disk).toHaveAttribute('href', '/admin/storage');
    await expect(disk).toHaveAttribute('target', '_blank');
    expect(await disk.evaluate((link) => link.getClientRects().length)).toBe(1);
    await expect(text).toHaveValue(prompt);
    expect(sent).toBe(1);
    await panel.getByRole('button', { name: '보내기', exact: true }).click();
    await expect(panel).toContainText('저장 공간이 부족');
    await expect(panel).not.toContainText('요청을 접수하는 중입니다');
    blocked = false;
    const answer = panel.getByLabel('답변', { exact: true });
    await expect(answer).toBeVisible({ timeout: 15000 });
    await expect(panel).not.toContainText('저장 공간이 부족');
    let replies = 0;
    await page.route('**/assistant/runs/*/answer', (route) =>
      ++replies === 1 ? route.fulfill({ status: 507 }) : route.continue(),
    );
    await answer.fill('계속하십시오.');
    const send = panel.getByRole('button', { name: '답변 보내기' });
    await send.click();
    await expect(panel.locator('[data-question] [role="alert"]')).toContainText(
      '관리자에게 공간 확보를 요청하십시오.',
    );
    await expect(answer).toHaveValue('계속하십시오.');
    await expect(disk).toHaveAttribute('href', '/admin/storage');
    expect(replies).toBe(1);
    await send.click();
    await expect(panel).toContainText('답변을 확인했습니다.');
    expect(replies).toBe(2);
    expect(sent).toBe(2);
  } finally {
    await ctx.close();
  }
});

test('도우미는 저장 공간 부족으로 연결 상태나 집계를 읽을 수 없으면 새 요청을 보내지 않는다', async ({
  browser,
}) => {
  const { ctx, page, panel } = await enabledAssistant(browser);
  const problem = '관리자에게 공간 확보를 요청하십시오.';
  const usage = page.getByRole('region', { name: '사용량' });
  try {
    const endpoint = /\/api\/v2\/assistant\/usage(?:\?.*)?$/;
    await page.route(endpoint, (r) =>
      r.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }),
    );
    await usage.getByRole('button', { name: '사용량 새로 고침' }).click();
    await expect(usage.getByRole('alert')).toContainText(problem);
    await expect(usage.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
      'href',
      '/admin/storage',
    );
    await expect(usage.getByRole('table')).toHaveCount(0);
    await page.unroute(endpoint);
    await usage.getByRole('button', { name: '다시 시도' }).click();
    await expect(usage.getByRole('alert')).toHaveCount(0);
    await expect(usage).toContainText('조회 시각');
    await page.route('**/assistant/settings', (r) => r.fulfill({ status: 507 }));
    await page.reload();
    const retry = page.locator('.as-screen').getByRole('alert').filter({ hasText: problem });
    await expect(retry).toBeVisible();
    await page.unroute('**/assistant/settings');
    await retry.getByRole('button', { name: '다시 시도' }).click();
    await expect(page.getByLabel('최대 단계 수')).toBeVisible();
    await expect(retry).toHaveCount(0);
    await expect(panel).toBeVisible();
    await panel.getByRole('button', { name: /^도우미 접기/ }).click();
    await expect(panel).toBeHidden();
    await page.route('**/assistant/status', (r) => r.fulfill({ status: 507 }));
    await page.getByRole('button', { name: /^도우미 열기/ }).click();
    const notice = panel.getByRole('alert').filter({ hasText: problem });
    await expect(notice).toBeVisible();
    await expect(notice.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
      'href',
      '/admin/storage',
    );
    const text = panel.getByLabel('도우미에게 요청');
    await text.fill('현재 진행 상황을 알려 주십시오.');
    const send = panel.getByRole('button', { name: '보내기', exact: true });
    await expect(send).toBeDisabled();
    await page.unroute('**/assistant/status');
    await notice.getByRole('button', { name: '다시 시도' }).click();
    await expect(notice).toHaveCount(0);
    await expect(send).toBeEnabled();
    await expect(text).toHaveValue('현재 진행 상황을 알려 주십시오.');
  } finally {
    await ctx.close();
  }
});

const noLostCorrections = {
  secondChecks: 0,
  undecided: 0,
  undeliveredCorrections: 0,
  correctionIds: [],
  correctionMessage: '',
};

test('삭제 응답을 잃은 관리자는 본인이 승인한 삭제의 저장된 결과를 대조한다', async ({
  browser,
}) => {
  const { ctx, page, panel, headers } = await enabledAssistant(browser);
  try {
    const create = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '삭제 확인 자료' },
    });
    expect(create.status()).toBe(201);
    const id = (await create.json()).id;
    await page.goto('/p/' + id + '/operate');
    await ask(page, '[프로젝트 삭제] 이 프로젝트를 삭제하십시오.');
    const pending = panel.locator('.tl-card.approval');
    await expect(pending).toContainText('삭제 확인 자료');
    const runId = await page.evaluate((key) => localStorage.getItem(key), 'mv-assistant-run:' + id);
    let calls = 0;
    await page.route('**/assistant/runs/*/approval', async (route) => {
      ++calls;
      const response = await route.fetch();
      expect(await response.json()).toEqual({
        accepted: true,
        removal: { project: id, complete: true, ...noLostCorrections },
      });
      await route.abort('connectionreset');
    });
    await pressApprove(pending);
    await expect
      .poll(async () => (await page.request.get('/api/v2/projects/' + id)).status())
      .toBe(404);
    const history = await page.request.get('/api/v2/assistant/runs/' + runId + '/events');
    expect(history.status()).toBe(200);
    expect((await history.json()).events).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          type: 'result',
          result: { deleted: id, complete: true, recoverable: false, ...noLostCorrections },
        }),
      ]),
    );
    await expect(page).toHaveURL(MAIN() + '/');
    await expect(
      panel.getByRole('status').filter({ hasText: '프로젝트를 삭제했습니다.' }),
    ).toContainText('프로젝트 ‘삭제 확인 자료’');
    await expect(page.locator('#main')).not.toContainText('삭제 확인 자료');
    expect(calls).toBe(1);
  } finally {
    await ctx.close();
  }
});

test('담당자가 기록 변경 뒤 다시 승인하면 삭제 결과만 받고 지난 요청은 열 수 없다', async ({
  browser,
}) => {
  const { ctx, page, headers } = await enabledAssistant(browser);
  const second = await newContext(browser, MAIN());
  try {
    const member = await second.newPage();
    await member.goto('/');
    await login(member, 'member');
    const userId = (await (await member.request.get('/api/session/me')).json()).id;
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '삭제 범위 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const id = (await created.json()).id;
    const path = '/api/v2/projects/' + id;
    const assigned = await page.request.put(path + '/access/assignment', {
      headers,
      data: { userId, role: 'manager' },
    });
    expect(assigned.status()).toBe(200);
    await member.goto('/p/' + id + '/operate');
    const panel = panelOf(member);
    const card = panel.locator('.tl-card.approval');
    const button = card.getByRole('button', { name: '승인하고 실행' });
    const prompt = '[프로젝트 삭제] 이 프로젝트를 삭제하십시오.';
    await ask(member, prompt);
    await expect(card).toContainText('검사 0건');
    await expect(card).toContainText('결정 기록 0건');
    await expect(card).toContainText('전송 대기 0건');
    const changed = await page.request.patch(path, {
      headers,
      data: { name: '정정한 프로젝트 이름' },
    });
    expect(changed.status()).toBe(200);
    await pressApprove(card);
    await expect(panel.getByRole('alert')).toContainText('프로젝트를 삭제하지 않았습니다');
    expect((await page.request.get(path)).status()).toBe(200);
    await ask(member, prompt);
    await expect(card).toContainText('정정한 프로젝트 이름');
    const previous = await member.evaluate(
      (key) => localStorage.getItem(key),
      'mv-assistant-run:' + id,
    );
    expect(previous).toBeTruthy();
    // 삭제 직후부터 이전 기록을 읽을 수 없다. 결과 응답보다 먼저 조회가 돌아오는 경우도 포함한다.
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => (release = resolve));
    let receipt: unknown;
    await member.route('**/assistant/runs/*/approval', async (route) => {
      const response = await route.fetch();
      receipt = await response.json();
      await delayed;
      await route.fulfill({ response });
    });
    try {
      await pressApprove(card);
      await expect
        .poll(() => receipt)
        .toEqual({
          accepted: true,
          removal: { project: id, complete: true, ...noLostCorrections },
        });
      await expect(card.getByRole('heading')).toHaveText('삭제 결과 확인 중');
      await expect(card).not.toContainText('승인하시겠습니까?');
      await expect(button).toBeDisabled();
      await expect(card.getByRole('button', { name: '거절' })).toBeDisabled();
      await expect(panel).toContainText('이미 시작한 삭제는 되돌릴 수 없습니다.');
      await expect(panel.getByRole('button', { name: /확인이 필요한 항목/ })).toHaveCount(0);
      expect((await page.request.get(path)).status()).toBe(404);
      expect(
        (await member.request.get('/api/v2/assistant/runs/' + previous + '/events')).status(),
      ).toBe(404);
      await expect(panel).not.toContainText('이 기록을 열 수 없습니다');
    } finally {
      release();
    }
    await expect(member).toHaveURL(MAIN() + '/');
    await expect(
      panel.getByRole('status').filter({ hasText: '프로젝트를 삭제했습니다.' }),
    ).toContainText('프로젝트 ‘정정한 프로젝트 이름’');
    await expect(panel).not.toContainText('이 기록을 열 수 없습니다');
    await expect(panel.locator('[data-approval]')).toHaveCount(0);
    await expect(member.locator('#main')).not.toContainText('정정한 프로젝트 이름');
    expect(
      await member.evaluate((key) => localStorage.getItem(key), 'mv-assistant-run:' + id),
    ).toBeNull();
    await member.reload();
    await expect(panel).not.toContainText('이 기록을 열 수 없습니다');
    await expect(panel.getByLabel('도우미에게 요청')).toBeEnabled();
  } finally {
    await second.close();
    await ctx.close();
  }
});

test('프로젝트 설정 변경을 승인하기 전에 이름과 확인 비율을 대조하고 충돌 뒤에는 다시 묻는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '초기 검사', task: 'classification', targetReviewShare: 0.12 },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const url = '/api/v2/projects/' + project;
    const status = async () => (await page.request.get(url)).json();
    await page.goto('/p/' + project + '/operate');
    const card = panel.locator('[data-approval]');
    const prompt = '[설정 확인] 이름과 확인으로 보낼 양품 비율을 변경하십시오.';
    await ask(page, prompt);
    await expect(card).toContainText('프로젝트 이름 · ‘초기 검사’ → ‘표면 검사’');
    await expect(card).toContainText('확인으로 보낼 양품 비율 · 12% → 15%');
    await expect(card).toContainText('다음 학습부터 적용됩니다');
    expect(await status()).toMatchObject({ name: '초기 검사', targetReviewShare: 0.12 });
    const updated = await page.request.patch(url, { headers, data: { targetReviewShare: 0.14 } });
    expect(updated.status()).toBe(200);
    await pressApprove(card);
    await expect(panel.locator('.tl-card.ending')).toContainText('프로젝트가 바뀌었습니다');
    expect(await status()).toMatchObject({ name: '초기 검사', targetReviewShare: 0.14 });
    await ask(page, prompt);
    await expect(card).toContainText('확인으로 보낼 양품 비율 · 14% → 15%');
    await pressApprove(card);
    await expect(panel.locator('.tl-card.final')).toContainText('설정을 변경했습니다.');
    expect(await status()).toMatchObject({ name: '표면 검사', targetReviewShare: 0.15 });
    const view = panel.getByRole('link', { name: '자동 합격 기준 보기' });
    await expect(view).toHaveAttribute('href', '/p/' + project + '/settings#pass-targets');
    await view.click();
    const targets = page.locator('#pass-targets');
    await expect(targets).toBeFocused();
    await expect(page.locator('.page-head')).toContainText('표면 검사');
    await expect(targets).toContainText('확인으로 보낼 양품 비율은 15%입니다.');
  } finally {
    await ctx.close();
  }
});

test('도우미가 재검률만 변경하고 승인 중에 바뀐 다른 허용 범위를 덮어쓰지 않는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '허용 범위 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const path = `/api/v2/projects/${project}/drift`;
    const read = async () => (await (await page.request.get(path)).json()).thresholds;
    const edit = async (data: Record<string, number>) => {
      const response = await page.request.put(path + '/thresholds', { headers, data });
      expect(response.status()).toBe(200);
      return response.json();
    };
    const first = {
      reviewRate: 0.07,
      passToFailRate: 0.005,
      inputRelativeChange: 0.81,
      revision: 1,
    };
    expect(await edit({ ...first, revision: 0 })).toEqual(first);
    await page.goto(`/p/${project}/operate/drift`);
    const card = panel.locator('[data-approval]');
    const prompt = '[재검률 변경] 재검률만 0.1%로 바꾸십시오.';
    await ask(page, prompt);
    await expect(card).toContainText('재검률 · 7% → 0.1%');
    await expect(card).toContainText('합격 → 불합격 변경률 · 0.5% → 0.5% (현재 값 유지)');
    await expect(card).toContainText('사진 특성 변화 · 81% → 81% (현재 값 유지)');
    await expect(card).not.toContainText('기본값 적용');
    expect(await read()).toEqual(first);
    const second = { ...first, inputRelativeChange: 0.63, revision: 2 };
    expect(await edit({ revision: 1, inputRelativeChange: 0.63 })).toEqual(second);
    await pressApprove(card);
    await expect(panel.locator('.tl-card.ending')).toContainText(
      '확인한 프로젝트나 설정이 바뀌었습니다',
    );
    expect(await read()).toEqual(second);
    await ask(page, prompt);
    await expect(card).toContainText('사진 특성 변화 · 63% → 63% (현재 값 유지)');
    await expect(card).toContainText('합격 → 불합격 변경률 · 0.5% → 0.5% (현재 값 유지)');
    await shot(page, 'drift-approval');
    await pressApprove(card);
    await expect(panel.locator('.tl-card.final')).toContainText('재검률만 변경했습니다.');
    expect(await read()).toEqual({ ...second, reviewRate: 0.001, revision: 3 });
    await expect(panel).toContainText('저장한 허용 범위');
    await expect(panel).toContainText('사진 특성 변화 · 63%');
  } finally {
    await ctx.close();
  }
});

test('도우미 창을 줄여도 실패 사유와 다음 동작이 보이고 앞서 읽던 기록은 움직이지 않는다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const large = { width: 1920, height: 1080 };
    const small = { width: 1366, height: 768 };
    await page.setViewportSize(large);
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '입력 폴더 확인', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    await page.goto('/p/' + (await created.json()).id + '/data');
    const request = '[등록 위치 확인] 등록 대기 폴더에서 확인 전 이름표를 미리 보십시오.';
    await ask(page, request);
    const end = panel.locator('.tl-card.ending');
    await expect(end).toContainText('이름표를 가져오지 않았습니다.');
    await expect(end).toContainText('등록 이름과 입력 경로를 확인하십시오.');
    await expect(panel.locator('[data-approval]')).toHaveCount(0);
    const action = end.getByRole('link', { name: '서버 폴더 확인' });
    await expect(action).toHaveAttribute('href', '/admin/folders');
    await expect(end).toBeInViewport({ ratio: 1 });
    await page.setViewportSize(small);
    await expect(end).toBeInViewport({ ratio: 1 });
    await expect(action).toBeInViewport({ ratio: 1 });
    const body = panel.locator('.ap-body');
    await body.hover();
    await page.mouse.wheel(0, -1500);
    await expect.poll(() => body.evaluate((e) => e.scrollTop)).toBe(0);
    await expect(action).not.toBeInViewport();
    await page.setViewportSize({ ...small, height: 720 });
    await page.evaluate(
      () =>
        new Promise<void>((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
        ),
    );
    await expect(panel.getByText(request, { exact: true })).toBeInViewport({ ratio: 1 });
    expect(await body.evaluate((e) => e.scrollTop)).toBe(0);
    await expect(action).not.toBeInViewport();
  } finally {
    await ctx.close();
  }
});

test('승인할 값은 마지막 사진까지 펼쳐 있고 기본값과 다른 값을 확인한 뒤 거절할 수 있다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '승인 대조', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    await page.goto('/p/' + project + '/data');
    await showPanel(page);
    const card = panel.locator('.tl-card.approval');
    const values = card.locator('[data-approval-values]');
    const reject = card.getByRole('button', { name: '거절' });
    await ask(page, '[예약 값 확인] 표면 사진 35장을 가져올 작업을 예약하십시오.');
    // 정하는 값은 접지도 나누지도 않는다: 35장의 경로가 모두 펼쳐 있다
    await expect(values.locator('dd').filter({ hasText: /^표면\/\d\d\.png$/ })).toHaveCount(35);
    await expect(values).toContainText('표면/01.png');
    await values.getByText('표면/35.png').scrollIntoViewIfNeeded();
    await expect(values.getByText('표면/35.png')).toBeInViewport({ ratio: 1 });
    await reject.click();
    await expect(card).toHaveCount(0);
    await ask(
      page,
      '[학습 값 확인] 정밀 학습 후보 2개, 입력 크기 256, 학습 8회, 사전 학습 없이 시작하십시오.',
    );
    await expect(values.locator('dl')).toBeVisible();
    await expect(values).toContainText('기본값 빠르게 → 정밀하게');
    await expect(values).toContainText('사전 학습 사용');
    await expect(values).toContainText('사용 안 함');
    await expect(values).toContainText('256');
    await expect(values.locator('dl > div').filter({ hasText: '학습 횟수' })).toContainText('8');
    // 접힌 곳에는 기본값과 같은 설정과 이미 표시한 대상만 있다
    const rest = card.locator('[data-approval-rest]');
    await expect(rest.locator('dl')).toBeHidden();
    await rest.locator('summary').click();
    await expect(rest).not.toContainText('→');
    await reject.click();
    await expect(card).toHaveCount(0);
    const saved = await page.request.get('/api/v2/projects/' + project);
    expect(await saved.json()).toMatchObject({ photoCount: 0, modelCount: 0 });
  } finally {
    await ctx.close();
  }
});

test('도우미의 기본 역할 승인에서 권한과 명단을 확인하고 그 사이에 바뀐 역할을 지킨다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '담당 범위 확인', task: 'classification', teamDefaultRole: 'viewer' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    const url = '/api/v2/projects/' + project + '/access';
    const status = async () => (await page.request.get(url)).json();
    const people = (await status()).users.filter((u: { usesDefault: boolean }) => u.usesDefault);
    expect(people.length).toBeGreaterThan(0);
    await page.goto('/p/' + project + '/operate');
    const card = panel.locator('.tl-card.approval');
    const prompt = '[기본 변경] 기본 역할을 검사자로 바꾸십시오.';
    await ask(page, prompt);
    await expect(card).toContainText('팀 전체 기본 역할 · 보기 전용 → 검사자');
    await expect(card).toContainText('검사 결과를 확인하고 판정을 확정합니다.');
    await expect(card).toContainText('기본 역할이 바뀌는 사용자 ' + people.length + '명');
    if (people.length > 3) await card.getByText(/전체 명단 보기/).click();
    for (const user of people) await expect(card).toContainText(user.username);
    expect((await status()).defaultRole).toBe('viewer');
    const updated = await page.request.put(url, {
      headers,
      data: { mode: 'team', defaultRole: 'labeller' },
    });
    expect(updated.status()).toBe(200);
    await pressApprove(card);
    await expect(panel.locator('.tl-card.ending')).toContainText('프로젝트가 바뀌었습니다');
    expect((await status()).defaultRole).toBe('labeller');
    await ask(page, prompt);
    await expect(card).toContainText('팀 전체 기본 역할 · 라벨러 → 검사자');
    await pressApprove(card);
    await expect(panel.locator('.tl-card.final')).toContainText('기본 역할을 변경했습니다.');
    expect((await status()).defaultRole).toBe('inspector');
    const view = panel.getByRole('link', { name: '프로젝트 접근 보기' });
    await expect(view).toHaveAttribute('href', '/p/' + project + '/settings#project-access');
    await view.click();
    const access = page.locator('#project-access');
    await expect(access).toBeFocused();
    await expect(page.locator('.page-head')).toContainText('담당 범위 확인');
    // 이동한 곳의 제목이 고정 머리글에 덮이지 않는다. 사람과 역할도 같은 위치에 연다.
    for (const target of [access, page.locator('#project-members')]) {
      if (target !== access) {
        await page.goto('/p/' + project + '/settings#project-members');
        await expect(target).toBeFocused();
      }
      const heading = target.getByRole('heading').first();
      await expect(heading).toBeInViewport({ ratio: 1 });
      await expect
        .poll(() =>
          heading.evaluate((h) => {
            const box = h.getBoundingClientRect();
            return h.contains(document.elementFromPoint(box.left + 2, box.top + 2));
          }),
        )
        .toBe(true);
    }
    await expect(access.getByLabel('팀 전체 기본 역할')).toHaveValue('inspector');
  } finally {
    await ctx.close();
  }
});

test('도우미가 미검률을 강화하면 열린 설정은 따라가고 작성 중인 이전 목표는 저장할 수 없다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const card = page.getByRole('region', { name: '자동 합격 기준' });
    const input = card.getByLabel('놓친 불량 비율 목표 (%)');
    const save = card.getByRole('button', { name: '저장', exact: true });
    for (const editing of [true, false]) {
      const created = await page.request.post('/api/v2/projects', {
        headers,
        data: {
          name: '목표 확인',
          task: 'classification',
          variant: 'goodbad',
          missRateTarget: 0.05,
        },
      });
      expect(created.status()).toBe(201);
      const id = (await created.json()).id;
      await page.goto('/p/' + id + '/settings#pass-targets');
      await expect(input).toHaveValue('5');
      if (editing) await input.fill('8');
      await ask(page, '[목표 변경] 놓친 불량 비율 목표를 2%로 변경해 주십시오.');
      const approval = panel.locator('.tl-card.approval');
      await expect(approval).toContainText('놓친 불량 비율 목표 · 5% → 2%');
      await pressApprove(approval);
      await expect(panel.locator('.tl-card.final')).toContainText(
        '놓친 불량 비율 목표를 변경했습니다.',
      );
      await expect(card).toContainText('지금 목표 2%');
      await expect(save).toBeDisabled();
      if (editing) {
        await expect(input).toHaveValue('8');
        await expect(card).toContainText('기준이 바뀌었습니다');
        await card.getByRole('button', { name: '현재 기준 불러오기' }).click();
      }
      await expect(input).toHaveValue('2');
      await expect(save).toBeDisabled();
      const current = await page.request.get('/api/v2/projects/' + id);
      expect(await current.json()).toMatchObject({ missRateTarget: 0.02 });
    }
  } finally {
    await ctx.close();
  }
});

test('양품 이름표 누락 시 도우미가 변경을 승인받지 않고 현재 이름표 목록을 안내한다', async ({
  browser,
}) => {
  const { ctx, page, headers, panel } = await enabledAssistant(browser);
  try {
    const created = await page.request.post('/api/v2/projects', {
      headers,
      data: { name: '기존 검사', task: 'classification' },
    });
    expect(created.status()).toBe(201);
    const project = (await created.json()).id;
    await page.goto('/p/' + project + '/operate');
    await ask(page, '[이름표 누락] 이름과 양품 이름표를 변경하십시오.');
    const end = panel.locator('.tl-card.ending');
    await expect(end).toContainText('양품 이름표를 찾을 수 없습니다');
    await expect(panel.locator('[data-approval]')).toHaveCount(0);
    await expect(end).toContainText('등록된 이름표');
    const view = end.getByRole('link', { name: '사진과 이름표 보기' });
    await view.click();
    await expect(page).toHaveURL('/p/' + project + '/data');
    const current = await page.request.get('/api/v2/projects/' + project);
    expect(await current.json()).toMatchObject({ name: '기존 검사', normalLabel: null });
  } finally {
    await ctx.close();
  }
});

async function settingsCard(browser: Browser) {
  const setup = await enabledAssistant(browser);
  const { page, headers, panel } = setup;
  await page.setViewportSize({ width: 1366, height: 768 });
  const created = await page.request.post('/api/v2/projects', {
    headers,
    data: { name: '승인 대기', task: 'classification', targetReviewShare: 0.12 },
  });
  expect(created.status()).toBe(201);
  const project = (await created.json()).id;
  await page.goto('/p/' + project + '/operate');
  await showPanel(page);
  const prompt = '[설정 확인] 이름과 확인으로 보낼 양품 비율을 변경하십시오.';
  await ask(page, prompt);
  const card = panel.locator('[data-approval]');
  await expect(card).toBeVisible();
  return { ...setup, project, prompt, card };
}

test('승인 직후 같은 자리에서 지난 요청이 열리지 않고 키보드는 바로 작동한다', async ({
  browser,
}) => {
  const { page, panel, card, ctx, prompt } = await settingsCard(browser);
  try {
    await card.getByRole('button', { name: '거절', exact: true }).click();
    await ask(page, prompt);
    await expect(card).toBeVisible();
    const summary = panel.locator('.ap-past > summary');
    await summary.press('Enter');
    const earlier = panel.locator('.past-row:not([aria-current])').first();
    await expect(earlier).toBeVisible();
    const accept = card.getByRole('button', { name: '승인하고 실행' });
    await accept.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await expect(accept).toBeEnabled();
    const box = (await accept.boundingBox())!;
    const x = Math.round(box.x + box.width / 2);
    const y = Math.round(box.y + box.height / 2);
    await page.mouse.click(x, y);
    await expect(panel.locator('.tl-card.final')).toBeVisible();
    // 창 높이와 글꼴에 따라 달라지는 이동량만 맞춘다. 포인터는 승인 자리 그대로 둔다.
    for (const control of [earlier, summary]) {
      await control.evaluate((el, y) => {
        const body = el.closest<HTMLElement>('.ap-body')!;
        el.closest('details')!.style.paddingBottom = '100vh';
        const box = el.getBoundingClientRect();
        body.scrollTop += box.y + box.height / 2 - y;
      }, y);
      await expect
        .poll(() =>
          control.evaluate((el, p) => el.contains(document.elementFromPoint(p.x, p.y)), { x, y }),
        )
        .toBe(true);
      await page.mouse.click(x, y);
      await expect(panel.locator('.ap-past[open]')).toBeVisible();
      await expect(panel.locator('.tl-card.final')).toBeVisible();
      await expect(panel.locator('.place-note')).toBeVisible();
    }
    await earlier.press('Enter');
    await expect(panel.locator('.ap-past[open]')).toHaveCount(0);
    await expect(panel).toContainText('거절했습니다. 이 작업은 실행하지 않았습니다.');
  } finally {
    await ctx.close();
  }
});

test('승인 응답을 잃으면 서버를 다시 확인하고 지난 로그인의 카드로는 실행하지 않는다', async ({
  browser,
}) => {
  const { page, panel, ctx, headers, project, card } = await settingsCard(browser);
  try {
    let blocked = false;
    const reads = '**/assistant/runs/*/events*';
    await page.route(reads, (route) => (blocked ? route.abort() : route.continue()));
    await page.route(
      '**/assistant/runs/*/approval',
      (route) => {
        blocked = true;
        return route.abort();
      },
      { times: 1 },
    );
    await pressApprove(card);
    await expect(card).toContainText('결정이 접수되었는지 아직 알 수 없습니다.');
    await expect(card.getByRole('button', { name: '승인하고 실행' })).toBeDisabled();
    await expect(card.getByRole('button', { name: '거절' })).toBeDisabled();
    blocked = false;
    await expect(card).toContainText('서버에서 아직 결정을 기다리고 있습니다.', { timeout: 15000 });
    await expect(card.getByRole('button', { name: '승인하고 실행' })).toBeEnabled();
    expect((await page.request.post('/api/session/logout', { headers })).ok()).toBeTruthy();
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible({ timeout: 20000 });
    await login(page, 'admin');
    await showPanel(page);
    await expect(panel).toContainText('로그인이 끝나 작업을 실행하지 않았습니다.');
    await expect(panel).not.toContainText('승인했습니다.');
    await expect(panel.getByRole('button', { name: '승인하고 실행' })).toHaveCount(0);
    const data = await (await page.request.get('/api/v2/projects/' + project)).json();
    expect(data.name).toBe('승인 대기');
  } finally {
    await ctx.close();
  }
});
