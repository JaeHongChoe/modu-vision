import { expect, test, type Page } from '@playwright/test';

// 운영 모델의 평가가 아직 없는 두 상태. 평가 중에는 오늘과 프로젝트가 상태를 모른다고 말하고,
// 평가하지 못했으면 보류라고 말한다. 어느 쪽도 빈칸으로 두지 않는다.

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
] as const;
const UNKNOWN = '자동 합격 상태 미확인';
const STATES = [
  { scene: 'pass-unknown', flag: UNKNOWN, project: UNKNOWN },
  {
    scene: 'pass-failed',
    flag: '자동 합격 보류',
    project: '모델을 평가하지 못했습니다.',
  },
] as const;

async function shot(page: Page, name: string) {
  const folder = process.env.MV_E2E_SHOTS;
  if (folder)
    await page.screenshot({ path: `${folder}/${name}-${page.viewportSize()!.width}.png` });
}

/** 재검이 남은 검사를 하나 만들고 오늘로 돌아온다 (가짜 어댑터의 상태는 연 화면 안에서만 이어진다) */
async function withReview(page: Page, query: string) {
  await page.goto(`/p/recent-screw/operate/inspect${query}`);
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: 8 }, (_, i) => ({
      name: `LOT7_${i + 1}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(2400 + i)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  await page.getByRole('link', { name: '모두비전 오늘' }).click();
}

for (const size of SIZES) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    for (const state of STATES)
      for (const role of ['manager', 'team', 'inspector', 'viewer'] as const)
        test(`${state.scene} ${role}: 오늘과 프로젝트가 자동 합격의 상태를 말한다`, async ({
          page,
        }) => {
          const query = `?fake=fast&role=${role}&record=${state.scene}`;
          // 검사자와 열람자는 이 장면에서 검사를 시작할 수 없어 이어하기의 줄만 있다.
          if (role === 'inspector' || role === 'viewer') await page.goto(`/${query}`);
          else {
            await withReview(page, query);
            const held = page.getByRole('region', { name: '재검 확인' }).locator('.queue-held');
            await expect(held).toHaveCount(1);
            await expect(held).toContainText(state.flag);
            await expect(held.getByRole('link', { name: /근거 보기/ })).toHaveText(
              '2라인 나사 검사',
            );
          }
          const line = page.locator('.pass-line', { hasText: '2라인 나사 검사' });
          if (role === 'manager' && state.scene === 'pass-failed') {
            // 재검 목록 위에 이미 적은 보류를 아래에서 되풀이하지 않는다
            await expect(line).toHaveCount(0);
            await expect(page.locator('.queue-row .primary')).toHaveCount(1);
          } else if (role === 'manager') {
            await expect(line).toContainText(state.flag);
            await expect(line).not.toHaveClass(/is-open/);
            await expect(line).toBeVisible();
            await expect(line.getByRole('link', { name: /근거 보기/ })).toBeVisible();
            await expect(page.locator('.queue-row .primary')).toHaveCount(1);
          } else if (role === 'team' && state.scene === 'pass-failed') {
            await expect(line).toHaveCount(0);
          } else {
            await expect(line).toHaveCount(0);
            await expect(
              page.locator('.recent-row', { hasText: '2라인 나사 검사' }).locator('.pass-flag'),
            ).toContainText(state.flag);
          }
          await expect(page.locator('#main')).not.toContainText('자동 합격 허용');
          await shot(page, `r288-today-${state.scene}-${role}`);

          await page.goto(`/p/recent-screw/operate${query}`);
          const status = page.getByRole('region', { name: '상태', exact: true });
          await expect(status).toContainText(state.project);
          await status.scrollIntoViewIfNeeded();
          await shot(page, `r288-project-${state.scene}-${role}`);
        });
  });
}
