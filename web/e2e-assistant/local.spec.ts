import { expect, test, type Browser, type Page } from '@playwright/test';
import { mkdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { assistantLocal as L } from '../src/messages.assistantLocal';

/**
 * 사내 설치 모델(OpenAI 호환 주소)로 도우미를 쓰는 팀 서버. 모델 서버는 global-setup이 루프백에 띄운 시험 서버이고,
 * 이 팀 서버에는 모의 공급자를 끼우지 않았으므로 백엔드의 실제 LocalProvider가 요청을 보낸다.
 * MV_CAPTURE_DIR을 주면 1366·1920, 밝게·어둡게 화면을 그 폴더(저장소 밖)에 남긴다.
 */
const PASSWORD = 'fixture-password-123';
const SERVER = () => process.env.MV_E2E_LOCAL_URL!;
const STUB = () => process.env.MV_E2E_STUB_URL!;
const CAPTURE = process.env.MV_CAPTURE_DIR;

test.describe.configure({ mode: 'serial' });

async function signIn(browser: Browser, user: 'admin' | 'member', width = 1440) {
  const ctx = await browser.newContext({
    baseURL: SERVER(),
    ignoreHTTPSErrors: true,
    viewport: { width, height: width >= 1900 ? 1080 : 768 },
  });
  // 패널은 스스로 열리지 않는다. 이 시험의 사람은 도우미를 열어 두고 쓰던 사람이다 (시험 도중에 접으면 그 선택을 따른다).
  await ctx.addInitScript(() => {
    if (localStorage.getItem('mv-assistant-open') === null)
      localStorage.setItem('mv-assistant-open', '1');
  });
  const page = await ctx.newPage();
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(user);
  await page.getByLabel('비밀번호').fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel(`계정 메뉴 (${user})`, { exact: true })).toBeVisible();
  return { ctx, page };
}

async function capture(page: Page, name: string, top = false) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  const size = page.viewportSize()!;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      if (top) await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(200);
      await page.screenshot({
        path: join(CAPTURE, `${name}-${width}-${scheme}.png`),
        animations: 'disabled',
      });
    }
  }
  await page.setViewportSize(size);
  await page.emulateMedia({ colorScheme: 'light' });
}

async function saveLocal(page: Page, model: string, url = STUB(), withKey = false) {
  await page.goto('/admin/assistant');
  await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
  await page.getByLabel('주소', { exact: true }).fill(url);
  await page.getByLabel('모델 이름', { exact: true }).fill(model);
  if (withKey) await page.getByLabel('키 (선택)').fill(process.env.MV_E2E_STUB_KEY!);
  if (url !== STUB()) {
    await expect(page.getByRole('button', { name: '설정 저장' })).toBeDisabled();
    await page
      .getByRole('checkbox', { name: '저장된 키를 새 주소로 보내도 됩니다.', exact: true })
      .check();
  }
  await page.getByRole('button', { name: '설정 저장' }).click();
}

async function ask(page: Page, message: string) {
  const toggle = page.locator('.assistant-toggle');
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const panel = page.locator('[data-assistant-panel]');
  await panel.getByLabel('도우미에게 요청').fill(message);
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
  return panel;
}

test('관리자가 사내 설치 모델을 연결하면 도우미는 그 주소로만 요청한다', async ({ browser }) => {
  const { ctx, page } = await signIn(browser, 'admin');
  try {
    await page.goto('/admin/assistant');
    await expect(page.getByRole('heading', { name: '도우미 설정', level: 1 })).toBeVisible();
    await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
    // 회사 API 키 칸은 외부 공급자에만 있다
    await expect(page.getByLabel('새 API 키')).toHaveCount(0);
    await expect(page.getByText('10.0.0.0/8', { exact: false }).first()).toBeVisible();

    // 사내 네트워크 밖의 주소(문서용 예시 대역)는 서버가 연결하지 않고 거절한다
    await page.getByLabel('주소', { exact: true }).fill('http://203.0.113.10:8000/v1');
    await page.getByLabel('모델 이름', { exact: true }).fill('stub-tools');
    await page.getByRole('button', { name: '설정 저장' }).click();
    await expect(page.getByRole('alert')).toContainText(L.errors.assistant_local_address!);
    // 암호화하지 않은 주소에는 경고가 보인다
    await expect(page.getByText(L.plainHttp)).toBeVisible();

    await page.getByLabel('주소', { exact: true }).fill(STUB() + '/');
    await page.getByLabel('키 (선택)').fill(process.env.MV_E2E_STUB_KEY!);
    await page.getByRole('button', { name: '설정 저장' }).click();
    await expect(page.getByText('설정과 키를 저장했습니다.', { exact: false })).toBeVisible();
    await expect(page.getByText(L.statusLocal('stub-tools'))).toBeVisible();
    await expect(page.getByText(L.toolsUnknown)).toBeVisible();
    await expect(page.getByText(L.keySet)).toBeVisible();
    await expect(page.getByLabel('주소', { exact: true })).toHaveValue(STUB());
    await capture(page, 'settings-local-form', true);

    await page.getByRole('button', { name: '연결 시험', exact: true }).click();
    const result = page.locator('.as-result');
    await expect(result).toContainText(L.testOk('stub-tools', 'OK'));
    await expect(result).toContainText(L.toolsYes);
    await expect(result).toContainText('stub-notools, stub-texttool, stub-tools');
    await capture(page, 'settings-local');

    const panel = await ask(page, '프로젝트 목록을 확인해 주십시오.');
    const notice = panel.getByRole('region', { name: L.providerLabel });
    await expect(notice).toContainText(L.panelLocal('stub-tools'));
    await expect(notice).toContainText(L.panelLocalNote);
    await expect(panel.locator('.tl-card.final')).toContainText(
      '사내 모델이 프로젝트 0개를 확인했습니다.',
      { timeout: 60_000 },
    );
    // 모델이 생각한 흔적(<think>)은 화면에 남지 않는다
    await expect(panel.locator('.tl-card.final')).not.toContainText('목록을 셉니다');
    await expect(panel.locator('.tl-card.final')).not.toContainText('토큰');
    await capture(page, 'panel-local');
    await ask(page, '[토큰 추정] 프로젝트 목록을 확인하십시오.');
    await expect(panel.locator('.tl-card.final')).toContainText('프로젝트 목록을 확인했습니다.');
    await expect(panel.locator('.tl-card.final')).not.toContainText('추정');
    await page.goto('/admin/assistant');
    const usage = page.getByRole('region', { name: '사용량' });
    const summary = usage.getByRole('status').filter({ hasText: '조회 시각' });
    await expect(summary).toContainText('실행 2회');
    await expect(summary).toContainText('추정 1회');
    for (const title of ['사용자별', '프로젝트별']) {
      await expect(usage.getByRole('table', { name: title })).toContainText('추정 1회');
    }
    const limit = page.getByLabel('최대 토큰 수');
    const prior = await limit.inputValue();
    const saveLimit = async (value: string) => {
      await limit.fill(value);
      await page.getByRole('button', { name: '설정 저장', exact: true }).click();
      await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    };
    await saveLimit('1');
    await ask(page, '목록을 확인하십시오.');
    await expect(panel.getByRole('heading', { name: '실행 한도에 도달했습니다' })).toBeVisible();
    await usage.getByRole('button', { name: '사용량 새로 고침' }).click();
    await expect(summary).toContainText('실행 3회');
    await expect(summary).toContainText('미확인 1회 · 추정 1회');
    for (const title of ['사용자별', '프로젝트별']) {
      await expect(usage.getByRole('table', { name: title })).toContainText(
        '미확인 1회 · 추정 1회',
      );
    }
    await saveLimit(prior);
  } finally {
    await ctx.close();
  }
});

test('도구 호출이 없는 모델은 설명만 하고 그렇다고 알린다', async ({ browser }) => {
  const { ctx, page } = await signIn(browser, 'admin');
  try {
    await saveLocal(page, 'stub-notools');
    await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
    await page.getByRole('button', { name: '연결 시험', exact: true }).click();
    await expect(page.locator('.as-result')).toContainText(L.toolsNo);
    await expect(page.locator('.as-status')).toContainText(L.toolsNo);
    const panel = await ask(page, '사진 두 장을 지워 주십시오.');
    await expect(panel.getByRole('region', { name: L.providerLabel })).toContainText(
      L.panelToolless,
    );
    const final = panel.locator('.tl-card.final');
    await expect(final).toContainText('시작 화면에서 확인하십시오', { timeout: 60_000 });
    await expect(final).toContainText(L.finalToolless);
    await expect(panel.locator('.tl-plan')).toContainText('실행할 수 있는 작업인지 판단합니다.');
    await expect(panel.locator('.cmp-clip')).toBeDisabled();
    await capture(page, 'panel-toolless');
    await ask(page, '[요청하지 않은 호출] 프로젝트를 불러오십시오.');
    await expect(final).toContainText('요청한 작업은 실행하지 않았습니다.', { timeout: 60_000 });
    await expect(final).toContainText(L.finalToolless);
    await expect(panel.locator('.tl-step, [data-approval]')).toHaveCount(0);
    await expect(panel).not.toContainText('list_projects');
  } finally {
    await ctx.close();
  }
});

test('도우미 키가 형식에 맞지 않으면 해당 칸에서 원인을 안내하고 교체하지 않는다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await prepareReplyModel(page);
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const local = page.getByLabel('키 (선택)', { exact: true });
    const company = page.getByLabel('새 API 키', { exact: true });
    let writes = 0;
    page.on('request', (request) => {
      if (request.method() === 'PUT' && request.url().endsWith('/assistant/settings')) writes++;
    });
    const invalid = async (field: typeof local, value: string, cause: string) => {
      await field.fill(value);
      await expect(field).toHaveAttribute('aria-invalid', 'true');
      await expect(field).toHaveAccessibleDescription(new RegExp(cause));
      await expect(page.getByRole('alert').filter({ hasText: cause })).toBeVisible();
      await expect(save).toBeDisabled();
      await expect(probe).toBeDisabled();
      await field.press('Enter');
      await expect(field).toHaveValue(value);
    };
    for (const value of ['  ', '전용 키', 'abc ', '임시', 'a\u200bb'])
      await invalid(local, value, '앞뒤 공백');
    await invalid(local, 'a'.repeat(4097), '4,096자');
    await page.getByRole('radio', { name: /^외부 공급자/ }).check();
    for (const value of ['  ', '한글', ' 앞', 'x\u200b'])
      await invalid(company, value, '앞뒤 공백');
    await company.fill(crypto.randomUUID());
    await expect(company).not.toHaveAttribute('aria-invalid', 'true');
    await expect(save).toBeEnabled();
    await company.clear();
    await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
    await expect(save).toBeDisabled();
    await local.clear();
    await expect(local).not.toHaveAttribute('aria-invalid', 'true');
    await expect(save).toBeEnabled();
    expect(writes).toBe(0);
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await expect(page.getByText(L.keySet)).toBeVisible();
    expect(writes).toBe(1);
    await probe.click();
    await expect(page.locator('.as-result')).toContainText(L.testOk('stub-notools', 'OK'));
  } finally {
    await ctx.close();
  }
});

test('사내 설치 모델의 이름과 인증서 입력 오류가 다른 설정을 지우지 않는다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const url = page.getByLabel('주소', { exact: true });
    const model = page.getByLabel('모델 이름', { exact: true });
    const ca = page.getByLabel(/^사내 인증 기관 인증서/);
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const steps = page.getByLabel('최대 단계 수');
    const original = await steps.inputValue();
    await steps.fill('19');
    let writes = 0;
    page.on('request', (r) => {
      if (r.method() === 'PUT' && r.url().endsWith('/assistant/settings')) writes++;
    });
    for (const [value, cause] of [
      ['_test', '첫 글자'],
      ['m'.repeat(201), '200자'],
    ] as const) {
      await model.fill(value);
      await expect(model).toHaveAccessibleDescription(new RegExp(cause));
      await expect(save).toBeDisabled();
    }
    await model.fill('stub-notools');
    await url.fill(STUB().replace('http:', 'https:'));
    await page.getByLabel('키 (선택)').fill(process.env.MV_E2E_STUB_KEY!);
    const wrap = (v: string) => '-----BEGIN CERTIFICATE-----\n' + v + '\n-----END CERTIFICATE-----';
    for (const [value, cause] of [
      ['x'.repeat(65537), '65,536'],
      [wrap('잘못된 본문'), 'PEM'],
      [wrap('x') + '\n-----BEGIN PRIVATE KEY-----', '개인 키'],
      [wrap('a\u200bb'), 'PEM'],
    ] as const) {
      await ca.fill(value);
      await expect(ca).toHaveAttribute('aria-invalid', 'true');
      await expect(ca).toHaveAccessibleDescription(new RegExp(cause));
      await expect(page.getByRole('alert')).toContainText(cause);
      await expect(save).toBeDisabled();
    }
    expect(writes).toBe(0);
    await ca.fill(wrap('invalid'));
    await save.click();
    await expect(page.getByRole('alert')).toContainText('인증서를 읽지 못했습니다.');
    await expect(steps).toHaveValue('19');
    await expect(ca).toHaveValue(wrap('invalid'));
    await expect(page.getByRole('button', { name: '저장된 설정 다시 읽기' })).toHaveCount(0);
    await ca.clear();
    await url.fill(STUB());
    await steps.fill(original);
    await save.click();
    await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
    expect(writes).toBe(2);
  } finally {
    await ctx.close();
  }
});

test('기존 주소를 대조할 수 없으면 확인할 키를 따로 안내한다', async ({ browser }) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const url = page.getByLabel('주소', { exact: true });
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const review = page.getByRole('group', { name: '사내 모델 주소 변경', exact: true });
    for (const local_url of [null, STUB() + '/a\u200bb']) {
      await page.route(
        '**/assistant/settings',
        async (route) => {
          const response = await route.fetch();
          const original = await response.json();
          expect(original.local_key_set).toBe(true);
          return route.fulfill({ response, json: { ...original, local_url, configured: false } });
        },
        { times: 1 },
      );
      await page.reload();
      await expect(url).toHaveValue(local_url ?? '');
      await url.fill(STUB() + '/현장');
      await expect(save).toBeDisabled();
      await expect(review).toContainText(local_url ? '저장된 주소 형식 오류' : '저장된 주소 없음');
      await expect(review).toContainText('기존 주소를 대조할 수 없습니다.');
      await expect(review).not.toContainText('두 주소를 확인하십시오');
      await expect(review.getByRole('checkbox')).not.toBeChecked();
    }
    await page.reload();
    await expect(url).toHaveValue(STUB());
    await expect(review).toHaveCount(0);
  } finally {
    await ctx.close();
  }
});

test('모델 주소의 포트, 경로와 글자 수를 확인할 때 잘못된 주소로 키를 보내지 않는다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const url = page.getByLabel('주소', { exact: true });
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const test = page.getByRole('button', { name: '연결 시험', exact: true });
    const confirm = page.getByRole('checkbox', { name: /저장된 키를 새 주소/ });
    const host = STUB().slice(0, STUB().lastIndexOf(':'));
    let writes = 0;
    page.on('request', (request) => {
      if (request.method() === 'PUT' && request.url().endsWith('/assistant/settings')) writes++;
    });
    for (const [value, cause] of [
      [host + ':0/v1', '포트'],
      [host + ':68001/v1', '포트'],
      [host + ':/v1', '포트'],
      [STUB() + '/./sub', '경로'],
      [STUB() + '/../sub', '경로'],
      [STUB() + '?', '물음표'],
      [STUB() + '/a\u200bb', '보이지 않는'],
      [STUB() + '/a\u0007b', '보이지 않는'],
      [STUB() + '/' + '가'.repeat(300), '300자'],
    ] as const) {
      await url.fill(value);
      await expect(url).toHaveAttribute('aria-invalid', 'true');
      await expect(url).toHaveAccessibleDescription(new RegExp(cause));
      await expect(page.getByRole('alert')).toContainText(cause);
      await expect(save).toBeDisabled();
      await expect(test).toBeDisabled();
      await expect(confirm).toHaveCount(0);
      await url.press('Enter');
      await expect(url).toHaveValue(value);
    }
    await url.fill(STUB() + '/현장');
    await expect(url).not.toHaveAttribute('aria-invalid', 'true');
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    await url.fill(STUB());
    await expect(save).toBeEnabled();
    expect(writes).toBe(0);
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    expect(writes).toBe(1);
    await test.click();
    await expect(page.locator('.as-result')).toContainText(L.testOk('stub-notools', 'OK'));
  } finally {
    await ctx.close();
  }
});

test('설정에서 빠진 파일명 전송 범위와 다른 모델의 연결 시험을 다시 확인한다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await prepareReplyModel(page);
    const sharing = page.getByRole('checkbox', { name: /사진 파일명을 도우미 공급자/ });
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const reload = page.getByRole('button', { name: '저장된 설정 다시 읽기', exact: true });
    await sharing.check();
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    for (const field of [
      'allow_filenames',
      'local_key_set',
      'local_networks',
      'local_model',
      'provider',
    ]) {
      await page.route(
        '**/assistant/settings',
        async (route) => {
          const response = await route.fetch();
          const json = await response.json();
          expect(json.allow_filenames).toBe(true);
          expect(json.local_key_set).toBe(true);
          delete json[field];
          return route.fulfill({ response, json });
        },
        { times: 1 },
      );
      await page.reload();
      await expect(page.getByRole('alert')).toContainText('설정을 불러오지 못했습니다.');
      await expect(page.locator('.as-status,.as-test,.as-form')).toHaveCount(0);
      await page.getByRole('button', { name: '다시 시도', exact: true }).click();
      await expect(sharing).toBeChecked();
      await expect(page.getByText(L.keySet)).toBeVisible();
    }
    for (const patch of [
      { provider: 'openai' },
      { model: 'stub-tools' },
      { answer: ' ' },
      { models: ['valid', null] },
      { toolCalling: true },
      { modelsTotal: 60 },
      { tokensEstimated: 'yes' },
    ]) {
      await page.route(
        '**/assistant/settings/test',
        async (route) => {
          const response = await route.fetch();
          expect(response.status()).toBe(200);
          return route.fulfill({ response, json: { ...(await response.json()), ...patch } });
        },
        { times: 1 },
      );
      await probe.click();
      await expect(reload).toBeInViewport();
      await expect(page.locator('.as-result')).toBeEmpty();
      await expect(probe).toBeDisabled();
      await expect(sharing).toBeDisabled();
      await reload.click();
      await expect(probe).toBeEnabled();
      await expect(sharing).toBeChecked();
    }
    await sharing.uncheck();
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await probe.click();
    await expect(page.locator('.as-result')).toContainText(L.testOk('stub-notools', 'OK'));
  } finally {
    await ctx.close();
  }
});

test('사내 모델 시험에서 잘린 목록과 빈 목록, 조회 실패를 구분한다', async ({ browser }) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await prepareReplyModel(page);
    const result = page.locator('.as-result');
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const names = Array.from({ length: 49 }, (_, i) => String(i) + 'x'.repeat(185));
    const list = async (models: string[] | null, modelsTotal?: number) => {
      await page.route(
        '**/assistant/settings/test',
        async (route) => {
          const response = await route.fetch();
          expect(response.status()).toBe(200);
          return route.fulfill({
            response,
            json: { ...(await response.json()), models, modelsTotal },
          });
        },
        { times: 1 },
      );
      await probe.click();
      await expect(result).toContainText(L.testOk('stub-notools', 'OK'));
      await expect(result).toContainText(L.toolsNo);
    };
    await list([...names, 'stub-notools'], 61);
    const summary = result.locator('summary');
    await expect(summary).toContainText('모델 목록');
    await expect(summary).toContainText('61개 중 50개');
    await expect(result).not.toContainText('모델 이름을 확인하십시오.');
    const items = result.locator('li');
    await expect(items).toHaveCount(50);
    await expect(items.first()).toBeHidden();
    await summary.click();
    await expect(items.last()).toHaveText('stub-notools');
    expect(await result.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await summary.click();
    await list(names);
    await expect(result).toContainText('모델 이름을 확인하십시오.');
    await expect(items.first()).toBeHidden();
    await list([]);
    await expect(result).toContainText('목록이 비어 있습니다.');
    await expect(summary).toHaveCount(0);
    await list(null);
    await expect(result).toContainText('모델 목록을 확인하지 못했습니다.');
    await expect(summary).toHaveCount(0);
  } finally {
    await ctx.close();
  }
});

test('사내 모델 연결 시험이 시간 초과로 끝나면 입력한 설정을 다시 편집할 수 있다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    await expect(page.locator('.as-test')).toContainText('최대 30초');
    await page.route('**/assistant/settings/test', (route) =>
      route.fulfill({
        status: 502,
        json: { code: 'assistant_local_probe_timeout', message: '연결 시험 시간 초과' },
      }),
    );
    await probe.click();
    await expect(page.locator('.as-result')).toContainText('30초 안에 응답하지 않았습니다.');
    await expect(probe).toBeEnabled();
    const address = page.getByLabel('주소', { exact: true });
    const model = page.getByLabel('모델 이름', { exact: true });
    await expect(address).toHaveValue(STUB());
    await expect(address).toBeEditable();
    await expect(model).toHaveValue('stub-notools');
    await expect(page.getByLabel('키 (선택)')).toBeEditable();
    await model.fill('stub-tools');
    await expect(page.getByRole('button', { name: '설정 저장' })).toBeEnabled();
  } finally {
    await ctx.close();
  }
});

async function prepareReplyModel(page: Page) {
  await page.goto('/admin/assistant');
  await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
  await page.getByLabel('주소', { exact: true }).fill(STUB());
  await page.getByLabel('모델 이름', { exact: true }).fill('stub-notools');
  await page.getByLabel('키 (선택)').fill(process.env.MV_E2E_STUB_KEY!);
  await page.getByRole('button', { name: '설정 저장' }).click();
  await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
}

test('사내 모델 주소를 바꿀 때 저장된 키를 보내려면 두 주소를 대조하고 확인한다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await prepareReplyModel(page);
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const url = page.getByLabel('주소', { exact: true });
    const key = page.getByLabel('키 (선택)', { exact: true });
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const confirm = page.getByRole('checkbox', {
      name: '저장된 키를 새 주소로 보내도 됩니다.',
      exact: true,
    });
    const review = page.getByRole('group', { name: '사내 모델 주소 변경', exact: true });
    const other = STUB() + '/other';
    const posted: { path: string | null; reuse?: boolean }[] = [];
    page.on('request', (request) => {
      if (request.method() !== 'PUT' || !request.url().endsWith('/assistant/settings')) return;
      const { local_url: path, reuse_local_key: reuse } = request.postDataJSON();
      posted.push({ path, reuse });
    });
    await url.fill(STUB() + '/');
    await expect(review).toHaveCount(0);
    await expect(save).toBeEnabled();
    await url.fill(other);
    await expect(review).toContainText('기존 주소');
    await expect(review.getByText(STUB(), { exact: true })).toBeVisible();
    await expect(review.getByText(other, { exact: true })).toBeVisible();
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    await expect(probe).toBeDisabled();
    await url.press('Enter');
    await expect(save).toBeDisabled();
    await confirm.check();
    await expect(save).toBeEnabled();
    await url.fill(other + '-2');
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    await confirm.check();
    await key.fill(process.env.MV_E2E_STUB_KEY!);
    await expect(review).toHaveCount(0);
    await expect(save).toBeEnabled();
    await key.clear();
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    await confirm.check();
    await page.getByRole('radio', { name: /^외부 공급자/ }).check();
    await expect(review).toHaveCount(0);
    await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    expect(posted).toEqual([]);
    // 다른 공급자를 저장할 때 숨겨진 주소나 확인 여부를 반영하지 않는다.
    await page.getByRole('radio', { name: /^외부 공급자/ }).check();
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    expect(posted).toStrictEqual([{ path: STUB(), reuse: undefined }]);
    await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
    await expect(url).toHaveValue(STUB());
    await url.fill(other);
    await expect(save).toBeDisabled();
    await confirm.check();
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await expect(review).toHaveCount(0);
    expect(posted[1]).toStrictEqual({ path: other, reuse: true });
    await page.reload();
    await expect(url).toHaveValue(other);
    await expect(page.getByText(L.keySet)).toBeVisible();
    await url.fill(STUB());
    await expect(confirm).not.toBeChecked();
    await expect(save).toBeDisabled();
    await key.fill(process.env.MV_E2E_STUB_KEY!);
    await expect(review).toHaveCount(0);
    await save.click();
    await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
    expect(posted[2]).toStrictEqual({ path: STUB(), reuse: undefined });
    expect(posted).toHaveLength(3);
    await probe.click();
    await expect(page.locator('.as-result')).toContainText(L.testOk('stub-notools', 'OK'));
  } finally {
    await ctx.close();
  }
});

async function confirmLocalKeyRemoval(page: Page) {
  await page.getByRole('button', { name: '저장된 키 지우기', exact: true }).click();
  const dialog = page.getByRole('alertdialog', { name: '저장된 사내 모델 키를 지우시겠습니까?' });
  await expect(dialog.getByRole('button', { name: '키 유지' })).toBeFocused();
  await dialog.getByRole('button', { name: '사내 모델 키 지우기', exact: true }).click();
}

test('도우미 설정이 바뀌면 이전 창에서 저장, 연결 시험과 키 삭제를 중단한다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const second = await ctx.newPage();
    const save = (p: Page) => p.getByRole('button', { name: '설정 저장', exact: true });
    const allow = (p: Page) => p.getByRole('checkbox', { name: /사진 파일명을 도우미 공급자/ });
    const steps = page.getByLabel('최대 단계 수');
    const model = (p: Page) => p.getByLabel('모델 이름', { exact: true });
    const remove = page.getByRole('button', { name: '저장된 키 지우기', exact: true });
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const conflict = page.getByRole('alert').filter({ hasText: '도우미 설정이 바뀌었습니다' });
    const refresh = conflict.getByRole('button', { name: '저장된 설정 다시 읽기', exact: true });
    const key = (p: Page) => p.getByLabel('키 (선택)', { exact: true });
    const expectBlocked = async (verb: string, action: () => Promise<void>) => {
      const denied = page.waitForResponse(
        (r) => r.url().includes('/assistant/settings') && r.request().method() === verb,
      );
      await action();
      expect((await denied).status()).toBe(412);
      await expect(conflict).toBeInViewport();
      await expect(refresh).toBeFocused();
      await expect(save(page)).toBeDisabled();
      await expect(probe).toBeDisabled();
      await expect(remove).toBeDisabled();
      await expect(page.locator('.as-result')).toBeEmpty();
    };
    const reload = async () => {
      await refresh.click();
      await expect(conflict).toBeHidden();
      await expect(probe).toBeEnabled();
    };
    await allow(page).check();
    await save(page).click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await second.goto('/admin/assistant');
    await expect(allow(second)).toBeChecked();
    const initial = await steps.inputValue();
    await steps.fill(initial === '19' ? '18' : '19');
    await key(page).fill(crypto.randomUUID());
    await allow(second).uncheck();
    await model(second).fill('stub-tools');
    await save(second).click();
    await expect(second.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await expectBlocked('PUT', () => save(page).click());
    await expect(steps).not.toHaveValue(initial);
    await expect.poll(async () => (await key(page).inputValue()) === '').toBe(false);
    await reload();
    await expect(steps).toHaveValue(initial);
    await expect.poll(async () => (await key(page).inputValue()) === '').toBe(true);
    await expect(allow(page)).not.toBeChecked();
    await expect(model(page)).toHaveValue('stub-tools');

    await model(second).fill('stub-notools');
    await save(second).click();
    await expect(second.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
    await expectBlocked('POST', () => probe.click());
    await reload();
    await expect(model(page)).toHaveValue('stub-notools');
    await probe.click();
    await expect(page.locator('.as-result')).toContainText(L.toolsNo);

    await second.reload();
    await key(second).fill(crypto.randomUUID());
    await save(second).click();
    await expect(second.getByText('설정과 키를 저장했습니다.')).toBeVisible();
    await expectBlocked('DELETE', () => confirmLocalKeyRemoval(page));
    await expect(page.getByText(L.keyRemoved)).toHaveCount(0);
    await expect(page.getByText(L.keyRemoveFailed)).toHaveCount(0);
    await reload();
    await expect(remove).toBeEnabled();
    await steps.fill('20');
    const deletes: string[] = [];
    page.on('request', (request) => {
      if (request.method() === 'DELETE' && request.url().includes('/assistant/settings/key'))
        deletes.push(request.method());
    });
    await remove.click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText('모든 사용자가 이 모델로 도우미를 사용할 수 없습니다.');
    await expect(dialog.getByRole('button', { name: '키 유지' })).toBeFocused();
    await capture(page, 'settings-local-key-removal');
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(page.getByText(L.keySet)).toBeVisible();
    await expect(steps).toHaveValue('20');
    expect(deletes).toEqual([]);
    await confirmLocalKeyRemoval(page);
    await expect(page.getByText(L.keyRemoved)).toBeVisible();
    expect(deletes).toEqual(['DELETE']);
    await expect(steps).toHaveValue('20');
    await steps.fill(initial);
    await key(page).fill(process.env.MV_E2E_STUB_KEY!);
    await save(page).click();
    await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
    await expect(page.getByText(L.keySet)).toBeVisible();
    await expect(page.getByText(L.keyRemoved)).toHaveCount(0);
    await probe.click();
    await expect(page.locator('.as-result')).toContainText(L.testOk('stub-notools', 'OK'));
  } finally {
    await ctx.close();
  }
});

test('도우미 설정을 확인할 수 없으면 저장, 연결 시험과 키 삭제를 반복하지 않는다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    await prepareReplyModel(page);
    const steps = page.getByLabel('최대 단계 수');
    const initial = await steps.inputValue();
    const updated = initial === '19' ? '20' : '19';
    const save = page.getByRole('button', { name: '설정 저장', exact: true });
    const probe = page.getByRole('button', { name: '연결 시험', exact: true });
    const remove = page.getByRole('button', { name: '저장된 키 지우기', exact: true });
    const config = '**/assistant/settings';
    const keyPath = /\/assistant\/settings\/key\?provider=local$/;
    const refresh = page.getByRole('button', { name: '저장된 설정 다시 읽기', exact: true });
    const alerts = page.getByRole('alert');
    const form = page.locator('.as-form');
    const missing = alerts.filter({ hasText: '도우미 설정을 확인할 수 없습니다.' });
    const blocked = async () => {
      await expect(refresh).toBeInViewport();
      await expect(refresh).toBeFocused();
      await expect(save).toBeDisabled();
      await expect(probe).toBeDisabled();
      await expect(remove).toBeDisabled();
      await expect(page.locator('.as-status')).toHaveCount(0);
      await expect(page.locator('.as-result')).toBeEmpty();
      await expect(form).not.toContainText('저장했습니다.');
      await expect(form).not.toContainText('지웠습니다.');
      await expect(form).not.toContainText(L.keyRemoveFailed);
      await expect(form).not.toContainText(L.keySet);
      await expect(form).not.toContainText(L.keyNotSet);
      await expect(form).toContainText(L.keyUnknown);
    };
    const reload = async (value: string) => {
      await refresh.click();
      await expect(refresh).toHaveCount(0);
      await expect(steps).toHaveValue(value);
      await expect(probe).toBeEnabled();
      await expect(save).toBeDisabled();
    };
    await steps.fill(updated);
    await page.route(
      config,
      async (route) => {
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        const second = await ctx.newPage();
        await second.goto('/admin/assistant');
        await expect(second.getByLabel('최대 단계 수')).toHaveValue(updated);
        await second.getByLabel('최대 단계 수').fill(initial);
        await second.getByRole('button', { name: '설정 저장', exact: true }).click();
        await expect(second.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
        await second.close();
        await route.fulfill({ response });
      },
      { times: 1 },
    );
    await save.click();
    await blocked();
    await expect(alerts).toContainText('도우미 설정이 바뀌었습니다.');
    await expect(steps).toHaveValue(updated);
    await reload(initial);

    const actions: string[] = [];
    await page.route('**/assistant/settings**', async (route) => {
      const method = route.request().method();
      if (method === 'GET') return route.continue();
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      actions.push(method);
      return route.abort('connectionreset');
    });
    await steps.fill(updated);
    await save.click();
    await blocked();
    await expect(missing).toContainText('다시 읽으면 작성 중인 내용');
    await reload(updated);
    await probe.click();
    await blocked();
    await expect(missing).toBeVisible();
    await reload(updated);
    await expect(page.locator('.as-status')).toContainText(L.toolsNo);
    await page.route(
      keyPath,
      (route) => route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }),
      { times: 1 },
    );
    await confirmLocalKeyRemoval(page);
    const storage = alerts.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
    await expect(storage).toBeInViewport();
    expect(await storage.evaluate((el) => el.getClientRects().length)).toBe(1);
    await expect(remove).toBeEnabled();
    await confirmLocalKeyRemoval(page);
    await blocked();
    await expect(missing).toBeVisible();
    await reload(updated);
    await expect(remove).toHaveCount(0);
    expect(actions).toEqual(['PUT', 'POST', 'DELETE']);
    await page.unroute('**/assistant/settings**');
    await prepareReplyModel(page);
    let writes = 0;
    const recovered = initial === '21' ? '22' : '21';
    await page.route(config, (route) => {
      if (route.request().method() === 'PUT') {
        writes++;
        return route.continue();
      }
      return route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } });
    });
    await steps.fill(recovered);
    await expect(save).toBeEnabled();
    await save.click();
    await expect(missing.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toBeInViewport();
    await expect(missing).toContainText('다시 읽으면 작성 중인 내용');
    await expect(refresh).toBeFocused();
    await expect(form).toHaveCount(0);
    await page.unroute(config);
    await reload(recovered);
    expect(writes).toBe(1);
    await prepareReplyModel(page);
    await steps.fill(initial);
    await expect(save).toBeEnabled();
    await save.click();
    await expect(page.getByText('설정을 저장했습니다.', { exact: true })).toBeVisible();
  } finally {
    await ctx.close();
  }
});

test('실행 기록 없는 완료 안내는 거절하고 격식에 맞지 않는 모델 답변과 질문은 원문으로 구분한다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await prepareReplyModel(page);
    await page.getByRole('button', { name: '연결 시험', exact: true }).click();
    await expect(page.locator('.as-result')).toContainText(L.toolsNo);
    await page.goto('/');
    const panel = await ask(page, '[근거 없는 완료] 사진 두 장을 삭제해 주십시오.');
    const final = panel.locator('.tl-card.final');
    await expect(final).toBeVisible({ timeout: 60000 });
    await expect(final).toContainText('요청한 작업은 실행하지 않았습니다.');
    await expect(final).toContainText(L.finalToolless);
    await expect(panel).not.toContainText('사진 두 장을 삭제했습니다.');
    await expect(panel.locator('.tl-step, [data-approval]')).toHaveCount(0);
    await ask(page, '[응답 줄바꿈] 검사 수를 요약하십시오.');
    const reply = final.locator('.tl-reply');
    await expect(reply).toContainText('확인할 사진이 8장입니다.');
    expect(await reply.innerText()).toBe(
      '검사 결과\n확인할 사진이 8장입니다.\n전체 18장 · 재검 8장',
    );
    await expect(final.locator('.tl-original')).toHaveCount(0);
    await ask(page, '[설명 말투] 프로젝트 만드는 방법을 알려 주십시오.');
    await expect(final).toContainText('모델 응답이 한국어 안내 형식에 맞지 않습니다.');
    const original = final.getByText('새 검사에서 프로젝트를 만들면 돼요.', { exact: true });
    await expect(original).toBeHidden();
    await final.getByText('모델 응답 원문', { exact: true }).click();
    await expect(original).toBeVisible();
    await saveLocal(page, 'stub-tools');
    await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
    await page.goto('/');
    await ask(page, '[실행 없는 변경] 자동 합격을 허용해 주십시오.');
    await expect(final).toContainText('요청한 작업은 실행하지 않았습니다.');
    await expect(panel).not.toContainText('자동 합격을 허용했습니다.');
    await expect(panel.locator('.tl-step, [data-approval]')).toHaveCount(0);
    await ask(page, '[질문 말투] 먼저 물어보십시오.');
    const question = panel.locator('[data-question]').last();
    await expect(question).toContainText('모델의 질문을 확인한 뒤 답변하십시오.');
    await expect(question.getByText('계속 진행할까요?', { exact: true })).toBeHidden();
    await expect(question.getByRole('textbox')).toHaveCount(0);
    await panel.locator('.ap-jump').click();
    await expect(question.getByText('모델 질문 원문', { exact: true })).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(question.getByRole('textbox')).toBeVisible();
    await expect(question.getByRole('button', { name: '답변 보내기' })).toBeInViewport({
      ratio: 1,
    });
    await expect(question.getByText('계속 진행할까요?', { exact: true })).toBeVisible();
    await question.getByRole('textbox').fill('설명만 하십시오.');
    await question.getByRole('button', { name: '답변 보내기', exact: true }).click();
    await expect(final).toContainText('답변을 받았습니다.');
    await expect(final).toContainText(L.readOnly);
    await expect(question).toContainText(L.modelQuestionHistory);
    await expect(question).toContainText('설명만 하십시오.');
    const problems: string[] = [];
    page.on('pageerror', (error) => problems.push(error.message));
    for (const marker of ['[형식 없는 질문]', '[빈 질문]']) {
      await ask(page, marker + ' 어떤 기준이 필요한지 물어보십시오.');
      await expect(panel.locator('.tl-item.ending')).toContainText(
        '도우미의 응답을 읽을 수 없습니다',
      );
      await expect(panel.locator('[data-question], [data-approval]')).toHaveCount(0);
      await expect(panel.getByLabel('도우미에게 요청')).toBeEnabled();
      await expect(page.locator('main h1').first()).toBeVisible();
    }
    await ask(page, '[실행 없는 질문] 먼저 확인하십시오.');
    await expect(panel.locator('.tl-item.ending')).toContainText(
      '요청한 작업은 실행하지 않았습니다',
    );
    await expect(panel.locator('[data-question], [data-approval]')).toHaveCount(0);
    await expect(panel).not.toContainText('자동 합격을 허용했습니다.');
    await ask(page, '[잘못된 마무리] 진행 상태를 알려 주십시오.');
    await expect(panel.locator('.tl-item.ending')).toContainText(
      L.errors.assistant_local_tool_format!,
    );
    await expect(panel.locator('.tl-step, [data-approval], .tl-card.final')).toHaveCount(0);
    await page.reload();
    await expect(page.locator('main h1').first()).toBeVisible();
    await expect(page.locator('.assistant-toggle')).toBeVisible();
    expect(problems).toEqual([]);
    await saveLocal(page, 'stub-notools');
    await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
  } finally {
    await ctx.close();
  }
});

test('도우미 이력은 다음 쪽과 연결 중단을 복구하고 원래 프로젝트에서만 다시 요청한다', async ({
  browser,
}) => {
  const { ctx, page } = await signIn(browser, 'admin', 1366);
  try {
    page.setDefaultTimeout(15000);
    await saveLocal(page, 'stub-tools');
    await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
    const headers = {
      'X-CSRF-Token': (await ctx.cookies()).find((c) => c.name === '__Host-mv-csrf')!.value,
      Origin: SERVER(),
    };
    const create = async (path: string, data: object) => {
      const result = await page.request.post('/api/v2' + path, { headers, data });
      expect(result.ok()).toBe(true);
      return ((await result.json()) as { id: string }).id;
    };
    const name = '이력 검사용 부품';
    const project = await create('/projects', { name, task: 'classification', normalLabel: 'OK' });
    for (let i = 1; i <= 11; i++) {
      const id = await create('/assistant/runs', {
        project,
        message: `예전 기록 ${i}번에서 사진 수를 확인하십시오.`,
      });
      await expect
        .poll(async () => {
          const view = await page.request.get('/api/v2/assistant/runs/' + id + '/events');
          return ((await view.json()) as { state: string }).state;
        })
        .toBe('done');
    }
    const path = '/p/' + project + '/operate/trends';
    const inquiry = '[잘못된 마무리] 이 프로젝트의 검사 상태를 확인하십시오.';
    await page.goto(path);
    const panel = await ask(page, inquiry);
    const ending = panel.locator('.tl-item.ending');
    await expect(ending).toContainText(L.errors.assistant_local_tool_format!);
    const calls: unknown[] = [];
    page.on('request', (req) => {
      if (req.method() === 'POST' && req.url().endsWith('/assistant/runs'))
        calls.push(req.postDataJSON());
    });
    await page.goto('/');
    const toggle = page.locator('.assistant-toggle');
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    const past = panel.locator('.ap-past');
    const open = async () => {
      await expect(past).toBeVisible();
      if (!(await past.evaluate((el) => (el as HTMLDetailsElement).open)))
        await past.locator('summary').click();
    };
    const list = '**/assistant/runs?*';
    await page.route(list, (r) => r.abort('connectionreset'));
    await open();
    await expect(past.getByRole('alert')).toContainText('지난 요청을 불러오지 못했습니다.');
    await expect(past.locator('.past-row')).toHaveCount(0);
    await page.unroute(list);
    await past.getByRole('button', { name: '다시 시도', exact: true }).click();
    const rows = past.locator('.past-row');
    await expect(rows).toHaveCount(8);
    await expect(rows.first()).toContainText(inquiry);
    await expect(rows.first()).toContainText(name);
    await expect(rows.first()).toContainText(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}/);
    await expect(rows.nth(1)).toContainText('응답 완료');
    await past.getByRole('button', { name: '다음 쪽', exact: true }).click();
    const earlier = rows.filter({ hasText: '예전 기록 1번' });
    await expect(earlier).toHaveCount(1);
    await earlier.click();
    await expect(panel.locator('.tl-card.final')).toBeInViewport();
    await expect(panel.locator('.ap-ask')).toContainText('예전 기록 1번');
    await open();
    await expect(earlier).toHaveAttribute('aria-current', 'true');
    await earlier.click();
    await expect(panel.locator('.tl-card.final')).toBeInViewport();
    await expect(panel).not.toContainText('요청을 접수하는 중입니다');
    await open();
    await past.getByRole('button', { name: '이전 쪽', exact: true }).click();
    await rows.filter({ hasText: inquiry }).click();
    await expect(ending).toBeInViewport();
    await expect(ending.getByRole('button', { name: '같은 요청 다시 보내기' })).toHaveCount(0);
    const original = ending.getByRole('link', {
      name: '원래 프로젝트 열기 · ' + name,
      exact: true,
    });
    await expect(original).toHaveAttribute('href', path);
    const input = panel.getByLabel('도우미에게 요청');
    await input.fill('대상을 옮기기 전에 작성한 문장입니다.');
    await original.click();
    await expect(page).toHaveURL(SERVER() + path);
    const prepare = ending.getByRole('button', { name: '요청 문구 불러오기', exact: true });
    await expect(prepare).toBeVisible();
    await expect(input).toHaveValue('대상을 옮기기 전에 작성한 문장입니다.');
    await expect(panel.getByRole('alert')).toContainText('대상 프로젝트가 바뀌었습니다.');
    await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeDisabled();
    await input.clear();
    await input.fill('작성 중인 새 요청입니다.');
    await prepare.click();
    await expect(input).toHaveValue('작성 중인 새 요청입니다.');
    await expect(panel.getByRole('alert')).toContainText(
      '작성 중인 내용과 첨부를 그대로 두었습니다.',
    );
    await input.clear();
    await prepare.click();
    await expect(input).toBeFocused();
    await expect(input).toHaveValue(inquiry);
    await expect(panel.locator('.cmp-recovered')).toContainText(name);
    await expect(panel.locator('.cmp-recovered')).toContainText('필요한 파일을 다시 첨부');
    expect(calls).toEqual([]);
    await expect(prepare).toBeInViewport({ ratio: 1 });
    await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeInViewport({
      ratio: 1,
    });
    const status = await page.request.get('/api/v2/assistant/status');
    expect(status.ok()).toBe(true);
    const expectedConnection = status.headers()['x-modu-assistant-connection'];
    expect(expectedConnection).toMatch(/^[a-f0-9]{64}$/);
    const receipt = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' && response.url().endsWith('/assistant/runs'),
    );
    const observed: string[] = [];
    page.on('response', async (response) => {
      if (!response.url().includes('/assistant/runs/') || !response.url().includes('/events?'))
        return;
      const view = (await response.json().catch(() => null)) as { state: string } | null;
      if (view?.state === 'failed') observed.push(new URL(response.url()).pathname);
    });
    await panel.getByRole('button', { name: '보내기', exact: true }).click();
    await expect
      .poll(() => calls)
      .toEqual([{ message: inquiry, project, handles: [], expectedConnection }]);
    const run = (await (await receipt).json()) as { id: string };
    await expect.poll(() => observed).toContain('/api/v2/assistant/runs/' + run.id + '/events');
    await expect(ending).toContainText(L.errors.assistant_local_tool_format!);
    await panel.getByRole('button', { name: '새 요청', exact: true }).click();
    await expect(ending).toHaveCount(0);
    await expect(input).toHaveValue('');
    await saveLocal(page, 'stub-notools');
    await expect(page.getByText('설정을 저장했습니다.')).toBeVisible();
  } finally {
    await ctx.close();
  }
});

test('구성원이 창을 연 뒤 설명 전용 모델로 바뀌면 새 연결을 확인하기 전에는 보내지 않는다', async ({
  browser,
}) => {
  const admin = await signIn(browser, 'admin');
  const configure = async (model: string, capability: string) => {
    const first = model === 'stub-tools';
    await saveLocal(admin.page, model, STUB(), first);
    const saved = first ? '설정과 키를 저장했습니다.' : '설정을 저장했습니다.';
    await expect(admin.page.getByText(saved)).toBeVisible();
    await admin.page.getByRole('button', { name: '연결 시험', exact: true }).click();
    await expect(admin.page.locator('.as-result')).toContainText(capability);
  };
  try {
    await configure('stub-tools', L.toolsYes);
    const { ctx, page } = await signIn(browser, 'member', 1366);
    try {
      await page.locator('.assistant-toggle').click();
      const panel = page.locator('[data-assistant-panel]');
      const notice = panel.getByRole('region', { name: L.providerLabel });
      await expect(notice).toContainText(L.panelLocal('stub-tools'));
      const input = panel.getByLabel('도우미에게 요청');
      const text = '프로젝트 목록은 어디에서 확인합니까?';
      await input.fill(text);
      const send = panel.getByRole('button', { name: '보내기', exact: true });
      let posts = 0;
      page.on('request', (r) => {
        if (r.method() === 'POST' && r.url().endsWith('/assistant/runs')) posts++;
      });
      const submit = async () => {
        const response = page.waitForResponse(
          (r) => r.request().method() === 'POST' && r.url().endsWith('/assistant/runs'),
        );
        await send.click();
        return (await response).status();
      };
      await configure('stub-notools', L.toolsNo);
      const received = () => statSync(process.env.MV_E2E_STUB_LOG!).size;
      const before = received();
      expect(await submit()).toBe(412);
      await expect(notice).toContainText(L.panelLocal('stub-notools'));
      await expect(notice).toContainText(L.panelToolless);
      await expect(panel).not.toContainText('도우미가 대신 진행합니다');
      await expect(panel).toContainText(L.providerChanged);
      const confirm = panel.getByRole('button', { name: L.confirmProvider });
      await expect(confirm).toBeInViewport({ ratio: 1 });
      await expect(send).toBeInViewport({ ratio: 1 });
      await expect(send).toBeDisabled();
      await input.press('Enter');
      await expect(input).toHaveValue(text);
      await capture(page, 'panel-changed');
      await confirm.click();
      await expect(send).toBeEnabled();
      expect(posts).toBe(1);
      expect(received()).toBe(before);
      expect(await submit()).toBe(202);
      await expect(panel.locator('.tl-card.final')).toContainText(L.finalToolless);
      expect(posts).toBe(2);
      expect(received()).toBeGreaterThan(before);
    } finally {
      await ctx.close();
    }
  } finally {
    await admin.ctx.close();
  }
});

test('구성원도 공급자를 보고, 모델 서버에 닿지 않으면 원인을 안내받는다', async ({ browser }) => {
  const admin = await signIn(browser, 'admin');
  try {
    await saveLocal(admin.page, 'stub-tools');
    await expect(admin.page.getByText('설정을 저장했습니다.')).toBeVisible();
    // 도구를 문장으로 흉내 내는 모델은 실패 이유를 알린다
    await saveLocal(admin.page, 'stub-texttool');
    await expect(admin.page.getByText('설정을 저장했습니다.')).toBeVisible();
    const panel = await ask(admin.page, '프로젝트 목록을 확인해 주십시오.');
    await expect(panel.locator('.tl-item.ending')).toContainText(
      L.errors.assistant_local_tool_format!,
      { timeout: 60_000 },
    );
    await capture(admin.page, 'panel-tool-format');
    // 닫힌 포트: 연결 시험과 실행 모두 같은 원인을 말한다
    const closed = new URL(STUB());
    closed.port = process.env.MV_E2E_STUB_CLOSED_PORT!;
    await saveLocal(admin.page, 'stub-tools', closed.href);
    await admin.page.getByRole('button', { name: '연결 시험', exact: true }).click();
    await expect(admin.page.locator('.as-result')).toContainText(
      L.errors.assistant_local_unreachable!,
    );
  } finally {
    await admin.ctx.close();
  }
  const member = await signIn(browser, 'member', 1366);
  try {
    const panel = await ask(member.page, '프로젝트 목록을 확인해 주십시오.');
    await expect(panel.getByRole('region', { name: L.providerLabel })).toContainText(
      L.panelLocal('stub-tools'),
    );
    const ending = panel.locator('.tl-item.ending');
    await expect(ending).toContainText(L.errors.assistant_local_unreachable!, { timeout: 60_000 });
    await expect(ending).toContainText(L.errorMember);
    await capture(member.page, 'panel-member-unreachable');
  } finally {
    await member.ctx.close();
  }
});

test('시험 모델 서버가 받은 요청에는 사진 자료가 없고 모두 키를 가졌다', () => {
  const rows = readFileSync(process.env.MV_E2E_STUB_LOG!, 'utf8')
    .trim()
    .split('\n')
    .map((l) => JSON.parse(l) as { authorized: boolean; imageData: boolean; host: string });
  expect(rows.length).toBeGreaterThan(6);
  expect(rows.every((r) => r.authorized)).toBe(true);
  expect(rows.some((r) => r.imageData)).toBe(false);
  expect(new Set(rows.map((r) => r.host))).toEqual(new Set([new URL(STUB()).host]));
});
