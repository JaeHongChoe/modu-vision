import { expect, test, type Page, type Route } from '@playwright/test';
import { join } from 'node:path';
import { api, fixture } from './site-helpers';

// 지정 창, 모델 비교, 이상 영역 기준의 작은 보완을 진짜 백엔드의 저장한 평가로 확인한다 (학습하지 않는다).
// MV_CAPTURE_DIR가 있으면 화면을 그 폴더에 남긴다 (저장소 밖).

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) await page.screenshot({ path: join(dir, `${name}.png`), animations: 'disabled' });
};
/** 서버의 답을 고쳐 화면에 준다. 화면이 답을 기다리지 않고 떠났으면 줄 곳이 없으므로 그만둔다. */
const changed = async (
  route: Route,
  change: (body: Record<string, unknown>) => Record<string, unknown>,
) => {
  const response = await route.fetch();
  const body = await response.json().catch((error: Error) => {
    if (error.message.includes('disposed')) return undefined;
    throw error;
  });
  if (body) await route.fulfill({ response, json: change(body) });
};
const SIZES = [
  [1366, 768],
  [1920, 1080],
] as const;
const ACTIVE = 'job_92dc0d';
/** 저장한 평가가 지금과 다른 모델 파일의 결과일 때 서버가 주는 답 */
const OTHER_FILES = {
  status: 'other',
  notedAt: null as string | null,
  evaluatedAt: '2026-12-01T00:00:00+00:00',
  reevaluatedAt: null as string | null,
  canReevaluate: true,
};
const NOTED = { ...OTHER_FILES, status: 'noted', notedAt: '2026-12-25T01:00:00+00:00' };

/** 시험 사진을 따로 두고 저장한 분류 모델 두 개 */
const pair = async () =>
  JSON.parse(await fixture('evaluation_charts_fixture', '--test', '--paired'))
    .classification as string;

/** 칸 안의 글자가 몇 줄인지 */
const lines = (el: Element) => {
  const range = document.createRange();
  range.selectNodeContents(el);
  return new Set([...range.getClientRects()].map((r) => Math.round(r.top / 8))).size;
};

test('이상 영역의 기준을 자동 값으로 되돌릴 때도 늘어나는 합격 후보를 말하고 묻는다', async ({
  page,
}) => {
  // 불량 시험이 없는 모델: 저장한 기준을 서버가 그대로 쓴다
  const { unmeasured: id } = JSON.parse(await fixture('evaluation_fixture', 'anomaly')) as {
    unmeasured: string;
  };
  await page.goto(`/p/${id}/result`);
  await page.getByText('사진별 판정과 판정 기준', { exact: true }).click();
  const card = page.locator('.threshold-card');
  const dialog = page.getByRole('alertdialog');
  const stored = async () =>
    (await api<{ reviewThreshold: number | null }>(`/projects/${id}`)).reviewThreshold;
  await card.getByRole('spinbutton').fill('0.15');
  await card.getByRole('button', { name: '기준 적용' }).click();
  await expect.poll(stored).toBe(0.15);
  await expect(dialog).toHaveCount(0);

  const reset = card.getByRole('button', { name: '자동 값으로 되돌리기' });
  await reset.click();
  await expect(dialog).toContainText('판정 기준을 자동 값으로 되돌리시겠습니까?');
  await shot(page, 'reset-1280');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(dialog).toHaveCount(0);
  expect(await stored()).toBe(0.15);
  await reset.click();
  await dialog.getByRole('button', { name: '자동 값으로 되돌리기' }).click();
  await expect.poll(stored).not.toBe(0.15);
});

test('경고가 없는 지정 창은 사유가 선택이라고 말한다', async ({ page }) => {
  const id = await pair();
  // 저장한 평가에는 놓친 불량이 있어 창이 경고한다. 서버가 경고하지 않는 답만 바꿔 넣는다.
  await page.route('**/designation-preview*', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, warning: null, reasonRequired: false } });
  });
  await page.goto(`/p/${id}/operate/model`);
  await page.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
  const dialog = page.getByRole('alertdialog');
  const reason = dialog.getByRole('textbox', { name: '지정 사유 (선택)', exact: true });
  await expect(reason).toBeVisible();
  await expect(reason).not.toHaveAttribute('required');
  await reason.scrollIntoViewIfNeeded();
  await shot(page, 'reason-optional-1280');
  await reason.fill('검증 후 사용');
  await reason.press('Escape');
  await page.getByRole('button', { name: '계속 작성' }).click();
  await expect(page.getByRole('button', { name: '계속 작성' })).toBeHidden();
  await expect(reason).toBeFocused();
  await expect(reason).toHaveValue('검증 후 사용');
  await reason.press('Escape');
  const discard = page.getByRole('button', { name: '지우고 닫기' });
  await expect(discard).toBeVisible();
  await discard.click();
  await expect(dialog).toBeHidden();
});

for (const [width, height] of SIZES) {
  test(`지정 창의 줄 이름과 수가 한 자씩 접히지 않는다 (${width})`, async ({ page }) => {
    const id = await pair();
    await api(`/projects/${id}/models/${ACTIVE}/active`, { reason: '비교할 운영 모델' }, 'PUT');
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/operate/model`);
    await page.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
    const dialog = page.getByRole('alertdialog');
    const table = dialog.locator('.dd-table');
    await expect(table.locator('thead th')).toHaveCount(3);
    await expect(dialog.getByTestId('designation-daily')).toBeVisible();
    await expect(dialog.getByText('재검 예상량을 계산하는 중…')).toHaveCount(0);
    await shot(page, `designate-${width}`);
    for (const name of await table.locator('tbody th[scope="row"]').all())
      expect(await name.evaluate(lines)).toBeLessThanOrEqual(2);
    // 표는 제 틀을 넘지 않고, 확인할 양은 표 옆에 자리가 없으면 표 아래에 있다
    const frame = dialog.locator('.dd-figures > .table-scroll');
    expect(await frame.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    const [a, b] = [
      (await frame.boundingBox())!,
      (await dialog.getByTestId('designation-daily').boundingBox())!,
    ];
    expect(b.y >= a.y + a.height || b.x >= a.x + a.width).toBe(true);
    // 내용이 길어도 지정 단추는 처음부터 보인다
    await expect(
      dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
    ).toBeInViewport({ ratio: 1 });
    // 사유 바로 앞의 자세히로 이동하면 고정한 사유와 단추 줄이 초점을 가리지 않는다
    await dialog.getByRole('textbox', { name: '지정 사유 (필수)', exact: true }).focus();
    await page.keyboard.press('Shift+Tab');
    const fold = dialog.locator('summary').filter({ hasText: '자세히: 바뀌는 것과 판정 기준' });
    await expect(fold).toBeFocused();
    await shot(page, `designate-focus-${width}`);
    const [focused, bar] = [
      (await fold.boundingBox())!,
      (await dialog.locator('.modal-acts').boundingBox())!,
    ];
    expect(focused.y + focused.height).toBeLessThanOrEqual(bar.y);
    const reason = dialog.getByRole('textbox', { name: '지정 사유 (필수)', exact: true });
    expect(focused.y + focused.height).toBeLessThanOrEqual((await reason.boundingBox())!.y);
    await page.keyboard.press('Tab');
    await expect(reason).toBeFocused();
    await expect(reason).toBeInViewport({ ratio: 1 });
    expect(focused.y).toBeGreaterThanOrEqual((await dialog.boundingBox())!.y);
  });
}

for (const [width, height] of SIZES)
  test(`가장 긴 지정 창에서도 취소·지정 단추와 사유 안내가 화면 안에 있다 (${width})`, async ({
    page,
  }) => {
    const id = await pair();
    await api(`/projects/${id}/models/${ACTIVE}/active`, { reason: '비교할 운영 모델' }, 'PUT');
    // 저장한 평가 위에 창이 함께 보일 수 있는 알림을 모두 얹는다. 표와 수는 서버의 답 그대로다.
    await page.route('**/designation-preview*', async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      const training = { ...body.candidateTraining, designationNormal: ['불량'] };
      await route.fulfill({
        response,
        json: {
          ...body,
          rollback: true,
          warning: 'missed_defects',
          reasonRequired: true,
          candidateTraining: { ...training, normal: ['양품'] },
          candidateMisses: { missed: 2, misclassifiedDefects: 2, missedLocations: 0 },
          candidateHeldOut: { reason: 'missing_photo', rows: 48, unmatched: 3 },
          candidateField: {
            total: 60,
            unavailable: 4,
            trial: 12,
            defects: 20,
            missed: 2,
            heldMissed: 1,
            goods: 36,
            overcalls: 5,
            review: 9,
          },
          candidateEvaluationFiles: OTHER_FILES,
          candidateLaterResults: {
            evaluation: { split: 'test', evaluatedAt: '2026-12-24T17:00:00+00:00', missed: 2 },
            comparison: { split: 'test', missed: 0, misclassifiedDefects: 1 },
          },
          currentReevaluation: {
            status: 'affected',
            photos: 12,
            unread: 3,
            canReevaluate: true,
            evaluatedAt: null,
            reevaluatedAt: null,
          },
        },
      });
    });
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/operate/model`);
    await page.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog.getByRole('heading', { name: '이전 모델로 되돌리기' })).toBeVisible();
    await expect(dialog.getByText('재검 예상량을 계산하는 중…')).toHaveCount(0);
    const confirm = dialog.getByRole('button', { name: '이전 모델로 되돌리기', exact: true });
    const step = [
      dialog.getByRole('button', { name: '취소', exact: true }),
      confirm,
      dialog.getByText('지정 사유를 두 글자 이상 적으십시오.'),
    ];
    const whole = async () => {
      for (const item of step) await expect(item).toBeInViewport({ ratio: 1 });
    };
    await expect(dialog.getByTestId('designation-later-results')).toContainText(
      '모델 비교 기록에서 불량을 양품으로 오분류 1장',
    );
    await whole();
    await shot(page, `designate-longest-${width}`);
    // 자세히를 펼쳐 끝까지 내려도 같은 자리에 있다
    await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
    await whole();
    await dialog.evaluate((el) => el.scrollTo(0, el.scrollHeight));
    await whole();
    await shot(page, `designate-longest-end-${width}`);
    // 사유를 적는 동안에는 그 칸과 단추가 함께 보인다
    const reason = dialog.getByRole('textbox', { name: '지정 사유 (필수)', exact: true });
    await dialog.getByRole('button', { name: '지정 사유를 두 글자 이상 적으십시오.' }).click();
    await expect(reason).toBeFocused();
    await expect(reason).toBeInViewport({ ratio: 1 });
    await page.keyboard.type('놓친 두 장을 확인함');
    await expect(reason).toBeInViewport({ ratio: 1 });
    await expect(confirm).toBeInViewport({ ratio: 1 });
    const [field, bar] = [
      (await reason.boundingBox())!,
      (await dialog.locator('.modal-acts').boundingBox())!,
    ];
    expect(field.y + field.height).toBeLessThanOrEqual(bar.y);
    await shot(page, `designate-longest-reason-${width}`);
    // 검사에 쓰지 말라는 모델은 사유만으로 지정되지 않는다. 남은 일을 단추 옆에서 알리고 그 자리로 데려간다.
    const agreed = dialog.getByRole('checkbox', {
      name: '검사에 쓰지 말라는 모델임을 확인했습니다',
    });
    await expect(confirm).toBeDisabled();
    await dialog.getByRole('button', { name: '확인란을 선택하십시오.' }).click();
    await expect(agreed).toBeFocused();
    await expect(agreed).toBeInViewport({ ratio: 1 });
    const box = (await agreed.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(bar.y);
    await page.keyboard.press('Space');
    await expect(confirm).toBeEnabled();
    await expect(confirm).toBeInViewport({ ratio: 1 });
  });

// 평가는 그 평가가 읽은 모델 파일에만 쓴다. 지정 창과 결과 확인이 같은 말을 한다 (판정은 서버 시험이 확인한다).
for (const [width, height] of SIZES)
  test(`지금 파일의 평가인지 모르는 모델은 지정 창과 결과 확인에서 그렇게 말한다 (${width})`, async ({
    page,
  }) => {
    const id = await pair();
    let files: typeof OTHER_FILES = OTHER_FILES;
    await page.route('**/designation-preview*', async (route) => {
      const warning = files === OTHER_FILES ? 'evaluation_other_files' : null;
      await changed(route, (body) => ({
        ...body,
        warning,
        reasonRequired: warning !== null,
        candidateMisses: { missed: 0, misclassifiedDefects: 0, missedLocations: 0 },
        candidateEvaluationFiles: files,
      }));
    });
    await page.route('**/models/*/results*', (route) =>
      changed(route, (body) => ({ ...body, evaluationFiles: files })),
    );
    await page.setViewportSize({ width, height });
    const look = async (name: string, sentence: string, reason: boolean) => {
      await page.goto(`/p/${id}/operate/model`);
      await page.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
      const dialog = page.getByRole('alertdialog');
      const confirm = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
      await expect(dialog.getByText(sentence)).toBeInViewport({ ratio: 1 });
      await expect(confirm).toBeInViewport({ ratio: 1 });
      // 검사 부적합 모델은 확인란을 먼저 선택한다. 그 뒤에는 파일이 달라진 평가만 사유를 더 묻는다.
      await expect(confirm).toBeDisabled();
      await dialog
        .getByRole('checkbox', { name: '검사에 쓰지 말라는 모델임을 확인했습니다' })
        .check();
      await (reason ? expect(confirm).toBeDisabled() : expect(confirm).toBeEnabled());
      await expect(dialog.getByText('재검 예상량을 계산하는 중…')).toHaveCount(0);
      await shot(page, `files-${name}-dialog-${width}`);
      await page.goto(`/p/${id}/result`);
      const notice = page.getByTestId('evaluation-files');
      await expect(notice.getByText(sentence)).toBeInViewport({ ratio: 1 });
      const again = notice.getByRole('button', { name: '다시 평가' });
      await expect(again).toHaveCount(reason ? 1 : 0);
      await shot(page, `files-${name}-result-${width}`);
    };
    await look('other', '표시한 평가는 지금의 모델 파일로 한 것이 아닙니다.', true);
    files = NOTED;
    await look('noted', '표시한 평가가 지금의 모델 파일로 한 것인지는 확인할 수 없습니다.', false);
    files = { ...OTHER_FILES, reevaluatedAt: '2026-12-25T02:00:00+00:00' };
    await look('again', '다시 평가한 기록에 있습니다.', false);
    // 화면이 막 보낸 요청의 답을 기다리지 않고 끝낸다.
    await page.unrouteAll({ behavior: 'ignoreErrors' });
  });

// 저장한 검출 평가는 불량 사진 5장 중 3장에서만 위치를 찾는다. 검사할 수 없다는 판단은 서버가 계산한 그대로다.
// 이 묶음에는 승인된 사전 학습 파일이 없으므로 그 기록만 바꿔, 모델 자신의 이유만 남긴다.
for (const [width, height] of SIZES)
  test(`검사할 수 없는 모델은 지정 단추 대신 이유를 보인다 (${width})`, async ({ page }) => {
    const { detection: id } = JSON.parse(await fixture('evaluation_charts_fixture')) as {
      detection: string;
    };
    const approved = { pretrainedRequired: false, pretrainedWeights: { used: true, reason: null } };
    await page.route(
      (url) =>
        /\/(designation-preview|results)$/.test(url.pathname) ||
        url.pathname.endsWith(`/projects/${id}/models`),
      (route) =>
        changed(route, (body) =>
          Array.isArray(body.items)
            ? { ...body, items: body.items.map((item: object) => ({ ...item, ...approved })) }
            : { ...body, ...approved },
        ),
    );
    await page.setViewportSize({ width, height });
    const why = '불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다.';
    const designate = page.getByRole('button', { name: '운영 모델로 지정…' });

    await page.goto(`/p/${id}/result`);
    const strip = page.getByTestId('decision-strip');
    await expect(strip).toContainText('이 모델로 검사하지 마십시오');
    await expect(strip).toContainText(why);
    const bar = page.locator('.usebar');
    await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
    await expect(page.locator('.model-record').first()).toBeVisible();
    await expect(designate).toHaveCount(0);
    await bar.scrollIntoViewIfNeeded();
    await shot(page, `may-not-inspect-result-${width}`);

    await page.goto(`/p/${id}/operate/model`);
    await expect(designate).toHaveCount(0);
    await page.getByRole('button', { name: '지정 제한 확인…' }).first().click();
    const dialog = page.getByRole('alertdialog');
    const verdict = dialog.locator('.dd-verdict');
    await expect(verdict).toHaveText(
      `이 모델로 검사하지 마십시오. ${why} 그래서 운영 모델로 지정할 수 없습니다.`,
    );
    await expect(verdict).toBeInViewport({ ratio: 1 });
    await expect(
      dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
    ).toBeDisabled();
    await expect(dialog).not.toContainText('지정하려면');
    // 쓸 수 없는 사유 칸은 닫힌 칸으로 보인다. 창과 같은 흰 바탕이면 쓸 수 있는 칸과 구별되지 않는다.
    const field = dialog.locator('textarea');
    await expect(field).toBeDisabled();
    await expect(field).toHaveCSS('cursor', 'not-allowed');
    const ground = (e: Element) => getComputedStyle(e).backgroundColor;
    expect(await field.evaluate(ground)).not.toBe(await dialog.evaluate(ground));
    await shot(page, `may-not-inspect-dialog-${width}`);

    await page.goto(`/p/${id}/operate`);
    await expect(page.getByText('운영 모델로 지정할 수 있는 모델이 없습니다')).toBeVisible();
    await shot(page, `may-not-inspect-operate-${width}`);
    // 화면이 막 보낸 요청의 답을 기다리지 않고 끝낸다.
    await page.unrouteAll({ behavior: 'ignoreErrors' });
  });

// 1000: 1366 화면에서 도우미를 열었을 때 남는 폭
for (const width of [1000, 1366, 1920])
  test(`비교 표의 모델 이름은 접히지 않고 넘치는 폭은 표의 틀 안에서 넘어간다 (${width})`, async ({
    page,
  }) => {
    const id = await pair();
    await page.setViewportSize({ width, height: width === 1920 ? 1080 : 768 });
    await page.goto(`/p/${id}/operate/model`);
    const picks = page.getByRole('checkbox', { name: /비교에 넣기/ });
    await expect(picks).toHaveCount(2);
    await picks.first().check();
    await picks.last().check();
    await page.getByRole('button', { name: '선택한 모델 비교' }).press('Enter');
    const table = page.locator('.comparison-summary');
    await table.scrollIntoViewIfNeeded();
    await shot(page, `compare-${width}`);
    const wide = await table
      .locator('tbody th')
      .first()
      .evaluate((el) => el.clientWidth / Number.parseFloat(getComputedStyle(el).fontSize));
    expect(wide).toBeGreaterThanOrEqual(13.9);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      ),
    ).toBeLessThanOrEqual(0);
  });

for (const [width, height] of SIZES) {
  test(`비교 묶음이 다르면 고정한 사진의 비교로 가는 길을 보인다 (${width})`, async ({ page }) => {
    const id = await pair();
    await page.route(`**/projects/${id}/models`, async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      for (const item of body.items) item.splitDigest = `group-${item.id}`;
      await route.fulfill({ response, json: body });
    });
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${id}/operate/model`);
    const picks = page.getByRole('checkbox', { name: /비교에 넣기/ });
    await expect(picks).toHaveCount(2);
    await picks.first().check();
    await picks.last().check();
    await expect(page.getByTestId('unseen')).toContainText('두 모델이 학습하지 않은 사진');
    const way = page.getByTestId('compare-fixed-photos');
    await expect(way).toContainText('평가 사진을 고정한 뒤 학습한 모델만 나타납니다.');
    await shot(page, `mixed-${width}`);
    await way.getByRole('link', { name: '고정한 사진으로 모델 비교' }).click();
    await expect(page).toHaveURL(new RegExp(`/p/${id}/operate/model/field#compare$`));
    await expect(page.locator('#compare[open] > summary')).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('heading', { name: '현장에서 배운 것' })).toBeVisible();
    await shot(page, `field-${width}`);
  });
}

test('결과에서 지정 창을 먼저 열어도 늦게 읽은 목록의 시험 사진 재사용을 알린다', async ({
  page,
}) => {
  const id = await pair();
  let active: string;
  // 파일 변경 안내의 지정 단추는 모델 목록이 오기 전부터 열린다.
  await page.route(`**/projects/${id}`, async (route) => {
    const response = await route.fetch();
    const project = await response.json();
    active = project.latestModelId;
    await route.fulfill({
      response,
      json: {
        ...project,
        activeModelId: project.latestModelId,
        modelFilesChangedAt: new Date().toISOString(),
      },
    });
  });
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(/\/models(\?|$)/, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    for (const item of data.items) {
      item.validationOnly = true;
      item.metrics.test = null;
      item.testPhotoUses = ['comparison'];
    }
    await waiting;
    await route.fulfill({ response, json: { ...data, activeModelId: active } });
  });
  let previews = 0;
  page.on('request', (r) => {
    if (r.url().includes('/designation-preview')) previews++;
  });
  await page.goto(`/p/${id}/result`);
  const dialog = page.getByRole('alertdialog');
  try {
    await page
      .getByRole('button', { name: '운영 모델 다시 지정…' })
      .first()
      .click({ timeout: 8000 });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('status')).toBeVisible();
    expect(previews).toBe(0);
  } finally {
    release();
  }
  await expect(dialog).toContainText(
    /이 모델을 평가하기 위해 따로 둔 시험 사진 [0-9,]+장을 다시 사용했습니다/,
  );
  expect(previews).toBe(1);
  await page.unrouteAll({ behavior: 'wait' });
});
