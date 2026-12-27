import { expect, test } from '@playwright/test';
import { execFile } from 'node:child_process';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { api, switchableRoute } from './site-helpers';

// 진짜 백엔드의 자동 불합격 중지 알림: 불합격 표본을 사람이 양품으로 확인해 서버가 스스로 멈춘 기록(reject_stop_fixture)을
// 운영 현황에서 읽는다. 운영 모델은 중지 당시 표본 2장 중 2장, 지금까지 4장 중 4장이 양품이고, 운영 모델이 아닌 이전 모델의
// 중지 기록에는 표본이 없다.

const fixture = async (...args: string[]) =>
  (
    await promisify(execFile)(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      [
        '-m',
        'web.e2e-http.reject_stop_fixture',
        join(process.env.MV_E2E_TMP!, 'projects'),
        ...args,
      ],
      { cwd: resolve('..'), encoding: 'utf8' },
    )
  ).stdout;

type Stop = {
  modelId: string;
  suspendedAt: string | null;
  samples: number | null;
  overturned: number | null;
};

test('자동 불합격 중지 알림은 서버의 중지 당시 표본과 지금까지의 표본을 운영 모델에만 붙입니다', async ({
  page,
}) => {
  const { project, model, suspendedAt } = JSON.parse(await fixture()) as {
    project: string;
    model: string;
    suspendedAt: string;
  };
  const stopRecord = async () =>
    (await api<{ activeRejectStop: Stop | null }>(`/projects/${project}/operations-status`))
      .activeRejectStop;
  expect(await stopRecord()).toEqual({ modelId: model, suspendedAt, samples: 2, overturned: 2 });
  const held = await api<{
    items: { modelId: string; suspended: boolean; samples: number; overturned: number }[];
  }>(`/projects/${project}/reject-safety`);
  expect(
    held.items.map((item) => [item.modelId, item.suspended, item.samples, item.overturned]),
  ).toEqual([
    ['job_01234567', true, 0, 0],
    [model, true, 4, 4],
  ]);

  await page.goto(`/p/${project}/operate`);
  const notice = page.getByTestId('reject-safety-notice');
  await expect(notice).toContainText('운영 모델 아님');
  await expect(notice).not.toContainText('운영 모델 · 모델');
  await expect(notice).toContainText('자동 불합격 중지 · 운영 모델 ');
  await expect(notice).toContainText('표본 기록이 없습니다');
  // 기준을 다시 맞추기까지 모자란 두 수: 서버의 현재 수로 말하고, 다 차기 전에는 맞출 수 있다고 하지 않는다
  const calibration = await api<{
    available: boolean;
    ready: boolean;
    confirmed: number;
    minimumPhotos: number;
    confirmedRejectCandidates: number;
    minimumRejectCandidates: number;
  }>(`/projects/${project}/models/${model}/calibration`);
  expect(calibration).toMatchObject({ available: true, ready: false, confirmed: 4 });
  expect(calibration.confirmedRejectCandidates).toBe(4);
  const needs = notice.getByTestId('reject-refit-needs');
  await expect(needs).toHaveCount(1);
  await expect(needs).toContainText(
    `기준을 다시 맞추려면 확인한 사진이 ${calibration.minimumPhotos - calibration.confirmed}장 더 필요합니다.`,
  );
  await expect(needs).toContainText(
    `모델이 불량으로 본 사진 가운데 확인한 사진이 ${calibration.minimumRejectCandidates - calibration.confirmedRejectCandidates}장 더 필요합니다.`,
  );
  await expect(notice.getByRole('link', { name: '기준 다시 맞추기' })).toHaveCount(0);
  await expect(notice.getByRole('link', { name: '기준 맞춤 보기' })).toHaveCount(1);
  await expect(
    notice.locator('.warn').filter({ hasText: '운영 모델 아님' }).getByRole('link'),
  ).toHaveCount(0);
  const zone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const when = notice
    .locator('.warn')
    .filter({ has: page.getByRole('link', { name: '기준 맞춤 보기' }) });
  await expect(when).toContainText('자동 불합격 중지 · 운영 모델 ');
  await expect(when).toContainText(
    new RegExp(`중지 시각 .*\\d\\d:\\d\\d:${suspendedAt.slice(17, 19)}`),
  );
  await expect(when).toContainText(zone);
  const triggered = '중지 당시 불합격 표본 2장 중 2장이 양품이었습니다.';
  await expect(when).toContainText(triggered);
  await expect(when).toContainText('현재까지 확인한 불합격 표본 4장 중 4장이 양품이었습니다.');
  await expect(notice.locator('.warn').filter({ hasText: '운영 모델 아님' })).not.toContainText(
    triggered,
  );

  // 운영 현황과 중지 목록이 서로 다른 중지를 가리키는 경우는 서버 하나로 만들 수 없으므로, 실제 운영 현황 응답의
  // 중지 시각이나 모델만 바꿔 화면이 중지 당시 수를 다른 중지에 붙이지 않는지 확인한다.
  const operation = `**/projects/${project}/operations-status`;
  const unknown = '중지 당시의 표본 수와 양품 수는 확인할 수 없습니다.';
  const later = new Date(Date.parse(suspendedAt) + 111).toISOString();
  const setOperation = await switchableRoute(page, operation);
  for (const change of [{ suspendedAt: later }, { modelId: 'job_01234567' }]) {
    setOperation(async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      await route.fulfill({
        response,
        json: { ...data, activeRejectStop: { ...data.activeRejectStop, ...change } },
      });
    });
    await page.reload();
    await expect(when).toContainText('현재까지 확인한 불합격 표본 4장');
    // 중지 목록만 도착해도 2장이 보일 수 있다. 바꾼 운영 현황까지 화면에 반영된 뒤 비교한다.
    await expect(page.getByText('검사 입력 상태와 운영 알림을 확인하는 중입니다.')).toHaveCount(0);
    await expect(page.getByText('운영 상태를 불러오지 못했습니다.')).toHaveCount(0);
    if ('suspendedAt' in change) {
      // 같은 모델의 다른 중지를 가리키면 어느 중지의 수인지 알 수 없으므로 중지 당시 수를 보이지 않는다.
      await expect(notice).not.toContainText(triggered);
      await expect(when).toContainText(unknown);
    } else {
      // 운영 현황이 다른 모델의 중지를 가리키면, 중지 목록이 운영 모델의 중지에 함께 남긴 당시 수(2장 중 2장)만 붙인다.
      await expect(when).toContainText(triggered);
      await expect(when).not.toContainText(unknown);
      await expect(notice.locator('.warn').filter({ hasText: '운영 모델 아님' })).not.toContainText(
        triggered,
      );
    }
  }
  // 마지막 경로를 해제할 때 진행 중인 처리기가 뒤늦게 새 경로까지 지울 수 있다.
  // 두 경로를 유지하고 다음 요청의 처리기만 바꾼다.
  setOperation();

  const safety = `**/projects/${project}/reject-safety`;
  const setSafety = await switchableRoute(page, safety);
  const failed = '자동 불합격 중지 여부를 확인하지 못했습니다.';
  await page.clock.install();
  setSafety((route) => route.abort('connectionreset'));
  await page.reload();
  await expect(notice).toContainText(failed);
  await expect(notice).toContainText('운영 현황에 중지 기록이 있습니다.');
  await expect(notice).not.toContainText(/현재까지 확인한|표본 0장/);
  setSafety();
  await notice.getByRole('button', { name: '다시 시도' }).click();
  await expect(when).toContainText(triggered);
  await expect(notice).not.toContainText('운영 현황에 중지 기록이 있습니다.');

  // 같은 화면에서 다음 정기 조회가 실패하면 이전 집계를 현재 수치로 표시하지 않는다.
  setSafety((route) => route.abort('connectionreset'));
  await page.clock.fastForward(61_000);
  await expect(notice).toContainText(failed);
  await expect(when).toContainText('마지막으로 확인한 표본 집계입니다.');
  await expect(notice).not.toContainText('현재까지 확인한');
  setSafety();

  // 이전 설치가 남긴, 중지 당시 근거가 없는 기록: 서버가 중지 당시 수를 보내지 않는다.
  await fixture('--legacy', project);
  expect(await stopRecord()).toMatchObject({ samples: null, overturned: null });
  await page.reload();
  await expect(when).toContainText('현재까지 확인한 불합격 표본 4장');
  await expect(notice).not.toContainText(triggered);
  await expect(when).toContainText(unknown);
});
