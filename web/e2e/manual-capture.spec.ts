import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from './confirm';
import { cleanHeight, insideShot } from './manual-crop';

/**
 * 사용 설명서(docs/manual)의 화면 그림을 가짜 어댑터의 합성 값으로 다시 찍는다.
 * 사진, 이름, 숫자는 모두 가짜 어댑터가 만든다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 이름별 PNG로 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({
  viewport: { width: 1280, height: 900 },
  colorScheme: process.env.MV_SHOT_THEME === 'dark' ? 'dark' : 'light',
});

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

const h1 = (page: Page, text: string | RegExp) =>
  expect(page.getByRole('heading', { name: text, level: 1 })).toBeVisible();

async function shot(page: Page, name: string, target?: Locator, most = 1100) {
  // 알림은 3초 안에 사라진다. 머리글이 가운데에 끼지 않게 맨 위로 올린다.
  await page.waitForTimeout(3600);
  if (!target) await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  const file = join(OUT, `${name}.png`);
  if (target) {
    // 카드보다 화면이 낮으면 위와 아래에 붙은 막대가 카드 가운데에 찍힌다. 찍는 동안만 감춘다.
    const bars = (visibility: string) =>
      page.evaluate((v) => {
        for (const bar of document.querySelectorAll<HTMLElement>('header.top, .footdock'))
          bar.style.visibility = v;
      }, visibility);
    await bars('hidden');
    await target.screenshot({ path: file });
    await bars('');
  } else {
    // 머리글을 포함한 쪽 전체 (너무 길면 most까지). 아래에 붙은 막대가 있으면 막대가 가운데에 끼지 않게 한 화면만 찍는다.
    // 너무 길면 글줄이나 표의 줄 사이에서 자른다.
    const docked = await page.evaluate(() =>
      document.querySelector('.footdock, .footbar, [data-bottom-bar]') ? window.innerHeight : 0,
    );
    const height = docked || (await cleanHeight(page, most));
    await page.screenshot({
      path: file,
      fullPage: true,
      clip: { x: 0, y: 0, width: page.viewportSize()!.width, height: Math.min(height, most) },
    });
  }
}

/** 도구 메뉴에서 서랍을 연다 */
async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

async function pickYolo(page: Page) {
  // 화면에 고른 폴더의 이름이 나온다
  const dir = join(mkdtempSync(join(tmpdir(), 'mv-manual-')), '이름표 자료');
  mkdirSync(dir);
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
  // 창 안에서 넘기는 내용이 다 들어가는 높이
  const more = await drawer.evaluate((el) =>
    Math.max(
      0,
      ...[el, ...el.querySelectorAll('*')].map((e) =>
        /auto|scroll/.test(getComputedStyle(e).overflowY) ? e.scrollHeight - e.clientHeight : 0,
      ),
    ),
  );
  await page.setViewportSize({ width: 1280, height: 900 + more });
  await shot(page, 'import', drawer);
  await page.setViewportSize({ width: 1280, height: 900 });
  await drawer.getByRole('button', { name: '가져오기', exact: true }).click();
  await expect(drawer.getByRole('status', { name: '가져오기를 마쳤습니다' })).toBeVisible();
  await shot(page, 'import-done', drawer);
});

test('사진 보기: 400%로 키우고 밝기·대비를 연 박스 편집기', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  const stage = page.locator('.zs').first();
  await expect(stage.locator('.zs-viewport')).toBeVisible();
  await page.keyboard.press('Shift+0');
  for (let i = 0; i < 4; i++) await page.keyboard.press('+');
  await expect(stage.locator('.zs-viewport')).toHaveAttribute('data-zoom', '4.0000');
  await stage.getByRole('button', { name: '밝기·대비' }).click();
  await stage.getByRole('slider', { name: /^밝기/ }).fill('130');
  // 가운데 단추로 끌어 사진 아래쪽의 긁힘을 화면 가운데로 옮긴다
  const box = (await stage.locator('.zs-viewport').boundingBox())!;
  for (let i = 0; i < 2; i++) {
    await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.8);
    await page.mouse.down({ button: 'middle' });
    await page.mouse.move(box.x + box.width * 0.55 - 44, box.y + box.height * 0.8 - 274, {
      steps: 8,
    });
    await page.mouse.up({ button: 'middle' });
  }
  await page.mouse.move(box.x + box.width * 0.45, box.y + box.height * 0.5);
  await stage.scrollIntoViewIfNeeded();
  await shot(page, 'viewer', stage);
});

test('단축키 목록: 박스 편집기에서 ?', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  await expect(page.locator('.zs-viewport')).toBeVisible();
  await page.keyboard.press('?');
  const sheet = page.getByRole('dialog', { name: '단축키' });
  await expect(sheet).toBeVisible();
  await shot(page, 'shortcuts', sheet);
});

test('분할: 마스크 편집', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const stage = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(stage).toBeVisible({ timeout: 15_000 });
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  await shot(page, 'mask');
});

test.describe('편집기: 1367×768에서 도우미 창을 열어 양옆 칸이 접힌 마스크 편집기', () => {
  test.use({ viewport: { width: 1367, height: 768 } });
  test('편집기: 접힌 양옆 칸', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
    await page.goto('/?fake=fast&assistant=idle');
    await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
    await page
      .locator('#main')
      .getByRole('button', { name: '프로젝트 만들기', exact: true })
      .click();
    await h1(page, '사진과 이름표');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    const stage = page.getByRole('application', { name: /마스크 편집 영역/ });
    await expect(stage).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
    await expect(page.locator('.det')).toHaveAttribute('data-side', 'closed');
    await page.waitForTimeout(3600);
    await page.screenshot({ path: join(OUT, 'editor-compact.png') });
  });
});

test('라벨링 보조: 비슷한 곳 초안과 한꺼번에 확인', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('mv.drafts.auto.recent-bracket', 'off'));
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: 'IMG_001.jpg, 확인됨' }).click();
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  await page.locator('.stage button.box:not(.proposal)').first().click();
  await bar.locator('summary', { hasText: '찾을 범위' }).click();
  await bar.getByRole('radio', { name: '이 사진과 다음 10장' }).check();
  await bar.locator('summary', { hasText: '찾을 범위' }).click();
  await bar.getByRole('button', { name: /비슷한 곳 찾기/ }).click();
  await expect(bar.getByText(/사진 \d+장에서 초안 \d+개를 만들었습니다./)).toBeVisible();
  // 편집기가 창보다 길어 머리글이 위를 덮지 않게 이 그림에서만 머리글을 붙이지 않는다
  await page.addStyleTag({ content: 'header.top { position: static !important; }' });
  // 초안 목록과 모두 채택 단추는 옆 칸에 있다: 사진 칸과 옆 칸을 함께 찍는다.
  await shot(page, 'drafts', page.locator('.det'));
  await bar.getByRole('button', { name: /초안 한꺼번에 확인/ }).click();
  const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
  await expect(drawer.locator('.draft-card').first()).toBeVisible();
  await drawer.locator('.draft-card-list input[type=checkbox]').first().uncheck();
  await shot(page, 'drafts-review', drawer);
});

test('사전 박스', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await page.getByRole('button', { name: /사진과 이름표/ }).click();
  await h1(page, '사진과 이름표');
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  await expect(
    page.getByRole('button', {
      name: /^사전 박스 만들기 \(잘못된 박스 사진당 평균 3개 이하 · 권장\)/,
    }),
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
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await h1(page, '실시간 검사');
  await shot(page, 'live');
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  for (let i = 0; i < 2; i++) {
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await page
      .getByRole('heading', { level: 1, name: /^(검사를 마쳤|자동 검사 후 다시 판정할)/ })
      .waitFor({ timeout: 30_000 });
    if (i === 0) await page.getByRole('button', { name: '검사 목록', exact: true }).click();
  }
  await page.getByRole('button', { name: /^9번 / }).click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  // 넓은 창에서는 옆 칸이 안에서 스크롤해 글이 잘린다. 위아래로 쌓이는 폭에서 쪽 전체를 찍는다.
  await page.setViewportSize({ width: 1040, height: 1000 });
  await expect(page.getByRole('button', { name: '이전 검사 열기' })).toBeVisible();
  await shot(page, 'review-needed', undefined, 2000);
});

test('학습, 학습 중 편집, 결과, 다시 평가', async ({ page }) => {
  await page.goto('/p/recent-screw/train?fake=fast');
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
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await expect(page.locator('.model-record')).toContainText('사진 3장');
  await page.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
  await expect(page.getByText('다시 평가했습니다.')).toBeVisible();
  await page.locator('details.record-history summary').click();
  await shot(page, 'result-reevaluated', page.locator('.model-record'));

  await page.goto('/p/recent-screw/operate/model?fake=fast&record=none');
  const pick = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await pick.nth(0).check();
  await pick.nth(1).check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  const photosSection = page.getByRole('region', { name: '사진별 비교' });
  await expect(photosSection).toBeVisible();
  // 긴 표를 찍을 때 고정 머리글과 탭이 표 위에 겹치지 않게 한다
  await page.evaluate(() => {
    for (const el of document.querySelectorAll<HTMLElement>('body *')) {
      if (['sticky', 'fixed'].includes(getComputedStyle(el).position)) el.style.position = 'static';
    }
  });
  await shot(page, 'compare-photos', photosSection);

  await page.goto('/p/recent-screw/train/advanced/settings?fake=fast');
  await shot(page, 'advanced');
});

test('판정 기준과 점수 분포', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  const card = page.getByTestId('threshold-preview');
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  await card.getByRole('button', { name: /검증 경계/ }).click();
  await expect(card.getByTestId('tp-value')).toHaveText('67%');
  // 포인터 설명이 그림에 남지 않게 치우고, 붙어 있는 머리글이 카드를 덮지 않게 숨긴 뒤 쪽 전체에서 카드만 자른다
  await page.mouse.move(0, 0);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.addStyleTag({ content: 'header.top { visibility: hidden !important; }' });
  await page.waitForTimeout(3600);
  const box = await card.evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height };
  });
  await page.screenshot({ path: join(OUT, 'threshold-preview.png'), fullPage: true, clip: box });
});

test('학습 곡선과 한 장 처리 시간', async ({ page }) => {
  test.setTimeout(120_000);
  // 종류 분류를 빠르게 학습한 뒤 학습 화면의 곡선 칸 (회차마다 손실과 검증 점수)
  await page.goto('/p/recent-parts/train');
  await page.locator('#main').getByText('학습 방식').click();
  await page.locator('#main .seg label', { hasText: '빠르게' }).click();
  await page.locator('#main').getByRole('button', { name: '학습 시작' }).click();
  await expect(page).toHaveURL(/\/result/, { timeout: 60_000 });
  await page
    .getByRole('navigation', { name: /단계/ })
    .getByRole('button', { name: '학습' })
    .click();
  const curves = page
    .locator('#main .curves-panel')
    .filter({ has: page.getByRole('heading', { name: '학습 곡선' }) });
  await expect(curves.getByTestId('curve-progress')).toHaveText('30회 중 30회 기록');
  await shot(page, 'train-curves', curves);

  // 모델 목록의 한 장 처리 칸과 기록 칸 (잰 장치·사진 크기·잰 사진 수)
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  const models = page.getByRole('table', { name: '완료한 모델' });
  await models.getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(page.getByTestId('model-timing')).toContainText('중앙값');
  await shot(page, 'model-timing', page.getByTestId('model-timing'));
});

test('사전 학습 파일이 없는 검출 학습, 낮은 검출 결과, 자동 합격 카드, 운영 현황', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  await expect(page.getByText('사전 학습 없이 처음부터 학습합니다')).toBeVisible();
  await shot(page, 'train');
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-poor');
  await expect(page.getByTestId('decision-strip')).toContainText('놓쳤습니다');
  await shot(page, 'result-weak');
  await page.goto('/p/recent-screw/operate?fake=fast&record=today');
  await h1(page, '운영 현황');
  await expect(page.getByRole('heading', { name: '오늘 검사' })).toBeVisible();
  await shot(page, 'operate');
});

test('검출 오판정 사진 격자와 운영 모델 지정 창', async ({ page }) => {
  await page.goto('/p/sample-detection/result?fake=fast&record=dense-scratch');
  const grid = page.getByTestId('detection-mistakes');
  await expect(grid.locator('.dm-tile')).toHaveCount(3);
  await page.mouse.move(0, 0);
  await shot(page, 'result-mistakes', grid);
  await page.goto('/p/recent-screw/operate/model?fake=fast');
  await page
    .getByRole('table', { name: '완료한 모델' })
    .getByRole('button', { name: '운영 모델로 지정…' })
    .first()
    .click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByTestId('designation-daily')).toBeVisible();
  await page.waitForTimeout(400);
  await insideShot(page, dialog, join(OUT, 'designate.png'));
});

test('운영 추이', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&days=30&field=closed-release');
  await h1(page, '운영 추이');
  await expect(page.getByRole('group', { name: /^확정분 수율\./ })).toBeVisible();
  await shot(page, 'trends');
});

test('샘플로 시작한 학습 화면과 결과', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await h1(page, '사진과 이름표');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page.locator('.guide-card')).toHaveCount(1);
  await shot(page, 'sample-train');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
  await shot(page, 'sample-result');
});

test('검토 대기와 한 장씩 확인, 맡은 확인', async ({ page }) => {
  await page.goto('/?fake=fast');
  await h1(page, '오늘');
  await shot(page, 'team-queue', page.locator('section.home-block').first());
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await shot(page, 'review');
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await h1(page, '프로젝트 설정');
  await shot(page, 'access', page.locator('#project-access'));
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await page.getByRole('radio', { name: /^지정한 사람만/ }).check();
  await shot(page, 'access-preview', page.locator('#project-access'));
});

test('검사 사진의 두 사람 확인과 판정별 복사', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 판정별 복사를 마친 줄
  await page.locator('summary', { hasText: '판정별 폴더로 복사 · 보관' }).click();
  await page.getByLabel('판정별 복사 폴더').selectOption('검사 보관');
  await page.getByRole('button', { name: '복사', exact: true }).click();
  const outputs = page.locator('.outputs');
  await expect(outputs.getByRole('status')).toContainText('판정별 복사를 마쳤습니다');
  await shot(page, 'copy-done', outputs);
  // 첫 확인 세 장을 불합격으로 확정하고 두 사람 확인을 연다
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  for (let i = 0; i < 3; i++) {
    await expect(reject).toBeEnabled();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText('기록했습니다');
  }
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
  await page
    .locator('.queue-row', { hasText: '두 사람 확인' })
    .first()
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await h1(page, '두 사람 확인');
  await expect(page.getByLabel('두 사람 확인 위치')).toHaveText('1번째 · 남은 3장');
  // 옆 칸의 안내가 확정 단추 위에서 잘리지 않는 높이
  await page.setViewportSize({ width: 1280, height: 1040 });
  await shot(page, 'second-check');
});

test('검사 작업자 안내: 한 장씩 확인과 다시 묻는 합격', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 30_000 });
  // 옆 칸의 이유와 확정 단추가 한 화면에 나오는 높이
  await page.setViewportSize({ width: 1280, height: 1040 });
  // 모델이 불량으로 본 사진: 합격을 누르면 한 번 더 묻는다
  const opinion = page.locator('.review .review-opinion dd').first();
  for (let i = 0; i < 40; i++) {
    await page.locator('.review[data-confirm-photo]').waitFor();
    if ((await opinion.count()) && (await opinion.innerText()).startsWith('불량')) break;
    await page.keyboard.press(']');
  }
  await expect(opinion).toHaveText(/^불량/);
  await shot(page, 'inspector-review');
  await confirmKey(page, 'p');
  await expect(page.locator('.review .decide-armed')).toContainText('Enter 키를 누르거나');
  await shot(page, 'inspector-pass-again', page.locator('.review-side'));
});

test('관리 화면', async ({ page }) => {
  for (const [name, path, heading] of [
    ['admin-summary', '/admin?fake=fast&record=team-backups', '관리 요약'],
    ['pretrained', '/admin/pretrained?fake=fast', '사전 학습 파일'],
    ['folders', '/admin/folders?fake=fast', /서버 폴더/],
    ['gpu', '/admin/gpus?fake=fast', '서버 GPU'],
    ['storage', '/admin/storage?fake=fast', /저장 공간/],
    ['line', '/admin/line-keys?fake=fast', '통보 설정'],
    ['decisions', '/admin/decisions?fake=fast&record=closed-release', /결정 기록/],
  ] as const) {
    // 결정 기록의 표는 좁은 창에서 시각과 판정이 잘린다
    await page.setViewportSize({ width: name === 'decisions' ? 1920 : 1280, height: 900 });
    await page.goto(path);
    await h1(page, heading);
    if (name === 'folders') {
      await page.getByLabel('판정별 복사 폴더 경로 (선택)').fill('/srv/modu/line/sorted');
      await page.getByLabel('판정별 복사 폴더 표시 이름 (선택)').fill('판정 보관');
    }
    await shot(page, name);
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/admin/storage?fake=fast&record=team-backups#backup-title');
  await h1(page, /저장 공간/);
  await shot(page, 'backups', page.getByRole('region', { name: '백업' }).locator('.card').first());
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
  // 메일 알림: 주소는 예약된 시험용 도메인으로 실행할 때 만든다
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  await mail
    .getByLabel('받을 주소')
    .fill(['quality-shift', 'line-lead'].map((n) => [n, 'plant.test'].join('@')).join('\n'));
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await expect(mail.getByRole('table')).toContainText('전송함');
  // 카드가 머리글 아래로 스크롤되어 가려지지 않도록 쪽 전체가 들어가는 높이에서 찍는다
  await page.setViewportSize({ width: 1280, height: 2400 });
  await shot(page, 'alert-mail', mail);
});

test('프로젝트 설정의 맡은 확인과 두 사람 확인, 맡은 항목의 목록', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  await h1(page, '프로젝트 설정');
  const claims = page.locator('details.adv').filter({ hasText: '맡은 확인' });
  await claims.locator('summary').click();
  await expect(claims.getByRole('row').nth(1)).toContainText('민수');
  const second = page.locator('details.adv').filter({ hasText: '두 사람 확인' });
  await second.locator('summary').click();
  await shot(page, 'access-claims', claims);

  await page.goto('/?fake=fast&role=labeller');
  await expect(page.locator('.queue-row').first()).toBeVisible();
  await page
    .locator('.queue-row')
    .first()
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await expect(page.locator('.claim-bar')).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 1040 });
  await shot(page, 'review-claimed');
  await page.getByRole('link', { name: '모두비전 오늘' }).click();
  await expect(page.locator('.queue-row').first()).toContainText('내가 맡음');
  await shot(
    page,
    'queue-claimed',
    page.locator('.queue-row').first().locator('xpath=ancestor::section[1]'),
  );
});

test('이름표 품질: 독립 표시, 반려 사유, 불량 정의서, 일치 점수, 사람별 작업량', async ({
  page,
}) => {
  // 박스 두 사람 확인: 먼저 박스를 가린 채 그리고 제출한 뒤
  await page.goto('/?fake=fast&role=manager&review=second');
  await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
  await page
    .locator('.queue-row', { hasText: '브래킷 찍힘 검출' })
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await page.locator('.db-panel summary', { hasText: '찍힘' }).click();
  await page.keyboard.press('2');
  const canvas = (await page.getByTestId('label-canvas').boundingBox())!;
  await page.mouse.move(canvas.x + canvas.width * 0.55, canvas.y + canvas.height * 0.55);
  await page.mouse.down();
  await page.mouse.move(canvas.x + canvas.width * 0.68, canvas.y + canvas.height * 0.7, {
    steps: 6,
  });
  await page.mouse.up();
  await page.getByRole('button', { name: '내 표시 제출' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
  await expect(page.locator('.lq-table')).toBeVisible();
  await shot(page, 'label-check');

  // 이름표 두 사람 확인: 반려 사유
  await page.goto('/?fake=fast&role=manager&review=second');
  await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
  await page
    .locator('.queue-row', { hasText: '2라인 나사 검사' })
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await page.getByRole('radio', { name: '불량', exact: true }).check();
  await page.getByRole('button', { name: '내 이름표 제출' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
  const bar = page.locator('.claim-bar');
  await bar.getByRole('button', { name: '반려…' }).click();
  await bar.getByLabel('의견').fill('녹 자국은 정의서의 불량 예와 같습니다.');
  await shot(page, 'label-reject', bar);

  // 담당자 화면: 불량 정의서, 일치 점수, 사람별 작업량
  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=manager');
  await h1(page, '이름표 품질');
  await shot(page, 'defect-book');
  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=manager&view=agreement');
  await expect(page.locator('#main table').first()).toBeVisible();
  await shot(page, 'label-agreement');
  await page.goto('/p/recent-bracket/label-quality?fake=fast&role=manager&view=people');
  await expect(page.getByRole('row', { name: /민수/ })).toBeVisible();
  await shot(page, 'label-people');
});

test('검사 실행 가속', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=stale');
  await h1(page, '검사 실행 가속');
  await shot(page, 'acceleration');
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=refuse');
  await h1(page, '검사 실행 가속');
  await page
    .getByRole('table', { name: '이 서버에서 측정할 수 있는 실행 방식' })
    .getByRole('row')
    .filter({ hasText: 'OpenVINO' })
    .getByRole('button', { name: '동등성 확인' })
    .click();
  const report = page.locator('[aria-labelledby="accel-report"]');
  await expect(report.locator('[data-state]')).toHaveText('기준 미충족', { timeout: 20_000 });
  // 긴 카드를 찍을 때 고정 머리글이 카드 위에 겹치지 않게 한다
  await page.evaluate(() => {
    for (const el of document.querySelectorAll<HTMLElement>('body *')) {
      if (['sticky', 'fixed'].includes(getComputedStyle(el).position)) el.style.position = 'static';
    }
  });
  await shot(page, 'acceleration-refused', report);
});
