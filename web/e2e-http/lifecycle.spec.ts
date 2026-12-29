import { downloadInspectionReport } from './inspection-report';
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
  // CPU 학습 두 번이 서버 부하를 따른다. 학습마다 기한은 그대로이고 진행 중일 때만 더 기다린다 (trainFast).
  test.setTimeout(1_800_000);
  const { id } = await seedDetection('e2e 보관과 보고서', 40, 28);
  // 첫 학습을 기다리며 열어 둔 패키지 화면은 완료 뒤에 다시 열지 않아도 갱신되어야 한다.
  const [older] = await Promise.all([
    trainFast(id),
    (async () => {
      await until(
        '첫 학습 접수',
        () =>
          api<{ lastTraining?: { state: string } | null; latestModelId?: string }>(
            `/projects/${id}`,
          ),
        (project) => !!(project.lastTraining?.state || project.latestModelId),
      );
      await page.goto(`/p/${id}/operate/model/package`);
    })(),
  ]);
  await expect(page.getByRole('button', { name: '패키지 만들기', exact: true })).toBeVisible({
    timeout: 15000,
  });
  await expect(page.getByText('학습을 마친 모델이 없습니다', { exact: true })).toHaveCount(0);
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
  const run = (await started.json()) as { id: string; trial: boolean };
  expect(run.trial).toBe(true);
  await until(
    '검사',
    () => api<{ state: string }>(`/projects/${id}/inspections/${run.id}`),
    (r) => ['completed', 'aborted', 'failed', 'needs_review'].includes(r.state),
    180_000,
  );

  // 검사 목록: 번호를 눌러도 ‘열기’와 같은 검사가 열린다
  await page.goto(`/p/${id}/operate/inspect`);
  const listed = page.locator('.run-list .run-item');
  await listed.getByRole('link', { name: `검사 번호 ${run.id.slice(0, 6)}`, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/operate/inspect/${run.id}$`));
  // 사진만 여는 창의 제목은 파일 이름이다
  await page.goto(`/p/${id}/operate/inspect/${run.id}`);
  await page
    .locator('.run-table tbody tr')
    .filter({ hasText: 'chk-0.png' })
    .getByRole('button', { name: /확인$/ })
    .click();
  const opening = page.waitForEvent('popup');
  await page.getByRole('link', { name: /^새 창에서 사진 보기/ }).click();
  const photo = await opening;
  await expect(photo).toHaveTitle('chk-0.png');
  await expect(photo.locator('img')).toHaveCount(1);
  expect(new URL(photo.url()).searchParams.get('size')).toBe('2560');
  await photo.close();

  // 모델 삭제: 보관하지 않은 검사가 참조하면 이유와 함께 거절한다
  await page.goto(`/p/${id}/operate/model`);
  const table = page.getByRole('table', { name: '완료한 모델' });
  await expect(table).toBeVisible();
  const rows = table.locator('tbody tr');
  await rows.nth(1).getByRole('button', { name: '기록된 설정 보기' }).click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    '번호 ' + older.replace(/^job_/, '').slice(0, 6),
  );
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '아직 보관되지 않았습니다' }),
  ).toBeVisible();
  const receipt = page
    .getByRole('alert')
    .getByRole('link', { name: `검사 ${run.id.slice(0, 6)} 열기` });
  const path = `/p/${id}/operate/inspect/${run.id}`;
  await expect(receipt).toHaveAttribute('href', path);
  const viewport = page.viewportSize()!;
  await page.setViewportSize({ ...viewport, width: 880 });
  await expect(page.locator('.model-card .model-delete').getByRole('link')).toHaveAttribute(
    'href',
    path,
  );
  await page.setViewportSize(viewport);
  await expect(table).toBeVisible();
  await shot(page, 'lifecycle-1-delete-refused');
  await expect(receipt).toBeVisible();
  await receipt.click({ timeout: 10000 });
  await expect(page).toHaveURL(new RegExp(path + '$'));
  await expect(page.locator('.inspection .eyebrow').first()).toContainText(run.id.slice(0, 6));
  expect((await api<{ items: unknown[] }>(`/projects/${id}/models`)).items.length).toBe(2);

  // 목록이 늦거나 끊겨도 접수 당시의 모델 번호와 판정 기준은 그대로다.
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname.endsWith(`/projects/${id}/models`),
    async (route) => {
      await delayed;
      await route.fulfill({ status: 503, json: { detail: '목록 읽기 실패' } });
    },
    { times: 1 },
  );
  const policy = page.locator('details.run-fold').first();
  const number = '번호 ' + older.replace(/^job_/, '').slice(0, 6);
  const missing = '모델 목록에서 이 모델을 찾지 못했습니다';
  try {
    await page.goto(`/p/${id}/operate/inspect/${run.id}`);
    await openFolds(page);
    await expect(policy).toContainText('모델 목록을 불러오는 중');
    await expect(policy).not.toContainText(missing);
    await expect(policy).toContainText(number);
    await expect(policy).toContainText('불합격');
  } finally {
    release();
  }
  await expect(policy.getByRole('alert')).toContainText('모델 목록을 불러오지 못했습니다.');
  await expect(policy).not.toContainText(missing);
  await expect(policy).toContainText(number);
  await policy.getByRole('button', { name: '다시 시도' }).click();
  await expect(policy.getByRole('alert')).toHaveCount(0);
  await expect(policy).not.toContainText('모델 목록을 불러오는 중');
  await expect(policy).not.toContainText(missing);
  const recordedModel = await policy.locator('.keylist li').first().innerText();
  expect(recordedModel).toContain(number);
  expect(recordedModel.match(/\d{4}-\d\d-\d\d \d\d:\d\d/g)).toHaveLength(1);

  // 검사 보고서와 보관
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  // 지정하지 않은 모델의 기록은 보관 전에도 시험이다. 현장 보고서는 report-cover에서 같은 내보내기를 검증한다.
  await downloadInspectionReport(page.getByRole('group', { name: '보고서와 CSV' }), true);
  await shot(page, 'lifecycle-2-report');
  await expect(card.getByRole('button', { name: '검사 삭제' })).toHaveCount(0);
  await card.getByRole('button', { name: '보관', exact: true }).click();
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: '보관', exact: true })
    .click();
  await expect(card.getByText(/에 보관했습니다/)).toBeVisible();
  expect(
    (await api<{ archivedAt: string | null }>(`/projects/${id}/inspections/${run.id}/archive`))
      .archivedAt,
  ).not.toBeNull();

  // 보관한 뒤에는 모델을 지울 수 있다
  await page.goto(`/p/${id}/operate/model`);
  await page
    .locator('.model-table tbody tr')
    .nth(1)
    .getByRole('button', { name: '기록된 설정 보기' })
    .click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    '번호 ' + older.replace(/^job_/, '').slice(0, 6),
  );
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  await until(
    '모델 삭제',
    () => api<{ items: unknown[] }>(`/projects/${id}/models`),
    (m) => m.items.length === 1,
    30_000,
  );
  const afterDelete = await api<{ deletedAt?: string }>(`/projects/${id}/models/${older}/results`);
  expect(afterDelete.deletedAt).toBeTruthy();

  const record = `/projects/${id}/inspections/${run.id}`;
  const { policyRevision } = await api<{ policyRevision: string }>(record);
  const reviews = await api<{ items: { id: string; decisionRevision: number }[] }>(
    record + '/photos?verdict=REVIEW',
  );
  const first = reviews.items[0]!;
  const decision = `${record}/photos/${first.id}/decision`;
  const saved = await api<{ decisionRevision: number }>(decision, {
    decision: 'NG',
    revision: first.decisionRevision,
    policyRevision,
  });

  // 보관 상태를 모르면 보관이나 삭제를 권하지 않습니다.
  let unavailable = true;
  await page.route(
    (url) => url.pathname.endsWith(`/inspections/${run.id}/archive`),
    (route) =>
      unavailable && route.request().method() === 'GET'
        ? route.fulfill({ status: 503, json: { code: 'unavailable' } })
        : route.continue(),
  );
  await page.goto(`/p/${id}/operate/inspect/${run.id}`);
  await openFolds(page);
  await expect(policy).toContainText(missing);
  await expect(policy.locator('.keylist li').first()).toHaveText(recordedModel);
  const card2 = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await expect(card2.getByRole('alert')).toContainText('검사 보관 상태를 불러오지 못했습니다.');
  await expect(card2.getByRole('button', { name: /^(보관|검사 삭제)$/ })).toHaveCount(0);
  unavailable = false;
  await card2.getByRole('button', { name: '다시 시도' }).click();

  const other = await page.context().newPage();
  try {
    await other.goto(path);
    await expect(other.getByRole('button', { name: '확인 시작' })).toBeVisible();
    await card2.getByRole('button', { name: '검사 삭제' }).click();
    await expect(page.getByRole('alertdialog')).toContainText('결정 기록과 이미 만든 보고서');
    await test.step('삭제 창을 연 사이 다른 창에서 판정을 취소하면 새 재검 수로 다시 묻는다', async () => {
      const undo = await other.request.delete(`${backend()}/api/v2${decision}`, {
        headers: { 'X-Vision-Token': token() },
        params: { revision: saved.decisionRevision, policyRevision, records: 'undo' },
      });
      expect(undo.ok()).toBeTruthy();
      const current = await api<{ reviewCount: number }>(record);
      const dialog = page.getByRole('alertdialog');
      await dialog.getByRole('button', { name: '삭제', exact: true }).click();
      await expect(dialog).toContainText('남은 재검이 늘었으므로');
      await expect(dialog).toContainText(`남은 재검 ${current.reviewCount}장`);
      expect((await api<{ deletedAt: string | null }>(record + '/archive')).deletedAt).toBeNull();
    });
    await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
    await expect(card2).toHaveCount(0);
    const receipt = page.getByRole('heading', { name: '삭제 기록' }).locator('..');
    await expect(receipt.getByText(/에 삭제했습니다/)).toBeVisible();
    const stamp = await receipt.getByRole('status').innerText();
    for (const tab of [page, other]) {
      await expect(tab.getByRole('heading', { name: '삭제한 검사입니다' })).toBeVisible({
        timeout: 20000,
      });
      await expect(tab.getByText(stamp, { exact: true })).toBeVisible();
      await expect(tab.getByRole('heading', { name: '삭제 기록' })).toBeVisible();
      await expect(tab.getByText('검사 파일을 모두 삭제했습니다.')).toBeVisible();
      await expect(
        tab.getByRole('button', { name: /확인 시작|보고서|복사|남은 검사 파일 삭제/ }),
      ).toHaveCount(0);
      await expect(tab.getByRole('link', { name: /결과 파일/ })).toHaveCount(0);
      await expect(tab.locator('.run-fold')).toHaveCount(0);
    }
    await page.reload();
    await expect(receipt.getByText(stamp, { exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: '검사 목록', exact: true })).toBeVisible();
  } finally {
    await other.close();
  }
  expect(
    (await api<{ deletedAt: string | null }>(`/projects/${id}/inspections/${run.id}/archive`))
      .deletedAt,
  ).not.toBeNull();

  // 검사 목록의 보관 필터: 삭제한 검사는 기본 목록에서 빠지고 삭제 기록에서만 보인다
  await page.goto(`/p/${id}/operate/inspect`);
  // 검사 이름은 시작 시각이고, 검사 번호는 이름의 title에 있다
  const runs = page.locator('.run-list .run-item');
  const deleted = await api<{
    items: { id: string; deletedAt: string | null; reviewCount: number }[];
  }>(`/projects/${id}/inspections?archive=deleted`);
  const waited = deleted.items.find((r) => r.id === run.id)!.reviewCount;
  expect(waited).toBeGreaterThan(0);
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
  await expect(gone).toContainText('삭제 당시');
  await expect(gone).toContainText('비운영 검사');
  // 지금 확인할 일이 남은 것으로 읽히지 않는다: 삭제 당시의 수라고 적는다
  await expect(gone).toContainText(`삭제 당시 확인 대기 ${waited}장`);
  await expect(gone).not.toContainText(/· 확인 대기/);
  await expect(gone.getByRole('button')).toHaveCount(0);
  await expect(gone.getByRole('link')).toHaveCount(0);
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
  const free = Number(/여유 공간 ([\d,.]+) GiB/.exec(shown)?.[1]?.replaceAll(',', ''));
  // 같은 서버에서 다른 작업이 파일을 쓰므로 조회 사이의 변화는 허용한다.
  expect(Math.abs(free - server.freeBytes / 1024 ** 3)).toBeLessThan(2);
  expect(shown).toContain(`최소 여유 ${(server.minimumFreeBytes / 1024 ** 3).toFixed(1)} GiB`);
  await page.getByRole('combobox').selectOption(id);
  await page.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await page.getByLabel('남길 모델 수').fill('2');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/다음 학습부터 운영 모델과 최근 2개를 남깁니다/)).toBeVisible();
  expect(
    (await api<{ keepRecentModels: number | null }>(`/projects/${id}/retention`)).keepRecentModels,
  ).toBe(2);
  await shot(page, 'lifecycle-3-storage');

  // 모델 보고서
  await page.goto(`/p/${id}/result`);
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  await expect(page.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });

  // 남은 모델까지 삭제한 뒤에는 평가 기록만 남고 검사를 시작하거나 지정할 수 없다.
  await page.goto(`/p/${id}/operate/model`);
  await rows.first().getByRole('button', { name: '기록된 설정 보기' }).click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  const lastNumber = newer.replace(/^job_/, '').slice(0, 6);
  await expect(page.getByRole('alertdialog')).toContainText('번호 ' + lastNumber);
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }).click();
  const deletedNotice = page.getByText('최근 학습한 모델을 삭제했습니다');
  await expect(deletedNotice).toBeVisible();
  await page.getByRole('link', { name: '삭제한 모델의 평가 요약' }).click();
  await expect(page.getByRole('heading', { name: '삭제한 모델의 평가 요약' })).toBeVisible();
  await expect(page.getByText('번호 ' + lastNumber, { exact: false })).toBeVisible();
  await expect(
    page.getByRole('button', { name: /운영 모델로 지정|지정 제한 확인|사진 선택/ }),
  ).toHaveCount(0);
  await page.getByRole('link', { name: '학습으로 이동' }).click();
  await expect(page.getByRole('heading', { name: '학습 시작', exact: true })).toBeVisible();
  await page.reload();
  const history = page.locator('.training-history');
  await expect(history.getByRole('button', { name: '삭제한 모델의 평가 요약' })).toHaveCount(2);
  await history.getByRole('button', { name: '삭제한 모델의 평가 요약' }).last().click();
  await expect(history.getByRole('region', { name: '삭제한 모델의 평가 요약' })).toContainText(
    number,
  );
  await expect(page.getByRole('button', { name: '결과 확인', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: '운영', exact: true }).click();
  await expect(deletedNotice).toBeVisible();
  await page.getByRole('link', { name: '검사', exact: true }).click();
  await expect(deletedNotice).toBeVisible();
  await expect(page.getByRole('button', { name: /사진 선택|폴더 선택|검사 시작/ })).toHaveCount(0);
  await expect(page.getByText('보관 전이나 보관함에 표시할 검사가 없습니다.')).toBeVisible();
  await page.getByRole('radio', { name: '삭제 기록' }).check({ force: true });
  await expect(gone).toHaveCount(1);
  for (const path of ['model/package', 'model/acceleration', 'drift', 'inspect/watch']) {
    await page.goto(`/p/${id}/operate/${path}`);
    await expect(deletedNotice).toBeVisible();
    await expect(page.getByRole('link', { name: '학습으로 이동' })).toHaveAttribute(
      'href',
      `/p/${id}/train`,
    );
    await expect(page.getByRole('link', { name: '삭제한 모델의 평가 요약' })).toHaveAttribute(
      'href',
      `/p/${id}/result`,
    );
    await expect(page.getByText(/학습을 마친 모델이 없습니다|먼저 지정하십시오/)).toHaveCount(0);
    await expect(
      page.getByRole('button', { name: /패키지 만들기|운영 모델로 지정|실시간 검사 시작/ }),
    ).toHaveCount(0);
  }
  await page.getByRole('link', { name: '삭제한 모델의 평가 요약' }).click();
  await expect(page.getByText('번호 ' + lastNumber, { exact: false })).toBeVisible();
});
