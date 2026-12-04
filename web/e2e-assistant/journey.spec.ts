import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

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
      const secret = 'sk-test-this-is-only-a-placeholder';
      await page.getByLabel('새 API 키').fill(secret);
      await page.getByRole('button', { name: '설정 저장' }).click();
      await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
      await expect(page.getByLabel('새 API 키')).toHaveValue('');
      await expect(page.getByText('키가 설정되어 있습니다.')).toBeVisible();
      await page.reload();
      await expect(page.getByLabel('새 API 키')).toHaveValue('');
      expect(await page.content()).not.toContain(secret);
      // 모델은 서버가 허용한 목록에서만 고른다
      await expect(page.getByLabel('사용할 모델').locator('option')).toHaveText([
        'gpt-4.1-mini',
        'gpt-4.1',
      ]);
      await page.getByLabel('최대 토큰 수').fill('90000');
      await page.getByRole('button', { name: '설정 저장' }).click();
      await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
      await page.getByRole('button', { name: '연결 시험' }).click();
      // 서버의 연결 시험 경로가 공급자의 실제 답과 사용 토큰을 돌려준다 (실행 기록을 만들지 않는다)
      await expect(
        page.getByText(
          '연결되었습니다. gpt-4.1-mini이(가) "확인"(이)라고 응답했습니다 (토큰 12개).',
        ),
      ).toBeVisible({ timeout: 30000 });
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
      // 사진을 미리 고르지 않아도 보낼 수 있다. 도우미가 실행 도중 사진을 요청하면 그 자리에서 첨부한다.
      await panel
        .getByLabel('도우미에게 요청')
        .fill('[여정] 이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.');
      await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeEnabled();
      await panel.getByLabel(/단계가 끝날 때마다 해당 화면으로 안내/).check();
      await panel.getByRole('button', { name: '보내기', exact: true }).click();
      await expect(panel.getByRole('heading', { name: '사진이 필요합니다' })).toBeVisible({
        timeout: 90000,
      });
      const request = panel.locator('[data-files]');
      await expect(request).toContainText('프로젝트에 넣을 사진을 요청했습니다');
      await shot(page, 'files-request');
      const chooser = page.waitForEvent('filechooser');
      await request.getByRole('button', { name: '폴더 선택' }).click();
      await (await chooser).setFiles(writeFolder(work, 8));
      await expect(request.getByText(/사진 16장 · \d+MB 첨부/)).toBeVisible();
      await request.getByRole('button', { name: '첨부하고 계속' }).click();
      await expect(request).toContainText('사진 묶음 1개를 첨부했습니다.', { timeout: 60000 });

      // 질문: 도우미는 어느 이름표가 정상인지 묻는다. 이름표 버튼은 실제 이름이다.
      await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' })).toBeVisible({
        timeout: 90000,
      });
      const steps = panel.getByRole('list', { name: '도우미가 한 일' });
      await expect(steps.getByText('프로젝트 만들기')).toBeVisible();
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
      for (const operation of ['프로젝트 설정 변경', '모델 학습 시작']) {
        const approval = panel.locator('[data-approval]').filter({
          hasText: `${operation} 작업을 실행합니다.`,
        });
        await approval.getByRole('button', { name: '승인하고 실행' }).click({ timeout: 30000 });
      }

      await expect(panel.getByRole('heading', { name: '도우미의 답변' })).toBeVisible({
        timeout: 280000,
      });
      const projectView = await page.request.get(`/api/v2/projects/${projectId(page)}`);
      expect(projectView.ok()).toBeTruthy();
      expect((await projectView.json()).normalLabel).toBe('정상');
      await expect(
        panel
          .getByRole('list', { name: '도우미가 한 일' })
          .last()
          .getByText(/검증 사진 \d+장 중 \d+장을 맞혔습니다/),
      ).toBeVisible();
      await expect(page).toHaveURL(/\/p\/[^/]+\/result$/);
      await expect(page.locator('.score').first()).toBeVisible();
      await shot(page, 'done');
    });

    const project = projectId(page);

    await test.step('결과 화면에서 새 사진 한 장을 판정한다', async () => {
      const photo = join(work, 'new.png');
      writeFileSync(photo, partImage(901, true));
      // 첨부는 요청 칸 왼쪽의 클립 단추 뒤에 있다
      await panel.getByRole('button', { name: '사진 첨부' }).click();
      await panel.getByRole('button', { name: '판정할 사진 한 장' }).click();
      const chooser = page.waitForEvent('filechooser');
      await panel.getByRole('button', { name: '사진 선택' }).click();
      await (await chooser).setFiles(photo);
      await expect(panel.getByText(/사진 1장 · \d+MB 첨부/)).toBeVisible();
      await ask(page, '[판정] 이 사진 한 장을 판정해 주십시오.');
      await expect(
        panel
          .getByRole('list', { name: '도우미가 한 일' })
          .last()
          .getByText(/판정 (합격|불합격|재검)/),
      ).toBeVisible({ timeout: 60000 });
      await expect(panel.getByRole('heading', { name: '도우미의 답변' }).last()).toBeVisible();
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
      // 초점은 빼앗기지 않는다. 키보드 사용자는 이동 버튼으로 승인 카드에 도달한다.
      await expect(card.getByRole('button', { name: '승인하고 실행' })).not.toBeFocused();
      await expect(page.locator('#main').getByText('전체 16장')).toBeVisible();
      await shot(page, 'approval');
      // 대상 사진의 섬네일과 파일 이름을 보이고, 화면에서 보기로 그 사진들을 선택해 보여 준다
      const targets = card.locator('[data-approval-targets] li');
      await expect(targets).toHaveCount(2);
      await expect(targets.first().locator('img')).toBeVisible();
      await card.getByRole('button', { name: '화면에서 보기' }).click();
      await expect(page.locator('.thumb[aria-pressed="true"]')).toHaveCount(2);
      await panel.getByRole('button', { name: /확인이 필요한 항목 1건으로 이동/ }).click();
      await expect(card.getByRole('button', { name: '거절' })).toBeFocused();
      await page.keyboard.press('Tab');
      await expect(card.getByRole('button', { name: '승인하고 실행' })).toBeFocused();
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
      await shot(page, 'rejected');
      const res = await page.request.get(`/api/v2/projects/${project}`);
      expect(res.status()).toBe(200);
      await expect(page.locator('#main').getByText('전체 14장')).toBeVisible();
    });

    await test.step('도우미를 멈추면 취소된 기록이 남고 새 요청을 받을 수 있다', async () => {
      await ask(page, '[질문] 계속 진행해 주십시오.');
      await expect(panel.getByRole('heading', { name: '도우미가 묻습니다' }).last()).toBeVisible({
        timeout: 30000,
      });
      await panel.getByRole('button', { name: '도우미 멈추기' }).click();
      await expect(panel.getByRole('heading', { name: '도우미를 멈췄습니다' })).toBeVisible({
        timeout: 30000,
      });
      await shot(page, 'cancelled');
      await expect(panel.getByLabel('도우미에게 요청')).toBeEnabled();
    });

    await test.step('긴 학습 중에도 패널을 접고 열 수 있고, 학습은 따로 중지한다', async () => {
      await ask(page, '[긴 학습] 꼼꼼하게 학습해 주십시오.');
      await panel
        .locator('[data-approval]')
        .filter({ hasText: '모델 학습 시작 작업을 실행합니다.' })
        .getByRole('button', { name: '승인하고 실행' })
        .click({ timeout: 30000 });
      await expect(panel.getByRole('progressbar', { name: '작업 진행' }))
        .toBeVisible({ timeout: 90000 })
        .catch(() => undefined);
      const stopTraining = panel.getByRole('button', { name: '학습 중지' });
      await expect(stopTraining).toBeVisible({ timeout: 90000 });
      await shot(page, 'training');
      // 패널을 접어도 진행 중임을 머리글 버튼이 알려 주고, 다시 열면 이어서 보인다
      await panel.getByRole('button', { name: '도우미 접기' }).click();
      await expect(panel).toHaveCount(0);
      await expect(page.getByRole('button', { name: /도우미 열기 \(작업 중\)/ })).toBeVisible();
      await page.getByRole('button', { name: /도우미 열기/ }).click();
      await expect(panelOf(page).getByRole('button', { name: '학습 중지' })).toBeVisible();
      await panelOf(page).getByRole('button', { name: '학습 중지' }).click();
      await expect(
        panelOf(page).getByRole('heading', { name: '도우미의 답변' }).last(),
      ).toBeVisible({
        timeout: 120000,
      });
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
    // 구성원에게도 보이지 않고, 계정 메뉴에 관리가 없다
    await expectAssistantHidden(page);
    await page.getByLabel('계정 메뉴 (member)', { exact: true }).click();
    await expect(page.locator('.account-options').getByRole('link')).toHaveCount(0);
    await shot(page, 'not-configured-member');
    // 예전 주소로 와도 권한 없음 화면이 처음 화면으로 가는 길을 준다
    await page.goto('/assistant/settings');
    await expect(
      page.getByRole('heading', { level: 1, name: '관리자만 볼 수 있는 화면입니다' }),
    ).toBeVisible();
    await page.getByRole('link', { name: '오늘로', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1, name: '오늘' })).toBeVisible();
  } finally {
    await member.close();
  }
});

test('로그인 머리글은 태블릿까지 한 줄로 유지되고 계정 메뉴는 키보드로 닫힙니다', async ({
  browser,
}) => {
  const ctx = await newContext(browser, MAIN());
  try {
    const page = await ctx.newPage();
    await page.goto('/');
    await login(page, 'admin');
    await page.getByText('양품/불량 분류', { exact: true }).click();
    await page
      .getByLabel('프로젝트 이름')
      .fill('머리글에서 줄여 표시되는 긴 부품 검사 프로젝트 이름');
    await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
    await expect(page).toHaveURL(/\/data$/);
    const top = page.locator('.top');
    const account = top.getByLabel('계정 메뉴 (admin)', { exact: true });
    const menu = top.locator('.account-options');
    for (const width of [1440, 1280, 1024, 768]) {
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
        expect(Math.abs(center(brand) - center(nav))).toBeLessThan(2);
        expect(Math.abs(center(nav) - center(tools))).toBeLessThan(2);
        expect(Math.abs(nav.x + nav.width / 2 - (container.x + container.width / 2))).toBeLessThan(
          2,
        );
        expect(brand.x + brand.width).toBeLessThanOrEqual(nav.x);
        expect(nav.x + nav.width).toBeLessThanOrEqual(tools.x);
        expect(tools.x + tools.width).toBeLessThanOrEqual(width);
        await top.screenshot({
          path: `docs/header-${width}-${colorScheme}.png`,
          animations: 'disabled',
        });
        await account.click();
        // 관리자 화면은 계정 메뉴의 관리 하나로 들어간다
        await expect(menu.getByRole('link')).toHaveText(['관리']);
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
