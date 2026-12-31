import { expect, test, type Page } from '@playwright/test';
import { api, call, seedDetection, sleep, SHORT_DETECTOR, trainFast, until } from './site-helpers';

// 놓친 불량은 화면마다 같은 수(자동 합격 보류 전 판정에서 합격으로 볼 불량 사진)이고, 검출의 위치 수는
// "위치를 찾지 못한 불량 사진"이라는 다른 이름으로 따로 보인다. 모델 목록·지정 창·결과 화면·모델 비교·보고서를
// 진짜 백엔드로 맞춰 본다. 두 모델의 사진별 비교도 같은 판정으로 센다.

interface Facts {
  split: string;
  defects: number;
  missed: number;
  missedLocations: number | null;
  selectionMissed?: number | null;
}
interface ComparedCall {
  photoId: string;
  modelVerdict: string | null;
  verdict: string | null;
  missed: boolean;
  boxes?: unknown[];
}
interface Comparison {
  split: string;
  models: { modelId: string; missed: number | null; photos?: ComparedCall[] }[];
  photos?: { id: string; defective: boolean | null }[];
}

const short = (id: string) => id.replace(/^job_/, '').slice(0, 6);

async function modelRow(page: Page, modelId: string) {
  return page.locator('table.model-table tbody tr', { hasText: `번호 ${short(modelId)}` });
}

test('놓친 불량과 위치를 찾지 못한 불량 사진: 모든 화면이 같은 두 수를 다른 이름으로 보인다', async ({
  page,
}) => {
  test.setTimeout(1_800_000);
  await page.setViewportSize({ width: 1366, height: 900 });
  const { id } = await seedDetection('두 수 검출', 80, 56);
  const previous = await trainFast(id, SHORT_DETECTOR);
  const latest = await trainFast(id, SHORT_DETECTOR);
  expect(latest).not.toBe(previous);

  // 첫 화면의 다음 할 일은 결과 화면과 같은 말을 한다: 위치를 놓치거나 사전 학습이 꺼져 운영에 쓸 수 없으면
  // 첫 화면도 검사 시작이 아니라 다시 학습을 안내한다.
  // 결과 화면은 마지막으로 학습한 모델(첫 화면이 보는 모델)을 연다
  await page.goto(`/p/${id}/result`);
  const advice = page.locator('.weak-next');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  const results = await api<{
    evaluationFacts: Facts | null;
    pretrainedWeights?: { reason?: string };
  }>(`/projects/${id}/models/${latest}/results`);
  const disabledOnServer = results.pretrainedWeights?.reason === 'server_disabled';
  if (disabledOnServer) {
    await expect(advice).toContainText(
      '서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오.',
    );
    await expect(page.getByTestId('decision-strip')).toContainText(
      /운영 검사 불가|이 모델로 검사하지 마십시오\.|비운영 검사만 가능합니다\./,
    );
  }
  const retrain =
    disabledOnServer ||
    ((await advice.count()) > 0 &&
      (await advice.first().innerText()).includes('검사하지 마십시오'));
  await page.goto('/');
  const card = page.getByRole('button', { name: /^'두 수 검출' 열기\./ }).first();
  await expect(card).toBeVisible();
  await expect(card).toHaveAccessibleName(
    retrain ? /다음: 결과 확인 후 다시 학습/ : /다음: 결과 확인 후 검사 시작/,
  );

  const facts = results.evaluationFacts as Facts;
  expect(facts).not.toBeNull();
  expect(facts.missedLocations).not.toBeNull();
  // 모델 목록과 지정 창 미리 보기가 같은 사실을 쓴다
  const list = await api<{
    items: { id: string; metrics: Record<string, { missed?: number; missedLocations?: number }> }[];
  }>(`/projects/${id}/models`);
  const listed = list.items.find((m) => m.id === latest)?.metrics[facts.split];
  expect(listed?.missed).toBe(facts.missed);
  expect(listed?.missedLocations).toBe(facts.missedLocations);
  const preview = await api<{
    candidate: Facts;
    candidateMisses: Pick<Facts, 'missed' | 'selectionMissed'>;
    warning: string | null;
    pretrainedRequired?: boolean;
  }>(`/projects/${id}/models/${latest}/designation-preview`);
  expect(preview.candidate.missed).toBe(facts.missed);
  expect(preview.candidate.missedLocations).toBe(facts.missedLocations);
  const selection = facts.selectionMissed ?? 0;
  expect(preview.candidate.selectionMissed ?? 0).toBe(selection);
  expect(preview.candidateMisses.selectionMissed ?? 0).toBe(selection);
  if (facts.missed > 0 || selection > 0) expect(preview.warning).toBe('missed_defects');
  else if (facts.missedLocations) expect(preview.warning).toBe('missed_locations');

  // 결과 화면: 첫 수는 놓친 불량, 둘째 수는 다른 이름
  await page.goto(`/p/${id}/result`);
  const strip = page.getByTestId('decision-strip');
  if (facts.missed)
    await expect(strip.locator('[data-figure="miss"]')).toHaveText(
      `불량 ${facts.defects}장 중 ${facts.missed}장을 놓쳤습니다.`,
      { timeout: 60_000 },
    );
  if (facts.missedLocations)
    await expect(strip.locator('[data-figure="locations"]')).toHaveText(
      `위치를 찾지 못한 불량 사진 ${facts.missedLocations}장`,
      { timeout: 60_000 },
    );

  // 모델 목록: 놓친 불량은 그 이름의 열에, 위치를 못 찾은 사진은 같은 칸에 제 이름과 함께 있다
  await page.goto(`/p/${id}/operate/model`);
  const row = await modelRow(page, latest);
  await expect(row).toBeVisible();
  const heads = await page.locator('table.model-table thead th').allInnerTexts();
  const missedColumn = heads.indexOf('놓친 불량');
  expect(missedColumn, heads.join(' | ')).toBeGreaterThan(0);
  const missedCell = row.locator('th, td').nth(missedColumn);
  await expect(missedCell).toHaveText(new RegExp(`^${facts.missed}( / \\d+)?장`));
  if (facts.missedLocations)
    await expect(missedCell).toContainText(`위치 못 찾음 ${facts.missedLocations}장`);

  // 지정 창: 놓친 불량 줄과 위치 줄이 따로, 위치만 놓쳐도 사유를 적어야 한다
  if (disabledOnServer) expect(preview.pretrainedRequired).toBe(true);
  const designationButton = preview.pretrainedRequired ? '지정 제한 확인…' : '운영 모델로 지정…';
  await row.getByRole('button', { name: designationButton, exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  const missedRow = dialog.locator('tr', {
    has: page.getByRole('rowheader', { name: '놓친 불량', exact: true }),
  });
  await expect(missedRow).toContainText(`${facts.missed}장`);
  const locRow = dialog.locator('tr', {
    has: page.getByRole('rowheader', { name: '위치를 찾지 못한 불량 사진', exact: true }),
  });
  await expect(locRow).toContainText(`${facts.missedLocations}장`);
  await expect(dialog).toContainText(
    '같은 사진이 두 항목에 모두 들어갈 수 있으므로 합산하지 마십시오.',
  );
  if (facts.missed > 0 || facts.missedLocations || selection > 0)
    await expect(dialog.getByLabel(/지정 사유/)).toBeVisible();
  if (selection > 0 && !preview.candidateMisses.missed)
    await expect(dialog).toContainText(
      `모델 선택에 쓴 검증 사진 중 적어도 ${selection}장에서 불량을 놓쳤거나 불량 위치를 찾지 못했습니다.`,
    );
  if (facts.missed === 0 && !selection && facts.missedLocations)
    await expect(dialog).toContainText('평가에서 위치를 찾지 못한 불량 사진이 있는 모델입니다');
  await dialog.getByRole('button', { name: '취소' }).click();

  // 보고서: 같은 이름과 같은 두 수
  const job = await api<{ id: string }>(`/projects/${id}/models/${latest}/reports`, {});
  await until(
    '보고서',
    () => api<{ state: string }>(`/projects/${id}/report-jobs/${job.id}`),
    (s) => s.state === 'completed' || s.state === 'failed',
    300_000,
  );
  const html = (await call<string>(`/projects/${id}/report-jobs/${job.id}/html`)).body;
  expect(html).toContain(`<td>놓친 불량</td><td>${facts.missed}</td>`);
  expect(html).toContain(`<td>위치를 찾지 못한 불량 사진</td><td>${facts.missedLocations}</td>`);
  expect(html).toContain('불량 위치 검출');

  // 모델 비교: 표의 미검은 사진별 판정(보류 전)에서 합격인 불량 사진 수와 같다
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await (await modelRow(page, latest)).getByRole('checkbox', { name: /비교에 넣기/ }).check();
  await (await modelRow(page, previous)).getByRole('checkbox', { name: /비교에 넣기/ }).check();
  expect(await boxes.count()).toBeGreaterThanOrEqual(2);
  const compared = page.waitForResponse((r) => r.url().endsWith('/models/compare'), {
    timeout: 600_000,
  });
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  const cmp = (await (await compared).json()) as Comparison;
  const defective = new Set((cmp.photos ?? []).filter((p) => p.defective).map((p) => p.id));
  expect(defective.size).toBeGreaterThan(0);
  for (const m of cmp.models) {
    const passed = (m.photos ?? []).filter(
      (c) => defective.has(c.photoId) && c.modelVerdict === 'OK',
    ).length;
    expect(m.missed).toBe(passed);
    expect(m.photos?.filter((c) => c.missed)).toHaveLength(passed);
  }
  // 사진별 비교: 두 모델의 판정이 다른 사진 수가 서버 판정과 같다
  const section = page.getByRole('region', { name: '사진별 비교' });
  await expect(section).toBeVisible({ timeout: 120_000 });
  const view = page.locator('.comparison');
  if (disabledOnServer) {
    await expect(view.getByRole('button', { name: '지정 제한 확인…', exact: true })).toHaveCount(2);
    await expect(view.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  }
  if (cmp.split === 'val') {
    await expect(view).toContainText('검증 사진 기준');
    await expect(view).not.toContainText('같은 시험 사진');
  } else {
    await expect(view).toContainText('시험 사진 기준');
    await expect(view).not.toContainText('같은 검증 사진');
  }
  const [a, b] = cmp.models;
  const bCalls = new Map((b?.photos ?? []).map((c) => [c.photoId, c.modelVerdict]));
  const differ = (a?.photos ?? []).filter((c) => bCalls.get(c.photoId) !== c.modelVerdict).length;
  await expect(section.getByTestId('compare-photos-count')).toContainText(
    `판정이 다른 사진 ${differ}장`,
  );
  await section.getByRole('checkbox', { name: '판정이 다른 사진만' }).uncheck();
  await expect(section).not.toContainText('합격 0%');
  const calls = cmp.models.flatMap((row) => row.photos ?? []);
  if ((cmp.photos?.length ?? 0) <= 40) {
    await expect(section.getByText('놓친 불량', { exact: true })).toHaveCount(
      calls.filter((c) => c.missed).length,
    );
  }
  if (calls.some((c) => c.boxes?.length === 0)) await expect(section).toContainText('박스 없음');
  if (calls.some((c) => c.modelVerdict === 'OK' && c.verdict === 'REVIEW'))
    await expect(section).toContainText('합격 후보 → 재검');
  if (calls.some((c) => c.boxes?.length)) await expect(section).toContainText('최고 박스 확신도');
  await section
    .locator('tbody tr')
    .first()
    .getByRole('button', { name: /크게 보기/ })
    .click();
  const viewer = page.getByRole('dialog');
  await expect(viewer).toContainText(/A .* · B /);
  // 사진은 서버가 고정한 근거 사진 주소에서 온다
  await expect(viewer.locator('img').first()).toHaveAttribute('src', /evidence\/photos\//);
  await sleep(300);
  await page.keyboard.press('Escape');
});
