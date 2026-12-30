import { expect, test, type BrowserContext, type Locator, type Page } from '@playwright/test';
import type { InspectionPhoto, RoutingForecast } from '../src/api/generated';
import { designate } from '../e2e/designate';
import { partImage } from './images';
import { downloadInspectionReport } from './inspection-report';
import { join } from 'node:path';
import { api, call, trainFast, until, upload } from './site-helpers';

/**
 * 진짜 백엔드가 만든 보고서의 첫 쪽(서명용 요약)과 화면 안의 사용 설명서.
 * 사진은 모두 시험이 만든 합성 PNG다. 첫 쪽의 숫자를 서버의 검사 기록에서 다시 세어 맞춘다.
 */
test.use({ actionTimeout: 20_000 });

async function stubPrint(context: BrowserContext) {
  await context.addInitScript(() => {
    window.print = () => {
      const w = window as { printed?: number };
      w.printed = (w.printed ?? 0) + 1;
    };
  });
}

async function openPrint(context: BrowserContext, card: Locator) {
  await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
  const opened = context.waitForEvent('page');
  await card.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
  const popup = await opened;
  await popup.waitForURL(/^blob:/);
  await expect
    .poll(() => popup.evaluate(() => (window as { printed?: number }).printed ?? 0))
    .toBe(1);
  return popup;
}

const kpi = (cover: Locator, label: string) =>
  cover.locator(`.kpi:has(.k-label:text-is("${label}"))`);

/** 인쇄 매체에서 첫 쪽이 A4 한 쪽(여백을 뺀 186 × 271 mm)에 들어가고, PDF로 저장된다. */
async function printable(popup: Page, name: string) {
  await popup.setViewportSize({ width: 1366, height: 768 });
  const cover = popup.locator('section.cover');
  const detail = popup.locator('main.detail');
  expect((await cover.boundingBox())!.width).toBeGreaterThan(1000);
  expect((await cover.boundingBox())!.width).toBe((await detail.boundingBox())!.width);
  await popup.setViewportSize({ width: 703, height: 1024 });
  await popup.emulateMedia({ media: 'print', colorScheme: 'light' });
  const box = await popup.locator('section.cover').boundingBox();
  expect(box!.height).toBeLessThanOrEqual(1024);
  // A4의 인쇄 가능 폭은 정수 픽셀이 아니다. 끝 한 칸이 잘려도 오른쪽 세로선은 온전히 남는다.
  for (const region of [
    cover.locator('.kpi').last(),
    cover.locator('.figure').last(),
    cover.locator('.sign-table'),
    detail.locator('table').last(),
  ]) {
    const edge = await region.boundingBox();
    expect(edge!.x + edge!.width).toBeLessThanOrEqual(702);
  }
  // 확인용 그림은 저장소 밖(MV_CAPTURE_DIR)에만 남긴다
  if (process.env.MV_CAPTURE_DIR)
    await popup
      .locator('section.cover')
      .screenshot({ path: join(process.env.MV_CAPTURE_DIR, `http-report-cover-${name}.png`) });
  // 긴 표의 마지막 한 줄만 새 쪽으로 밀리지 않도록 마지막 세 줄은 함께 인쇄한다.
  const last = detail.locator('table').last();
  if ((await last.locator('tbody tr').count()) >= 3) {
    const bottom = last.locator('tbody tr:nth-last-child(2)');
    expect(await bottom.evaluate((row) => getComputedStyle(row).breakAfter)).toBe('avoid');
  }
  const pdf = await popup.pdf({ format: 'A4', preferCSSPageSize: true });
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-');
  // 첫 쪽 다음에 상세 기록이 이어진다 (두 쪽 이상)
  expect((pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) ?? []).length).toBeGreaterThan(1);
}

test('모델·현장 검사 보고서의 첫 쪽이 서버 기록과 맞고 A4로 인쇄된다', async ({
  page,
  context,
}) => {
  test.setTimeout(900_000);
  await stubPrint(context);
  const { id } = await api<{ id: string }>('/projects', {
    name: '보고서 첫 쪽 시험',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = `/projects/${id}`;
  await upload(
    id,
    Array.from({ length: 24 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 12 ? '양품' : '불량'}/${i}.png`,
      buffer: partImage(i + 30, i >= 12),
    })),
  );
  const model = await trainFast(id);

  // 모델 결과 보고서
  await page.goto(`/p/${id}/result`);
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  const modelCard = page.locator('.report-box').first();
  await expect(modelCard.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
  await expect(modelCard).toContainText('보고서 요청 시각');
  // 만든 보고서의 창은 첫 카드의 단추 위에 놓인다. 닫으면 지정한 뒤에도 닫혀 있고, 단추를 누르면 다시 열린다.
  await modelCard.getByRole('button', { name: '닫기', exact: true }).click();
  await designate(
    page,
    page.getByRole('button', { name: '운영 모델로 지정…', exact: true }),
    '보고서 시험',
  );
  expect(await api(base)).toMatchObject({ activeModelId: model });
  await expect(page.locator('.result-title')).toContainText('운영 중');
  await expect(page.locator('.report-panel')).toHaveCount(0);
  await modelCard.getByRole('button', { name: '모델 결과 보고서', exact: true }).click();
  await expect(modelCard).toContainText('운영 모델이나 판정 근거가 바뀌었습니다.');
  await expect(modelCard.getByRole('button', { name: '인쇄·PDF로 저장' })).toBeHidden();
  await modelCard.getByText('변경 전 보고서 보기').click();
  const oldDownload = page.waitForEvent('download');
  await modelCard.getByRole('button', { name: 'HTML로 내려받기' }).click();
  const oldName = (await oldDownload).suggestedFilename();
  expect(oldName).toMatch(/\.html$/);
  const oldNumber = oldName.match(/RPT-[0-9A-F]{10}/)?.[0];
  expect(oldNumber).toBeTruthy();
  await expect(modelCard).toContainText(oldNumber!);
  await modelCard.getByRole('button', { name: /다시 만들기/ }).click();
  const modelPopup = await openPrint(context, modelCard);
  await expect(modelCard).not.toContainText('변경 전 보고서 보기');
  const modelCover = modelPopup.locator('section.cover');
  const forecast = await api<RoutingForecast>(base + '/models/' + model + '/routing-forecast');
  await expect(modelCover).toContainText(forecast.modelUse!.sentence);
  const documentNumber = await modelCover.locator('.doc-id dd').first().innerText();
  expect(documentNumber).toMatch(/^RPT-[0-9A-F]{10}$/);
  expect(documentNumber).not.toBe(oldNumber);
  await expect(modelCard).toContainText(documentNumber);
  expect(await modelPopup.title()).toContain(documentNumber);
  for (const label of ['HTML로 내려받기', 'XLSX로 내려받기', '불량 사진 집계 CSV 내려받기']) {
    const transfer = page.waitForEvent('download');
    await modelCard.getByRole('button', { name: label }).click();
    const file = await transfer;
    expect(file.suggestedFilename()).toContain(documentNumber);
    expect(file.suggestedFilename()).not.toBe(oldName);
    expect(await file.failure()).toBeNull();
  }
  await expect(modelCover.getByRole('heading', { level: 1 })).toContainText('모델 결과 보고서');
  await expect(modelCover.locator('.facts')).toContainText('현재 운영 모델');
  await expect(kpi(modelCover, '평가 사진')).not.toContainText('미측정');
  await expect(modelCover.locator('svg.chart')).toHaveCount(2);
  await expect(modelCover.getByRole('region', { name: '자동 합격 근거' })).toBeVisible();
  await expect(
    modelCover.getByRole('region', { name: '확인 및 승인' }).getByRole('table'),
  ).toContainText('승인');
  await printable(modelPopup, 'model');
  await modelPopup.close();

  // 현장 검사: 사진 6장, 첫 사진을 사람이 불량으로 고친다
  const form = new FormData();
  for (let i = 0; i < 6; i++)
    form.append('files', new Blob([new Uint8Array(partImage(900 + i, i % 3 === 0))]), `c${i}.png`);
  const start = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = `${base}/inspections/${start.body.id}`;
  const first = await until(
    '현장 검사',
    () => api<{ items: InspectionPhoto[] }>(`${run}/photos`),
    (r) => r.items.length === 6,
    180_000,
  );
  await until(
    '검사 끝',
    () => api<{ state: string }>(run),
    (r) => ['completed', 'needs_review'].includes(r.state),
    180_000,
  );
  const info = await api<{ policyRevision: string }>(run);
  const target = first.items[0]!;
  await api(`${run}/photos/${target.id}/decision`, {
    decision: 'NG',
    override: true,
    revision: target.decisionRevision,
    policyRevision: info.policyRevision,
  });
  const rows = (await api<{ items: InspectionPhoto[] }>(`${run}/photos`)).items;
  const misses = rows.filter((r) => r.verdict === 'OK' && r.decision === 'NG').length;
  const unseen = rows.filter((r) => r.verdict === 'OK' && !r.decision).length;

  await page.goto(`/p/${id}/operate/inspect/${start.body.id}`);
  await page.locator('details.run-fold').first().waitFor({ state: 'attached' });
  await page.evaluate(() =>
    document
      .querySelectorAll('details.run-fold')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );
  const card = page.getByRole('group', { name: '보고서와 CSV' });
  await expect(card.getByRole('button', { name: '현장 검사 보고서', exact: true })).toBeVisible();
  await downloadInspectionReport(card, false);
  const runPopup = await openPrint(context, card);
  const runCover = runPopup.locator('section.cover');
  await expect(runCover.getByRole('heading', { level: 1 })).toContainText('현장 검사 보고서');
  await expect(kpi(runCover, '놓친 불량 정정').locator('.k-value')).toHaveText(
    rows.some((r) => r.verdict === 'OK') ? `${misses}장` : '자동 합격 없음',
  );
  await expect(runCover).toContainText('모델 판단대로였다면 놓쳤을 불량');
  await expect(kpi(runCover, '확인 없이 자동 합격').locator('.k-value')).toHaveText(`${unseen}장`);
  await expect(runCover.locator('.facts')).toContainText('사진 6장');
  await expect(runCover.locator('svg.chart')).toHaveCount(2);
  await printable(runPopup, 'inspection');
  // 실제 첫 쪽에 검사 기준 변경, 두 사람 확인, 이견과 현재 검사 영역이 모두 들어가는 경우의 인쇄 여백.
  await runCover.evaluate((cover) => {
    const facts = cover.querySelector('.facts dl')!;
    for (const [label, value] of [
      [
        '검사 기준 변경',
        '1회 · 모든 구간을 포함합니다. 사진 번호별로 검사 기준 변경 기록을 확인하십시오.',
      ],
      ['마지막 구간 검사 영역', '판 1 · 사진 전체'],
      ['현재 판정의 두 사람 확인', '확인 대기 1장 · 동의 2장 · 다른 의견 1장 · 대조 불가 1장'],
      ['의견이 달랐던 사진', '2장 · 이 가운데 담당자가 이견을 정리한 사진 1장'],
      ['합격으로 정리한 이견', '1장 (사진 번호 3) · 한 사람 이상이 불합격으로 판정했습니다.'],
      ['두 사람 확인 목록의 답', '동의 2건 · 다른 의견 1건 · 되돌림 1건'],
      [
        '현재 검사 영역',
        '판 2 · 검사 뒤 영역이 바뀌었습니다. 검사 당시의 자동 합격은 이 보고서에서 재검으로 표시하고, 당시 판정은 따로 적습니다.',
      ],
    ] as const) {
      const term = document.createElement('dt');
      const description = document.createElement('dd');
      term.textContent = label;
      description.textContent = value;
      facts.append(term, description);
    }
    const notes = cover.querySelector('.notes')!;
    while (notes.children.length < 8) {
      const note = document.createElement('li');
      note.textContent =
        '판정 당시의 두 사람 확인 설정을 알 수 없어 당시 합격이었는지 확인할 수 없는 재검 사진이 1장 있습니다.';
      notes.append(note);
    }
    document.querySelector('main.detail')!.remove();
  });
  await expect(runCover.getByText('현재 검사 영역', { exact: true })).toBeVisible();
  expect((await runCover.boundingBox())!.height).toBeLessThanOrEqual(1024);
  const firstPage = await runPopup.pdf({ preferCSSPageSize: true });
  expect(firstPage.toString('latin1').match(/\/Type\s*\/Page\b/g)).toHaveLength(1);
  await runPopup.close();

  // 다른 담당자가 같은 검사에서 한 장을 더 확정하면 갱신 전 내려받기도 변경을 확인한다.
  const next = rows.find((row) => row.id !== target.id)!;
  await api(`${run}/photos/${next.id}/decision`, {
    decision: 'NG',
    override: true,
    revision: next.decisionRevision,
    policyRevision: info.policyRevision,
  });
  const html = card.getByRole('button', { name: 'HTML로 내려받기' });
  const downloads: string[] = [];
  page.on('download', (file) => downloads.push(file.suggestedFilename()));
  if (await html.isVisible()) await html.click();
  await expect(card).toContainText('검사 기록이 바뀌었습니다.');
  await expect(html).toBeHidden();
  expect(downloads).toEqual([]);
  await card.getByRole('button', { name: /다시 만들기/ }).click();
  const updatedPopup = await openPrint(context, card);
  const updatedRow = updatedPopup
    .locator('main.detail table')
    .filter({ hasText: '현재 판정' })
    .locator('tbody tr')
    .filter({ has: updatedPopup.getByRole('cell', { name: next.name, exact: true }) });
  await expect(updatedRow.getByRole('cell').nth(4)).toHaveText('불합격');
  await expect(card).not.toContainText('변경 전 보고서 보기');
  await updatedPopup.close();
});

test('진짜 서버 빌드에서도 도움말이 이 서버의 파일만으로 열린다', async ({
  page,
  context,
  baseURL,
}) => {
  const outside: string[] = [];
  context.on('request', (r) => {
    if (!r.url().startsWith(baseURL!) && !/^(blob|data):/.test(r.url())) outside.push(r.url());
  });
  await page.goto('/');
  const opened = context.waitForEvent('page');
  await page.getByRole('link', { name: /^도움말:/ }).click();
  const manual = await opened;
  await expect(manual.getByRole('heading', { level: 1, name: '처음 10분' })).toBeVisible();
  await manual.goto('/help/reports');
  await expect(manual.getByRole('heading', { level: 1, name: '보고서와 서명' })).toBeVisible();
  const figures = manual.locator('.help-doc img');
  // 그림 수는 설명서를 고칠 때마다 달라진다. 여기서는 있는 그림이 모두 열리는지 본다.
  await expect(figures).not.toHaveCount(0);
  for (const img of await figures.all()) {
    await img.scrollIntoViewIfNeeded();
    await expect
      .poll(() => img.evaluate((e) => (e as HTMLImageElement).naturalWidth))
      .toBeGreaterThan(0);
  }
  expect(outside).toEqual([]);
});
