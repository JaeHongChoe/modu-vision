import { OPENED } from './opened';
import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, upload } from './site-helpers';

test('재전송은 같은 경로·번호의 새 시도와 대조하고 최근 기록 밖은 성공으로 처리하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '전송 확인',
    task: 'classification',
  });
  const base = '**/projects/' + id + '/';
  const old = '2026-05-01T04:05:06+00:00';
  const fresh = '2026-05-01T04:05:39+00:00';
  const alert = { deliveryId: 42, type: 'reject_suspended', failedAt: old, attempts: 10 };
  let web = [alert, { ...alert, deliveryId: 43, type: 'backup_failed' }];
  let messages = [{ ...alert, partial: true }];
  const posts: string[] = [];
  let stage = 'waiting';
  let reads = 0;
  await page.route(base + 'operations-status', async (route) => {
    const r = await route.fetch();
    await route.fulfill({ response: r, json: { ...(await r.json()), failedAlerts: web } });
  });
  await page.route(base + 'alert-mail/failures', (route) =>
    route.fulfill({
      json: {
        failed: messages,
        retrying: messages.length
          ? []
          : [{ deliveryId: 54, type: 'drift_alert', attempts: 1, partial: false }],
      },
    }),
  );
  await page.route(base + 'operations-status/alerts/*/retry', (route) => {
    const deliveryId = Number(route.request().url().split('/').at(-2));
    posts.push('hook-' + deliveryId);
    web = web.filter((a) => a.deliveryId !== deliveryId);
    return route.fulfill({ status: 202, json: { deliveryId } });
  });
  await page.route(base + 'alert-mail/failures/42/retry', (route) => {
    posts.push('mail-42');
    messages = [];
    return route.fulfill({ status: 202, json: { deliveryId: 42 } });
  });
  await page.route(base + 'decision-webhook', async (route) => {
    reads++;
    if (stage === 'offline') return route.abort('connectionreset');
    const r = await route.fetch();
    const previous = { deliveryId: 42, attemptedAt: old, attempt: 10, status: 204, error: null };
    const other = { ...previous, deliveryId: 44, attemptedAt: fresh };
    const current = { ...previous, attemptedAt: fresh, attempt: 1 };
    const attempts =
      stage === 'waiting'
        ? [{ ...current, type: 'test' }, { ...current, type: null }, current, other, previous]
        : stage === 'busy'
          ? Array.from({ length: 20 }, (_, i) => ({ ...other, deliveryId: 100 + i }))
          : stage === 'refused'
            ? [{ ...current, type: alert.type, status: 503, error: 'http_error' }, other, previous]
            : [{ ...current, type: alert.type, attempt: 2 }, other, previous];
    await route.fulfill({ response: r, json: { ...(await r.json()), pendingCount: 0, attempts } });
  });
  await page.route(base + 'alert-mail', async (route) => {
    reads++;
    const r = await route.fetch();
    const previous = {
      deliveryId: 42,
      attemptedAt: old,
      attempt: 10,
      type: alert.type,
      result: 'sent',
    };
    const wrong = { ...previous, attemptedAt: fresh, attempt: 1, type: 'test' };
    const last = {
      ...previous,
      attemptedAt: fresh,
      attempt: 1,
      result: 'partial',
      error: 'recipients_partly_refused',
      coverage: { total: 4, acceptedEarlier: 1, refused: 2, refusedPositions: [2, 4] },
    };
    const attempts =
      stage === 'already'
        ? [
            {
              ...last,
              attempt: 3,
              result: 'already_accepted',
              error: null,
              coverage: { total: 2, acceptedEarlier: 2, refused: 0, refusedPositions: [] },
            },
          ]
        : stage === 'declined'
          ? [
              {
                ...last,
                attempt: 2,
                result: 'failed',
                error: 'recipients_refused',
                coverage: { total: 4, acceptedEarlier: 2, refused: 2, refusedPositions: [2, 4] },
              },
              last,
            ]
          : stage === 'busy'
            ? []
            : stage === 'waiting'
              ? [wrong, previous]
              : [last, wrong, previous];
    await route.fulfill({ response: r, json: { ...(await r.json()), pendingCount: 0, attempts } });
  });
  await page.clock.install();
  await page.goto('/p/' + id + '/operate');
  const hook = page.getByRole('region', { name: '웹훅 통보 전송 실패' });
  const mail = page.getByRole('region', { name: '메일 통보 전송 실패' });
  const zone = process.env.MV_TIMEZONE!;
  for (const box of [hook, mail]) {
    await expect(box).toContainText(/\d\d:\d\d:06 · 10회 시도/);
    await expect(box).toContainText(zone);
  }
  await expect(mail).toContainText('일부 주소만 수락했습니다.');
  await expect(mail).toContainText('이미 수락한 주소에는 같은 전송 번호로 다시 보내지 않습니다.');
  await expect(hook).not.toContainText('이미 수락한 주소');
  expect(reads).toBe(0);
  await hook.getByRole('button', { name: '다시 전송 요청' }).first().click();
  await expect(hook).toContainText('#42');
  await expect(hook).toContainText('전송 번호 43');
  await hook.getByRole('button', { name: '다시 전송 요청' }).click();
  await expect(hook).toContainText('#43');
  await mail.getByRole('button', { name: '메일 다시 보내기' }).click();
  for (const box of [hook, mail]) {
    await expect(box.getByRole('heading')).toContainText('실패 후 재전송');
    await expect(box).toContainText('#42');
    await expect(box).toContainText('새 전송 결과를 아직 확인하지 못했습니다.');
    await expect(box).toContainText(
      '같은 번호의 새 기록은 있지만 이 운영 알림인지 확인되지 않았습니다.',
    );
    await expect(box).not.toContainText(/성공|서버가 메일을 받았습니다/);
  }
  await expect(mail).toContainText('그 밖의 재전송 대기 1건');
  await expect(mail).toContainText('메일 전송 번호 54');
  await expect.poll(() => reads).toBeGreaterThanOrEqual(2);
  stage = 'refused';
  await page.clock.fastForward(6000);
  await expect(hook).toContainText('실패: HTTP 503 응답');
  await expect(mail).toContainText('일부 주소만 전송함');
  await expect(mail).not.toContainText('서버가 메일을 받았습니다');
  await expect(mail).toContainText('이번에 보낸 주소 3개 중 2개 거절');
  await expect(mail).toContainText('이전 시도에서 수락한 주소 1개');
  stage = 'offline';
  await page.clock.fastForward(6000);
  await expect(hook.getByRole('alert')).toContainText('재전송 기록을 읽지 못했습니다');
  await expect(hook).toContainText('새 전송 결과를 확인할 수 없습니다.');
  await expect(hook).not.toContainText('읽는 중입니다.');
  stage = 'accepted';
  await hook.getByRole('button', { name: '다시 시도' }).click();
  await expect(hook).toContainText('성공 (HTTP 204)');
  await expect(hook).not.toContainText('같은 번호의 새 기록');
  await expect(hook).toContainText('#42 · 2번째 시도');
  await expect(hook).toContainText(/\d\d:\d\d:39/);
  await expect(hook).toContainText('새 전송 결과를 아직 확인하지 못했습니다.');
  stage = 'busy';
  await page.clock.fastForward(6000);
  await expect(hook).toContainText('최근 20건에서');
  await expect(hook).toContainText('성공 (HTTP 204)');
  await expect(mail).toContainText('일부 주소만 전송함');
  stage = 'declined';
  await page.clock.fastForward(6000);
  await expect(mail).toContainText('이전 시도에서 수락한 주소 2개');
  await expect(mail).toContainText('이번에 보낸 주소 2개 중 2개 거절');
  await expect(mail).toContainText('#42 · 2번째 시도');
  stage = 'busy';
  await page.clock.fastForward(6000);
  await expect(mail).toContainText('#42 · 2번째 시도');
  await expect(mail).not.toContainText('일부 주소만 전송함');
  stage = 'already';
  await page.clock.fastForward(6000);
  await expect(mail).toContainText(
    '중계 서버가 현재 주소를 모두 수락한 기록이 있어 다시 보내지 않았습니다.',
  );
  await expect(mail).not.toContainText(/서버가 메일을 받았습니다|이번에 보낸 주소/);
  await expect(mail.getByRole('link', { name: '메일 설정 확인' })).toHaveAttribute(
    'href',
    '/admin/line-keys?project=' + id + '#alert-mail-title',
  );
  await hook.getByRole('link', { name: '웹훅 설정 확인' }).click();
  await expect(page.locator('#webhook-title')).toBeFocused();
  await expect(page.getByRole('combobox')).toHaveValue(id);
  expect(posts).toEqual(['hook-42', 'hook-43', 'mail-42']);
  await page.unrouteAll({ behavior: 'wait' });
});

test('재전송 거절은 원래 실패를 남기고 새 회차가 실패하면 같은 번호의 재전송을 다시 허용한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '재전송 회차',
    task: 'classification',
  });
  const base = '**/projects/' + id + '/';
  const item = {
    deliveryId: 95,
    type: 'backup_overdue',
    attempts: 10,
    failedAt: '2026-05-01T00:00:00Z',
  };
  let writes = 0;
  let reads = 0;
  let failedAgain = false;
  await page.route(base + 'alert-mail/failures', (route) =>
    route.fulfill({
      json: { failed: [failedAgain ? { ...item, failedAt: '2026-05-01T00:25:21Z' } : item] },
    }),
  );
  await page.route(base + 'alert-mail/failures/95/retry', (route) => {
    writes++;
    return writes === 1
      ? route.fulfill({
          status: 409,
          json: { code: 'mail_disabled', message: '받을 주소를 먼저 저장하십시오.' },
        })
      : route.fulfill({ status: 202, json: { deliveryId: 95 } });
  });
  await page.route(base + 'alert-mail', async (route) => {
    reads++;
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), attempts: [] } });
  });
  await page.clock.install();
  await page.goto('/p/' + id + '/operate');
  const card = page.getByRole('region', { name: '메일 통보 전송 실패' });
  const retry = card.getByRole('button', { name: '메일 다시 보내기' });
  await retry.click();
  await expect(card.getByRole('alert')).toContainText('메일을 다시 보내도록 접수하지 못했습니다.');
  await expect(card).toContainText('메일 전송 번호 95');
  await expect(retry).toBeEnabled();
  expect(reads).toBe(0);
  await retry.click();
  await expect(card).toContainText('백업 기한 초과 · #95');
  await expect(retry).toHaveCount(0);
  await expect(card.getByRole('alert')).toHaveCount(0);
  await expect.poll(() => reads).toBeGreaterThan(0);
  failedAgain = true;
  await page.clock.fastForward(16_000);
  await expect(card).toContainText('메일 전송 번호 95');
  await expect(card).toContainText(/:\d\d:21 · 10회 시도/);
  await expect(card).not.toContainText('#95');
  await expect(retry).toBeEnabled();
  expect(writes).toBe(2);
  await page.unrouteAll({ behavior: 'wait' });
});

test('재전송 대기는 새로 고쳐도 전송 번호별로 보이고 중계 설정이나 주소가 없으면 수동 전송을 막는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '알림 인계',
    task: 'classification',
  });
  const base = '**/projects/' + id + '/';
  const item = { deliveryId: 52, type: 'reject_suspended', attempts: 1, partial: true };
  const failed = { ...item, deliveryId: 48, attempts: 10, failedAt: '2026-05-01T04:05:06+00:00' };
  const retrying = [
    ...Array.from({ length: 3 }, (_, i) => ({
      ...item,
      deliveryId: 99 - i,
      type: 'drift_alert',
      partial: false,
    })),
    item,
  ];
  let state = 'blocked';
  let writes = 0;
  await page.route(base + '**/retry', (route) => {
    writes++;
    return route.abort();
  });
  await page.route(base + 'operations-status', async (route) => {
    const waiting = state !== 'ok';
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        retryingAlerts: waiting ? [{ ...item, attempts: 0, partial: false }] : [],
      },
    });
  });
  await page.route(base + 'alert-mail/failures', (route) => {
    if (state === 'unavailable') return route.abort('connectionreset');
    return route.fulfill({
      json: {
        failed: state === 'blocked' || state === 'off' ? [failed] : [],
        blocked:
          state === 'blocked' || state === 'empty'
            ? 'relay'
            : state === 'off'
              ? 'recipients'
              : null,
        retrying: state === 'blocked' || state === 'waiting' ? retrying : [],
      },
    });
  });
  // 메일 조회가 먼저 끝나도 웹훅의 실제 상태 응답을 받기 전에 다음 단계로 넘어가지 않는다.
  const readBoth = async (action: () => Promise<unknown>) => {
    const [status] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/projects/' + id + '/operations-status')),
      action(),
    ]);
    expect(status.status()).toBe(200);
    expect((await status.json()).retryingAlerts).toHaveLength(state === 'ok' ? 0 : 1);
  };
  await page.clock.install();
  await readBoth(() => page.goto('/p/' + id + '/operate'));
  const mail = page.locator('[aria-labelledby="failed-mail"]');
  const hook = page.getByRole('region', { name: '웹훅 재전송 대기' });
  const retry = mail.getByRole('button', { name: '메일 다시 보내기' });
  await expect(mail).toContainText('설치 관리자에게 설정 복구를 요청하십시오.');
  await expect(mail).toContainText('메일 전송 번호 48');
  await expect(retry).toBeDisabled();
  await expect(mail).toContainText('재전송 대기 4건');
  await expect(mail.getByText(/메일 전송 번호 52/)).toBeVisible();
  await expect(mail.getByText(/메일 전송 번호 97/)).not.toBeVisible();
  await mail.getByText('나머지 1건 보기').click();
  await expect(mail.getByText(/메일 전송 번호 97/)).toBeVisible();
  await expect(hook).toContainText('자동 불합격 중지 · 전송 번호 52 · 이번 차례 시도 전');
  await expect(hook).not.toContainText('중계 서버');
  state = 'off';
  await readBoth(() => page.clock.fastForward(16_000));
  await expect(mail).toContainText('메일 통보가 꺼져 있습니다.');
  await expect(retry).toBeDisabled();
  await mail.getByRole('link', { name: '메일 설정 확인' }).click();
  await expect(page).toHaveURL('/admin/line-keys?project=' + id + '#alert-mail-title');
  await expect(page.locator('#alert-mail-title')).toBeFocused();
  state = 'empty';
  await readBoth(() => page.goto('/p/' + id + '/operate'));
  await expect(mail.getByRole('heading')).toHaveText('메일 통보 전송 불가');
  await expect(retry).toHaveCount(0);
  await expect(hook).toContainText('자동 불합격 중지 · 전송 번호 52 · 이번 차례 시도 전');
  state = 'waiting';
  await readBoth(() => page.reload());
  await expect(mail.getByRole('heading')).toHaveText('메일 통보 재전송 대기');
  await expect(mail).toContainText('자동 불합격 중지 · 메일 전송 번호 52 · 이번 차례 1회 시도');
  await expect(mail).toContainText('일부 주소만 수락했습니다.');
  await expect(mail).not.toContainText('메일 전송 번호 48');
  await expect(hook).toContainText('자동 불합격 중지 · 전송 번호 52 · 이번 차례 시도 전');
  for (const box of [mail, hook]) await expect(box.getByRole('button')).toHaveCount(0);
  state = 'unavailable';
  await readBoth(() => page.clock.fastForward(16_000));
  await expect(mail).toContainText('마지막으로 읽은 전송 상태입니다.');
  state = 'ok';
  await mail.getByRole('button', { name: '다시 시도' }).click();
  await expect(mail).toHaveCount(0);
  await readBoth(() => page.clock.fastForward(16_000));
  await expect(hook).toHaveCount(0);
  expect(writes).toBe(0);
  await page.unrouteAll({ behavior: 'wait' });
});

test('통보를 끄면 첫 전송과 재전송을 함께 보류하고 실패 건은 주소를 설정해야 다시 보낸다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '웹훅 보류',
    task: 'classification',
  });
  const base = '**/projects/' + id + '/';
  const stop = {
    deliveryId: 37,
    type: 'reject_suspended',
    attempts: 10,
    failedAt: '2026-05-01T04:05:06+00:00',
  };
  const other = { deliveryId: 38, type: 'drift_alert', attempts: 2, partial: false };
  const first = { ...other, deliveryId: 39, attempts: 0 };
  let available = false;
  let sent = false;
  let writes = 0;
  await page.route(base + 'operations-status', async (route) => {
    const response = await route.fetch();
    const alerts = sent ? [other, { ...stop, attempts: 1 }] : [other];
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        failedAlerts: sent ? [] : [stop],
        webhookBlocked: !available,
        heldAlerts: available ? [] : [first, ...alerts],
        retryingAlerts: available ? alerts : [],
      },
    });
  });
  await page.route(base + 'operations-status/alerts/37/retry', (route) => {
    writes++;
    sent = true;
    return route.fulfill({ status: 202, json: { deliveryId: 37 } });
  });
  await page.clock.install();
  const path = '/p/' + id + '/operate';
  await page.goto(path);
  const box = page.locator('[aria-labelledby="failed-deliveries"]');
  const retry = box.getByRole('button', { name: '다시 전송 요청' });
  await expect(box).toContainText('웹훅 통보가 꺼져 있습니다.');
  await expect(box).toContainText('전송 번호 37');
  await expect(box).toContainText('전송 보류 2건');
  await expect(box).toContainText('전송 번호 38 · 이번 차례 2회 시도');
  await expect(box).toContainText('전송 번호 39 · 이번 차례 시도 전');
  await expect(box).not.toContainText('재전송 대기');
  await expect(retry).toBeDisabled();
  await box.getByRole('link', { name: '웹훅 설정 확인' }).click();
  await expect(page).toHaveURL('/admin/line-keys?project=' + id + '#webhook-title');
  await expect(page.locator('#webhook-title')).toBeFocused();
  expect(writes).toBe(0);
  available = true;
  await page.goto(path);
  await expect(box).toContainText('재전송 대기 1건');
  await expect(box).not.toContainText('전송 보류');
  await expect(retry).toBeEnabled();
  await retry.click();
  await expect(box).toContainText('#37');
  await expect(box).toContainText('그 밖의 재전송 대기 1건');
  await expect(box).toContainText('전송 번호 38');
  await expect(box).not.toContainText('전송 번호 37');
  available = false;
  await page.clock.fastForward(16_000);
  await expect(box.getByRole('heading')).toHaveText('웹훅 전송 보류');
  await expect(box).toContainText('전송 보류 3건');
  await expect(box).toContainText('자동 불합격 중지 · 전송 번호 37 · 이번 차례 1회 시도');
  await expect(box).not.toContainText(/재전송 대기|5초마다|다시 전송을 요청했습니다/);
  await expect(retry).toHaveCount(0);
  await page.reload();
  await expect(box).toContainText('전송 보류 3건');
  await expect(box).toContainText('수신 주소를 저장한 뒤 같은 전송 번호의 결과를 확인하십시오.');
  await expect(retry).toHaveCount(0);
  expect(writes).toBe(1);
  await page.unrouteAll({ behavior: 'wait' });
});

test('빈 프로젝트의 운영 준비는 사진 추가부터 시작하고 사진을 준비한 뒤 학습으로 이어진다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '첫 운영 준비',
    task: 'classification',
  });
  const path = '/p/' + id;
  await page.goto(path + '/operate');
  const info = page
    .locator('.op-overview [role="status"]')
    .filter({ hasText: '학습을 마친 모델이 없습니다' });
  await expect(info).toContainText('등록한 사진이 없습니다.');
  const add = info.getByRole('button', { name: '사진 추가', exact: true });
  await expect(add).toBeInViewport();
  await expect(info.getByRole('button', { name: '학습으로' })).toHaveCount(0);
  await info.locator('summary').filter({ hasText: '사진을 준비한 뒤' }).click();
  await expect(info.getByRole('button', { name: '학습으로', exact: true })).toBeVisible();
  await add.click();
  await expect(page).toHaveURL(path + '/data');
  await expect(page.getByRole('button', { name: '폴더 선택' })).toBeVisible();
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 18, i >= 10),
    })),
  );
  await page.goto(path + '/operate');
  await expect(info).not.toContainText('등록한 사진이 없습니다.');
  await expect(add).toHaveCount(0);
  await info.getByRole('button', { name: '학습으로', exact: true }).click();
  await expect(page).toHaveURL(path + '/train');
  // 학습 화면은 사진 수를 종류의 수와 한 줄로 말한다
  await expect(page.getByText(/^20장 · /).first()).toBeVisible();
});

test('운영 알림과 관리 정보 조회가 끊기면 내용을 구별해 알리고 화면에서 다시 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '알림 복구',
    task: 'classification',
  });
  const cases = [
    {
      path: `/p/${id}/operate`,
      endpoints: ['operations-status', 'reject-safety', 'alert-mail/failures'],
      messages: ['검사 입력 상태와 운영 알림', '자동 불합격 중지 여부', '메일 통보 전송 실패 여부'],
    },
    { path: '/admin', endpoints: ['admin-summary'], messages: ['관리 요약을 읽지 못했습니다'] },
    // 백업은 저장 공간 화면에서 따로 연다
    {
      path: '/admin/storage#backup-title',
      endpoints: ['backups'],
      messages: ['불러오지 못했습니다'],
    },
    {
      path: '/admin/line-keys',
      endpoints: ['decision-webhook', 'alert-mail'],
      messages: ['전송 상태를 읽지 못했습니다', '메일 전송 상태를 읽지 못했습니다'],
    },
  ];
  for (const { path, endpoints, messages } of cases) {
    const pattern = new RegExp(`/(${endpoints.join('|')})$`);
    await page.route(pattern, (route) => route.abort('connectionreset'));
    await page.goto(path);
    if (path.endsWith('line-keys')) {
      await page.getByRole('combobox').selectOption(id);
      await expect(page.getByRole('button', { name: '통보 끄기', exact: true })).toBeDisabled();
    }
    const retry = page
      .getByRole('button', { name: '다시 시도' })
      .or(page.getByRole('button', { name: '운영 상태 다시 불러오기', exact: true }));
    const together = endpoints.includes('operations-status');
    const sentences = page.getByRole(together ? 'status' : 'alert');
    for (const message of messages)
      await expect(sentences.filter({ hasText: message }).first()).toBeVisible();
    const buttons = together ? 1 : messages.length;
    await expect(retry).toHaveCount(buttons);
    await page.unroute(pattern);
    for (let n = buttons; n > 0; n--) {
      await retry.first().click();
      await expect(retry).toHaveCount(n - 1);
    }
    // 저장 공간에는 앞선 시험이 남긴 복사 폴더의 안내가 그대로 있을 수 있다. 여기서 끊은 조회의 안내만 본다.
    for (const message of messages)
      await expect(sentences.filter({ hasText: message })).toHaveCount(0);
  }
  await page.route('**/server/admin-summary', async (route) => {
    const response = await route.fetch();
    const summary = await response.json();
    await route.fulfill({
      response,
      json: {
        ...summary,
        alerts: {
          ...summary.alerts,
          failedAlerts: 1,
          projectsWithIssues: 1,
          incomplete: true,
          // 마지막 쪽을 읽었어도 일부 프로젝트 확인에 실패한 경우다.
          nextOffset: null,
          nextDigest: null,
          unavailableProjects: [],
          unreadableFolders: 0,
          affectedProjects: [{ id, name: '알림 복구' }],
        },
      },
    });
  });
  await page.goto('/admin');
  await expect(page.getByText(/일부 프로젝트를 확인하지 못했습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '다음 프로젝트 확인' })).toHaveCount(0);
  await page.getByRole('link', { name: '알림 복구 운영 현황' }).click();
  await expect(page).toHaveURL(`/p/${id}/operate`);
});

test('통보 설정에서 알림이 발생한 프로젝트와 전송 경로를 열고, 없는 프로젝트에는 변경 권한을 표시하지 않는다', async ({
  page,
}) => {
  const one = await api<{ id: string }>('/projects', {
    name: '첫 번째 공정',
    task: 'classification',
  });
  await api('/projects', { name: '두 번째 공정', task: 'classification' });
  const base = '/admin/line-keys?project=' + one.id;
  for (const [anchor, text] of [
    ['webhook-title', '통보(웹훅)'],
    ['alert-mail-title', '통보(메일)'],
  ] as const) {
    await page.goto(base + '#' + anchor);
    await expect(page.getByRole('combobox')).toHaveValue(one.id);
    const heading = page.locator('#' + anchor);
    await expect(heading).toBeInViewport();
    await expect(heading).toBeFocused();
    await page.getByRole('link', { name: text, exact: true }).click();
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport();
  }
  await page.goto('/admin/line-keys?project=missing#webhook-title');
  await expect(page.getByRole('alert')).toContainText('프로젝트를 찾을 수 없습니다');
  await expect(page.getByRole('combobox')).toHaveValue('');
  await expect(page.getByRole('button', { name: '키 발급' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '시험 전송' })).toHaveCount(0);
  await page.getByRole('combobox').selectOption(one.id);
  await expect(page.locator('#webhook-title')).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('프로젝트 목록 연결이 끊긴 동안은 라인 설정을 숨기고 다시 읽은 프로젝트의 설정을 연다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '수신 확인',
    task: 'classification',
  });
  const pattern = /\/api\/v2\/projects(?:\?.*)?$/;
  let release!: () => void;
  const wait = new Promise<void>((r) => (release = r));
  await page.route(pattern, async (route) => {
    await wait;
    await route.abort('connectionreset');
  });
  try {
    await page.goto('/admin/line-keys?project=' + id + '#webhook-title');
    await expect(page.getByText('프로젝트 목록을 읽는 중입니다.')).toBeVisible();
    await expect(page.getByText(/프로젝트가 없습니다/)).toHaveCount(0);
  } finally {
    release();
  }
  await expect(page.getByRole('alert')).toContainText('프로젝트 목록을 불러오지 못했습니다.');
  await expect(page.getByRole('button', { name: '키 발급' })).toHaveCount(0);
  await expect(page.getByText(/프로젝트가 없습니다/)).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(page.getByRole('combobox')).toHaveValue(id);
  await expect(page.locator('#webhook-title')).toBeFocused();
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('운영 모델 목록이 끊겨도 중지와 전송 상태를 독립적으로 확인하고 이전 검사 추이를 연다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '알림 확인',
    task: 'classification',
  });
  const path = '/p/' + id + '/operate';
  const pattern = /\/(reject-safety|operations-status|alert-mail\/failures)$/;
  const models = /\/models(?:\?.*)?$/;
  let release!: () => void;
  const wait = new Promise<void>((resolve) => (release = resolve));
  await page.route(models, (r) => r.abort('connectionreset'));
  await page.route(pattern, async (r) => {
    await wait;
    await r.abort('connectionreset');
  });
  try {
    await page.goto(path);
    await expect(page.getByText('모델 목록을 불러오지 못했습니다.')).toBeVisible();
    for (const message of [
      '자동 불합격 중지 여부',
      '검사 입력 상태와 운영 알림',
      '메일 통보 전송 실패 여부',
    ]) {
      await expect(page.getByText(new RegExp(message + '.*확인하는 중'))).toBeVisible();
    }
  } finally {
    release();
  }
  const reload = page.getByRole('button', { name: '운영 상태 다시 불러오기', exact: true });
  const mail = page.getByText('메일 통보 전송 실패 여부를 확인하지 못했습니다.');
  await expect(mail.first()).toBeVisible();
  const retry = page.getByRole('button', { name: '다시 시도', exact: true }).or(reload);
  await expect(retry).toHaveCount(1);
  await page.unrouteAll({ behavior: 'wait' });
  await retry.click();
  await expect(retry).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await page.getByRole('link', { name: '운영 추이 보기' }).click();
  await expect(page).toHaveURL(path + '/trends');
  await expect(page.getByRole('heading', { name: '이 기간에 검사 기록이 없습니다' })).toBeVisible();
  // 견줄 기록이 없으면 보류 대조 칸이 없다. 그 칸의 연결은 operation-after-changes.spec.ts가 기록이 있는 기간에 연다.
  await expect(page.getByRole('link', { name: '자동 합격 기준 보기' })).toHaveCount(0);
});

test(
  '자동 합격 기준 조회가 끊기면 저장을 막고 다시 읽은 뒤에도 작성하던 사유를 보존한다',
  { tag: OPENED },
  async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '기준 확인',
      task: 'classification',
    });
    const endpoint = '**/operations-status';
    await page.clock.install();
    await page.goto('/p/' + id + '/operate#op-pass-criterion');
    const card = page.locator('.card', {
      has: page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
    });
    await expect(card).toContainText('아직 운영 모델이 없습니다.');
    await expect(card).not.toContainText('미측정');
    await expect(card.getByRole('checkbox')).toHaveCount(0);
    await card.getByText('최소 불량 사진 수 변경', { exact: true }).click();
    const save = card.getByRole('button', { name: '저장', exact: true });
    await card.getByLabel('최소 불량 사진 수').fill('60');
    await card.getByLabel('변경 사유').fill('추가 비교 필요');
    await expect(save).toBeEnabled();
    await page.route(endpoint, (r) => r.abort('connectionreset'));
    await page.clock.fastForward(16_000);
    await expect(
      page.getByRole('alert').filter({ hasText: '검사 입력 상태와 운영 알림' }),
    ).toBeVisible();
    await expect(save).toBeDisabled();
    await expect(card).toContainText('마지막으로 읽은 기준');
    await page.unroute(endpoint);
    await page.getByRole('button', { name: '운영 상태 다시 불러오기', exact: true }).click();
    await expect(save).toBeEnabled();
    await expect(card.getByLabel('최소 불량 사진 수')).toHaveValue('60');
    await expect(card.getByLabel('변경 사유')).toHaveValue('추가 비교 필요');
  },
);

for (const [task, required] of [
  ['classification', '이름표가 없는 사진 2장'],
  ['detection', '확인하지 않은 사진 2장'],
  ['segmentation', '확인하지 않은 사진 2장'],
] as const) {
  test(`운영 준비에서 학습에 쓸 이름표가 아직 없으면 먼저 사진을 열어 확인한다 (${task})`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '이름표 확인 순서 ' + task,
      task,
    });
    await upload(id, [
      { name: 'one.png', buffer: partImage(1, false) },
      { name: 'two.png', buffer: partImage(2, true) },
    ]);
    const path = '/p/' + id;
    await page.goto(path + '/operate');
    const status = page
      .locator('.op-overview [role="status"]')
      .filter({ hasText: '학습을 마친 모델이 없습니다' });
    await expect(status).toContainText(required);
    await expect(status).toContainText('등록한 사진 2장');
    await expect(status.getByRole('button', { name: '학습으로', exact: true })).toHaveCount(0);
    await status.getByText('사진을 준비한 뒤', { exact: true }).click();
    await expect(status.getByRole('button', { name: '학습으로', exact: true })).toBeVisible();
    await status.getByRole('button', { name: '사진과 이름표 확인', exact: true }).click();
    await expect(page).toHaveURL(path + '/data');
  });
}

test('운영 준비에서 이름표 수를 읽지 못한 경우 학습을 권하지 않고 다시 읽은 수를 표시한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이름표 조회',
    task: 'classification',
  });
  await upload(id, [
    { name: 'one.png', buffer: partImage(18, false) },
    { name: 'two.png', path: '흠집/two.png', buffer: partImage(19, true) },
  ]);
  let full = true;
  let reads = 0;
  await page.route('**/projects/' + id + '/photo-facets', (r) => {
    reads++;
    return full ? r.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }) : r.continue();
  });
  await page.goto('/p/' + id + '/operate');
  const status = page
    .locator('.op-overview [role="status"]')
    .filter({ hasText: '학습을 마친 모델이 없습니다' });
  await expect(status).toContainText('이름표 상태를 확인하지 못했습니다.');
  await expect(page.locator('.op-overview')).toContainText('저장 공간');
  await expect(status).not.toContainText('학습하십시오.');
  await expect(status).toContainText('공간을 확보한 뒤 ‘다시 시도’를 누르십시오.');
  await expect(status.locator('button.primary')).toHaveText('다시 시도');
  const alert = status.getByRole('alert');
  await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  const storage = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(storage).toHaveAttribute('href', '/admin/storage?project=' + id);
  await expect(storage).toHaveAttribute('target', '_blank');
  await expect(storage).toHaveAttribute('rel', 'noopener');
  await expect(page.getByRole('button', { name: '상태 다시 읽기' })).toHaveCount(0);
  await expect(status.getByRole('button', { name: '학습으로', exact: true })).toHaveCount(0);
  await expect(
    status.getByRole('button', { name: '사진과 이름표 확인', exact: true }),
  ).toBeVisible();
  const prev = reads;
  full = false;
  await status.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(status).toContainText('등록한 사진 2장');
  await expect(status).toContainText('이름표가 없는 사진 1장');
  await expect(status).toContainText('이름표마다 사진 5장 이상');
  await expect(
    status.getByRole('button', { name: '사진과 이름표 확인', exact: true }),
  ).toBeVisible();
  await expect(status.getByRole('button', { name: '학습으로', exact: true })).toBeVisible();
  await expect(status).not.toContainText('이름표 상태를 확인하지 못했습니다.');
  expect(reads).toBeGreaterThan(prev);
});

test('운영 상태와 이름표가 함께 공간 부족이면 한 번에 다시 읽고 남은 실패만 표시한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 준비 조회',
    task: 'classification',
  });
  await upload(id, [
    { name: 'one.png', buffer: partImage(23, false) },
    { name: 'two.png', path: '흠집/two.png', buffer: partImage(24, true) },
  ]);
  const combined = page.getByRole('button', { name: '상태 다시 읽기' });
  const local = page.getByRole('button', { name: '다시 시도', exact: true });
  const alert = page.getByRole('alert').filter({ hasText: '공간 확보를 요청하십시오.' });
  const reasons = page.getByText(/이름표 상태를 확인하지 못했습니다/);
  const minimumFreeBytes = 5 * 1024 ** 3;
  const details = { minimumFreeBytes, freeBytes: minimumFreeBytes - 1 };
  const retried = new Set<string>();
  let step: 'blocked' | 'part' | 'ready' = 'blocked';
  await page.route(/\/(operations-status|photo-facets)$/, (route) => {
    const name = route.request().url().split('/').at(-1)!;
    if (step !== 'blocked') retried.add(name);
    if (name === 'photo-facets' && step !== 'ready')
      return route.fulfill({ status: 507, json: { code: 'disk_nearly_full', details } });
    if (step === 'blocked') return route.fulfill({ status: 507, body: '' });
    return route.continue();
  });
  await page.goto('/p/' + id + '/operate');
  await expect(combined).toBeVisible();
  await expect(reasons).toBeVisible();
  await expect(alert).toHaveCount(1);
  await expect(alert).toContainText('5,368,709,119바이트');
  await expect(alert).toContainText('5,368,709,120바이트보다 적습니다.');
  await expect(reasons).not.toContainText('학습하십시오.');
  await expect(reasons).toContainText('공간을 확보한 뒤 ‘상태 다시 읽기’를 누르십시오.');
  await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  await expect(local).toHaveCount(0);
  await expect(alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
    'href',
    '/admin/storage?project=' + id,
  );
  step = 'part';
  await combined.click();
  await expect.poll(() => [...retried].sort()).toEqual(['operations-status', 'photo-facets']);
  await expect(combined).toHaveCount(0);
  await expect(local).toBeEnabled();
  await expect(reasons).toBeVisible();
  await expect(reasons).toContainText('공간을 확보한 뒤 ‘다시 시도’를 누르십시오.');
  await expect(alert).toHaveCount(1);
  await expect(alert).toContainText('5,368,709,119바이트');
  await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  retried.clear();
  step = 'ready';
  await local.click();
  await expect(page.getByText(/이름표가 없는 사진 1장/)).toBeVisible();
  await expect(reasons).toHaveCount(0);
  await expect(alert).toHaveCount(0);
  expect([...retried]).toEqual(['photo-facets']);
});

for (const [task, kind, after] of [
  ['classification', '분류', '먼저 사진을 추가하고 학습에 쓸 이름표를 확인하십시오.'],
  ['image_enhancement', '사진 복원', '복원 학습에 쓸 기준 사진을 추가하십시오.'],
] as const) {
  test(`운영 준비에서 ${kind} 사진 추가보다 저장 공간 복구를 먼저 안내한다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { name: kind + ' 시작', task });
    let full = true;
    await page.route('**/projects/' + id + '/operations-status', (r) =>
      full ? r.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }) : r.continue(),
    );
    await page.goto('/p/' + id + '/operate');
    const retry = page.getByRole('button', { name: '상태 다시 읽기' });
    const status = page
      .locator('.op-overview [role="status"]')
      .filter({ hasText: '등록한 사진이 없습니다.' });
    const add = status.getByRole('button', { name: '사진 추가', exact: true });
    await expect(retry).toBeVisible();
    await expect(add).toBeVisible();
    await expect(status).not.toContainText(after);
    await expect(status).toContainText('공간을 확보한 뒤 ‘상태 다시 읽기’를 누르십시오.');
    await expect(add).not.toHaveClass(/\bprimary\b/);
    full = false;
    await retry.click();
    await expect(status).toContainText(after);
    await expect(status).not.toContainText('상태 다시 읽기');
    await expect(add).toHaveClass(/\bprimary\b/);
    await add.click();
    await expect(page).toHaveURL('/p/' + id + '/data');
  });
}

test('운영 준비에서 이름표가 있는 사진도 공간을 확보한 뒤 다시 읽도록 안내한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 준비와 공간 확인',
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품/' : '흠집/') + i + '.png',
      buffer: partImage(i + 50, i >= 10),
    })),
  );
  let full = true;
  await page.route('**/projects/' + id + '/operations-status', (r) =>
    full ? r.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }) : r.continue(),
  );
  await page.goto('/p/' + id + '/operate');
  const retry = page.getByRole('button', { name: '상태 다시 읽기' });
  const status = page
    .locator('.op-overview [role="status"]')
    .filter({ hasText: '학습을 마친 모델이 없습니다' });
  await expect(retry).toBeVisible();
  await expect(status.getByRole('button', { name: '학습으로', exact: true })).toBeVisible();
  await expect(status).toContainText('공간을 확보한 뒤 ‘상태 다시 읽기’를 누르십시오.');
  full = false;
  await retry.click();
  await expect(status).toContainText('학습을 마치면 결과 확인에서');
  await expect(status).not.toContainText('상태 다시 읽기');
});

test('이름표가 다 있어도 분류 학습에 쓸 사진이 부족하면 사진 확인부터 안내한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '부족한 분류 사진',
    task: 'classification',
  });
  await upload(id, [
    { name: 'one.png', path: '양품/one.png', buffer: partImage(28, false) },
    { name: 'two.png', path: '흠집/two.png', buffer: partImage(29, true) },
  ]);
  await page.goto('/p/' + id + '/operate');
  const status = page
    .locator('.op-overview [role="status"]')
    .filter({ hasText: '학습을 마친 모델이 없습니다' });
  await expect(status).toContainText('이름표를 붙인 사진은 2장입니다.');
  await expect(status).toContainText('이름표가 2개 이상');
  await expect(status).toContainText('이름표마다 사진 5장 이상');
  await expect(status).not.toContainText('이름표가 없는 사진');
  await expect(status.getByRole('button', { name: '학습으로', exact: true })).toBeVisible();
  await status.getByRole('button', { name: '사진과 이름표 확인' }).click();
  await expect(page).toHaveURL('/p/' + id + '/data');
});
