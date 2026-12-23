import { expect, test } from '@playwright/test';
import type { InspectionPhoto } from '../src/api/generated';
import { partImage } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';

// 진짜 백엔드의 지정 창: 현장에서 보낸 이름표 후보로 학습한 모델은 고정한 평가 사진에서 현재 운영 모델과 비교하기 전까지
// 지정할 수 없다. 서버의 지정 미리 보기가 비교를 요구하면 창은 안내를 보이고 사유 입력과 지정 단추를 막는다.

type Preview = {
  fieldComparisonRequired: boolean;
  alreadyDesignated: boolean;
  pretrainedRequired?: boolean | null;
};

test('현장 후보로 학습한 모델은 고정 평가 사진 비교 전에는 지정 창에서 지정할 수 없습니다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 비교 요구',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const original = await trainFast(id);
  await api(base + '/models/' + original + '/active', { reason: '현장 후보 수집' }, 'PUT');

  // 운영 모델로 현장 사진 두 장을 검사하고, 사람이 이름표 후보로 보내 불량 이름표를 붙인다.
  const form = new FormData();
  for (const i of [0, 1])
    form.append('files', new Blob([new Uint8Array(partImage(900 + i, true))]), '현장' + i + '.png');
  const start = await call<{ id: string }>(base + '/models/' + original + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = base + '/inspections/' + start.body.id;
  const rows = await until(
    '현장 검사',
    () => api<{ items: InspectionPhoto[] }>(run + '/photos'),
    (r) => r.items.length === 2,
  );
  for (const photo of rows.items) {
    const proposed = await api<{ photoId: string }>(base + '/field/candidates', {
      decisionId: start.body.id + '-' + photo.id,
      flagged: true,
    });
    const listed = await api<{ items: { id: string; revision?: number }[] }>(
      base + '/photos?limit=500',
    );
    const revision = listed.items.find((p) => p.id === proposed.photoId)?.revision;
    expect(revision).toBeDefined();
    await api(base + '/photos/' + proposed.photoId, { label: '불량', revision }, 'PATCH');
  }
  const candidate = await trainFast(id);
  expect(candidate).not.toBe(original);
  const preview = await api<Preview>(base + '/models/' + candidate + '/designation-preview');
  expect(preview).toMatchObject({ fieldComparisonRequired: true, alreadyDesignated: false });
  expect(preview.pretrainedRequired).toBeFalsy();

  await page.goto(`/p/${id}/operate/model`);
  const models = page.getByRole('table', { name: '완료한 모델' });
  const opener = models.getByRole('button', { name: '운영 모델로 지정…' });
  await expect(opener).toHaveCount(1);
  await opener.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('alert')).toContainText(
    '고정한 평가 사진을 확인하고 현재 운영 모델과 비교하십시오.',
  );
  await expect(dialog.getByRole('textbox')).toBeDisabled();
  await expect(dialog).toContainText('지정할 수 없는 모델은 사유를 입력하거나 저장할 수 없습니다.');
  await expect(
    dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
  ).toBeDisabled();
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(dialog).toHaveCount(0);

  // 서버도 같은 지정을 거절하고 운영 모델은 그대로다.
  const refused = await call<{ code: string }>(base + '/models/' + candidate + '/active', {
    method: 'PUT',
    json: { reason: '비교 없이 지정' },
  });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('field_comparison_required');
  expect((await api<{ activeModelId: string | null }>(base)).activeModelId).toBe(original);
});
