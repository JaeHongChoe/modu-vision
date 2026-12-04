import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/**
 * 사용 설명서(docs/manual)의 화면 그림을 가짜 어댑터의 합성 값으로 다시 찍는다.
 * 사진, 이름, 숫자는 모두 가짜 어댑터가 만든다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 이름별 PNG로 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' });

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

const h1 = (page: Page, text: string | RegExp) =>
  expect(page.getByRole('heading', { name: text, level: 1 })).toBeVisible();

async function shot(page: Page, name: string, target?: Locator) {
  // 알림은 3초 안에 사라진다. 머리글이 가운데에 끼지 않게 맨 위로 올린다.
  await page.waitForTimeout(3600);
  if (!target) await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  const file = join(OUT, `${name}.png`);
  if (target) await target.screenshot({ path: file });
  else {
    // 머리글을 포함한 쪽 전체 (너무 길면 1100px까지)
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.screenshot({
      path: file,
      fullPage: true,
      clip: { x: 0, y: 0, width: 1280, height: Math.min(height, 1100) },
    });
  }
}

/** 도구 메뉴에서 서랍을 연다 */
async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

async function pickYolo(page: Page) {
  const dir = mkdtempSync(join(tmpdir(), 'mv-manual-'));
  for (let i = 0; i < 8; i++) writeFileSync(join(dir, `f${i}.txt`), '0 0.5 0.5 0.2 0.2');
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 고르기' }).click();
  await (await chooser).setFiles(dir);
}

test('오늘, 새 검사, 샘플로 시작', async ({ page }) => {
  await page.goto('/?fake=fast');
  await h1(page, '오늘');
  await shot(page, 'today');
  const create = page.locator('.taskcard').first().locator('xpath=ancestor::section[1]');
  await shot(page, 'types', create);
});

test('분류: 사진과 이름표, 중복 사진 점검', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await h1(page, '사진과 이름표');
  await shot(page, 'photos');
  await page.locator('aside.side').scrollIntoViewIfNeeded();
  await shot(page, 'photos-checks', page.locator('aside.side'));
});

test('검출: 박스 편집과 이름표 가져오기', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  await shot(page, 'boxes');
  await openTool(page, '이름표 가져오기');
  await page.getByRole('radio', { name: 'YOLO', exact: true }).check({ force: true });
  await pickYolo(page);
  await page.getByRole('radio', { name: /확인한 이름표로 가져오기/ }).check({ force: true });
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByRole('group', { name: '미리보기 결과' })).toBeVisible();
  await shot(page, 'import', drawer);
  await drawer.getByRole('button', { name: '가져오기', exact: true }).click();
  await expect(drawer.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
  await shot(page, 'import-done', drawer);
});

test('분할: 마스크 편집', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^결함 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const stage = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(stage).toBeVisible({ timeout: 15_000 });
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  await shot(page, 'mask');
});

test('사전 박스', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await page.getByRole('button', { name: /사진과 이름표/ }).click();
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: '예산 계산', exact: true }).click();
  await expect(
    page.getByRole('button', { name: /^사전 박스 만들기 \(잘못된 박스 사진당 3개 이하 · 권장\)/ }),
  ).toBeVisible({ timeout: 20_000 });
  await shot(page, 'prelabel', page.locator('.prelabel-panel'));
});

test('도우미 승인 카드', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/?fake=fast&assistant=approval');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await h1(page, '사진과 이름표');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const panel = page.locator('[data-assistant-panel]');
  await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
  await expect(panel.getByRole('button', { name: /승인/ }).first()).toBeVisible({
    timeout: 20_000,
  });
  await shot(page, 'assistant', panel);
});

test('실시간 검사와 재검토 필요', async ({ page }) => {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await h1(page, '실시간 검사');
  await shot(page, 'live');
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  for (let i = 0; i < 2; i++) {
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await page
      .getByRole('heading', { level: 1, name: /^검사를 마쳤/ })
      .waitFor({ timeout: 30_000 });
    if (i === 0) await page.getByRole('button', { name: '← 검사 목록' }).click();
  }
  await page.getByRole('button', { name: /^9번 / }).click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  await shot(page, 'review-needed');
});

test('학습, 학습 중 편집, 결과, 다시 평가', async ({ page }) => {
  await page.goto('/p/recent-screw/train?fake=fast');
  await shot(page, 'train');
  await page.goto('/p/recent-screw/train');
  await page.getByRole('button', { name: '다시 학습' }).click();
  await expect(page.getByText(/학습 중에도 사진과 이름표를 고칠 수 있습니다/)).toBeVisible();
  await shot(page, 'train-running');
  await page.getByRole('link', { name: '사진과 이름표로 돌아가기' }).click();
  await page.getByRole('button', { name: '이름표 없는 사진 모두 선택' }).click();
  await page.getByRole('button', { name: '→ 양품' }).click();
  await expect(page.locator('.quiet-line')).toContainText('고친 사진 4장', { timeout: 12_000 });
  await shot(page, 'data-during-training');

  await page.goto('/p/recent-screw/result?fake=fast');
  await shot(page, 'team-result');
  await page.goto('/p/recent-screw/result?fake=fast&record=changed,partial');
  await expect(page.locator('.model-record')).toContainText('사진 3장');
  await page.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
  await expect(page.getByText('다시 평가했습니다.')).toBeVisible();
  await page.locator('details.record-history summary').click();
  await shot(page, 'result-reevaluated', page.locator('.model-record'));

  await page.goto('/p/recent-screw/train/advanced/settings?fake=fast');
  await shot(page, 'advanced');
});

test('샘플로 시작한 학습 화면과 결과', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page.locator('.guide-card')).toBeVisible();
  await shot(page, 'sample-train');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
  await shot(page, 'sample-result');
});

test('검토 대기와 한 장씩 확인, 맡은 확인', async ({ page }) => {
  await page.goto('/?fake=fast');
  await h1(page, '오늘');
  await shot(page, 'team-queue', page.locator('section.home-block').first());
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await shot(page, 'review');
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await h1(page, '프로젝트 설정');
  await shot(page, 'access');
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await page.getByRole('radio', { name: /^지정한 사람만/ }).check();
  await shot(page, 'access-preview');
});

test('관리 화면', async ({ page }) => {
  for (const [name, path, heading] of [
    ['folders', '/admin/folders?fake=fast', /감시 폴더/],
    ['gpu', '/admin/gpus?fake=fast', '서버 GPU'],
    ['storage', '/admin/storage?fake=fast', /저장 공간/],
    ['line', '/admin/line-keys?fake=fast', /라인 연동/],
    ['decisions', '/admin/decisions?fake=fast', /결정 기록/],
  ] as const) {
    await page.goto(path);
    await h1(page, heading);
    await shot(page, name);
  }
  await page.goto('/admin/storage?fake=fast');
  await h1(page, /저장 공간/);
  await page.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await shot(
    page,
    'retention',
    page.getByRole('radio', { name: '최근 모델만 남김' }).locator('xpath=ancestor::section[1]'),
  );
  await page.goto('/admin/line-keys?fake=fast');
  await page.getByLabel('수신 주소').fill('https://127.0.0.1:28445/acceptance');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: '127.0.0.1' })).toBeVisible();
  await shot(page, 'webhook', page.locator('[aria-labelledby="webhook-title"]'));
});

test('프로젝트 설정의 맡은 확인과 두 사람 확인, 맡은 항목의 목록', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await h1(page, '프로젝트 설정');
  const claims = page.locator('details.adv').filter({ hasText: '맡은 확인' });
  await claims.locator('summary').click();
  await expect(claims.getByRole('row').nth(1)).toContainText('민수');
  const second = page.locator('details.adv').filter({ hasText: '두 사람 확인' });
  await second.locator('summary').click();
  await shot(page, 'access-claims');

  await page.goto('/?fake=fast&role=labeller');
  await expect(page.locator('.queue-row').first()).toBeVisible();
  await page
    .locator('.queue-row')
    .first()
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await expect(page.locator('.claim-bar')).toBeVisible();
  await shot(page, 'review-claimed');
  await page.getByRole('link', { name: '모두비전 오늘' }).click();
  await expect(page.locator('.queue-row').first()).toContainText('내가 맡음');
  await shot(
    page,
    'queue-claimed',
    page.locator('.queue-row').first().locator('xpath=ancestor::section[1]'),
  );
});
