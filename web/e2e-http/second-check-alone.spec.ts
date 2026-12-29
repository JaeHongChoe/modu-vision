import { expect, test } from '@playwright/test';
import { api, fixture } from './site-helpers';

/**
 * 로그인 없이 쓰는 설치의 두 사람 확인: 켤 수 없는 까닭과 할 일을 설정에서 말하고, 예전에 켜 둔 곳은 운영 현황의
 * 안내에서 그 설정을 열어 끌 수 있다.
 */
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const WHY = '로그인 없이 쓰는 설치에서는 사람을 구분할 수 없어 두 번째 확인을 마칠 수 없습니다.';

for (const viewport of SIZES)
  test(`로그인 없이 쓰는 설치는 두 사람 확인을 켤 수 없고, 켜져 있으면 안내에서 끈다 (${viewport.width})`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    const capture = async (state: string) => {
      const dir = process.env.MV_REVIEW_CAPTURES;
      if (dir) await page.screenshot({ path: `${dir}/${viewport.width}-${state}.png` });
    };
    const { id } = await api<{ id: string }>('/projects', {
      name: `두 사람 확인 설정 ${viewport.width}`,
      task: 'classification',
    });
    const card = page.locator('details', { has: page.locator('#second-check') });
    await page.goto(`/p/${id}/settings`);
    await page.locator('#second-check').click();
    await expect(card).toContainText(WHY);
    await expect(card).toContainText('먼저 팀 서버로 설치하고 확인할 사람마다 계정을 만드십시오.');
    await expect(card.getByRole('radio')).toHaveCount(0);
    await expect(card.getByRole('button')).toHaveCount(0);
    await card.scrollIntoViewIfNeeded();
    await capture('settings-locked');

    await fixture('second_check_fixture', id, '100');
    await page.goto(`/p/${id}/operate`);
    const title = page.getByText('두 사람 확인을 마칠 수 없는 설정입니다', { exact: true });
    await expect(title).toHaveCount(1);
    await page.getByRole('link', { name: '두 사람 확인 설정 열기' }).click();
    // 안내의 링크는 접힌 설정을 열고 그 자리로 간다.
    await expect(card).toHaveAttribute('open', '');
    await expect(card.getByRole('radio', { name: '사용 안 함' })).toBeInViewport({ ratio: 1 });
    await expect(card.getByRole('button', { name: '설정 적용' })).toBeInViewport({ ratio: 1 });
    await expect(card).toContainText(WHY);
    await capture('settings-turn-off');
    await card.getByRole('radio', { name: '사용 안 함' }).check();
    await card.getByRole('button', { name: '설정 적용' }).click();
    await expect(card.getByRole('radio')).toHaveCount(0);
    await expect(card).toContainText('지금은 꺼져 있습니다.');
    await page.goto(`/p/${id}/operate`);
    await expect(page.getByText('학습을 마친 모델이 없습니다', { exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: '운영 추이 보기' })).toBeVisible();
    await expect(title).toHaveCount(0);
    await expect(page.locator('body')).toHaveJSProperty('scrollWidth', viewport.width);
  });
