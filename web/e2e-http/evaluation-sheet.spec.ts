import { expect, test, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { EvaluationSheetList, SheetFigures } from '../src/api/generated';
import { api, fixture } from './site-helpers';

// 진짜 백엔드의 품목 평가표: 새 부품 160개(evaluation_sheet_fixture)를 폴더로 검사한 결론을 보고, 재검 한도를 정하고, 평가표로 남긴다.
// 놓친 불량 1건, 근거 부족, 확인 전 사진은 확대를 보류해야 한다.

const seed = async (...options: ('--missed' | '--waiting' | '--few' | '--unnumbered')[]) =>
  (JSON.parse(await fixture('evaluation_sheet_fixture', ...options)) as { project: string })
    .project;
/** 서명하는 첫 쪽은 인쇄할 때 A4 한 쪽(186 × 271 mm)에 들어가야 한다. */
async function onePage(paper: Page, name: string) {
  await paper.setViewportSize({ width: 703, height: 1024 });
  await paper.emulateMedia({ media: 'print', colorScheme: 'light' });
  const cover = paper.locator('section.cover');
  expect((await cover.boundingBox())!.height).toBeLessThanOrEqual(1024);
  if (process.env.MV_CAPTURE_DIR)
    await cover.screenshot({
      path: join(process.env.MV_CAPTURE_DIR, `evaluation-${name}-print.png`),
    });
  return cover;
}
/** 운영 모델이 목록에 있으면 모델 목록의 제목 옆에 있다. */
const toSheets = (page: Page) =>
  page
    .getByRole('region', { name: '모델 목록', exact: true })
    .getByRole('link', { name: '품목 평가표' });
const conclusion = (page: Page) => page.getByRole('region', { name: /결론/ });
const shot = async (page: Page, name: string) => {
  if (!process.env.MV_CAPTURE_DIR) return;
  // 고정 머리글이 쪽 가운데에 찍히지 않게 맨 위에서 찍는다.
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: join(process.env.MV_CAPTURE_DIR, `evaluation-${name}.png`),
    fullPage: true,
    animations: 'disabled',
  });
};
async function noSideScroll(page: Page) {
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(over).toBeLessThanOrEqual(0);
}
/** 보고서를 만들어 HTML을 받고 첫 쪽을 확인한다. */
async function signedReport(page: Page, name: string) {
  await page.getByRole('button', { name: '품목 평가표 보고서' }).click();
  await expect(page.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 30_000 });
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'HTML로 내려받기' }).click(),
  ]);
  const report = await readFile((await file.path())!, 'utf8');
  const paper = await page.context().newPage();
  await paper.setViewportSize({ width: 900, height: 1200 });
  await paper.setContent(report);
  await shot(paper, name);
  const cover = await onePage(paper, name);
  await expect(cover).toContainText('모델의 결과를 본 뒤 판정했을 수 있습니다');
  await expect(cover).toContainText('화소 값이 있는 사진은 화소로도 확인했습니다');
  await paper.close();
  return report;
}
async function setLimit(page: Page, hours: string, reviews: string) {
  await page.getByLabel('한 교대의 시간').fill(hours);
  await page.getByLabel('한 교대에 볼 수 있는 재검 장수').fill(reviews);
  await page.getByRole('button', { name: '한도 저장' }).click();
}

test('재검 한도를 정한 뒤에만 확대 가능이 되고, 만든 평가표는 뒤의 판정으로 바뀌지 않는다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const project = await seed();
  await page.goto(`/p/${project}/operate/model`);
  await expect(page.getByRole('link', { name: '품목 평가표' })).toHaveCount(1);
  await toSheets(page).click();
  await expect(page.getByRole('heading', { level: 1, name: '품목 평가표' })).toBeVisible();

  // 한도를 정하기 전: 놓친 불량이 없어도 보류한다.
  await expect(conclusion(page)).toContainText('확대 보류');
  await expect(conclusion(page).getByRole('listitem')).toHaveCount(1);
  await expect(conclusion(page)).toContainText('교대당 재검 한도를 정하지 않았습니다.');
  await expect(page.locator('[data-tile="missed"]')).toContainText('0개');
  await expect(page.locator('[data-tile="missed"]')).toContainText('불량 부품 100개 중 합격 후보');
  await expect(page.locator('[data-tile="sent"]')).toContainText(
    '재검률 100.0% · 판정한 검사 기록 160건 중',
  );
  await expect(page.locator('[data-tile="time"]')).toContainText('12분 0초');
  await expect(conclusion(page)).toContainText('기록을 읽은 때');
  await shot(page, 'limit-unset');

  await setLimit(page, '4', '');
  await expect(page.getByText(/정수로 함께 입력하십시오/)).toBeVisible();
  // 세 분마다 한 장: 네 시간에 80장. 한도 79장이면 넘는다.
  await setLimit(page, '4', '79');
  await expect(conclusion(page)).toContainText(
    '한 교대의 처음 재검이 최대 80장으로 한도 79장을 넘었습니다.',
  );
  await expect(conclusion(page)).toContainText('확대 보류');
  await setLimit(page, '4', '80');
  await expect(page.getByText(/재검 한도를 저장했습니다/)).toBeVisible();
  await expect(conclusion(page)).toContainText('확대 가능');
  await expect(conclusion(page)).toContainText('보증이 아닙니다.');
  for (const [theme, width] of [
    ['light', 1366],
    ['dark', 1920],
    ['light', 480],
  ] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize({ width, height: 900 });
    await noSideScroll(page);
    await shot(page, `expandable-${theme}-${width}`);
  }
  await page.emulateMedia({ colorScheme: 'light' });
  await page.setViewportSize({ width: 1366, height: 900 });

  await page.getByRole('button', { name: '평가표 만들기' }).click();
  await expect(page).toHaveURL(/operate\/model\/evaluation\/[a-f0-9]{32}$/);
  await expect(page.getByText(/^EVS-[A-F0-9]{10}$/)).toBeVisible();
  await expect(conclusion(page)).toContainText('확대 가능');
  await page.getByText('사진 구분', { exact: true }).click();
  const groups = page.getByTestId('sheet-groups');
  await expect(groups.getByRole('row', { name: /^불량으로 확인/ })).toContainText('100장');
  await expect(groups.getByRole('row', { name: /^양품으로 확인/ })).toContainText('60장');
  await expect(groups.getByRole('row', { name: /^합계/ })).toContainText('160장');
  const report = await signedReport(page, 'report');
  expect(report).toContain('확대 가능');
  expect(report).toContain('기록을 읽은 때');
  await expect(conclusion(page)).toContainText('기록을 읽은 때');
  expect(report).toContain('불량 부품 100개 중 합격 후보');
  await shot(page, 'stored');
  const url = page.url();

  // 저장한 뒤 한도를 낮추면 지금 결론만 바뀌고 만든 평가표는 그대로다.
  const list = await api<EvaluationSheetList>(`/projects/${project}/evaluation-sheets`);
  await api(
    `/projects/${project}/evaluation-sheet-capacity`,
    { shiftHours: 4, reviewsPerShift: 1, expected: list.capacity },
    'PUT',
  );
  await page.locator('.page-over').getByRole('link', { name: '품목 평가표' }).click();
  await expect(conclusion(page)).toContainText('한도 1장을 넘었습니다.');
  // 화면을 연 뒤 다른 담당자가 바꾼 한도를 덮어쓰지 않고, 거절한 이유와 새 값을 함께 보인다.
  await api(
    `/projects/${project}/evaluation-sheet-capacity`,
    { shiftHours: 4, reviewsPerShift: 2, expected: { shiftHours: 4, reviewsPerShift: 1 } },
    'PUT',
  );
  await setLimit(page, '4', '500');
  await expect(page.getByText(/다른 담당자가 재검 한도를 바꿨습니다/)).toBeVisible();
  await expect(page.getByTestId('sheet-limit-now')).toHaveText('4시간에 2장');
  await expect(conclusion(page)).toContainText('한도 2장을 넘었습니다.');
  await expect(page.getByRole('row', { name: /EVS-/ })).toContainText('확대 가능');
  await shot(page, 'list');
  await page.goto(url);
  await expect(conclusion(page)).toContainText('확대 가능');
  await page.getByText('평가 근거', { exact: true }).click();
  await expect(page.getByText('80장 / 한도 80장 (4시간)')).toBeVisible();
  expect(errors).toEqual([]);
});

test('놓친 불량 한 건과 확인 전 사진은 한도와 근거를 채워도 확대를 보류한다', async ({ page }) => {
  const project = await seed('--missed', '--waiting', '--unnumbered');
  await api(
    `/projects/${project}/evaluation-sheet-capacity`,
    {
      shiftHours: 4,
      reviewsPerShift: 1000,
      expected: { shiftHours: null, reviewsPerShift: null },
    },
    'PUT',
  );
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(conclusion(page)).toContainText('확대 보류');
  await expect(conclusion(page)).toContainText(
    '불량 부품 94개 중 1개를 모델이 합격 후보로 보았습니다.',
  );
  await expect(conclusion(page)).toContainText('사람 확인이 끝나지 않은 사진이 2장 있습니다.');
  await shot(page, 'missed');

  // 놓친 날을 뺀 기간을 골라도 놓침은 보류 사유로 남는다.
  await page.getByRole('button', { name: '이 기간으로 보기' }).click();
  await expect(page.getByText('시작일과 종료일을 함께 정하십시오.')).toBeVisible();
  await page.getByLabel('시작일').fill('2026-02-29');
  await page.getByLabel('종료일').fill('2026-03-01');
  await page.getByRole('button', { name: '이 기간으로 보기' }).click();
  await expect(page.getByText(/날짜를 yyyy-mm-dd 형식으로/)).toBeVisible();
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toBeDisabled();
  await page.getByLabel('시작일').fill('2020-01-01');
  await page.getByLabel('종료일').fill('2020-01-02');
  await page.getByRole('button', { name: '이 기간으로 보기' }).click();
  await expect(page.getByText(/모델과 판정 기준을 정하기 전입니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toBeDisabled();
  await expect(page.getByText('불러오지 못했습니다')).toHaveCount(0);
  await shot(page, 'period-refused');
  await page.getByRole('button', { name: '전부로 되돌리기' }).click();

  await page.getByRole('button', { name: '평가표 만들기' }).click();
  await expect(page).toHaveURL(/evaluation\/[a-f0-9]{32}$/);
  await expect(conclusion(page)).toContainText('확대 보류');
  await shot(page, 'stored-hold');
  await signedReport(page, 'report-hold');
  await page.locator('.page-over').getByRole('link', { name: '품목 평가표' }).click();
  await expect(page.getByRole('row', { name: /EVS-/ })).toContainText('1개 / 94개');
});

test('부품 번호가 없는 불량 사진은 프로젝트에 한 장씩 찍는다고 확인한 동안만 센다', async ({
  page,
}) => {
  const project = await seed('--unnumbered');
  await api(
    `/projects/${project}/evaluation-sheet-capacity`,
    { shiftHours: 4, reviewsPerShift: 80, expected: { shiftHours: null, reviewsPerShift: null } },
    'PUT',
  );
  await page.goto(`/p/${project}/operate/model/evaluation`);
  // 번호로 확인한 93개로는 97개에 모자란다.
  await expect(conclusion(page)).toContainText('불량 부품 4개를 더 확인하고');
  await expect(page.getByTestId('sheet-parts')).toContainText(
    '부품 번호로 확인한 불량 부품 93개 · 번호가 없는 불량 사진 7장까지 한 개씩 세면 100개.',
  );
  const setting = page.getByRole('region', { name: '번호 없이 찍은 사진' });
  const now = page.getByTestId('sheet-loose-now');
  const save = setting.getByRole('button', { name: '확인 저장' });
  const make = page.getByRole('button', { name: '평가표 만들기' });
  const kept = page.getByRole('row', { name: /번호 없는 사진의 확인/ });
  await expect(now).toHaveText('확인 없음');
  await expect(save).toBeDisabled();
  await shot(page, 'unnumbered');
  await make.click();
  await expect(page).toHaveURL(/evaluation\/[a-f0-9]{32}$/);
  await expect(conclusion(page)).toContainText('확대 보류');
  await page.getByText('평가 근거', { exact: true }).click();
  await expect(kept).toContainText('확인 없음');

  // 한 번 확인하면 다음 평가표마다 다시 묻지 않는다.
  await page.locator('.page-over').getByRole('link', { name: '품목 평가표' }).click();
  await setting.getByRole('checkbox', { name: /모두 부품 하나에 한 장씩/ }).check();
  await save.click();
  await expect(setting.getByRole('status')).toContainText('확인을 저장했습니다.');
  await expect(now).toContainText(/^확인함 · .+ · \d{4}-/);
  await expect(conclusion(page)).toContainText('확대 가능');
  await expect(page.getByTestId('sheet-parts')).toContainText(
    '번호가 없는 사진도 근거로 셌습니다.',
  );
  await shot(page, 'unnumbered-stated');
  await page.setViewportSize({ width: 480, height: 900 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await noSideScroll(page);
  await shot(page, 'unnumbered-stated-dark-480');
  await page.emulateMedia({ colorScheme: 'light' });
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.reload();
  await make.click();
  await expect(page).toHaveURL(/evaluation\/[a-f0-9]{32}$/);
  await page.getByText('평가 근거', { exact: true }).click();
  await expect(kept).toContainText(/부품 하나에 한 장씩 찍은 사진임을 확인함 · .+ · \d{4}-/);
  await shot(page, 'unnumbered-stored');
  const url = page.url();
  const report = await signedReport(page, 'report-stated');
  expect(report).toContain('프로젝트 담당자의 확인에 따라 한 장을 한 부품으로 셌습니다');

  // 화면을 연 뒤 다른 담당자가 철회하면 그 결론으로 평가표를 만들지 못하고, 새 결론을 보인다.
  await page.locator('.page-over').getByRole('link', { name: '품목 평가표' }).click();
  // 만든 평가표의 화면에도 같은 결론이 있다. 목록 화면이 결론을 다시 읽은 뒤(단추가 켜진 뒤)에 철회해야, 늦은
  // 기계에서도 화면이 철회 전의 결론을 들고 있다.
  await expect(page).toHaveURL(/operate\/model\/evaluation$/);
  await expect(make).toBeEnabled();
  await expect(conclusion(page)).toContainText('확대 가능');
  const { unnumberedParts } = await api<EvaluationSheetList>(
    `/projects/${project}/evaluation-sheets`,
  );
  await api(
    `/projects/${project}/unnumbered-parts`,
    { onePhotoPerPart: false, expectedAt: unnumberedParts.at },
    'PUT',
  );
  await make.click();
  await expect(page.getByText(/번호 없이 찍은 사진의 확인이 바뀌었습니다/)).toBeVisible();
  await expect(conclusion(page)).toContainText('확대 보류');
  await expect(now).toContainText(/^확인을 철회함 · .+ · \d{4}-/);
  await shot(page, 'unnumbered-withdrawn');

  // 화면에서도 철회할 수 있고, 이미 만든 평가표는 그대로다.
  await setting.getByRole('checkbox', { name: /모두 부품 하나에 한 장씩/ }).check();
  await save.click();
  await expect(conclusion(page)).toContainText('확대 가능');
  await setting.getByRole('button', { name: '확인 철회' }).click();
  await expect(setting.getByRole('status')).toContainText('확인을 철회했습니다.');
  await expect(conclusion(page)).toContainText('확대 보류');
  await page.goto(url);
  await expect(conclusion(page)).toContainText('확대 가능');
});

test('놓친 불량 비율 목표는 입력한 자릿수 그대로 화면과 보고서에 적는다', async ({ page }) => {
  const project = await seed('--few');
  await api(`/projects/${project}`, { missRateTarget: 0.0496 }, 'PATCH');
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(conclusion(page)).toContainText('목표 4.96% 이하일 때만');
  await page.getByRole('button', { name: '평가표 만들기' }).click();
  await expect(page).toHaveURL(/evaluation\/[a-f0-9]{32}$/);
  expect(await signedReport(page, 'report-target')).toContain('목표 4.96% 이하일 때만');
});

test('보류 사유와 한계가 많아도 서명하는 첫 쪽은 한 쪽에 들어간다', async ({ page }) => {
  const made = JSON.parse(await fixture('evaluation_sheet_fixture', '--crowded')) as {
    html: string;
    holds: string[];
    unanswered: number;
  };
  expect(made.holds).toEqual([
    'restore_unconfirmed',
    'missed_defects',
    'unresolved_risk',
    'unconfirmed',
    'limit_unset',
  ]);
  expect(made.unanswered).toBe(1);
  await page.setContent(made.html);
  const cover = await onePage(page, 'report-crowded');
  await expect(cover).toContainText('백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다');
  await expect(cover).toContainText('현재 기준으로 다시 판정하지 못한 불량 1장');
});

test('복원한 뒤에는 담당자가 복원한 상태를 확인할 때까지 보류한다', async ({ page }) => {
  // 복원 기록은 시험 서버 전체에 걸리므로 응답만 바꾼다. 복원 뒤의 규칙은 서버 시험이 확인한다.
  const project = await seed();
  const restore = {
    id: '2026-12-20T00:00:00+00:00',
    backupAt: '2026-12-19T00:00:00+00:00',
    restoredAt: '2026-12-20T00:00:00+00:00',
    confirmedBy: null as string | null,
    confirmedAt: null as string | null,
  };
  await page.route(`**/projects/${project}/evaluation-sheets`, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as EvaluationSheetList;
    await route.fulfill({ response, json: { ...body, restore } });
  });
  await page.route(`**/projects/${project}/evaluation-sheet-preview*`, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as SheetFigures;
    const holds = restore.confirmedAt
      ? body.holds
      : [{ code: 'restore_unconfirmed' as const, count: null }, ...body.holds];
    await route.fulfill({ response, json: { ...body, holds, restores: [restore] } });
  });
  await page.route(`**/projects/${project}/restored-state`, async (route) => {
    expect(route.request().postDataJSON()).toEqual({ restoreId: restore.id });
    restore.confirmedBy = 'lead';
    restore.confirmedAt = '2026-12-21T00:00:00+00:00';
    await route.fulfill({ json: restore });
  });
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(conclusion(page)).toContainText('프로젝트 담당자가 아직 확인하지 않았습니다.');
  await page.getByRole('link', { name: '복원 상태 확인하기' }).click();
  await expect(page.getByText(/^백업 시각부터 복원 시각까지의 판정은/)).toBeVisible();
  const card = page.getByRole('region', { name: '백업에서 복원한 상태' });
  const save = card.getByRole('button', { name: '복원 상태 확인' });
  await expect(save).toBeDisabled();
  await shot(page, 'restored');
  await card.getByRole('checkbox').check();
  await save.click();
  await expect(card.getByRole('status')).toContainText('복원한 상태를 확인했습니다.');
  await expect(page.getByTestId('sheet-restore-now')).toContainText(/^확인함 · .+ · 2026-12-21/);
  await expect(conclusion(page)).not.toContainText('복원한 상태를');
  await page.setViewportSize({ width: 480, height: 900 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await noSideScroll(page);
  await shot(page, 'restored-dark-480');
});

test('불량 다섯 개를 모두 찾은 결과는 근거로 부족하다', async ({ page }) => {
  const project = await seed('--few');
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(conclusion(page)).toContainText(
    '근거가 부족합니다. 불량 부품 92개를 더 확인하고 하나도 놓치지 않아야 합니다.',
  );
  await expect(page.locator('[data-tile="missed"]')).toContainText('불량 부품 5개 중 합격 후보');
  const now = await api<SheetFigures>(`/projects/${project}/evaluation-sheet-preview`);
  expect(now.evidence.upper95).toBeGreaterThan(0.5);
  // 라인 기록이 있는 자료 폴더는 이번 버전이 열지 않는다. 뒤의 시험이 같은 폴더를 연다.
  expect(now.selection.lineRecords).toBe(0);
  await shot(page, 'few');
});

test('운영 모델이 없으면 다음에 할 일을, 담당자가 아니면 읽기 화면을 보인다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '평가표 운영 모델 없음',
    task: 'classification',
    variant: 'goodbad',
  });
  await page.goto(`/p/${id}/operate/model/evaluation`);
  await expect(page.getByText(/운영 모델이 없습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toHaveCount(0);
  await expect(page.getByText('확대 가능')).toHaveCount(0);
  await shot(page, 'no-model');

  // 시험 서버에는 팀 로그인이 없다. 권한 거절은 서버 시험이 확인하고, 여기서는 읽기 화면의 모양만 본다.
  const project = await seed('--few');
  await page.route(`**/projects/${project}/evaluation-sheets`, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as EvaluationSheetList;
    await route.fulfill({ response, json: { ...body, canManage: false } });
  });
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(conclusion(page)).toContainText('확대 보류');
  await expect(page.getByText(/프로젝트 담당자가 합니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '한도 저장' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '확인 저장' })).toHaveCount(0);
  await shot(page, 'read-only');
});

test('평가표 작업의 진행 건수와 서버 재시작을 알리고 다시 시도하면 작업 결과를 연다', async ({
  page,
}) => {
  const project = await seed();
  const base = `/projects/${project}`;
  const result = await api<SheetFigures>(`${base}/evaluation-sheet-preview`);
  let requests = 0;
  let phase = 'reading';
  const receipt = { projectId: project, kind: 'sheet', state: 'running', stage: 'evaluating' };
  await page.route('**/evaluation-sheet-preview', (route) =>
    route.fulfill({ status: 202, json: { ...receipt, id: `eval_sheet${++requests}` } }),
  );
  await page.route('**/jobs/eval_sheet*', (route) =>
    route.fulfill({
      json:
        phase === 'reading'
          ? { ...receipt, progress: { read: 12500 } }
          : phase === 'restart'
            ? { ...receipt, state: 'failed', error: '서버가 다시 시작되었습니다.' }
            : { ...receipt, state: 'done', result },
    }),
  );
  const capture = async (name: string) => {
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await noSideScroll(page);
      if (process.env.MV_CAPTURE_DIR) {
        await page.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `sheet-${name}-${width}.png`),
          animations: 'disabled',
        });
      }
    }
  };
  await page.goto(`/p/${project}/operate/model/evaluation`);
  await expect(page.getByText(/검사 기록 12,500건을 읽었습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toBeDisabled();
  await capture('reading');
  phase = 'restart';
  await expect(page.getByText('서버가 다시 시작되었습니다.')).toBeVisible();
  await expect(conclusion(page)).toHaveCount(0);
  await capture('restart');
  phase = 'ready';
  await page.getByRole('button', { name: '다시 시도' }).click();
  await expect(conclusion(page)).toContainText('확대 보류');
  await expect(page.getByRole('button', { name: '평가표 만들기' })).toBeEnabled();
  await capture('ready');
  expect(requests).toBe(2);
});

test('같은 프로젝트의 더 새로운 요청에 순서를 내준 화면은 오류 없이 스스로 다시 요청한다', async ({
  page,
}) => {
  const project = await seed();
  let asked = 0;
  await page.route(`**/api/v2/projects/${project}/evaluation-sheet-preview*`, async (route) => {
    asked += 1;
    if (asked > 1) return route.continue();
    return route.fulfill({
      status: 202,
      json: { id: 'eval_1', projectId: project, kind: 'sheet', state: 'running', stage: 'waiting' },
    });
  });
  await page.route(`**/api/v2/projects/${project}/jobs/eval_1`, (route) =>
    route.fulfill({
      json: {
        id: 'eval_1',
        projectId: project,
        kind: 'sheet',
        state: 'failed',
        stage: 'failed',
        code: 'evaluation_sheet_replaced',
        error:
          '같은 프로젝트에서 나중에 요청한 평가표를 먼저 계산합니다. 잠시 후 다시 요청하십시오.',
      },
    }),
  );
  const answered = page.waitForResponse((response) => response.url().includes('/jobs/eval_1'));
  await page.goto(`/p/${project}/operate/model`);
  await toSheets(page).click();
  await answered;
  await expect(page.getByText('나중에 요청한 평가표를 먼저')).toHaveCount(0);
  await expect(conclusion(page)).toContainText('확대 보류', { timeout: 20_000 });
  expect(asked).toBe(2);
});
