import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';
import { expectNoRawIds } from '../e2e/rawIds';

/**
 * 진짜 백엔드의 검사 실행 가속 계약. 서버에 설치된 실행 방식에 따라 결과가 달라지므로 먼저 서버의 상태를 읽고,
 * 설치되지 않은 실행 방식은 확인이 '사용 거절'로 끝나며 적용할 수 없고, 설치된 실행 방식은 합성 사진의
 * 평가 사진에서 동등성을 통과해야만 적용된다는 것을 화면과 서버 양쪽에서 확인한다. 사진은 모두 합성 PNG다.
 */
type Status = {
  supported: boolean;
  unsupportedReason: string | null;
  evaluationPhotos: number;
  runtimes: { id: string; available: boolean; reason: string | null }[];
  applied: { runtime: string; active: boolean } | null;
};
type Report = {
  id: string;
  state: string;
  reasons: string[];
  counts: { compared: number; lenient: number };
};

test('검사 실행 가속: 동등성 확인을 통과하지 않은 실행 방식은 적용할 수 없다', async ({ page }) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 실행 가속',
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? 'OK' : 'NG') + '/' + i + '.png',
      buffer: partImage(i + 70, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const designated = await call(`/projects/${id}/models/${model}/active`, {
    method: 'PUT',
    json: { reason: 'e2e 실행 가속 확인' },
  });
  expect(designated.status, JSON.stringify(designated.body)).toBe(200);
  const base = `/projects/${id}/models/${model}/acceleration`;
  const status = await api<Status>(base);
  expect(status.applied).toBeNull();
  expect(status.runtimes.map((r) => r.id).sort()).toEqual(['openvino', 'tensorrt']);

  await page.goto(`/p/${id}/operate/model`);
  await page.getByRole('link', { name: '검사 실행 가속' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 실행 가속');
  await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
    '모든 사진을 기준 실행으로 판정합니다.',
  );
  const table = page.getByRole('table', { name: '이 서버에서 쓸 수 있는 실행 방식' });
  const openvino = status.runtimes.find((r) => r.id === 'openvino')!;
  const row = table.getByRole('row').filter({ hasText: 'OpenVINO' });
  if (!openvino.available) await expect(row).toContainText('서버에 설치되지 않음');

  const started = await call<Report & { code?: string }>(base + '/checks', {
    method: 'POST',
    json: { runtime: 'openvino' },
  });
  test.info().annotations.push({
    type: 'server',
    description: `supported=${status.supported} ${status.unsupportedReason ?? ''} openvino=${openvino.available}`,
  });
  if (!status.supported) {
    // ONNX 추론 그래프가 없는 모델: 서버가 이유와 함께 거절하고 화면도 같은 이유를 보인다
    expect(started.status).toBe(422);
    expect(started.body.code).toBe(status.unsupportedReason);
    await expect(page.getByText(/가속 실행을 (쓸 수 없습니다|지원하지 않습니다)/)).toBeVisible();
    expect(errors).toEqual([]);
    return;
  }
  expect(started.status).toBe(202);
  const report = await until(
    '동등성 확인',
    () => api<Report>(`${base}/checks/${started.body.id}`),
    (r) => r.state !== 'running',
    600_000,
  );
  expect(report.counts.compared + report.reasons.length).toBeGreaterThan(0);
  await page.reload();
  const result = page.getByRole('region', { name: 'OpenVINO 동등성 확인 결과' });
  if (!openvino.available) {
    expect(report.state).toBe('refused');
    expect(report.reasons).toEqual(['not_installed']);
    await expect(result).toContainText('사용 거절');
    await expect(result).toContainText('가속 실행 프로그램이 서버에 설치되어 있지 않습니다.');
  }
  if (report.state !== 'passed') {
    await expect(result.getByRole('button', { name: /적용/ })).toHaveCount(0);
    const refused = await call<{ code: string }>(base, {
      method: 'PUT',
      json: { runtime: 'openvino', checkId: report.id },
    });
    expect(refused.status).toBe(409);
    expect(refused.body.code).toBe('check_not_passed');
    expect((await api<Status>(base)).applied).toBeNull();
  } else {
    expect(report.counts.lenient).toBe(0);
    await result.getByRole('button', { name: '이 실행 방식 적용…' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '적용', exact: true }).click();
    await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText('OpenVINO');
    expect((await api<Status>(base)).applied?.active).toBe(true);
    await page.getByRole('button', { name: '기준 실행으로 되돌리기' }).click();
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: '되돌리기', exact: true })
      .click();
    await expect(page.getByRole('region', { name: '현재 실행 방식' })).toContainText(
      '모든 사진을 기준 실행으로 판정합니다.',
    );
  }
  await expectNoRawIds(page, '검사 실행 가속');
  expect(errors).toEqual([]);
});
