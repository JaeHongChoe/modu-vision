import { expect, test } from '@playwright/test';
import type { ModelResultsResponse } from '../src/api/generated';
import { partImage } from './images';
import { api, upload, trainFast } from './site-helpers';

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
  // 정상 폴더에 불량과 같은 모양을 섞어 과검출 사진이 생기게 한다. 과검출은 한 사람이 바로 고칠 수 있다.
  await upload(
    id,
    Array.from({ length: 220 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 120 ? '불량' : '정상'}/${i}.png`,
      buffer: partImage(1900 + i, i < 160),
    })),
  );
  await api(base, { normalLabel: '정상' }, 'PATCH');
  const model = await trainFast(id);
  const path = `${base}/models/${model}/results`;
  const editPath = path + '?includeCurrentLabels=true';
  const recorded = await api<ModelResultsResponse>(path);
  expect(recorded.mistakes!.length).toBeGreaterThan(0);
  await page.goto(`/p/${id}/result`);
  const card = page.locator('.wrong-group.falseAlarm .wrong').first();
  const photoId = await card.locator('[data-photo]').getAttribute('data-photo');
  const update = card.getByRole('button', { name: '이름표 바꾸기' });
  const current = (await api<ModelResultsResponse>(editPath)).currentLabels![photoId!]!;
  const target = `${base}/photos/${photoId}`;
  await api(target, { label: null, revision: current.revision }, 'PATCH');
  const conflict = page.waitForResponse((r) => r.url().endsWith(editPath));
  await update.click();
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
  await update.click();
  await expect(card.getByRole('alert')).toHaveText(
    '화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.',
  );
  expect((await missing).status()).toBe(200);
  const retry = page.waitForRequest((r) => r.method() === 'PATCH' && r.url().endsWith(target));
  await update.click();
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

test('두 장을 연이어 고치고 다시 평가하면 새 시험 수치와 이전 정답을 함께 본다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '오판정 연속 수정',
    task: 'classification',
    variant: 'goodbad',
  });
  const base = `/projects/${id}`;
  // 정상 폴더에 불량과 같은 모양을 섞어 과검출 사진이 생기게 한다. 과검출은 한 사람이 바로 고칠 수 있다.
  await upload(
    id,
    Array.from({ length: 440 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 240 ? '불량' : '정상'}/${i}.png`,
      buffer: partImage(1900 + i, i < 320),
    })),
  );
  await api(base, { normalLabel: '정상' }, 'PATCH');
  const model = await trainFast(id);
  await page.goto(`/p/${id}/result`);
  const group = page.locator('.wrong-group.falseAlarm').first();
  await expect(group).toBeVisible();
  const original = await group.elementHandle();
  const update = group.getByRole('button', { name: '이름표 바꾸기' });
  await expect(update.nth(1)).toBeVisible();
  const previous = page.getByTestId('previous-evaluation');
  const notice = page.getByTestId('evaluation-orientation');
  const capture = async (state: string) => {
    if (!process.env.MV_CAPTURE_DIR) return;
    for (const width of [1366, 1920]) {
      await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/${state}-${width}.png` });
    }
  };
  for (const n of [1, 2]) {
    await update.first().click();
    await expect(group.locator('.wrong.fixed')).toHaveCount(n);
    await expect(previous).toBeVisible();
    expect(await original!.evaluate((el) => el.isConnected)).toBe(true);
  }
  await expect(notice).toBeVisible();
  await capture('corrections');
  await notice.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
  await expect(notice).toHaveCount(0, { timeout: 120_000 });
  await expect(page.getByTestId('current-evaluation')).toContainText(/20\d\d.*시험 사진.*장/);
  await expect(previous).toBeVisible();
  await expect(group.locator('.wrong.fixed')).toHaveCount(2);
  await capture('fresh');
  if (process.env.MV_CAPTURE_DIR) {
    await page.goto(`/p/${id}/operate/model`);
    await expect(page.getByText(/재평가 ·/).first()).toBeVisible();
    await capture('listing');
    await page.goto('/');
    await expect(
      page.locator('.recent-row', { hasText: '오판정 연속 수정' }).first(),
    ).toContainText('재평가 ·');
    await capture('start');
  }
  expect(
    (await api<ModelResultsResponse>(`${base}/models/${model}/results`)).evaluationRequired,
  ).toBeFalsy();
});
