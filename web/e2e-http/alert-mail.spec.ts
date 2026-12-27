import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { api, call, until } from './site-helpers';

/**
 * 진짜 백엔드의 메일 알림. 중계 서버는 global-setup이 띄운 시험용 SMTP 수신기(이 서버의 localhost,
 * STARTTLS, 시험이 만든 인증서)다. 주소는 저장소에 남기지 않도록 실행할 때 만든다(예약된 시험용 도메인).
 */
const at = (name: string) => [name, 'plant.test'].join('@');
const received = () => {
  const dir = process.env.MV_E2E_MAIL_DIR as string;
  return (
    readdirSync(dir)
      .filter((f) => f.endsWith('.eml'))
      // 수신기는 1부터 번호를 붙인다. 이름 순서로는 9번이 10번보다 뒤에 놓인다.
      .sort((a, b) => Number.parseInt(a, 10) - Number.parseInt(b, 10))
      .map((f) => ({
        serial: Number.parseInt(f, 10),
        eml: readFileSync(join(dir, f), 'utf8'),
        envelope: JSON.parse(readFileSync(join(dir, f.replace('.eml', '.json')), 'utf8')) as {
          recipients: string[];
          secure: boolean;
        },
      }))
  );
};

test('시험 전송과 주소 저장이 공간 부족으로 거절되면 입력을 남긴 채 저장 공간을 새 탭에서 확인한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '전송 설정 저장 확인',
    task: 'classification',
  });
  const url = process.env.MV_E2E_RECEIVER!;
  const path = '/projects/' + id;
  await api(path + '/decision-webhook', { url }, 'PUT');
  await api(path + '/alert-mail', { recipients: [at('first')] }, 'PUT');
  const writes: string[] = [];
  await page.route(/\/(decision-webhook|alert-mail)(\/test)?$/, (route) => {
    if (route.request().method() === 'GET') return route.continue();
    writes.push(route.request().method());
    return route.fulfill({ status: 507, contentType: 'text/plain', body: 'No space' });
  });
  await page.goto('/admin/line-keys?project=' + id);
  for (const [card, testTitle, label, saveTitle, value] of [
    ['webhook', '시험 전송', '수신 주소', '저장', url + '?next'],
    ['alert-mail', '시험 메일 보내기', '받을 주소', '받을 주소 저장', at('second')],
  ] as const) {
    const box = page.locator('[aria-labelledby="' + card + '-title"]');
    const field = box.getByLabel(label, { exact: true });
    const problem = async () => {
      const alert = box.getByRole('alert').filter({ hasText: '공간이 부족' });
      await expect(alert).toContainText('직접 정리할 수 없으면');
      await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
      const link = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
      await expect(link).toHaveAttribute('href', '/admin/storage?project=' + id);
      await expect(link).toHaveAttribute('target', '_blank');
      await expect(link).toHaveAttribute('rel', 'noopener');
      expect(await link.evaluate((element) => element.getClientRects().length)).toBe(1);
    };
    await box.getByRole('button', { name: testTitle, exact: true }).click();
    await problem();
    await expect(box.getByRole('alert')).toContainText(
      '다시 보내기 전에 최근 전송 시도를 확인하십시오.',
    );
    await field.fill(value);
    await expect(box.getByRole('alert')).toHaveCount(0);
    await box.getByRole('button', { name: saveTitle, exact: true }).click();
    if (card === 'webhook')
      await page.getByRole('alertdialog').getByRole('button', { name: '통보 설정 교체' }).click();
    await problem();
    await expect(box.getByRole('alert')).toContainText(
      '주소 설정과 전송 대기를 다시 확인하십시오.',
    );
    await expect(field).toHaveValue(value);
    await expect(box.getByRole('button', { name: testTitle, exact: true })).toBeDisabled();
  }
  expect(writes).toEqual(['POST', 'PUT', 'POST', 'PUT']);
});

test('메일 기록에서 시각과 전송 번호를 한 줄씩 읽고 이번 시도의 수신 범위를 구별한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 알림 확인',
    task: 'classification',
  });
  const recipients = [at('day'), at('refuse-' + 'a'.repeat(52)), at('evening'), at('refuse-night')];
  await api('/projects/' + id + '/alert-mail', { recipients }, 'PUT');
  await page.route('**/alert-mail', async (route) => {
    const response = await route.fetch();
    const item = {
      attemptedAt: '2026-05-01T04:05:06+00:00',
      attempt: 10,
      result: 'failed',
      error: 'recipients_refused',
      coverage: { total: 4, acceptedEarlier: 2, refused: 2, refusedPositions: [2, 4] },
    };
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        attempts: [
          { ...item, deliveryId: 123456, type: 'drift_alert' },
          { ...item, deliveryId: 22, type: 'reject_suspended' },
        ],
      },
    });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/line-keys?project=' + id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const rows = mail.locator('table tbody tr');
  await expect(rows).toHaveCount(2);
  await rows.first().getByText('거절한 주소 2개 보기', { exact: true }).click();
  await expect(rows.first()).toContainText(recipients[1]!);
  for (const row of await rows.all()) {
    expect(
      await row.locator('td').evaluateAll((cells) =>
        cells.slice(0, 3).map((cell) => {
          const range = document.createRange();
          range.selectNodeContents(cell);
          return range.getClientRects().length;
        }),
      ),
    ).toEqual([1, 1, 1]);
    const counts = row.locator('td').last();
    await expect(counts.getByText('이전 시도에서 수락한 주소 2개', { exact: true })).toBeVisible();
    await expect(
      counts.getByText('이번에 보낸 주소 2개 중 2개 거절 · 0개 수락', { exact: true }),
    ).toBeVisible();
    expect(await counts.evaluate((cell) => cell.scrollWidth <= cell.clientWidth + 1)).toBe(true);
  }
  expect(
    await mail.locator('.table-scroll').evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
  ).toBe(true);
});

test('저장 전 대기열이 바뀌면 웹훅 교체와 메일 중지를 거절하고 편집한 주소를 유지한다', async ({
  page,
}) => {
  test.setTimeout(90000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '전송 대기 확인',
    task: 'classification',
  });
  const path = '/projects/' + id;
  const url = process.env.MV_E2E_RECEIVER!;
  const recipients = [at('first')];
  await api(path + '/decision-webhook', { url }, 'PUT');
  await api(path + '/alert-mail', { recipients }, 'PUT');
  const header = 'x-modu-queue-revision';
  const stale = new Set(['alert-mail', 'decision-webhook']);
  await page.route(/\/(alert-mail|decision-webhook)$/, async (route) => {
    const key = route.request().url().split('/').at(-1)!;
    if (route.request().method() !== 'GET' || !stale.has(key)) return route.continue();
    const response = await route.fetch();
    expect(response.headers()[header]).toBeTruthy();
    // A changed set of pending deliveries can have the same count as the one in the dialog.
    return route.fulfill({ response, headers: { ...response.headers(), [header]: 'prior' } });
  });
  await page.goto('/admin/line-keys?project=' + id);
  const dialog = page.getByRole('alertdialog');
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const draft = mail.getByLabel('받을 주소');
  const destination = hook.getByLabel('수신 주소', { exact: true });
  const revision = async () =>
    (await call(path + '/decision-webhook')).headers.get('X-Modu-Webhook-Revision');
  const before = await revision();
  expect(before).toBeTruthy();
  await expect(destination).toHaveValue(url);
  await expect(draft).toHaveValue(recipients[0]!);
  await draft.fill(at('second'));
  for (const [key, card, open, confirm] of [
    ['decision-webhook', hook, '저장', '통보 설정 교체'],
    ['alert-mail', mail, '메일 알림 끄기', '메일 알림 끄기'],
  ] as const) {
    await card.getByRole('button', { name: open, exact: true }).click();
    await expect(dialog).toContainText('전송 대기 0건');
    await expect(dialog).toContainText('운영 알림 전송 실패 0건');
    await expect(dialog.getByRole('button', { name: '유지' })).toBeFocused();
    stale.delete(key);
    const failed = page.waitForResponse(
      (r) => r.url().endsWith(path + '/' + key) && r.request().method() === 'PUT',
    );
    await dialog.getByRole('button', { name: confirm, exact: true }).click();
    const refused = await failed;
    expect(refused.status()).toBe(412);
    expect(await refused.json()).toMatchObject({ code: 'delivery_queue_changed' });
    await expect(
      card.getByRole('alert').filter({ hasText: '전송 대기 내역이 바뀌어' }),
    ).toBeVisible();
    await expect(draft).toHaveValue(at('second'));
    await expect(destination).toHaveValue(url);
    expect(await api(path + '/alert-mail')).toMatchObject({
      enabled: true,
      recipients,
      pendingCount: 0,
    });
    expect(await revision()).toBe(before);
  }
  await mail.getByRole('button', { name: '메일 알림 끄기' }).click();
  await dialog.getByRole('button', { name: '메일 알림 끄기', exact: true }).click();
  await expect(mail).toContainText('메일 알림을 껐습니다.');
  expect(await api(path + '/alert-mail')).toMatchObject({ enabled: false, recipients: [] });
  await hook.getByRole('button', { name: '저장', exact: true }).click();
  await expect(dialog).toContainText(url);
  await dialog.getByRole('button', { name: '통보 설정 교체', exact: true }).click();
  await expect(hook).toContainText('서명 암호는 지금 한 번');
  await expect(hook.getByRole('alert').filter({ hasText: '서명 암호는 지금 한 번' })).toContainText(
    '전송 번호와 시각을 포함한 서명',
  );
  const verify = hook
    .locator('details')
    .filter({ has: page.getByText('수신 확인과 재전송 기준', { exact: true }) });
  await expect(verify.locator('.body')).toBeHidden();
  await verify.locator('summary').click();
  const details = verify.locator('.body');
  await expect(details).toBeVisible();
  for (const text of [
    'X-Modu-Timestamp',
    'X-Modu-Delivery-Id',
    'X-Modu-Signature-V2',
    'HMAC-SHA256',
    '프로젝트와 전송 번호',
    '결정·수정 통보',
    'decisionId',
    '시험 통보',
    '한 차례에 최대 10회',
    '첫 실패부터 7일',
    '운영 현황',
  ])
    await expect(details).toContainText(text);
  await verify.locator('summary').click();
  await expect(details).toBeHidden();
  expect(await revision()).not.toBe(before);
  await hook.getByRole('button', { name: '서명 암호 닫기' }).click();
  await hook.getByRole('button', { name: '통보 끄기', exact: true }).click();
  await dialog.getByRole('button', { name: '통보 끄기', exact: true }).click();
  await expect(hook.getByRole('status')).toContainText('통보를 껐습니다.');
  await expect(hook).not.toContainText('전송을 보류했습니다.');
  await destination.fill(url);
  await expect(hook.getByRole('status')).toHaveCount(0);
});

test('전송 조회가 끊기면 예전 성공은 펼쳐야 보이고 권한이 없어지면 주소와 기록도 가린다', async ({
  page,
}) => {
  test.setTimeout(90000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '통보 상태 확인',
    task: 'classification',
  });
  const path = '/projects/' + id;
  const url = process.env.MV_E2E_RECEIVER;
  expect(url).toBeTruthy();
  await api(path + '/decision-webhook', { url }, 'PUT');
  await api(path + '/alert-mail', { recipients: [at('check')] }, 'PUT');
  for (const key of ['decision-webhook', 'alert-mail']) await api(path + '/' + key + '/test', {});
  await page.goto('/admin/line-keys?project=' + id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  const draft = mail.getByLabel('받을 주소');
  const receiver = hook.getByLabel('수신 주소', { exact: true });
  const latest = '마지막으로 읽은 전송 기록';
  const pattern = /\/(alert-mail|decision-webhook)$/;
  let writes = 0;
  let fail: 'offline' | 'space' | 'denied' | 'ok' = 'ok';
  await page.route(pattern, (route) => {
    if (route.request().method() !== 'GET') {
      writes++;
      return route.abort();
    }
    if (fail === 'offline') return route.abort('connectionreset');
    if (fail === 'space') return route.fulfill({ status: 507 });
    if (fail === 'denied') return route.fulfill({ status: 403, json: { code: 'forbidden' } });
    return route.continue();
  });
  for (const panel of [hook, mail])
    await expect(panel.getByRole('table')).toContainText('#1 ·', { timeout: 30000 });
  await draft.fill(at('draft'));
  await receiver.fill(url + '-draft');
  for (const [card, name, problem] of [
    [mail, '메일 알림 끄기', 'offline'],
    [hook, '통보 끄기', 'space'],
  ] as const) {
    await card.getByRole('button', { name, exact: true }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toBeVisible();
    fail = problem;
    await expect(dialog).toHaveCount(0, { timeout: 16000 });
    for (const panel of [hook, mail]) {
      const alert = panel.getByRole('alert');
      await expect(alert).toContainText('전송 상태를 읽지 못했습니다.', { timeout: 16000 });
      await expect(alert.getByRole('link', { name: /저장 공간 확인/ })).toHaveCount(
        problem === 'space' ? 1 : 0,
      );
      await expect(panel.getByRole('table')).toHaveCount(0);
      await expect(panel.getByRole('definition')).toHaveCount(0);
      await expect(panel.getByText(/입력한 주소는 마지막으로 읽은 값과 다릅니다/)).toBeVisible();
      await expect(panel.getByRole('button', { name: /시험 (메일 보내기|전송)/ })).toHaveCount(0);
      await panel.getByText(latest, { exact: true }).click();
      await expect(panel.getByText(/조회가 끊기기 전의 기록/)).toBeVisible();
      await expect(panel.getByRole('table')).toContainText('#1 ·');
    }
    await expect(draft).toBeDisabled();
    await expect(receiver).toBeDisabled();
    fail = 'ok';
    for (const panel of [hook, mail]) {
      const again = panel.getByRole('button', { name: '다시 시도' });
      if (await again.isVisible()) await again.click();
      await expect(panel.getByText(latest, { exact: true })).toHaveCount(0);
      await expect(panel.getByText(/입력한 주소는 마지막으로 읽은 값과 다릅니다/)).toHaveCount(0);
      await expect(panel.getByRole('table')).toContainText('#1 ·');
    }
    await expect(draft).toHaveValue(at('draft'));
    await expect(receiver).toHaveValue(url + '-draft');
    await expect(dialog).toHaveCount(0);
    expect(writes).toBe(0);
  }
  fail = 'denied';
  await expect(draft).toHaveCount(0, { timeout: 16000 });
  await expect(receiver).toHaveCount(0, { timeout: 16000 });
  await expect(page.getByText(latest, { exact: true })).toHaveCount(0);
  for (const panel of [hook, mail]) await expect(panel.locator('table,dl')).toHaveCount(0);
  expect(writes).toBe(0);
});

test('웹훅 전송 번호마다 시험·결정·중지 알림을 구별하고 종류가 없는 예전 기록은 단정하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '통보 내역',
    task: 'classification',
  });
  const url = process.env.MV_E2E_RECEIVER;
  expect(url).toBeTruthy();
  const path = '/projects/' + id + '/decision-webhook';
  await api(path, { url }, 'PUT');
  const kinds = [
    'test',
    'decision',
    'reject_suspended',
    'input_stopped',
    'backup_failed',
    'backup_overdue',
    'low_disk_space',
    'designation_removed',
    'drift_alert',
    'model_files_changed',
    'passes_changed',
    'certificate_ending',
    null,
    undefined,
    'constructor',
  ];
  const labels = [
    '시험 통보',
    '결정·수정',
    '자동 불합격 중지',
    '검사 입력 중지',
    '예약 백업 실패',
    '백업 기한 초과',
    '저장 공간 부족',
    '운영 모델 지정 해제',
    '현장 판정 변화 감지',
    '운영 모델 파일 변경',
    '여러 기록의 합격 변경',
    '서버 인증서 만료',
    '종류 미확인',
    '종류 미확인',
    '종류 미확인',
  ];
  await page.route('**' + path, async (r) => {
    const response = await r.fetch();
    expect(response.ok()).toBe(true);
    const state = await response.json();
    const attempts = kinds.map((type, i) => ({
      deliveryId: 300 - i,
      attemptedAt: new Date(Date.now() - i * 1000).toISOString(),
      attempt: 1,
      type,
      status: 204,
      error: null,
    }));
    await r.fulfill({ response, json: { ...state, attempts } });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/line-keys?project=' + id);
  const table = page.locator('[aria-labelledby="webhook-title"]').getByRole('table');
  await expect(table.getByRole('columnheader', { name: '통보 종류' })).toBeVisible();
  const rows = table.locator('tbody tr');
  await expect(rows).toHaveCount(kinds.length);
  await expect(rows.locator('td:nth-child(2)')).toHaveText(labels);
  await expect(page.getByText(/같은 전송 번호로 시도 횟수를/)).toHaveCount(0);
  for (let i = 0; i < kinds.length; i++) {
    await expect(rows.nth(i)).toContainText('#' + (300 - i) + ' · 1번째 시도');
    await expect(rows.nth(i)).toContainText('성공 (HTTP 204)');
    expect(
      await rows
        .nth(i)
        .locator('td')
        .evaluateAll((cells) =>
          cells.slice(0, 3).map((cell) => {
            const range = document.createRange();
            range.selectNodeContents(cell);
            return range.getClientRects().length;
          }),
        ),
    ).toEqual([1, 1, 1]);
  }
  expect(
    await table.evaluate((e) => e.parentElement!.scrollWidth - e.parentElement!.clientWidth),
  ).toBeLessThanOrEqual(1);
});

test('같은 번호라도 다른 통보의 수신 성공을 시험 전송의 결과로 표시하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '시험 수신 대조',
    task: 'classification',
  });
  const path = '/projects/' + id + '/decision-webhook';
  const url = process.env.MV_E2E_RECEIVER;
  expect(url).toBeTruthy();
  await api(path, { url }, 'PUT');
  await page.route('**' + path, async (r) => {
    const response = await r.fetch();
    const state = await response.json();
    const delivery = {
      deliveryId: 1,
      type: 'reject_suspended',
      attemptedAt: '2026-05-01T05:05:06Z',
      attempt: 1,
      status: 204,
      error: null,
    };
    const old = {
      ...delivery,
      attempt: 10,
      attemptedAt: '2026-05-01T04:05:06Z',
      status: 400,
      error: 'http_error',
    };
    await r.fulfill({ response, json: { ...state, attempts: [delivery, old] } });
  });
  await page.goto('/admin/line-keys?project=' + id);
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  await expect(hook.getByText(/같은 전송 번호로 시도 횟수를/)).toBeVisible();
  await expect(hook.getByRole('row').filter({ hasText: '자동 불합격 중지' })).toHaveCount(2);
  await expect(hook.locator('tbody tr').first()).toContainText('성공 (HTTP 204)');
  await expect(hook.locator('tbody tr').last()).toContainText('실패: HTTP 400 응답');
  await hook.getByRole('button', { name: '시험 전송', exact: true }).click();
  await expect(hook.getByRole('alert')).toContainText(
    '시험 전송 번호 1 · 최근 20건에서 이 번호의 결과를 확인할 수 없습니다.',
  );
  await expect(hook.getByRole('alert')).toContainText(
    '같은 번호의 기록은 있지만 시험 전송인지 확인되지 않았습니다.',
  );
  await expect(hook).not.toContainText('수신 서버가 통보를 받았습니다.');
});

test('통보 종류가 빠진 기록은 시험 전송 성공의 근거로 쓰지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '시험 전송 확인',
    task: 'classification',
  });
  const path = '/projects/' + id + '/decision-webhook';
  const url = process.env.MV_E2E_RECEIVER;
  expect(url).toBeTruthy();
  await api(path, { url }, 'PUT');
  await page.route('**' + path, async (r) => {
    const response = await r.fetch();
    const delivery = {
      deliveryId: 1,
      attemptedAt: '2026-05-01T05:05:06Z',
      attempt: 1,
      status: 204,
      error: null,
    };
    await r.fulfill({ response, json: { ...(await response.json()), attempts: [delivery] } });
  });
  await page.goto('/admin/line-keys?project=' + id);
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  await expect(hook.getByRole('row').filter({ hasText: '종류 미확인' })).toHaveCount(1);
  await hook.getByRole('button', { name: '시험 전송', exact: true }).click();
  await expect(hook).toContainText('시험 전송 번호 1 ·');
  await expect(hook).not.toContainText('수신 서버가 통보를 받았습니다.');
  await expect(hook.getByRole('alert')).toContainText(
    '최근 20건에서 이 번호의 결과를 확인할 수 없습니다.',
  );
  await expect(hook.getByRole('alert')).toContainText(
    '같은 번호의 기록은 있지만 시험 전송인지 확인되지 않았습니다.',
  );
});

test('최근 20건에서 밀려나도 이 화면에서 확인한 시험 전송 결과를 유지한다', async ({ page }) => {
  test.setTimeout(160000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '알림 전송 번호',
    task: 'classification',
  });
  const path = '/projects/' + id;
  const url = process.env.MV_E2E_RECEIVER;
  expect(url).toBeTruthy();
  await api(path + '/decision-webhook', { url }, 'PUT');
  await api(path + '/alert-mail', { recipients: [at('shift')] }, 'PUT');
  await page.goto('/admin/line-keys?project=' + id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  const m = mail.locator('p').filter({ hasText: '시험 메일 전송 번호 1 ·' });
  const h = hook.locator('p').filter({ hasText: '시험 전송 번호 1 ·' });
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await hook.getByRole('button', { name: '시험 전송' }).click();
  const sent = '중계 서버가 모든 주소로 보낼 시험 메일을 받았습니다.';
  const received = '수신 서버가 통보를 받았습니다.';
  await expect(m).toContainText(sent, { timeout: 30000 });
  await expect(h).toContainText(received, { timeout: 30000 });
  await expect(
    hook
      .getByRole('row')
      .filter({ hasText: '#1 ·' })
      .getByRole('cell', { name: '시험 통보', exact: true }),
  ).toBeVisible();
  const newer = async (start: number) => {
    for (let i = start; i < start + 20; i++) {
      for (const endpoint of ['alert-mail', 'decision-webhook']) {
        const result = await api<{ deliveryId: number }>(path + '/' + endpoint + '/test', {});
        expect(result.deliveryId).toBe(i);
      }
    }
  };
  await newer(2);
  const zone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  for (const area of [mail, hook]) {
    await expect(area.getByRole('columnheader').first()).toHaveText('시각 (' + zone + ')');
    const lines = area.locator('table tbody tr');
    await expect(lines.first()).toContainText('#21 ·', { timeout: 45000 });
    await expect(lines).toHaveCount(20);
    await expect(lines.last()).toContainText('#2 ·');
    await expect(lines.first().locator('td').first()).toHaveText(
      /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/,
    );
    // 상태별 이름과 값은 한 줄에 놓는다. 주소나 설명이 길어지면 해당 값만 줄을 바꾼다.
    const fields = await area.locator('dl.facts-list').evaluateAll((lists) =>
      lists.map((dl) =>
        Array.from(dl.querySelectorAll('dt')).every((dt) => {
          const value = dt.nextElementSibling;
          return (
            value?.tagName === 'DD' &&
            Math.abs(value.getBoundingClientRect().top - dt.getBoundingClientRect().top) < 2
          );
        }),
      ),
    );
    expect(fields.length).toBeGreaterThan(0);
    expect(fields.every(Boolean)).toBe(true);
  }
  await expect.soft(m).toContainText(sent);
  await expect.soft(h).toContainText(received);

  // 화면이 전송 결과를 한 번도 읽기 전에 다른 요청 20건이 먼저 쌓인 경우.
  let release!: () => void;
  const wait = new Promise<void>((r) => {
    release = r;
  });
  const pattern = /\/(alert-mail|decision-webhook)$/;
  await page.route(pattern, async (route) => {
    if (route.request().method() === 'GET') await wait;
    await route.continue();
  });
  try {
    await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
    await hook.getByRole('button', { name: '시험 전송' }).click();
    for (const area of [mail, hook]) await expect(area).toContainText('전송 번호 22 ·');
    await expect(m).toHaveCount(0);
    await expect(h).toHaveCount(0);
    await newer(23);
    for (const endpoint of ['alert-mail', 'decision-webhook']) {
      await until(
        endpoint,
        () => api<{ pendingCount: number }>(path + '/' + endpoint),
        (o) => o.pendingCount === 0,
        60000,
      );
    }
  } finally {
    release();
  }
  for (const area of [mail, hook]) {
    await expect(area.locator('table tbody tr').first()).toContainText('#42 ·', { timeout: 20000 });
    await expect(area).toContainText('최근 20건에서 이 번호의 결과를 확인할 수 없습니다.');
    await expect(area).not.toContainText('같은 번호의 기록');
    await expect(area).not.toContainText('곧 나타납니다');
  }
  await expect(mail).not.toContainText(sent);
  await expect(hook).not.toContainText(received);
});

test('메일 설정은 발송 결과와 구별하고 중계 서버가 사라져도 기존 주소와 초안을 따로 보존한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '수신 설정',
    task: 'classification',
  });
  const path = '/projects/' + id + '/alert-mail';
  await api(path, { recipients: [at('active')] }, 'PUT');
  let configured = true;
  const writes: string[] = [];
  await page.route('**' + path, async (route) => {
    if (route.request().method() !== 'GET') writes.push(route.request().method());
    // 저장 응답도 화면이 다음 조회까지 쓰는 중계 서버 설정을 포함합니다.
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const data = await response.json();
    if (!configured) data.server = { configured: false };
    else data.pendingCount = 1;
    return route.fulfill({ response, json: data });
  });
  await page.goto('/admin/line-keys?project=' + id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const field = mail.getByLabel('받을 주소');
  const save = mail.getByRole('button', { name: '받을 주소 저장', exact: true });
  const testSend = mail.getByRole('button', { name: '시험 메일 보내기', exact: true });
  const disable = mail.getByRole('button', { name: '메일 알림 끄기', exact: true });
  await expect(field).toHaveValue(at('active'));
  await expect(mail.getByRole('definition').filter({ hasText: /^켜짐$/ })).toBeVisible();
  await expect(mail.getByText('아직 메일을 보낸 기록이 없습니다.')).toBeVisible();
  await expect(mail).not.toContainText('보냄');
  const zone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const changed = mail.getByText('마지막 변경', { exact: true }).locator('+ dd');
  await expect(changed).toContainText(/\d{4}-\d\d-\d\d \d\d:\d\d:\d\d/);
  await expect(changed).toContainText('(' + zone + ')');
  await field.fill(at('draft'));
  await save.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('보내지 못한 알림을 새 주소로 보내시겠습니까?');
  configured = false;
  await expect(mail).toContainText('메일 중계 서버가 설정되지 않았습니다.', { timeout: 15000 });
  await expect(dialog).toHaveCount(0);
  await expect(
    mail.getByRole('definition').filter({ hasText: /^켜짐 · 전송 불가$/ }),
  ).toBeVisible();
  await expect(field).not.toBeEditable();
  await expect(field).toHaveValue(at('draft'));
  await expect(mail).toContainText('입력한 주소는 아직 저장되지 않았습니다.');
  await expect(mail).not.toContainText('변경한 받을 주소를 먼저 저장하십시오');
  await mail.getByText('저장된 받을 주소 1개 보기').click();
  const stored = mail.locator('details[open]');
  await expect(stored).toContainText(at('active'));
  await expect(stored).not.toContainText(at('draft'));
  await expect(save).toBeDisabled();
  await expect(testSend).toBeDisabled();
  await expect(disable).toBeEnabled();
  await disable.click();
  await expect(dialog).toContainText('메일 알림을 끄시겠습니까?');
  await dialog.getByRole('button', { name: '유지', exact: true }).click();
  expect(writes).toEqual([]);
  configured = true;
  await expect(field).toBeEditable({ timeout: 15000 });
  await expect(dialog).toHaveCount(0);
  await expect(field).toHaveValue(at('draft'));
  await expect(save).toBeEnabled();
  await expect(testSend).toBeDisabled();
  expect(writes).toEqual([]);
  configured = false;
  await page.reload();
  await expect(field).toHaveValue(at('active'));
  await expect(field).not.toBeEditable();
  await disable.click();
  await dialog.getByRole('button', { name: '메일 알림 끄기' }).click();
  await expect(mail.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();
  await expect(field).toHaveValue('');
  await expect(field).toBeDisabled();
  expect(writes).toEqual(['PUT']);
});

test('메일 알림: 받을 주소를 저장하고 시험 메일이 STARTTLS로 중계 서버에 닿는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '메일 알림 라인',
    task: 'classification',
    variant: 'goodbad',
  });
  await page.goto('/admin/line-keys');
  await page.getByRole('combobox').selectOption(id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  await expect(mail.getByRole('heading', { name: '통보(메일)' })).toBeVisible();
  await expect(mail).toContainText('STARTTLS (인증서 확인)');
  await expect(mail).toContainText('자동 불합격 중지');
  await expect(mail.getByRole('definition').first()).toHaveText(/^localhost:\d+$/);
  await expect(mail.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();

  // 서버도 형식을 검사한다(화면은 서버의 거절 이유를 그대로 보인다)
  const field = mail.getByLabel('받을 주소');
  await field.fill(`${at('quality')}\nquality-shift`);
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByRole('alert')).toContainText('quality-shift');
  await expect(mail.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();

  await field.fill(`${at('quality')}\n${at('refuse-night')}`);
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByRole('status')).toHaveText('받을 주소 2개를 저장했습니다.');
  const before = received().length;
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  // 수신기는 refuse로 시작하는 주소를 거절한다: 일부만 전달했다고 말한다
  await expect(mail.getByRole('table')).toContainText('일부 주소만 전송함', { timeout: 60_000 });
  await expect(mail.getByRole('alert')).toContainText('일부 주소로만 보냈습니다');
  await expect(mail.getByRole('alert')).toContainText('주소 2개 중 1개 거절');
  const refusals = mail.getByRole('table').getByText('거절한 주소 1개 보기', { exact: true });
  await refusals.click();
  const refused = mail.getByRole('table').locator('details[open]');
  await expect(refused).toContainText(at('refuse-night'));
  await expect(refused).not.toContainText(at('quality'));
  await refusals.press('Enter');
  await expect(refused).toHaveCount(0);
  await refusals.press('Enter');
  await expect(refusals).toBeFocused();
  await expect(refused).toContainText(at('refuse-night'));
  // 키보드 초점 테두리가 거절 수량이나 저장 시점 안내를 덮지 않아야 한다.
  const clearance = await refusals.evaluate((el) => {
    const style = getComputedStyle(el);
    const reach = parseFloat(style.outlineOffset) + parseFloat(style.outlineWidth);
    const rect = el.getBoundingClientRect();
    return (
      Math.min(
        rect.top - el.parentElement!.previousElementSibling!.getBoundingClientRect().bottom,
        el.nextElementSibling!.getBoundingClientRect().top - rect.bottom,
      ) - reach
    );
  });
  expect(clearance).toBeGreaterThanOrEqual(0);
  await expect(mail).not.toContainText('곧 나타납니다');

  const mails = await until(
    '시험 메일 수신',
    async () => received(),
    (m) => m.length > before,
    60_000,
  );
  const last = mails[mails.length - 1]!;
  expect(last.serial).toBe(before + 1);
  expect(last.envelope.secure).toBe(true);
  expect(last.envelope.recipients).toEqual([at('quality')]);
  expect(last.eml).toMatch(/^Subject: =\?utf-8\?/im);
  expect(last.eml).toMatch(/^Auto-Submitted: auto-generated$/m);
  expect(last.eml).toMatch(/^X-Modu-Delivery-Id: \d+$/m);

  // 받을 주소를 하나로 줄이면 다시 보낸 시험 메일은 모두 전달된다
  await field.fill(at('quality'));
  await expect(mail.getByRole('button', { name: '시험 메일 보내기' })).toBeDisabled();
  await expect(mail).toContainText('변경한 받을 주소를 먼저 저장하십시오');
  await mail.getByRole('button', { name: '받을 주소 저장' }).click();
  await expect(mail.getByText('받을 주소 1개를 저장했습니다.')).toBeVisible();
  await expect(mail.getByRole('table')).not.toContainText(at('refuse-night'));
  await expect(mail.getByRole('table')).toContainText('주소 설정이 바뀌었습니다.');
  await expect(refusals).toHaveCount(0);
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await expect(mail.getByRole('table').getByRole('row').nth(1)).toContainText('전송함', {
    timeout: 60_000,
  });
  await expect(mail.getByRole('table').getByRole('row').nth(1)).not.toContainText('일부');
  await expect(mail.getByRole('alert')).toHaveCount(0);
  await expect(
    mail.getByText('중계 서버가 모든 주소로 보낼 시험 메일을 받았습니다.', { exact: false }),
  ).toBeVisible();

  await mail.getByRole('button', { name: '메일 알림 끄기' }).click();
  const offDialog = page.getByRole('alertdialog');
  await expect(offDialog).toContainText('메일 알림 라인');
  await expect(offDialog).toContainText('전송 대기');
  await expect(offDialog.getByRole('button', { name: '유지', exact: true })).toBeFocused();
  await offDialog.getByRole('button', { name: '메일 알림 끄기', exact: true }).click();
  await expect(mail.getByText('메일 알림을 껐습니다.')).toBeVisible();
  await expect(mail.getByRole('button', { name: '시험 메일 보내기' })).toBeDisabled();
});

test('다른 담당자가 주소를 바꾸면 이전 화면에서 시험 전송하거나 저장하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '통보 설정 변경',
    task: 'classification',
  });
  const base = '/projects/' + id;
  const recipients = [at('before')];
  const receiver = process.env.MV_E2E_RECEIVER!;
  const save = async (path: string, json: unknown) =>
    expect((await call(base + path, { method: 'PUT', json })).status).toBe(200);
  await save('/alert-mail', { recipients });
  await save('/decision-webhook', { url: receiver });
  await page.goto('/admin/line-keys?project=' + id);
  const mail = page.locator('[aria-labelledby="alert-mail-title"]');
  const hook = page.locator('[aria-labelledby="webhook-title"]');
  await expect(mail.getByLabel('받을 주소')).toHaveValue(recipients[0]!);
  await expect(hook.getByText(receiver, { exact: true })).toBeVisible();
  const same = hook.getByLabel('수신 주소');
  await expect(same).toHaveValue(receiver);
  await same.fill('');
  await expect(hook.getByRole('button', { name: '시험 전송', exact: true })).toBeDisabled();
  await hook.getByRole('button', { name: '저장한 주소로 되돌리기' }).click();
  await expect(same).toHaveValue(receiver);
  await same.fill(receiver);
  await hook.getByRole('button', { name: '저장', exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('통보 설정 변경');
  await expect(dialog).toContainText('서명 암호');
  await expect(dialog).toContainText('최근 전송 시도');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  const current = [at('after')];
  await save('/alert-mail', { recipients: current });
  await mail.getByRole('button', { name: '시험 메일 보내기' }).click();
  await expect(mail.getByRole('alert').first()).toContainText('받을 주소가 바뀌었습니다');
  await expect(mail.getByRole('button', { name: '시험 메일 보내기' })).toBeDisabled();
  await expect(mail.getByRole('button', { name: '받을 주소 저장' })).toBeDisabled();
  await mail.getByRole('button', { name: '현재 주소 불러오기' }).click();
  await expect(mail.getByLabel('받을 주소')).toHaveValue(current[0]!);
  await expect(mail.getByRole('alert')).toHaveCount(0);
  const state = await api<{ recipients: string[]; pendingCount: number; attempts: unknown[] }>(
    base + '/alert-mail',
  );
  expect(state).toMatchObject({ recipients: current, pendingCount: 0, attempts: [] });
  // The HTTPS listener accepts only its registered URL. Replacing just the signature must
  // invalidate the old form even though the destination text is identical.
  const endpoint = base + '/decision-webhook';
  const revision = async () => (await call(endpoint)).headers.get('X-Modu-Webhook-Revision');
  const prior = await revision();
  expect(prior).toBeTruthy();
  await save('/decision-webhook', { url: receiver });
  const rotated = await revision();
  expect(rotated).toBeTruthy();
  expect(rotated).not.toBe(prior);
  await hook.getByRole('button', { name: '시험 전송', exact: true }).click();
  await expect(hook.getByRole('alert').first()).toContainText('통보 설정이 바뀌었습니다');
  await expect(hook.getByRole('button', { name: '시험 전송', exact: true })).toBeDisabled();
  await hook.getByRole('button', { name: '현재 설정 불러오기' }).click();
  await expect(hook.getByText(receiver, { exact: true })).toBeVisible();
  await expect(hook.getByRole('button', { name: '시험 전송', exact: true })).toBeEnabled();
  await expect(hook.getByRole('alert')).toHaveCount(0);
  expect(await api(base + '/decision-webhook')).toMatchObject({ pendingCount: 0, attempts: [] });
});
