import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { OPENED } from './opened';
import {
  api,
  call,
  expectLedgerName,
  requirePassCandidates,
  trainFast,
  until,
  uploadGoodAndBad,
} from './site-helpers';

/** 학습을 마쳤지만 운영 모델로 지정하지 않은 분류 프로젝트. 이 상태의 검사는 모두 비운영 검사다. */
async function trainedProject(name: string) {
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await uploadGoodAndBad(id);
  return { id, model: await trainFast(id) };
}

/** 따옴표 안의 쉼표와 줄바꿈을 지키는 CSV 읽기 */
function csvRows(text: string): string[][] {
  const rows: string[][] = [[]];
  for (const [, quoted, plain, end] of text
    .replace(/^\uFEFF/, '')
    .trim()
    .matchAll(/(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/g)) {
    rows.at(-1)!.push(quoted?.replaceAll('""', '"') ?? plain ?? '');
    if (end === '') break;
    if (end !== ',') rows.push([]);
  }
  return rows;
}

async function inspect(id: string, model: string, count: number) {
  const body = new FormData();
  for (let i = 0; i < count; i++)
    body.append(
      'files',
      new Blob([new Uint8Array(partImage(7000 + i, i % 2 === 0))]),
      `점검-${i}.png`,
    );
  const run = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body,
  });
  expect(run.status).toBeLessThan(300);
  await until(
    `검사 사진 ${count}장`,
    () => api<{ state: string; processed: number }>(`/projects/${id}/inspections/${run.body.id}`),
    (r) => r.state === 'completed' && r.processed === count,
  );
  return `/projects/${id}/inspections/${run.body.id}`;
}

test('운영 모델이 없다는 안내가 첫 화면에 먼저 나오고, 지정하기 전의 30장은 비운영 검사로 따로 센다', async ({
  page,
}) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, model } = await trainedProject('현황 점검');
  await inspect(id, model, 30);
  // 전달하지 못한 알림이 여러 건 쌓인 현황. 나머지 값은 서버의 응답 그대로다.
  await page.route(`**/projects/${id}/operations-status`, async (route) => {
    const response = await route.fetch();
    const failedAlerts = Array.from({ length: 6 }, (_, i) => ({
      deliveryId: 40 + i,
      type: 'backup_failed',
      failedAt: '2026-05-01T04:05:06+00:00',
      attempts: 10,
    }));
    await route.fulfill({ response, json: { ...(await response.json()), failedAlerts } });
  });
  await page.goto(`/p/${id}/operate`);
  const alerts = page.getByText('운영 알림 전송 실패', { exact: false }).first();
  await expect(alerts).toBeAttached();
  const missing = page
    .getByText('운영 모델을 지정하면 운영을 시작합니다', { exact: false })
    .first();
  await expect(missing).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('button', { name: '결과 확인으로' })).toBeInViewport({ ratio: 1 });
  expect((await missing.boundingBox())!.y).toBeLessThan((await alerts.boundingBox())!.y);

  // 지정하기 전에 검사한 30장은 지정한 뒤에도 운영 검사가 아니다.
  await api(`/projects/${id}/models/${model}/active`, { reason: '합성 사진 시험' }, 'PUT');
  await page.reload();
  await expect(missing).toHaveCount(0);
  const today = page.getByRole('region', { name: '오늘 검사' });
  const figures = today.locator('.op-stats > div');
  await expect(figures).toHaveText([
    '0장운영 검사',
    '30장비운영 검사',
    '0장합격',
    '0장불합격',
    /^0장/,
    /^0장/,
  ]);
  // 두 수는 같은 줄에 나란히 있다.
  const [first, second] = [await figures.nth(0).boundingBox(), await figures.nth(1).boundingBox()];
  expect(second!.y).toBe(first!.y);
  await expect(today).toContainText('비운영 검사는 합격, 불합격 등 다른 수에 넣지 않습니다.');
  // 운영 추이도 같은 30장을 비운영 검사로 보고 세지 않는다.
  const trends = await api<{ totals: { total: number } }>(`/projects/${id}/operation-trends`);
  expect(trends.totals.total).toBe(0);
});

test('결정 기록에서 고른 판정은 표와 주소, 내려받은 파일에 똑같이 적용된다', async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, model } = await trainedProject('판정별 기록');
  await api(`/projects/${id}/models/${model}/active`, { reason: '합성 사진 시험' }, 'PUT');
  // 모델이 불합격으로 보지 않는 사진이 있어야 판정별로 나눈 표가 전체와 다르다.
  await requirePassCandidates(id, model, { '점검-11': partImage(7011, false) });
  const run = await inspect(id, model, 12);
  // 세 장은 사람이 불합격으로 확정한다. 나머지는 모델이 내린 판정 그대로 남는다.
  const photos = await api<{ items: { id: string; decisionRevision: number }[] }>(run + '/photos');
  const { policyRevision } = await api<{ policyRevision: string }>(run);
  for (const photo of photos.items.slice(0, 3))
    await api(`${run}/photos/${photo.id}/decision`, {
      decision: 'NG',
      override: true,
      revision: photo.decisionRevision,
      policyRevision,
    });
  const all = await api<{ items: { verdict: string; name: string }[] }>(
    `/projects/${id}/decisions?limit=1000`,
  );
  const chosen = '불합격';
  const expected = all.items.filter((d) => d.verdict === chosen).map((d) => d.name);
  expect(expected.length).toBeGreaterThan(0);
  expect(expected.length).toBeLessThan(all.items.length);

  await page.goto(`/p/${id}/operate/records`);
  const rows = page.locator('table.decision-table tbody tr');
  await expect(rows).toHaveCount(all.items.length);
  const verdict = page.getByRole('search').getByLabel('판정');
  await expect(verdict.locator('option')).toHaveText(['전체', '합격', '불합격', '재검']);
  await verdict.selectOption(chosen);
  // 고르기만 한 조건으로는 표도 파일도 바뀌지 않는다.
  await expect(page.getByRole('button', { name: 'CSV로 내려받기' })).toBeDisabled();
  await page.getByRole('search').getByRole('button', { name: '검색', exact: true }).click();
  await expect(rows).toHaveCount(expected.length);
  await expect(page).toHaveURL((url) => url.searchParams.get('verdict') === chosen);
  // 화면이 새 주소로 다시 그려져도 누른 단추를 떠나지 않는다.
  await expect(page.getByRole('button', { name: '검색', exact: true })).toBeFocused();
  await expect(page.locator('p', { hasText: '검색 조건:' })).toHaveText(
    `검색 조건: 판정 ${chosen}`,
  );

  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const ledger = await downloaded;
  const filename = ledger.suggestedFilename();
  expectLedgerName(filename, '판정별 기록', 'csv', true);
  const chunks: Buffer[] = [];
  for await (const part of await ledger.createReadStream()) chunks.push(part);
  const [head, ...lines] = csvRows(Buffer.concat(chunks).toString());
  const column = head!.indexOf('판정');
  expect(column).toBeGreaterThan(-1);
  expect(lines).toHaveLength(expected.length);
  expect(new Set(lines.map((line) => line[column]))).toEqual(new Set([chosen]));
  const started = `내려받기를 시작했습니다. ${filename} · ${expected.length}건`;
  await expect(page.locator('#main').getByText(started)).toBeVisible();

  // 주소를 다시 열어도 같은 조건이다. 해제하면 주소에서도 사라진다.
  await page.reload();
  await expect(verdict).toHaveValue(chosen);
  await expect(rows).toHaveCount(expected.length);
  await page.getByRole('button', { name: '검색 해제' }).click();
  await expect(rows).toHaveCount(all.items.length);
  await expect(verdict).toHaveValue('');
  await expect(page.getByRole('searchbox', { name: '검색어' })).toBeFocused();
  expect(new URL(page.url()).searchParams.has('verdict')).toBe(false);
});

test('관리 요약의 할 일은 그 일을 하는 화면의 칸을 바로 연다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const one = await api<{ id: string }>('/projects', { name: '첫 공정', task: 'classification' });
  const two = await api<{ id: string }>('/projects', { name: '둘째 공정', task: 'classification' });
  let affected = [{ id: one.id, name: '첫 공정' }];
  let grouped = false;
  await page.route(/\/server\/admin-summary(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    const summary = await response.json();
    const alerts = {
      projectsChecked: 2,
      projectsWithIssues: affected.length,
      incomplete: false,
      storageIssues: ['backup_failed'],
      failedAlerts: 2,
      heldAlerts: 1,
      blockedMailProjects: 1,
      stoppedInputs: 1,
      affectedProjects: affected,
      projectIdsByAlert: grouped
        ? {
            failedAlerts: [one.id, two.id],
            heldAlerts: [two.id],
            blockedMailProjects: [one.id],
            stoppedInputs: [two.id],
          }
        : undefined,
    };
    await route.fulfill({ response, json: { ...summary, alerts } });
  });
  // 운영 현황에는 전달하지 못한 알림과 멈춘 입력이 실제로 있는 상태를 만든다.
  await page.route(`**/projects/${one.id}/operations-status`, async (route) => {
    const response = await route.fetch();
    const failedAlerts = [
      {
        deliveryId: 42,
        type: 'backup_failed',
        failedAt: '2026-05-01T04:05:06+00:00',
        attempts: 10,
      },
    ];
    await route.fulfill({ response, json: { ...(await response.json()), failedAlerts } });
  });
  const tile = page.locator('[aria-labelledby="summary-alerts"]');
  for (const [text, address, anchor] of [
    ['예약 백업 실패', '/admin/storage#backup-title', 'backup-title'],
    ['전송하지 못한 운영 알림 2건', `/p/${one.id}/operate#op-notices`, 'op-notices'],
    [
      '웹훅 전송을 보류한 운영 알림 1건',
      `/admin/line-keys?project=${one.id}#webhook-title`,
      'webhook-title',
    ],
    [
      '메일 중계 서버 설정 확인이 필요한 프로젝트 1개',
      `/admin/line-keys?project=${one.id}#alert-mail-title`,
      'alert-mail-title',
    ],
  ] as const) {
    await page.goto('/admin');
    await tile.getByRole('link', { name: text, exact: true }).click();
    await expect(page).toHaveURL(address);
    const target = page.locator('#' + anchor);
    await expect(target).toBeFocused();
    await expect(target).toBeInViewport();
    // 고정된 머리와 탭 아래에 온다.
    const covered = await target.evaluate((el) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + 8, Math.max(r.top, 0) + 4);
      return !(top && (el === top || el.contains(top)));
    });
    expect(covered, text).toBe(false);
  }

  // 어느 프로젝트의 일인지 하나로 좁혀지지 않으면 단정하지 않고 같은 칸의 목록을 연다.
  affected = [...affected, { id: two.id, name: '둘째 공정' }];
  await page.goto('/admin');
  const list = tile.locator('details[data-affected]');
  await expect(list).not.toHaveAttribute('open', /.*/);
  await tile.getByRole('button', { name: '전송하지 못한 운영 알림 2건' }).click();
  await expect(list.locator('summary')).toBeFocused();
  await expect(list.getByRole('link', { name: '둘째 공정 운영 현황' })).toBeVisible();

  // 종류별로 알려 주는 서버에서는 해당하는 현장으로만 이어진다.
  grouped = true;
  await page.reload();
  await expect(
    tile.getByRole('link', { name: '웹훅 전송을 보류한 운영 알림 1건' }),
  ).toHaveAttribute('href', `/admin/line-keys?project=${two.id}#webhook-title`);
  await expect(tile.getByRole('link', { name: /메일 중계 서버 설정 확인/ })).toHaveAttribute(
    'href',
    `/admin/line-keys?project=${one.id}#alert-mail-title`,
  );
  await tile.getByRole('button', { name: '전송하지 못한 운영 알림 2건' }).click();
  for (const project of affected)
    await expect(tile.getByRole('link', { name: project.name, exact: true })).toHaveAttribute(
      'href',
      `/p/${project.id}/operate#op-notices`,
    );
});

test(
  '라인 연동의 예제는 접혀 있고 적은 만큼 높아지는 칸에는 안쪽 스크롤이 없다',
  { tag: OPENED },
  async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    const { id } = await api<{ id: string }>('/projects', {
      name: '예제 접기',
      task: 'classification',
    });
    await page.goto('/admin/line-keys?project=' + id);
    const name = page.getByLabel('라인 키 이름', { exact: true });
    await name.fill(
      '첫 줄은 장비가 놓인 곳을 적고 둘째 줄까지 이어지는 긴 이름입니다. '.repeat(4).trim(),
    );
    const mail = page.locator('#alert-mail-recipients');
    await mail.evaluate((el: HTMLTextAreaElement) => {
      // 메일 중계 서버가 없는 설치에서는 읽기 전용이다. 여기서는 높이만 잰다.
      el.value = ['a', 'b', 'c', 'd', 'e'].map((x) => x + '@localhost').join('\n');
    });
    for (const field of [name, mail]) {
      const { inner, outer } = await field.evaluate((el) => ({
        inner: el.scrollHeight,
        outer: el.clientHeight,
      }));
      expect(inner).toBeLessThanOrEqual(outer);
    }
    await name.fill('검사 장비');
    await page.getByRole('button', { name: '키 발급', exact: true }).click();
    await page.getByRole('button', { name: '복사했습니다. 닫기' }).click();
    const example = page.getByLabel('라인 PC 호출 예 (Python)');
    const fold = page.locator('summary', { hasText: '예제 프로그램과 호출 규칙 보기' });
    await expect(fold).toBeVisible();
    await expect(example).toBeHidden();
    // 모델이 없다는 안내는 접힌 곳에 숨기지 않는다.
    await expect(page.getByText(/학습을 마친 모델이 없/)).toBeVisible();
    await fold.click();
    await expect(example).toBeVisible();
    await expect(example).toContainText('Idempotency-Key');
  },
);
