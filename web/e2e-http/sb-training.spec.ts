import { expect, test } from '@playwright/test';
import { api, upload } from './site-helpers';
import { partImage } from './images';
import { inspectScreen } from './sb-screen';

test('빈 프로젝트에서는 사진 단계로 돌아갈 수 있지만 완료로 표시하지 않습니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '학습 준비 확인',
    task: 'classification',
  });
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('#main h1')).toBeVisible();
  await page.goto(`/p/${id}/train`);
  await expect(page.locator('.recap')).toBeVisible();
  const data = page.locator('.journey li').filter({ hasText: '사진과 이름표' });
  await expect(data.getByRole('button')).toBeEnabled();
  await expect(data).not.toHaveClass(/done/);
  await inspectScreen(page, 'emptytrain');
  await data.getByRole('button').click();
  await expect(page).toHaveURL(/\/data$/);
});

test('후보가 하나로 바뀌면 숨긴 강도를 버리고 기본 강도로 다시 조회하고 접수합니다', async ({
  page,
}) => {
  // 다른 시험에서 이미 학습한 공용 샘플 대신 첫 학습을 기다리는 프로젝트를 만듭니다.
  const { id } = await api<{ id: string }>('/projects', {
    name: '자동 학습 강도',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => ({
      name: i + '.png',
      path: (i < 15 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 55, i >= 15),
    })),
  );
  let single = false;
  const speeds: string[] = [];
  await page.route(`**/projects/${id}/training/estimate?speed=*`, async (route) => {
    const response = await route.fetch();
    const speed = new URL(route.request().url()).searchParams.get('speed')!;
    speeds.push(speed);
    if (speed === 'precise') single = true;
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        designationBlocker: null,
        fromNothing: null,
        singleReason: single ? 'others_from_nothing' : null,
      },
    });
  });
  const post = `**/projects/${id}/training`;
  await page.route(post, (route) => route.abort());
  await page.goto(`/p/${id}/train`);
  await expect(page.locator('.recap')).toBeVisible();
  await expect(page.locator('.journey li').filter({ hasText: '사진과 이름표' })).toHaveClass(
    /done/,
  );
  await page.locator('summary').filter({ hasText: '학습 방식' }).click();
  await page.getByText('꼼꼼하게', { exact: true }).click();
  await expect(page.getByText(/학습 강도는 기본값인 ‘보통’/)).toBeVisible();
  await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toHaveCount(0);
  expect(speeds.slice(-2)).toEqual(['precise', 'fast']);
  await inspectScreen(page, 'single');
  const sent = page.waitForRequest(post);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ speed: 'fast', candidateBudget: 2 });
});
