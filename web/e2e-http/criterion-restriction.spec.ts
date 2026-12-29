import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, call, trainFast, upload } from './site-helpers';

// 진짜 백엔드의 기준 편집: 검사 영역을 바꿔 운영 모델의 자동 합격이 보류된 동안에는 사유까지 적어도 최소 불량 사진 수를
// 낮추는 저장만 막고, 같은 칸에 더 큰 수를 적으면 저장한다. 서버도 같은 완화를 409 limitation_changed로 거절한다.

type Status = {
  passCriterionRevision: string;
  passCriterion: {
    minimumDefects: number;
    regionHold?: string | null;
    regionRevision?: number | null;
  };
};

test('검사 영역 보류 중에는 최소 불량 사진 수를 낮추는 저장만 막고 올리는 저장은 받습니다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '보류 중 기준 완화',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 15 ? '정상' : '불량'}/${i}.png`,
      buffer: partImage(i + 70, i >= 15),
    })),
  );
  expect(await api(`/projects/${id}`, { normalLabel: '정상' }, 'PATCH')).toMatchObject({
    normalLabel: '정상',
  });
  const modelId = await trainFast(id);
  await api(`/projects/${id}/models/${modelId}/active`, { reason: '보류 중 기준 확인' }, 'PUT');
  // 최소 불량 사진 수는 30장보다 적게 정할 수 없다: 낮추는 저장이 막히는지 보려면 먼저 높여 둔다.
  const before = await api<Status>(`/projects/${id}/operations-status`);
  await api(
    `/projects/${id}/pass-criterion`,
    {
      expectedModelId: modelId,
      expectedRevision: before.passCriterionRevision,
      minimumDefects: 60,
      reason: '낮추는 저장을 시험하려고 먼저 높입니다.',
    },
    'PUT',
  );
  // 낮추는 저장이 가는 사이에 검사 영역이 바뀌면 서버가 거절하고, 화면은 적은 값을 남긴 채 다시 작성하게 한다.
  const draft = await page.context().newPage();
  await draft.goto(`/p/${id}/operate`);
  await draft.getByText('기준 변경').click();
  await draft.getByLabel('최소 불량 사진 수').fill('59');
  await draft.getByLabel('변경 사유').fill('이전 영역을 확인했습니다.');
  let resume!: () => void;
  const hold = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await draft.route('**/pass-criterion', async (route) => {
    await hold;
    await route.continue();
  });
  const sending = draft.waitForRequest('**/pass-criterion');
  const answered = draft.waitForResponse('**/pass-criterion');
  await draft.getByRole('button', { name: '저장', exact: true }).click();
  const relax = draft.getByRole('alertdialog');
  await expect(relax.getByRole('button', { name: '확인하고 저장' })).toBeDisabled();
  await relax.getByRole('textbox').fill('기준 완화');
  await relax.getByRole('button', { name: '확인하고 저장' }).click();
  expect((await sending).postDataJSON()).toMatchObject({
    expectedRegionRevision: 0,
    confirmation: '기준 완화',
    minimumDefects: 59,
  });
  await api(
    `/projects/${id}/inspection-region`,
    {
      expectedRevision: 0,
      exclude: [
        {
          kind: 'rect',
          points: [
            [0.75, 0.75],
            [1, 1],
          ],
          handling: 'review',
        },
      ],
    },
    'PUT',
  );
  resume();
  expect((await answered).status()).toBe(409);
  await expect(
    draft.getByText(/검사 영역이 바뀌어 입력한 내용을 저장할 수 없습니다/),
  ).toBeVisible();
  await expect(draft.locator('[aria-labelledby="op-status"]')).toContainText(
    '현재 검사 영역으로 평가하기 전에는',
  );
  await expect(draft.getByLabel('최소 불량 사진 수')).toHaveValue('59');
  await expect(draft.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await draft.getByRole('button', { name: '입력을 지우고 다시 작성' }).click();
  await expect(draft.getByLabel('최소 불량 사진 수')).toHaveValue('');
  await expect(draft.getByLabel('최소 불량 사진 수')).toHaveAttribute('placeholder', '60');
  await draft.close();
  const held = await api<Status>(`/projects/${id}/operations-status`);
  expect(held.passCriterion.regionHold).toBeTruthy();
  expect(held.passCriterion.minimumDefects).toBe(60);
  const refused = await call<{ code: string }>(`/projects/${id}/pass-criterion`, {
    method: 'PUT',
    json: {
      expectedModelId: modelId,
      expectedRevision: held.passCriterionRevision,
      expectedRegionRevision: held.passCriterion.regionRevision ?? 0,
      minimumDefects: 59,
      confirmation: '기준 완화',
      reason: '보류 중에 기준을 낮춥니다.',
    },
  });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('limitation_changed');

  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/pass-criterion') && request.method() !== 'GET')
      sent.push(request.method());
  });
  await page.goto(`/p/${id}/operate`);
  await page.getByText('기준 변경').click();
  const count = page.getByRole('textbox', { name: '최소 불량 사진 수', exact: true });
  const reason = page.getByRole('textbox', { name: '변경 사유', exact: true });
  const save = page.getByRole('button', { name: '저장', exact: true });
  const noLowering = page
    .getByRole('alert')
    .filter({ hasText: '지금은 최소 불량 사진 수를 낮출 수 없습니다.' });
  await expect(count).toBeEnabled();
  await expect(count).toHaveAttribute('placeholder', '60');
  // 이전 영역에서 센 수는 현재 영역의 조건 옆에 놓지 않는다.
  await expect(page.getByText(/학습 당시의 저장 평가는 현재 검사 영역/)).toBeVisible();
  await expect(page.getByText(/저장 평가 · 비교한 불량 사진/)).toHaveCount(0);
  await expect(page.getByText(/저장 평가 기준 충족/)).toHaveCount(0);
  await expect(page.getByText('담당자 예외로 합격시킬 수 없습니다.')).toBeVisible();
  // 사유를 먼저 적어, 저장을 막는 조건이 낮춘 수 하나만 남게 한다.
  await reason.fill('보류 중에 기준을 확인했습니다.');
  await count.fill('59');
  await expect(noLowering).toBeVisible();
  await expect(save).toBeDisabled();
  await count.press('Enter');
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  expect(sent).toEqual([]);

  await count.fill('61');
  await expect(noLowering).toHaveCount(0);
  await expect(save).toBeEnabled();
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith('/pass-criterion') && response.request().method() === 'PUT',
  );
  await save.click();
  expect((await saved).status()).toBe(200);
  expect(sent).toEqual(['PUT']);
  await expect
    .poll(
      async () =>
        (await api<Status>(`/projects/${id}/operations-status`)).passCriterion.minimumDefects,
    )
    .toBe(61);
});
