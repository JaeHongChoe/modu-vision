import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { openTool } from './home';

/**
 * 최신 계약을 받아들인 화면을 1280·820 × 밝게·어둡게 찍는다 (가짜 어댑터의 합성 값만).
 * 찍을 때만 돈다: `MV_SHOTS=1 MV_SHOT_DIR=<저장소 밖 폴더> npx playwright test contracts3-capture`
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(300_000);

const dir = process.env.MV_SHOT_DIR ?? 'test-results/contracts3-shots';

const SCENES: { name: string; path: string; ready: (page: Page) => Promise<void> }[] = [
  ...(['poor', 'scratch', 'moderate'] as const).flatMap((s) => [
    {
      name: `det-${s}`,
      path: `/p/sample-detection/result?fake=fast&record=dense-${s}`,
      ready: (page: Page) => expect(page.getByTestId('dense-reading')).toBeVisible(),
    },
    {
      name: `seg-${s}`,
      path: `/p/sample-segmentation/result?fake=fast&record=dense-${s}`,
      ready: (page: Page) => expect(page.getByTestId('dense-reading')).toBeVisible(),
    },
  ]),
  {
    name: 'det-settings',
    path: '/p/sample-detection/settings?fake=fast&record=dense-moderate&role=manager#pass-targets',
    ready: (page: Page) =>
      expect(page.getByRole('region', { name: '자동 합격 기준' })).toBeVisible(),
  },
];

for (const width of [1280, 820])
  for (const theme of ['light', 'dark'] as const)
    test(`계약 3차 캡처 ${width} ${theme}`, async ({ page }) => {
      mkdirSync(dir, { recursive: true });
      await page.setViewportSize({ width, height: width === 1280 ? 900 : 1000 });
      await page.emulateMedia({ colorScheme: theme });
      const shot = async (name: string, fullPage = true) => {
        await page.evaluate(() => document.fonts?.ready);
        await page.waitForTimeout(150);
        await page.screenshot({ path: `${dir}/${name}-${width}-${theme}.png`, fullPage });
      };
      for (const s of SCENES) {
        await page.goto(s.path);
        await s.ready(page);
        await shot(s.name);
      }

      // 한 장씩 확인: 서버가 위치 부족이라고 한 모델
      await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-poor');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await page
        .getByRole('heading', { level: 1, name: /^검사를 마쳤/ })
        .waitFor({ timeout: 30_000 });
      await page
        .getByRole('button', { name: /확인 시작/ })
        .first()
        .click();
      await expect(page.locator('.whole-photo-note')).toBeVisible();
      await shot('det-review-whole-photo', false);

      // 이어받은 판정: 두 번째 검사의 목록 (조용한 한 줄과 거르기)
      await page.goto('/p/recent-screw/operate/inspect?fake=fast');
      for (let i = 0; i < 2; i++) {
        await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
        await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
        await page.getByRole('button', { name: '검사 시작', exact: true }).click();
        await page
          .getByRole('heading', { level: 1, name: /^검사를 마쳤/ })
          .waitFor({ timeout: 30_000 });
        if (i === 0) await page.getByRole('button', { name: '검사 목록', exact: true }).click();
      }
      await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
      await expect(page.locator('.carry-tag.is-quiet').first()).toBeVisible();
      await page.locator('.carried-view').scrollIntoViewIfNeeded();
      await shot('run-carried', false);

      // 이름표 가져오기 미리보기: 사진 밖 도형
      await page.goto('/p/recent-bracket/data?fake=fast');
      await openTool(page, '이름표 가져오기');
      const folder = mkdtempSync(join(tmpdir(), 'mv-contracts3-'));
      for (let i = 0; i < 8; i++) writeFileSync(join(folder, `f${i}.txt`), '0 0.5 0.5 0.2 0.2');
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 고르기' }).click();
      await (await chooser).setFiles(folder);
      await page.getByRole('button', { name: '미리보기', exact: true }).click();
      await expect(page.locator('.exchange-geometry')).toBeVisible();
      await page.locator('.exchange-geometry').scrollIntoViewIfNeeded();
      await shot('import-geometry', false);
    });
