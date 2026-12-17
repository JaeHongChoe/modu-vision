import { expect, test } from '@playwright/test';
import type { FieldSettings } from '../src/api/generated';
import { partImage } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';

test('운영 현황에서 이미 뽑힌 표본의 묶음 수와 고정 기한을 확인하고 미확인 상태를 구분한다', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '표본 확인',
    task: 'classification',
    normalLabel: '양품',
  });
  const path = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const base = path + '/models/' + model;
  await api(base + '/active', { reason: '합성 사진에서 표본 확인 기한 시험' }, 'PUT');
  const policy = async () =>
    (
      await api<{
        validationPolicy: {
          reason: string;
          releaseRevision: string;
          effectiveThreshold: number;
          fieldEvidence: { auditPending: number; pendingDeadline: number };
        };
      }>(path)
    ).validationPolicy;
  const settings = path + '/review/field-settings';
  const before = await api<FieldSettings>(settings);
  const first = await api<FieldSettings>(
    settings,
    { ...before, expected: before, fieldAuditPercent: 100, fieldPendingHours: 1 },
    'PUT',
  );
  const start = await policy();
  expect(start.reason).toBe('miss_bound_exceeded');
  // 격리된 시험 프로젝트에서 모든 표본이 재검으로 가게 한다.
  expect(start.releaseRevision).toMatch(/^"release-/);
  const approval = await call(base + '/auto-ok', {
    method: 'PUT',
    headers: { 'If-Match': start.releaseRevision },
    json: {
      enabled: true,
      writtenReason: '합성 사진 표본 100% 확인',
      reason: start.reason,
      threshold: start.effectiveThreshold,
    },
  });
  expect(approval.status).toBe(200);
  const body = new FormData();
  for (let j = 0; j < 8; j++)
    body.append(
      'files',
      new Blob([new Uint8Array(partImage(5360 + j, false))]),
      '표본-' + j + '.png',
    );
  const inspection = await call<{ id: string }>(base + '/inspections/upload', {
    method: 'POST',
    body,
  });
  expect(inspection.status).toBeLessThan(300);
  await until(
    '표본 사진 8장',
    () => api<{ state: string; processed: number }>(path + '/inspections/' + inspection.body.id),
    (r) => r.state !== 'running' && r.state !== 'accepted' && r.processed === 8,
  );
  const audit = (await policy()).fieldEvidence;
  expect(audit.auditPending).toBeGreaterThan(0);
  expect(audit.pendingDeadline).toBeGreaterThan(0);
  await api(settings, { ...first, expected: first, fieldPendingHours: 168 }, 'PUT');
  expect((await policy()).fieldEvidence.pendingDeadline).toBe(audit.pendingDeadline);
  const home = '/p/' + id + '/operate';
  const todo = page.getByRole('region', { name: '지금 할 일' });
  await page.clock.install();
  await page.goto(home);
  const due = await page.evaluate((at) => {
    const date = new Date(at * 1000);
    const pad = (x: number) => String(x).padStart(2, '0');
    return (
      date.getFullYear() +
      '-' +
      pad(date.getMonth() + 1) +
      '-' +
      pad(date.getDate()) +
      ' ' +
      pad(date.getHours()) +
      ':' +
      pad(date.getMinutes())
    );
  }, audit.pendingDeadline);
  await expect(todo).toContainText('재검 8장');
  await expect.soft(todo).toContainText('표본 확인 대기 ' + audit.auditPending + '묶음');
  await expect.soft(todo).toContainText('가장 이른 기한 ' + due);
  await expect.soft(todo).not.toContainText('168시간');
  // 라인 등 재검 목록 외에 표본이 있는 경우와 기한 없는 응답도 확인한다.
  const runsUrl = '**/api/v2' + path + '/inspections?archive=available';
  await page.route(runsUrl, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({ response, json: { ...data, items: [] } });
  });
  await page.goto(home);
  await expect(todo).toContainText('표본 확인 대기');
  await expect.soft(todo).not.toContainText('확인할 사진이 없습니다');
  await expect
    .soft(todo.getByRole('link', { name: '결정 기록 보기' }))
    .toHaveAttribute('href', home + '/records');
  await todo.getByRole('link', { name: '결정 기록 보기' }).click();
  await expect(page.getByRole('heading', { name: '결정 기록', exact: true }).first()).toBeVisible();
  let interrupted = false;
  const projectUrl = '**/api/v2' + path;
  await page.route(projectUrl, async (route) => {
    if (interrupted) return route.abort('connectionreset');
    const response = await route.fetch();
    const data = await response.json();
    delete data.validationPolicy.fieldEvidence.pendingDeadline;
    await route.fulfill({ response, json: data });
  });
  await page.goto(home);
  await expect(todo).toContainText('표본 확인 대기');
  await expect.soft(todo).toContainText('표본 확인 기한을 알 수 없습니다');
  await expect.soft(todo).not.toContainText('168시간');
  const status = page.getByRole('region', { name: '상태', exact: true });
  await expect(status).toContainText('새 표본 확인 기한');
  await expect(status).toContainText(
    '선정 후 168시간입니다. 이미 뽑힌 표본에는 선정 당시의 기한이 적용됩니다.',
  );
  interrupted = true;
  await page.clock.fastForward(31_000);
  await expect(page.getByText(/자동 합격 근거를 다시 읽지 못했습니다/)).toBeVisible();
  await expect.soft(todo).not.toContainText('확인할 사진이 없습니다');
  await expect.soft(todo).toContainText('표본 확인 대기 여부를 알 수 없습니다');
  await page.unrouteAll({ behavior: 'wait' });
  await page
    .getByRole('alert')
    .filter({ hasText: '자동 합격 근거를 다시 읽지' })
    .getByRole('button', { name: '다시 시도' })
    .click();
  await expect(todo).toContainText('재검 8장');
  await expect(todo).toContainText('가장 이른 기한 ' + due);
  await expect(todo).not.toContainText('표본 확인 대기 여부를 알 수 없습니다');
});
