import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, call, fixture } from './site-helpers';

// 라인 응답 시간: 진짜 백엔드가 요청 기록을 읽어 보인다. 기록은 팀 서버가 쓰는 것과 같은 기록기로 만든다
// (이 시험의 백엔드는 팀 서버의 라인 키 경로를 거치지 않는다. 그 연결은 backend/tests/test_line_timing.py가 본다).

const SHOTS = process.env.MV_E2E_SHOTS;
async function capture(page: Page, name: string) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    await page.screenshot({ path: join(SHOTS, `${name}-${colorScheme}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

test('라인 응답: 판정한 요청과 판정하지 않은 답을 나누어 보이고, 기록을 읽지 못하면 수를 보이지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 응답 시험',
    task: 'classification',
  });
  const key = await api<{ id: string }>(`/projects/${id}/inference-keys`, { name: '1호 카메라' });

  await page.goto(`/p/${id}/operate/line-response`);
  await expect(page.getByRole('heading', { level: 1, name: '라인 응답 시간' })).toBeVisible();
  await expect(page.getByText('아직 기록한 라인 요청이 없습니다')).toBeVisible();
  await capture(page, 'none');

  await fixture('line_response_fixture', id, key.id);
  await page.reload();
  // 40건: 제시간 24, 바쁨 12, 늦음·기한 초과·재전송·한도 초과 1건씩
  await expect(page.getByTestId('line-on-time')).toContainText('전체 요청 40건 중 24건');
  const row = (name: string) =>
    page.getByRole('row').filter({ has: page.getByRole('rowheader', { name, exact: true }) });
  await expect(row('서버가 바빠 재검')).toContainText('12건');
  await expect(page.getByTestId('line-busy')).toContainText('전체 요청 40건 중 12건');
  for (const name of ['늦게 판정', '기한 초과', '재전송', '요청 한도 초과'])
    await expect(row(name)).toContainText('1건');
  await expect(row('처리 실패·거절')).toContainText('0건');
  // 4 ms에 답한 바쁨이 시간에 섞이면 중앙값은 300 ms보다 작아진다
  const times = page.getByRole('region', { name: '판정한 요청의 응답 시간' });
  await expect(times.getByRole('listitem').filter({ hasText: '중앙값' }).first()).toContainText(
    '312 ms',
  );
  await expect(times.getByRole('listitem').filter({ hasText: '최대' })).toContainText('5.60초');
  // 기다렸을 때의 추정은 없고, 기한을 보내지 않은 요청이 없으면 가정할 기한도 묻지 않는다
  await expect(page.getByText(/기다렸다면|추정/)).toHaveCount(0);
  const assumed = page.getByLabel('기한을 보내지 않은 요청에 가정할 기한(초)');
  await expect(assumed).toHaveCount(0);
  await capture(page, 'ready');

  // 기한 없이 온 판정 4건(0.8초)은 가정한 기한으로 센다. 기한을 보낸 요청의 수는 그대로다
  await fixture('line_response_fixture', id, key.id, 'bare');
  await page.reload();
  await expect(page.getByTestId('line-on-time')).toContainText('전체 요청 44건 중 28건');
  await expect(page.getByText('기한이 없는 판정 4건은 5초로 가정')).toBeVisible();
  await assumed.fill('0.5');
  await page.getByRole('button', { name: '적용' }).click();
  await expect(page.getByTestId('line-on-time')).toContainText('전체 요청 44건 중 24건');
  await expect(row('늦게 판정')).toContainText('5건');
  await expect(page).toHaveURL(/assumed=0\.5/);
  await capture(page, 'assumed');
  await assumed.fill('0');
  await page.getByRole('button', { name: '적용' }).click();
  await expect(page.getByRole('alert')).toContainText('0보다 크고 60 이하인 초');
  await expect(page).toHaveURL(/assumed=0\.5/);
  await capture(page, 'assumed-refused');

  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: '요청 기록 내려받기 (CSV)' }).click(),
  ]);
  expect(file.suggestedFilename()).toMatch(/\.csv$/);

  // 둘째 라인은 0.4초마다 100장을 보낸다: 1분 150건이라 라인 키 하나의 한도에 들어가지 않는다
  const fast = await api<{ id: string }>(`/projects/${id}/inference-keys`, { name: '2호 카메라' });
  await fixture('line_response_fixture', id, fast.id, 'fast');
  await page.goto(`/p/${id}/operate/line-response`);
  await expect(page.getByRole('alert')).toHaveText(/^2호 카메라: .*400 ms.*150건.*한도 120건/);
  await expect(
    page.getByRole('region', { name: '라인별 결과' }).getByRole('row', { name: /2호 카메라/ }),
  ).toContainText('100건');
  await capture(page, 'over-limit');

  // 기록하지 못한 요청이 있으면 언제 왜인지 적고, 비율도 전체 수도 보이지 않는다
  await fixture('line_response_fixture', id, fast.id, 'lost');
  await page.reload();
  const gaps = page.getByRole('alert').filter({ hasText: '비율과 전체 수를 보이지 않습니다' });
  await expect(gaps).toContainText('답했지만 기록하지 못한 요청이 있습니다');
  await expect(page.getByTestId('line-on-time')).toContainText('기록된 요청 128건');
  await expect(row('전체 요청')).toHaveCount(0);
  await expect(page.getByText(/\d%/)).toHaveCount(0);
  await capture(page, 'lost');

  await fixture('line_response_fixture', id, 'damage');
  expect((await call(`/projects/${id}/line-response`)).status).toBe(503);
  await page.reload();
  await expect(page.getByRole('alert').first()).toContainText('라인 응답 기록을 읽을 수 없습니다');
  await expect(page.getByTestId('line-on-time')).toHaveCount(0);
  await capture(page, 'refused');
});
