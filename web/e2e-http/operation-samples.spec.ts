import { expect, test } from '@playwright/test';
import type { FieldSettings } from '../src/api/generated';
import { execFile } from 'node:child_process';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { partImage } from './images';
import {
  api,
  call,
  requirePassCandidates,
  switchableRoute,
  trainFast,
  until,
  uploadGoodAndBad,
} from './site-helpers';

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
  await uploadGoodAndBad(id);
  const model = await trainFast(id);
  const base = path + '/models/' + model;
  await api(base + '/active', { reason: '합성 사진에서 표본 확인 기한 시험' }, 'PUT');
  // 표본은 합격 후보에서만 뽑으므로 아래의 여덟 장이 모두 합격 후보여야 한다.
  const samples = Array.from({ length: 8 }, (_, j) => partImage(5360 + j, false));
  await requirePassCandidates(
    id,
    model,
    Object.fromEntries(samples.map((photo, j) => ['표본 ' + j, photo])),
  );
  const policy = async () =>
    (
      await api<{
        validationPolicy: {
          reason: string | null;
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
  // 담당자 허용으로는 보류가 풀리지 않는다. 저장 평가와 현장에서 확인한 불량 기록(open_gate_fixture)으로 연다.
  await promisify(execFile)(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    ['-m', 'web.e2e-http.open_gate_fixture', join(process.env.MV_E2E_TMP!, 'projects'), id, model],
    { cwd: resolve('..'), encoding: 'utf8' },
  );
  const start = await policy();
  expect(start.reason).toBeNull();
  // 격리된 시험 프로젝트에서 모든 표본이 재검으로 가게 한다.
  const body = new FormData();
  for (const [j, photo] of samples.entries())
    body.append('files', new Blob([new Uint8Array(photo)]), '표본-' + j + '.png');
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
  await expect.soft(todo).toContainText('표본 확인 대기 부품 ' + audit.auditPending + '개');
  await expect.soft(todo).toContainText('가장 이른 기한 ' + due);
  await expect.soft(todo).not.toContainText('168시간');
  // 기한 없는 응답: 표본이 남아 있으면 서버는 늘 기한을 보내므로, 이전 서버의 응답처럼 실제 응답에서 기한만 뺀다.
  const projectUrl = '**/api/v2' + path;
  const setProject = await switchableRoute(page, projectUrl);
  setProject(async (route) => {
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
  setProject((route) => route.abort('connectionreset'));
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

  // 보관한 검사에 표본이 남아 있으면 서버는 삭제를 거절하고, 뽑힌 표본의 수와 기한을 그대로 센다.
  const run = path + '/inspections/' + inspection.body.id;
  await api(run + '/archive', {});
  const refused = await call<{ code: string }>(run, { method: 'DELETE' });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('inspection_evidence_pending');
  const left = (await policy()).fieldEvidence;
  expect(left.auditPending).toBe(audit.auditPending);
  expect(left.pendingDeadline).toBe(audit.pendingDeadline);
  await page.goto(home);
  await expect(todo).toContainText('재검 8장');
  await expect(todo).toContainText('보관한 검사의 현장 확인이 남아 있습니다.');
  await expect(todo).toContainText('표본 확인 대기 부품 ' + audit.auditPending + '개');
  // 재검 목록 밖에 표본이 남는 경우: 삭제는 거절되고 보관한 검사도 목록에 남으므로 이 시험의 경로로는 만들 수 없다.
  // 실제 목록 응답에서 검사만 빼서, 화면이 할 일을 비우지 않고 결정 기록으로 안내하는지 확인한다.
  const runsUrl = '**/api/v2' + path + '/inspections?archive=available';
  await page.route(runsUrl, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({ response, json: { ...data, items: [] } });
  });
  await page.goto(home);
  await expect(todo).toContainText('표본 확인 대기');
  await expect(todo).not.toContainText('재검 8장');
  await expect(todo).toContainText('검사 목록에 확인 대기 사진은 없습니다.');
  await expect.soft(todo).not.toContainText('확인할 사진이 없습니다');
  await expect
    .soft(todo.getByRole('link', { name: '결정 기록 보기' }))
    .toHaveAttribute('href', home + '/records');
  await todo.getByRole('link', { name: '결정 기록 보기' }).click();
  await expect(page.getByRole('heading', { name: '결정 기록', exact: true }).first()).toBeVisible();
});
