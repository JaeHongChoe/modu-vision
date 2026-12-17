import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';

/**
 * 2차 검토 수정으로 바뀐 화면을 1280·820 × 밝게·어둡게 찍는다 (가짜 어댑터의 합성 값만).
 * 찍을 때만 돈다: `MV_SHOTS=1 MV_SHOT_DIR=<저장소 밖 폴더> npx playwright test round2-capture`
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(600_000);

const dir = process.env.MV_SHOT_DIR ?? 'test-results/round2-shots';
const h1 = (page: Page) => page.getByRole('heading', { level: 1 });
const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });

async function runInspection(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(h1(page)).toHaveText('검사를 마쳤지만 확인할 사진이 남아 있습니다', {
    timeout: 15_000,
  });
}

interface Scene {
  name: string;
  go: (page: Page) => Promise<void>;
}

const SCENES: Scene[] = [
  {
    name: 'result-held',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast');
      await expect(evidence(p)).toBeVisible();
    },
  },
  {
    name: 'result-held-details',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast#pass-evidence');
      await expect(evidence(p).getByRole('button', { name: /근거 보기/ })).toHaveAttribute(
        'aria-expanded',
        'true',
      );
    },
  },
  {
    name: 'result-open',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast&record=auto-pass-open');
      await expect(evidence(p).getByText('허용', { exact: true })).toBeVisible();
    },
  },
  {
    name: 'result-held-team',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast&role=team');
      await expect(evidence(p)).toBeVisible();
    },
  },
  {
    name: 'settings-from-result',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast&role=manager#pass-evidence');
      await evidence(p)
        .getByRole('link', { name: /자동 합격 기준/ })
        .click();
      await expect(p.getByRole('region', { name: '자동 합격 기준' })).toBeVisible();
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'settings-release-dialog',
    go: async (p) => {
      await p.goto('/p/recent-screw/settings?fake=fast&role=manager#pass-targets');
      await p.getByRole('button', { name: /먼저 허용/ }).click();
      await p
        .getByRole('alertdialog')
        .getByLabel('자동 합격 예외 허용 사유')
        .fill('평가 기록을 검토했습니다.');
      await p
        .getByRole('alertdialog')
        .getByLabel(/그대로 입력하십시오/)
        .fill('자동 합격 허용');
    },
  },
  {
    name: 'result-released',
    go: async (p) => {
      await p.goto('/p/recent-screw/result?fake=fast&role=manager#pass-evidence');
      await evidence(p)
        .getByRole('link', { name: /자동 합격 기준/ })
        .click();
      await p.getByRole('button', { name: /먼저 허용/ }).click();
      await p
        .getByRole('alertdialog')
        .getByLabel('자동 합격 예외 허용 사유')
        .fill('평가 기록을 검토했습니다.');
      await p
        .getByRole('alertdialog')
        .getByLabel(/그대로 입력하십시오/)
        .fill('자동 합격 허용');
      await p.getByRole('alertdialog').getByRole('button', { name: '허용', exact: true }).click();
      await p.getByRole('link', { name: '결과 확인으로 돌아가기' }).click();
      await expect(evidence(p).getByText('담당자 허용', { exact: true })).toBeVisible();
      await p.evaluate(() => window.scrollTo(0, 0));
    },
  },
  {
    name: 'anomaly-result-held',
    go: async (p) => {
      await p.goto('/p/sample-anomaly/result?fake=fast');
      await expect(evidence(p)).toBeVisible();
    },
  },
  {
    name: 'anomaly-result-good-only',
    go: async (p) => {
      await p.goto('/p/sample-anomaly/result?fake=fast&record=anomaly-good-only');
      await expect(evidence(p).getByText('불량 검증 없음', { exact: true })).toBeVisible();
    },
  },
  {
    name: 'anomaly-input-mode',
    go: async (p) => {
      await p.goto('/p/sample-anomaly/train/advanced/settings?fake=fast');
      await expect(p.locator('.journey')).toBeVisible();
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'inspect-start',
    go: async (p) => {
      await p.goto('/p/recent-screw/operate/inspect?fake=fast');
      await expect(p.getByRole('radio', { name: '내 컴퓨터의 사진' })).toBeChecked();
    },
  },
  { name: 'inspect-run-held', go: runInspection },
  {
    name: 'review-one',
    go: async (p) => {
      await runInspection(p);
      await p
        .getByRole('button', { name: /확인 시작/ })
        .first()
        .click();
      await expect(p.getByRole('button', { name: '합격으로 확정', exact: true })).toBeVisible();
    },
  },
  {
    name: 'today-review',
    go: async (p) => {
      await runInspection(p);
      await p.getByRole('link', { name: '모두비전 오늘로' }).click();
      await expect(h1(p)).toHaveText('오늘');
      await expect(p.locator('#home-review')).toBeVisible();
    },
  },
  {
    name: 'today',
    go: async (p) => {
      await p.goto('/?fake=fast');
      await expect(h1(p)).toHaveText('오늘');
      await expect(p.locator('.sample-line')).toBeVisible();
    },
  },
  {
    name: 'sample-data',
    go: async (p) => {
      await p.goto('/?fake=fast');
      await p.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
      await expect(h1(p)).toHaveText('사진과 이름표');
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'data-import-classification',
    go: async (p) => {
      await p.goto('/p/recent-screw/data?fake=fast');
      await p.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
      await p.getByRole('menuitem', { name: /^이름표 가져오기/ }).click();
      await expect(p.getByRole('dialog', { name: '이름표 가져오기' })).toBeVisible();
    },
  },
  {
    name: 'detection-editor',
    go: async (p) => {
      await p.goto('/p/recent-bracket/data?fake=fast');
      await expect(h1(p)).toHaveText('사진과 이름표');
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'advanced-settings-journey',
    go: async (p) => {
      await p.goto('/p/recent-screw/train/advanced/settings?fake=fast');
      await expect(p.locator('.journey')).toBeVisible();
    },
  },
  {
    name: 'admin',
    go: async (p) => {
      await p.goto('/admin/folders?fake=fast');
      await expect(p.locator('.admin-nav')).toBeVisible();
    },
  },
];

for (const width of [1280, 820])
  for (const theme of ['light', 'dark'] as const)
    test(`2차 수정 캡처 ${width} ${theme}`, async ({ page }) => {
      mkdirSync(dir, { recursive: true });
      await page.setViewportSize({ width, height: width === 1280 ? 900 : 1000 });
      await page.emulateMedia({ colorScheme: theme });
      for (const s of SCENES) {
        await s.go(page);
        await page.evaluate(() => document.fonts?.ready);
        await page.screenshot({ path: `${dir}/${s.name}-${width}-${theme}.png`, fullPage: true });
      }
    });
