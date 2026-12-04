import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import {
  backend,
  token,
  api,
  detectionImage,
  seedDetection,
  shot,
  trainFast,
  until,
} from './site-helpers';

/** 판정 기준과 보관·보고서는 확인할 사진이 남아 있으면 접혀 있다. 펼쳐서 본다. */
const openFolds = async (page: Page) => {
  await page.locator('details.run-fold').first().waitFor({ state: 'attached' });
  await page.evaluate(() =>
    document
      .querySelectorAll('details.run-fold')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );
};

/**
 * 진짜 백엔드의 모델 삭제·검사 보관·저장 공간·보고서. 사진은 모두 시험이 만든 합성 PNG다.
 * 서버 저장 공간 부족(507)은 실제 디스크를 채울 수 없어 가짜 어댑터 시험(e2e/lifecycle.spec.ts)이 확인한다.
 */
test('모델 삭제의 거절 이유, 검사 보관·삭제, 보고서와 저장 공간 설정을 서버 값과 맞춰 본다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await seedDetection('e2e 보관과 보고서', 40, 28);
  const older = await trainFast(id);
  const newer = await trainFast(id);
  expect(newer).not.toBe(older);

  // 오래된 모델로 검사 한 건을 만든다 (사진 올리기)
  const form = new FormData();
  for (let i = 0; i < 3; i++)
    form.append(
      'files',
      new Blob([new Uint8Array(detectionImage(200 + i, i === 0).buffer)]),
      `chk-${i}.png`,
    );
  const started = await fetch(
    `${backend()}/api/v2/projects/${id}/models/${older}/inspections/upload`,
    {
      method: 'POST',
      headers: { 'X-Vision-Token': token() },
      body: form,
    },
  );
  expect(started.ok).toBeTruthy();
  const run = (await started.json()) as { id: string };
  await until(
    '검사',
    () => api<{ state: string }>(`/projects/${id}/inspections/${run.id}`),
    (r) => ['completed', 'aborted', 'failed', 'needs_review'].includes(r.state),
    180_000,
  );

  // 모델 삭제: 보관하지 않은 검사가 참조하면 이유와 함께 거절한다
  await page.goto(`/p/${id}/train/advanced/models`);
  const table = page.getByRole('table', { name: '완료한 모델' });
  await expect(table).toBeVisible();
  const rows = table.locator('tbody tr');
  await rows.nth(1).getByRole('button', { name: '기록된 설정 보기' }).click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '아직 보관되지 않았습니다' }),
  ).toBeVisible();
  await shot(page, 'lifecycle-1-delete-refused');
  expect((await api<{ items: unknown[] }>(`/projects/${id}/models`)).items.length).toBe(2);

  // 검사 보고서와 보관
  await page.goto(`/p/${id}/result/inspect/${run.id}`);
  await openFolds(page);
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await card.getByRole('button', { name: '현장 검사 보고서' }).click();
  await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
  const html = page.waitForEvent('download');
  await card.getByRole('button', { name: 'HTML로 내려받기' }).click();
  expect(readFileSync((await (await html).path())!, 'utf8')).toContain('<html');
  const xlsx = page.waitForEvent('download');
  await card.getByRole('button', { name: 'XLSX로 내려받기' }).click();
  expect(
    readFileSync((await (await xlsx).path())!)
      .subarray(0, 2)
      .toString(),
  ).toBe('PK');
  await shot(page, 'lifecycle-2-report');
  await expect(card.getByRole('button', { name: '검사 삭제' })).toHaveCount(0);
  await card.getByRole('button', { name: '보관', exact: true }).click();
  await expect(card.getByText(/에 보관했습니다/)).toBeVisible();
  expect(
    (await api<{ archivedAt: string | null }>(`/projects/${id}/inspections/${run.id}/archive`))
      .archivedAt,
  ).not.toBeNull();

  // 보관한 뒤에는 모델을 지울 수 있다
  await page.goto(`/p/${id}/train/advanced/models`);
  await page
    .locator('.model-table tbody tr')
    .nth(1)
    .getByRole('button', { name: '기록된 설정 보기' })
    .click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await until(
    '모델 삭제',
    () => api<{ items: unknown[] }>(`/projects/${id}/models`),
    (m) => m.items.length === 1,
    30_000,
  );
  const afterDelete = await api<{ deletedAt?: string }>(`/projects/${id}/models/${older}/results`);
  expect(afterDelete.deletedAt).toBeTruthy();

  // 검사 삭제
  await page.goto(`/p/${id}/result/inspect/${run.id}`);
  await openFolds(page);
  const card2 = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await card2.getByRole('button', { name: '검사 삭제' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(card2.getByText(/에 삭제했습니다/)).toBeVisible();
  expect(
    (await api<{ deletedAt: string | null }>(`/projects/${id}/inspections/${run.id}/archive`))
      .deletedAt,
  ).not.toBeNull();

  // 검사 목록의 보관 필터: 삭제한 검사는 기본 목록에서 빠지고 삭제 기록에서만 보인다
  await page.goto(`/p/${id}/result/inspect`);
  // 검사 이름은 시작 시각이고, 검사 번호는 이름의 title에 있다
  const runs = page.locator('.run-list .run-item');
  const deleted = await api<{ items: { id: string; deletedAt: string | null }[] }>(
    `/projects/${id}/inspections?archive=deleted`,
  );
  expect(deleted.items.map((r) => r.id)).toContain(run.id);
  await expect(runs.filter({ has: page.locator(`b[title*="${run.id.slice(0, 6)}"]`) })).toHaveCount(
    0,
  );
  await page
    .getByRole('radiogroup', { name: '검사 기록 보기' })
    .getByText('삭제 기록', { exact: true })
    .click();
  await expect(page.getByRole('radio', { name: '삭제 기록' })).toBeChecked();
  const gone = runs.filter({ has: page.locator(`b[title*="${run.id.slice(0, 6)}"]`) });
  await expect(gone).toHaveCount(1);
  await expect(gone).toContainText('삭제됨');
  await expect(gone.getByRole('button', { name: /열기/ })).toBeDisabled();
  await shot(page, 'lifecycle-4-archive-filter');

  // 관리 화면: 서버의 저장 공간과 같은 값, 자동 정리 설정
  const server = await api<{
    bytes: { photos: number; models: number; runs: number; caches: number };
    freeBytes: number;
    minimumFreeBytes: number;
  }>('/server/disk-usage');
  await page.goto('/admin/storage');
  await expect(page.getByRole('heading', { level: 1, name: '저장 공간' })).toBeVisible();
  const shown = await page.locator('.disk-card p.small').first().innerText();
  const free = Number(/여유 공간 ([\d.]+) GB/.exec(shown)?.[1]);
  // 같은 서버에서 다른 작업이 파일을 쓰므로 조회 사이의 변화는 허용한다.
  expect(Math.abs(free - server.freeBytes / 1024 ** 3)).toBeLessThan(2);
  expect(shown).toContain(`최소 여유 ${(server.minimumFreeBytes / 1024 ** 3).toFixed(1)} GB`);
  await page.getByRole('combobox').selectOption(id);
  await page.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await page.getByLabel('남길 모델 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/다음 학습부터 사용 중인 모델과 최근 2개를 남깁니다/)).toBeVisible();
  expect(
    (await api<{ keepRecentModels: number | null }>(`/projects/${id}/retention`)).keepRecentModels,
  ).toBe(2);
  await shot(page, 'lifecycle-3-storage');

  // 모델 보고서
  await page.goto(`/p/${id}/result`);
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
});
