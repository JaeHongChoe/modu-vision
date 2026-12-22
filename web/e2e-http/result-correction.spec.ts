import { expect, test } from '@playwright/test';
import type { ModelResultsResponse } from '../src/api/generated';
import { partImage } from './images';
import { api, upload, trainFast } from './site-helpers';
import { relabelWrong } from '../e2e/result-actions';

test('오판정 사진에서 다른 사람의 수정을 지키고 새로 읽은 이름표로만 다시 저장한다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '오판정 확인',
    task: 'classification',
    variant: 'goodbad',
  });
  const base = `/projects/${id}`;
  // 정상과 불량을 같은 모양으로 준비해 오판정 사진이 생기게 한다.
  await upload(
    id,
    Array.from({ length: 160 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i % 2 ? '정상' : '불량'}/${i}.png`,
      buffer: partImage(1900 + i, false),
    })),
  );
  await api(base, { normalLabel: '정상' }, 'PATCH');
  const model = await trainFast(id);
  const path = `${base}/models/${model}/results`;
  const editPath = path + '?includeCurrentLabels=true';
  const recorded = await api<ModelResultsResponse>(path);
  expect(recorded.mistakes!.length).toBeGreaterThan(0);
  await page.goto(`/p/${id}/result`);
  const card = page.locator('.wrong').first();
  const photoId = await card.locator('[data-photo]').getAttribute('data-photo');
  const update = card.getByRole('button', { name: '이름표 바꾸기' });
  const current = (await api<ModelResultsResponse>(editPath)).currentLabels![photoId!]!;
  const target = `${base}/photos/${photoId}`;
  await api(target, { label: null, revision: current.revision }, 'PATCH');
  const conflict = page.waitForResponse((r) => r.url().endsWith(editPath));
  await relabelWrong(page, update);
  await expect(card.getByRole('alert')).toHaveText(
    '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
  );
  expect(
    ((await (await conflict).json()) as ModelResultsResponse).currentLabels![photoId!]!,
  ).toMatchObject({ revision: current.revision + 1, label: null });
  await expect(card).toContainText('현재 이름표 없음');
  await expect(page.locator('.wrong.fixed')).toHaveCount(0);
  // 이전 창이 읽은 판 없이 보낸 경우에도 서버가 거절하고 목록을 새로 읽는다.
  await page.route(
    '**' + target,
    async (route) => {
      const payload = route.request().postDataJSON();
      delete payload.revision;
      await route.continue({ postData: JSON.stringify(payload) });
    },
    { times: 1 },
  );
  const missing = page.waitForResponse((r) => r.url().endsWith(editPath));
  await relabelWrong(page, update);
  await expect(card.getByRole('alert')).toHaveText(
    '화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.',
  );
  expect((await missing).status()).toBe(200);
  const retry = page.waitForRequest((r) => r.method() === 'PATCH' && r.url().endsWith(target));
  const reason = '원본에서 조명 반사를 확인했습니다.';
  const required = await relabelWrong(page, update, reason);
  if (required) expect((await retry).postDataJSON()).toMatchObject({ reason });
  expect((await retry).postDataJSON()).toMatchObject({
    revision: current.revision + 1,
    existingLabelOnly: true,
  });
  await expect(page.locator('.wrong.fixed')).toHaveCount(1);
  await expect(card.getByRole('alert')).toHaveCount(0);
  await page.reload();
  await expect(card).toContainText('다음 학습에 반영');
  await expect(card).toHaveCSS('opacity', '1');
  await expect(update).toHaveCount(0);
  expect((await api<ModelResultsResponse>(path)).mistakes).toEqual(recorded.mistakes);
});
