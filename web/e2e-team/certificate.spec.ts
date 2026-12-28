import { expect, test } from '@playwright/test';

/** 관리 요약의 인증서 안내. 이 시험 서버는 만료일을 읽지 않으므로 답만 바꾸어 본다(날짜 계산은 서버의 단위 시험). */
const ANSWERS = [
  [
    { state: 'ending', daysLeft: 10, endsOn: '2027-01-03' },
    '서버 인증서가 10일 뒤 만료됩니다(2027-01-03).',
  ],
  [
    { state: 'ended', daysLeft: -1, endsOn: '2026-12-23' },
    '서버 인증서가 만료되었습니다(2026-12-23).',
  ],
  [
    { state: 'unreadable', daysLeft: null, endsOn: null },
    '서버 인증서의 만료일을 읽을 수 없습니다.',
  ],
  [null, '서버 인증서의 만료일을 확인하지 못했습니다.'],
] as const;

test('인증서가 곧 만료되면 관리 요약의 맨 위에서 알리고 다른 항목은 그대로 보인다', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();

  await page.goto('/admin');
  await expect(page.locator('.summary-tile')).toHaveCount(6);
  await expect(page.getByText('서버 인증서')).toHaveCount(0);

  for (const [answer, sentence] of ANSWERS) {
    await page.route('**/api/v2/server/certificate', (route) =>
      answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 500, body: '' }),
    );
    await page.goto('/admin');
    await expect(page.getByText(sentence, { exact: true })).toBeVisible();
    await expect(page.locator('.summary-tile')).toHaveCount(6);
    await page.unroute('**/api/v2/server/certificate');
  }

  await page.route('**/api/v2/server/certificate', (route) =>
    route.fulfill({ json: ANSWERS[0][0] }),
  );
  await page.goto('/admin');
  await page.getByRole('link', { name: '바꾸는 순서 보기' }).click();
  await expect(page.getByRole('heading', { name: '인증서가 끝나기 전에 바꾸기' })).toBeInViewport();
});
