import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { chooseTask } from './home';

// 학습 실패·중지, 쓸 수 없는 GPU, 불량 위치 검출의 한계 안내, 선택 막대 (서비스 준비 감사 B3·S3·B6).
// 가짜 어댑터 위에서 돈다. MV_CAPTURE_DIR을 주면 화면을 그 폴더(저장소 밖)에 남긴다.

const CAPTURE = process.env.MV_CAPTURE_DIR;

async function capture(page: Page, name: string, fullPage = true) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: join(CAPTURE, `fake-${name}.png`), fullPage });
}

test('학습이 도중에 끝나면 학습 화면과 오늘 화면이 실패 시각·까닭·이전 모델·다시 학습을 보인다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/p/recent-screw/train?fake=fast,train-fail');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습된 모델이 있습니다');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();

  // 학습 화면: 실패 제목, 한국어 까닭과 할 일, 이전 모델이 계속 쓰인다는 말, 다시 학습
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습에 실패했습니다', {
    timeout: 30_000,
  });
  const main = page.locator('#main');
  const note = main.locator('.training-note');
  await expect(note.getByText(/학습 프로세스가 결과를 남기기 전에 끝났습니다\./)).toBeVisible();
  await expect(note.getByText(/이전에 만든 모델을 계속 사용합니다/)).toBeVisible();
  await expect(note).toContainText('직접 지정하기 전까지 운영 모델은 바뀌지 않습니다');
  await expect(main.getByText(/^실패 시각 \d{4}-\d{2}-\d{2} \d{2}:\d{2}/)).toBeVisible();
  await expect(note.getByText(/Owned worker/)).toBeHidden(); // 원문은 접힘 안 (관리자용)
  await note.getByText('자세한 내용 (관리자용)').click();
  await expect(note.getByText(/Owned worker exited/)).toBeVisible();
  await expect(main.getByRole('button', { name: '다시 학습', exact: true })).toBeEnabled();
  const history = main.locator('.training-history');
  await expect(history.getByRole('heading', { name: '학습 기록' })).toBeVisible();
  await expect(history.locator('tbody tr').first()).toContainText('자동 학습');
  await expect(history.locator('tbody tr').first()).toContainText('실패');
  await expect(history.getByRole('columnheader', { name: '걸린 시간 (분:초)' })).toBeVisible();
  await expect(history.locator('tbody tr').first().locator('td').nth(3)).toHaveText(/^\d+:\d\d$/);
  // 팀에서 시작한 사람의 표시 이름과 긴 로그인 아이디가 함께 와도 표 안에 모두 보인다.
  const wrap = history.locator('.table-wrap');
  const overflow = await wrap.evaluate((area) => {
    const cell = area.querySelector('tbody tr td:last-child')!;
    const original = cell.textContent;
    try {
      cell.textContent = '검사 품질 담당자 (' + 'A'.repeat(64) + ')';
      return area.scrollWidth - area.clientWidth;
    } finally {
      cell.textContent = original;
    }
  });
  expect(overflow).toBeLessThanOrEqual(1);
  await capture(page, 'train-failed');

  // 오늘 화면: 실패한 프로젝트를 따로 적고, 이어하기 줄은 "모델 완성"이라 하지 않는다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  const block = main.locator('section[aria-labelledby="home-training"]');
  await expect(block).toContainText('2라인 나사 검사 · 학습 실패');
  await expect(block).toContainText('학습 프로세스가 결과를 남기기 전에 끝났습니다.');
  await expect(block).toContainText('이전에 만든 모델을 계속 사용합니다');
  await expect(block).toContainText('직접 지정하기 전까지 운영 모델은 바뀌지 않습니다');
  // 재검 목록에 이미 나온 프로젝트는 이어하기에서 접혀 있다: 모두 보기를 펼쳐 확인한다
  const row = main.locator('.recent-row', { hasText: '2라인 나사 검사' });
  const resume = main.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  if ((await row.count()) === 0)
    await resume.getByRole('button', { name: /^프로젝트 모두 보기/ }).click();
  await expect(row).toBeVisible();
  await expect(row).toContainText('마지막 학습 실패');
  await capture(page, 'home-failed');
  await block.getByRole('button', { name: /학습 화면 열기/ }).click();
  await expect(page).toHaveURL(/\/p\/recent-screw\/train/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/실패/);
});

test('설정된 GPU를 쓸 수 없으면 오늘·GPU·학습 화면이 같은 문장으로 알리고 학습을 시작하지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/?fake=fast,gpu-off');
  const sentence = '서버가 설정된 GPU를 쓸 수 없어 학습을 시작할 수 없습니다.';
  const main = page.locator('#main');
  await expect(main.getByText('학습 장치(GPU)를 쓸 수 없습니다')).toBeVisible();
  await expect(main.getByText(sentence)).toBeVisible();
  await capture(page, 'home-gpu-off');

  await main.getByRole('link', { name: 'GPU 화면 열기' }).first().click();
  await expect(page).toHaveURL(/\/admin\/gpus/);
  await expect(main.getByText(sentence)).toBeVisible();
  await expect(main.getByText(/서버 설정: cuda · 학습 환경에서 보이는 GPU 0개/)).toBeVisible();
  await capture(page, 'gpu-off');

  await page.goto('/p/recent-parts/train?fake=fast,gpu-off');
  await expect(main.getByText(sentence)).toBeVisible();
  await expect(main.getByRole('button', { name: '학습 시작', exact: true })).toBeDisabled();
  await capture(page, 'train-gpu-off');
});

test('학습 시작 화면은 승인된 파일이 필요하다는 것과 이 서버에 있는지를 함께 말한다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const main = page.locator('#main');
  const file = main.locator('.location-notice .notice-figures > div').first();
  await page.goto('/p/recent-bracket/train?fake=fast');
  await expect(file).toContainText('운영 시 승인된 파일 필요');
  await expect(file).toContainText('승인된 파일 있음');
  await expect(file).not.toHaveClass(/is-short/);
  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  await expect(file).toContainText('설치되지 않음');
  await expect(file).toHaveClass(/is-short/);

  // 영역 분할: 파일이 있으면 같은 안내가, 없으면 까닭과 할 일을 말하는 경고가 보인다
  const segmentation = main.getByTestId('segmentation-pretrained');
  await page.goto('/p/sample-segmentation/train?fake=fast&record=dense-moderate');
  await expect(segmentation).toContainText('운영 검사에는 승인된 사전 학습 파일이 필요합니다');
  await expect(segmentation).toContainText('이 서버의 영역 분할용 파일: 승인된 파일 있음');
  await page.goto('/p/sample-segmentation/train?fake=fast,no-pretrained&record=dense-moderate');
  await expect(main.getByText('사전 학습 없이 처음부터 학습합니다')).toBeVisible();
  await expect(segmentation).toHaveCount(0);
});

test('불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/?fake=fast,no-pretrained');
  const main = page.locator('#main');
  await expect(
    main.locator('.taskcard', { hasText: '불량 위치 검출' }).locator('.limit'),
  ).toHaveText(
    '운영 검사에는 승인된 사전 학습 파일이 필요합니다.불량 종류마다 사진 100장이 시작점',
  );
  await expect(
    main.locator('.taskcard', { hasText: '불량 영역 분할' }).locator('.limit'),
  ).toHaveText('운영 검사에는 승인된 사전 학습 파일이 필요합니다.');
  await chooseTask(page, '불량 위치 검출');
  const notice = main.locator('.location-notice');
  await expect(notice).toContainText('승인된 사전 학습 파일');
  await expect(notice.locator('dd').nth(1)).toContainText('사진 100장이 시작점');
  await expect(notice).toContainText('불량 종류마다 그 불량이 찍힌 사진을 100장 이상');
  await expect(notice).toContainText('운영 사용을 막고');
  await expect(notice.locator('dd').last()).toHaveText('시험·운영 검사 시작 불가');
  await expect(notice).toContainText('시험 불량 사진 120장 중 3장');
  await expect(notice).toContainText(
    '불량 사진 800장으로 학습한 모델도 시험 불량 사진 120장 중 12~23장',
  );
  await expect(notice).toContainText('합격으로 본 사진은 모두 사람이 확인');
  await expect(notice).toContainText(
    '800장을 이름표 하나로 학습했을 때는 시험 불량 사진 120장 중 3~6장',
  );
  // 만들기 전에 승인된 파일이 없다고 경고하고 등록 화면으로 가는 길을 준다
  const warning = main.getByTestId('pretrained-create-warning');
  await expect(warning).toContainText('사전 학습 파일 · 설치되지 않음');
  await expect(main.getByText(/설치되지 않음/)).toHaveCount(1);
  await expect(warning.getByRole('link', { name: '사전 학습 파일 등록' })).toHaveAttribute(
    'href',
    '/admin/pretrained',
  );
  await capture(page, 'home-location');

  await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
  await expect(main.locator('.location-notice')).toBeVisible();
  await expect(main.getByText('사전 학습 없이 처음부터 학습합니다')).toBeVisible();
  await expect(
    main.getByText('승인된 사전 학습 파일이 서버에 없어 처음부터 학습합니다.', {
      exact: false,
    }),
  ).toBeVisible();
  // 막다른 안내가 아니다: 관리자는 승인 화면으로 바로 간다
  await expect(main.getByRole('link', { name: '사전 학습 파일 등록' })).toHaveAttribute(
    'href',
    '/admin/pretrained',
  );
  await expect(main.getByText(/VisA/)).toHaveCount(0);
  // 운영에 지정할 수 없는 모델이 되므로, 확인 상자를 누르기 전에는 시작할 수 없다
  const start = main.getByRole('button', { name: '학습 시작', exact: true });
  await expect(start).toBeDisabled();
  await main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ }).check();
  await expect(start).toBeEnabled();
  await capture(page, 'train-location');
  // 1366×768 노트북의 브라우저가 화면에 남기는 높이는 650px 남짓이다
  for (const size of [
    { width: 1366, height: 768 },
    { width: 1366, height: 650 },
    { width: 1280, height: 720 },
  ]) {
    await page.setViewportSize(size);
    await expect(main.getByRole('button', { name: '학습 시작', exact: true })).toBeInViewport({
      ratio: 1,
    });
    await expect(
      main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ }),
    ).toBeInViewport({ ratio: 1 });
  }
});

test('학습 시작 단추와 확인란은 안내가 얼마나 길어도 함께 화면 안에 있다', async ({ page }) => {
  const main = page.locator('#main');
  const start = main.getByRole('button', { name: '학습 시작', exact: true });
  const confirm = main.getByRole('checkbox', { name: /운영에 지정할 수 없는 모델임을 알고/ });
  /** 온전히 창 안에 있고 다른 것에 덮이지 않았다 */
  const reachable = async (...targets: Locator[]) => {
    for (const target of targets) {
      await expect(target).toBeInViewport({ ratio: 1 });
      expect(
        await target.evaluate((node) => {
          const r = node.getBoundingClientRect();
          return node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
        }),
      ).toBe(true);
    }
  };
  // 안내 하나가 창만큼 길 때: 안내가 몇 개든 시작 줄의 제자리는 창 아래다
  const stretch = async (height: number) => {
    await page.addStyleTag({ content: `#main .warn { min-height: ${height}px !important; }` });
    const below = await main
      .locator('.warn')
      .evaluateAll((notes) => Math.max(...notes.map((n) => n.getBoundingClientRect().bottom)));
    expect(below).toBeGreaterThan(height);
  };
  for (const [width, height] of [
    [1920, 1080],
    [1366, 768],
    [1366, 650],
    [1280, 720],
    [1280, 900],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.goto('/p/recent-bracket/train?fake=fast,no-pretrained');
    await expect(confirm).toBeVisible();
    await expect(start).toBeDisabled();
    await reachable(start, confirm);
    await capture(page, `train-start-${width}x${height}-confirm`, false);
    await main.getByRole('link', { name: '까닭과 해결 방법 보기' }).click();
    await expect(main.locator('#designation-reason')).toBeFocused();
    await expect(main.locator('#designation-reason')).toBeInViewport();
    await expect(confirm).not.toBeChecked();
    await stretch(height);
    await reachable(start, confirm);
    await confirm.focus();
    await page.keyboard.press('Space');
    await expect(start).toBeEnabled();
    await reachable(start, confirm);
    // 끝까지 내려도 안내의 마지막 줄이 막대 뒤에 남지 않는다
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    const [note, bar] = await Promise.all([
      main.locator('.warn').last().boundingBox(),
      main.locator('.train-acts').boundingBox(),
    ]);
    expect(note!.y + note!.height).toBeLessThanOrEqual(bar!.y);

    // 확인이 필요 없으면 단추만 있다
    await page.goto('/p/recent-bracket/train?fake=fast');
    await expect(start).toBeEnabled();
    await expect(confirm).toHaveCount(0);
    await reachable(start);
    await capture(page, `train-start-${width}x${height}-plain`, false);
    await main.getByRole('link', { name: '까닭과 해결 방법 보기' }).click();
    await expect(main.locator('#designation-reason')).toBeFocused();
    await expect(main.locator('#designation-reason')).toBeInViewport();
    await expect(confirm).not.toBeChecked();
    await stretch(height);
    await reachable(start);
  }
});

test('사진을 고른 동안 선택 막대가 다음: 학습 단추를 가리지 않는다', async ({ page }) => {
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/?fake=fast');
    await page.getByRole('button', { name: '샘플로 시작' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
    await page.locator('button.thumb').first().click();
    await expect(page.locator('.selbar')).toBeVisible();
    const [sel, next] = await Promise.all([
      page.locator('.selbar').boundingBox(),
      page.getByRole('button', { name: /다음: 학습/ }).boundingBox(),
    ]);
    expect(sel && next).toBeTruthy();
    const overlapX =
      Math.min(sel!.x + sel!.width, next!.x + next!.width) - Math.max(sel!.x, next!.x);
    const overlapY =
      Math.min(sel!.y + sel!.height, next!.y + next!.height) - Math.max(sel!.y, next!.y);
    expect(overlapX <= 0 || overlapY <= 0).toBe(true);
    // 다음 단계 막대는 여전히 화면 아래에 붙어 있다
    expect(next!.y + next!.height).toBeGreaterThan(900 - 80);
    if (width === 1280) await capture(page, 'data-selection');
  }
});

test('고급 학습 설정도 사전 학습 파일 없이 처음부터 학습하려면 확인해야 시작한다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/p/recent-bracket/train/advanced/settings?fake=fast,no-pretrained');
  const main = page.locator('#main');
  const start = main.getByRole('button', { name: '이 설정으로 학습' });
  const confirm = main.locator('.start-confirm input[type=checkbox]');
  await expect(confirm).toBeVisible();
  await expect(start).toBeDisabled();
  await confirm.check();
  await expect(start).toBeEnabled();
  await confirm.uncheck();
  await expect(start).toBeDisabled();
});

test('다시 학습해도 펼친 실패 후보와 접기 단추가 그대로 남는다', async ({ page }) => {
  await page.clock.install();
  await page.goto('/p/recent-screw/train?record=retry-training');
  const retry = page.getByRole('button', { name: '다시 학습', exact: true });
  await retry.click();
  const heading = page.getByRole('heading', { level: 1 });
  await expect(heading).toHaveText('학습에 실패했습니다', { timeout: 30_000 });
  const history = page.locator('.training-history');
  const open = history.getByRole('button', { name: '실패한 후보 보기' });
  const button = await open.elementHandle();
  await open.click();
  const panel = history.getByRole('region', { name: '실패한 후보' });
  await expect(panel).toContainText('후보 1');
  const candidates = await panel.elementHandle();

  // 중지 접수와 결과 화면 이동 사이의 짧은 상태도 놓치지 않게 가짜 서버의 시계만 진행한다.
  await page.clock.pauseAt(new Date((await page.evaluate(() => Date.now())) + 10_000));
  async function state(title: string, shown: boolean) {
    await expect
      .poll(
        async () => {
          await page.clock.runFor(250);
          return heading.textContent();
        },
        { intervals: [25], timeout: 20_000 },
      )
      .toBe(title);
    expect(await button.evaluate((element) => element.isConnected)).toBe(true);
    expect(await candidates.evaluate((element) => element.isConnected)).toBe(true);
    await expect(history).toBeVisible({ visible: shown });
    await expect(panel).toBeVisible({ visible: shown });
    if (shown)
      await expect(history.getByRole('button', { name: '실패한 후보 접기' })).toBeVisible();
  }

  await retry.click();
  await state('모델 학습 중', false);
  await state('학습 상태를 확인할 수 없습니다', false);
  await state('모델 학습 중', false);
  await page.getByRole('button', { name: '학습 중지', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await state('학습을 중지하는 중', false);
  await state('학습을 중지했습니다', true);
  await retry.click();
  await state('모델 학습 중', false);
  await state('학습된 모델이 있습니다', true);
  await expect(history.locator('tbody tr').first()).toContainText('완료');
  await button.click();
  await expect(panel).toHaveCount(0);
});
