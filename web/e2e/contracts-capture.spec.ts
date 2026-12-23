import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';

/**
 * 새 계약을 쓰는 화면과 상태를 1280·820, 밝게·어둡게로 찍고 낱말 수·높이·가로 넘침을 남긴다 (가짜 어댑터의 합성 값만).
 * 찍을 때만 돈다: `MV_SHOTS=1 npx playwright test contracts-capture`
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(900_000);

type State = {
  name: string;
  path: string;
  ready: (page: Page) => Promise<unknown>;
  prep?: (page: Page) => Promise<unknown>;
};

const h1 = (text: string | RegExp) => (page: Page) =>
  expect(page.getByRole('heading', { name: text, level: 1 })).toBeVisible();
const fold = (page: Page, text: string) =>
  page.locator('details.adv').filter({ has: page.locator('summary', { hasText: text }) });

async function sampleToTrain(page: Page) {
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await h1('사진과 이름표')(page);
}

const STATES: State[] = [
  { name: 'home-sample', path: '/?fake=fast', ready: h1('오늘') },
  {
    name: 'sample-data',
    path: '/?fake=fast',
    ready: h1('오늘'),
    prep: sampleToTrain,
  },
  {
    name: 'sample-train',
    path: '/?fake=fast',
    ready: h1('오늘'),
    prep: async (p) => {
      await sampleToTrain(p);
      await p.getByRole('button', { name: /다음: 학습/ }).click();
      await expect(p.locator('.guide-card')).toBeVisible();
    },
  },
  {
    name: 'sample-result',
    path: '/?fake=fast',
    ready: h1('오늘'),
    prep: async (p) => {
      await sampleToTrain(p);
      await p.getByRole('button', { name: /다음: 학습/ }).click();
      await p.getByRole('button', { name: '학습 시작', exact: true }).click();
      await expect(p.locator('.result-sample')).toBeVisible({ timeout: 20_000 });
    },
  },
  {
    name: 'train-running-edits',
    path: '/p/recent-screw/train',
    ready: h1('학습된 모델이 있습니다'),
    prep: async (p) => {
      await p.getByRole('button', { name: '다시 학습' }).click();
      await expect(p.getByText(/학습 중에도 사진과 이름표를 고칠 수 있습니다/)).toBeVisible();
    },
  },
  {
    name: 'data-during-training',
    path: '/p/recent-screw/train',
    ready: h1('학습된 모델이 있습니다'),
    prep: async (p) => {
      await p.getByRole('button', { name: '다시 학습' }).click();
      await p.getByRole('link', { name: '사진과 이름표로 돌아가기' }).click();
      await p.getByRole('button', { name: '이름표 없는 사진 모두 선택' }).click();
      await p.getByRole('button', { name: '→ 양품' }).click();
      await expect(p.locator('.quiet-line')).toContainText('고친 사진 4장', { timeout: 12_000 });
      await p.waitForTimeout(3500); // 이동 알림이 사라진 뒤
    },
  },
  {
    name: 'train-preparing',
    path: '/p/recent-screw/train?record=transfer',
    ready: h1('학습된 모델이 있습니다'),
    prep: async (p) => {
      await p.getByRole('button', { name: '다시 학습' }).click();
      await expect(p.getByText(/기존 사진 원본을 보관하는 중 · [\d,]+/)).toBeVisible();
    },
  },
  {
    name: 'train-integrity',
    path: '/p/recent-screw/train?fake=fast&record=integrity',
    ready: h1('학습된 모델이 있습니다'),
    prep: async (p) => {
      await p.getByRole('button', { name: '다시 학습' }).click();
      await h1('사진 원본을 확인하지 못해 학습을 멈췄습니다')(p);
    },
  },
  {
    name: 'result-record',
    path: '/p/recent-screw/result?fake=fast&record=changed',
    ready: (p) => expect(p.locator('.model-record')).toContainText('사진 3장'),
  },
  {
    name: 'result-reevaluated',
    path: '/p/recent-screw/result?fake=fast&record=changed,partial',
    ready: (p) => expect(p.locator('.model-record')).toContainText('사진 3장'),
    prep: async (p) => {
      await p.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
      await p.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
      await expect(p.getByText('다시 평가했습니다.')).toBeVisible();
      await p.locator('details.record-history summary').click();
    },
  },
  {
    name: 'result-reevaluating',
    path: '/p/recent-screw/result?fake=fast&record=changed,slow-eval',
    ready: (p) => expect(p.locator('.model-record')).toContainText('사진 3장'),
    prep: async (p) => {
      await p.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
      await p.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
      await expect(p.getByText('서버의 평가 순서를 기다리는 중입니다.')).toBeVisible();
    },
  },
  {
    name: 'result-legacy',
    path: '/p/recent-screw/result?fake=fast&record=legacy',
    ready: (p) => expect(p.locator('.model-record')).toContainText('이전 모델'),
  },
  ...(['none', 'same-photos', 'labels'] as const).map((scene): State => ({
    name: `models-compare-${scene === 'none' ? 'same-data' : scene}`,
    path: `/p/recent-screw/operate/model?fake=fast&record=${scene}`,
    ready: h1('고급 학습'),
    prep: async (p) => {
      const boxes = p.getByRole('checkbox', { name: /비교에 넣기/ });
      await boxes.nth(0).check();
      await boxes.nth(1).check();
      await p.getByRole('button', { name: '선택한 모델 비교' }).click();
      await expect(p.locator('.comparison')).toBeVisible();
    },
  })),
  {
    name: 'models-legacy',
    path: '/p/recent-screw/operate/model?fake=fast&record=legacy',
    ready: h1('고급 학습'),
  },
  {
    name: 'models-record-open',
    path: '/p/recent-screw/operate/model?fake=fast&record=partial',
    ready: h1('고급 학습'),
    prep: async (p) => {
      await p.getByRole('button', { name: '기록된 설정 보기' }).first().click();
      await expect(p.locator('details.record-history')).toBeVisible();
    },
  },
  {
    name: 'compare-waiting',
    path: '/p/recent-screw/operate/model?fake=fast&record=slow-eval',
    ready: h1('고급 학습'),
    prep: async (p) => {
      const boxes = p.getByRole('checkbox', { name: /비교에 넣기/ });
      await boxes.nth(0).check();
      await boxes.nth(1).check();
      await p.getByRole('button', { name: '선택한 모델 비교' }).click();
      await expect(p.getByText('비교 순서를 기다리는 중입니다.')).toBeVisible();
    },
  },
  {
    name: 'settings-claims',
    path: '/p/recent-screw/settings?fake=fast&role=manager',
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      await fold(p, '맡은 확인').locator('summary').click();
      await expect(fold(p, '맡은 확인').getByText('민수')).toBeVisible();
    },
  },
  {
    name: 'settings-takeover',
    path: '/p/recent-screw/settings?fake=fast&role=manager',
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      const f = fold(p, '맡은 확인');
      await f.locator('summary').click();
      await f.getByRole('button', { name: /넘겨받기/ }).click();
      await f.getByLabel('메모').fill('교대 시간');
    },
  },
  {
    name: 'settings-taken',
    path: '/p/recent-screw/settings?fake=fast&role=manager',
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      const f = fold(p, '맡은 확인');
      await f.locator('summary').click();
      await f.getByRole('button', { name: /넘겨받기/ }).click();
      await f.getByRole('button', { name: '넘겨받기', exact: true }).click();
      await expect(f.getByRole('status')).toContainText('넘겨받았습니다');
    },
  },
  {
    name: 'settings-second-check',
    path: '/p/recent-screw/settings?fake=fast&role=manager',
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      const f = fold(p, '두 사람 확인');
      await expect(f.locator('summary')).toContainText('지금 꺼짐');
      await f.locator('summary').click();
      await f.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
      await f.getByRole('button', { name: '설정 적용' }).click();
      await expect(f.locator('summary')).toContainText('지금 켜짐');
    },
  },
  {
    name: 'today-claimed',
    path: '/p/recent-screw/settings?fake=fast&role=manager',
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      const f = fold(p, '맡은 확인');
      await f.locator('summary').click();
      await f.getByRole('button', { name: /넘겨받기/ }).click();
      await f.getByRole('button', { name: '넘겨받기', exact: true }).click();
      await expect(f.getByRole('status')).toContainText('넘겨받았습니다');
      await p.getByRole('link', { name: '모두비전 오늘로' }).click();
      await expect(p.locator('.queue-row').first()).toContainText('내가 맡음');
    },
  },
  {
    name: 'advanced-tiles',
    path: '/p/recent-bracket/train/advanced/settings?fake=fast',
    ready: h1('고급 학습'),
    prep: async (p) => {
      const f = fold(p, '작은 불량용 타일 학습');
      await f.locator('summary').click();
      await f.getByLabel('사진을 타일로 나눠 학습').check();
    },
  },
  {
    name: 'advanced-tiles-error',
    path: '/p/recent-bracket/train/advanced/settings?fake=fast',
    ready: h1('고급 학습'),
    prep: async (p) => {
      const f = fold(p, '작은 불량용 타일 학습');
      await f.locator('summary').click();
      await f.getByLabel('사진을 타일로 나눠 학습').check();
      await f.getByLabel('겹침 폭(원본 픽셀)').fill('2000');
      await p.getByRole('button', { name: '이 설정으로 학습' }).click();
      await expect(f.getByRole('alert')).toBeVisible();
    },
  },
  {
    name: 'storage-originals',
    path: '/admin/storage?fake=fast&project=recent-screw',
    ready: (p) =>
      expect(p.locator('[aria-labelledby="originals-title"]')).toContainText('옮기는 중'),
  },
  {
    name: 'storage-originals-partial',
    path: '/admin/storage?fake=fast&record=transfer-partial',
    ready: (p) => expect(p.getByText(/원본을 옮기지 못했습니다/)).toBeVisible(),
    prep: (p) => p.locator('summary').filter({ hasText: '옮기지 못한 사진' }).click(),
  },
  {
    name: 'upload-quota',
    path: '/p/recent-parts/data?fake=fast&record=upload-quota',
    ready: h1('사진과 이름표'),
    prep: async (p) => {
      await p.getByRole('button', { name: '폴더 선택', exact: true }).first().click();
      await expect(p.getByText(/약 3시간 20분 뒤/)).toBeVisible();
    },
  },
  {
    name: 'job-quota',
    path: '/p/recent-parts/train?fake=fast&record=job-quota',
    ready: h1('학습 시작'),
    prep: async (p) => {
      await p.getByRole('button', { name: '학습 시작', exact: true }).click();
      await expect(p.getByRole('alert')).toContainText('작업이 하나 끝난 뒤');
    },
  },
  {
    name: 'webhook-allowlist',
    path: '/admin/line-keys?fake=fast',
    ready: (p) => expect(p.getByLabel('수신 주소')).toBeVisible(),
    prep: async (p) => {
      await p.getByLabel('수신 주소').fill('https://10.24.8.19/quality');
      await p.getByRole('button', { name: '저장', exact: true }).click();
      await expect(p.getByRole('alert').filter({ hasText: '허용 목록' })).toBeVisible();
    },
  },
];

test('새 계약 화면 캡처', async ({ page }) => {
  const rows: unknown[] = [];
  mkdirSync('docs/contracts', { recursive: true });
  for (const width of [1280, 820])
    for (const theme of ['light', 'dark'] as const)
      for (const s of STATES) {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme });
        await page.goto(s.path);
        await s.ready(page);
        if (s.prep) await s.prep(page);
        await page.evaluate(() => window.scrollTo(0, 0));
        const m = await page.locator('#main').evaluate((el) => ({
          words: (el as HTMLElement).innerText.trim().split(/\s+/).filter(Boolean).length,
          height: document.documentElement.scrollHeight,
          overflow: document.documentElement.scrollWidth > innerWidth,
        }));
        expect(m.overflow, `${s.name} ${width} 가로 넘침`).toBe(false);
        rows.push({ name: s.name, width, theme, ...m });
        await page.screenshot({
          path: `docs/contracts/${s.name}-${width}-${theme}.png`,
          fullPage: true,
          animations: 'disabled',
        });
      }
  writeFileSync('docs/contracts/measurements.json', JSON.stringify(rows, null, 2) + '\n');
});
