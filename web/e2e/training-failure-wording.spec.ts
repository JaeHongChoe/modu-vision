import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { rounds } from '../src/messages.rounds';
import { trainingState } from '../src/messages.trainingState';

// 학습 실패의 까닭과 자동 학습의 단계 표시 (판매 가능성 독립 판정 5절 2·3행). 가짜 어댑터 위에서 돈다.
// 작업자의 원문(예외 이름, 내부 파일 이름, 다른 어미)은 고객에게 까닭으로 보이지 않고 관리자용 접힘 안에만 있다.

const RAW = /RuntimeError|local_worker\.log|확인하세요/;

async function visibleText(page: Page, selector: string) {
  // 접힌 <details> 안의 글자는 innerText에 나오지 않는다
  return page.locator(selector).first().innerText();
}

test('엔진이 오류로 끝난 학습: 까닭과 할 일은 제품 문장, 원문은 관리자용 접힘에만', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train?fake=fast,train-fail-raw');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/실패/, { timeout: 30_000 });
  const note = page.locator('#main .training-note').first();
  await expect(note).toContainText('원인 학습이 예상하지 못한 오류로 끝났습니다.');
  await expect(note).toContainText('할 일 아래 자세한 내용을 확인한 뒤 다시 학습하십시오.');
  expect(await visibleText(page, '#main')).not.toMatch(RAW);
  await note.getByText('자세한 내용 (관리자용)').click();
  await expect(
    note.getByText(/RuntimeError: getitune 학습 엔진이 오류로 끝났습니다/),
  ).toBeVisible();
  // 학습 기록 표도 같은 까닭
  await expect(page.locator('.training-history tbody tr').first()).toContainText(
    '학습이 예상하지 못한 오류로 끝났습니다.',
  );

  // 고급 → 후보 시험: 실패한 자동 학습과 후보의 까닭 (가짜 어댑터의 상태가 남도록 앱 안에서 옮긴다)
  await page.evaluate(() => {
    window.history.pushState({}, '', '/p/recent-screw/train/advanced/search');
    window.dispatchEvent(new PopStateEvent('popstate'));
  });
  const search = page.locator('#main').getByRole('region', { name: '후보 시험' });
  await expect(
    search.getByText('실패 이유: 학습이 예상하지 못한 오류로 끝났습니다.'),
  ).toBeVisible();
  await expect(search.getByRole('alert')).toContainText('학습이 예상하지 못한 오류로 끝났습니다.');
  expect(await visibleText(page, '#main')).not.toMatch(RAW);
  await expect(search.locator('.search-progress').getByRole('progressbar')).toHaveCount(0);
  await expect(search.locator('.search-progress')).not.toHaveText(
    /학습이 예상하지 못한 오류로 끝났습니다\.[\s\S]*학습이 예상하지 못한 오류로 끝났습니다\./,
  );

  // 오늘 화면의 학습 실패 상자
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const block = page.locator('#main section[aria-labelledby="home-training"]');
  await expect(block).toContainText('학습이 예상하지 못한 오류로 끝났습니다.');
  expect(await visibleText(page, '#main')).not.toMatch(RAW);
});

/** MV_CAPTURE_DIR을 주면 두 크기의 화면을 그 폴더(저장소 밖)에 남긴다. */
async function look(page: Page, name: string) {
  for (const size of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(size);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      size.width,
    );
    if (!process.env.MV_CAPTURE_DIR) continue;
    mkdirSync(process.env.MV_CAPTURE_DIR, { recursive: true });
    await page.screenshot({
      path: join(process.env.MV_CAPTURE_DIR, `${name}-${size.width}.png`),
      animations: 'disabled',
    });
  }
}

for (const role of ['admin', 'team'] as const) {
  test(`배운 것이 없는 학습: ${role}에게 파일 설치를 누가 하는지 바르게 말한다`, async ({
    page,
  }) => {
    const reader = role === 'admin' ? 'admin' : 'member';
    const { fromNothing } = rounds.failure;
    const says = fromNothing[reader];
    const wrong = fromNothing[reader === 'admin' ? 'member' : 'admin'];
    // 시작 전 안내와 같은 말이다 (S484).
    expect(says).toContain(rounds.scratch.ask.file_missing[reader]);

    await page.goto(`/p/recent-screw/train?fake=fast,train-fail-nothing&role=${role}`);
    await page.getByRole('button', { name: '다시 학습', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/실패/, { timeout: 30_000 });
    const main = page.locator('#main');
    await expect(main.locator('.training-note').first()).toContainText(says);
    await expect(main).not.toContainText(wrong);
    await look(page, `failed-${role}-train`);

    const row = page.locator('.training-history tbody tr').first();
    await row.getByRole('button', { name: trainingState.history.showNext }).click();
    const advice = page.getByRole('region', { name: /의 원인과 할 일$/ });
    await expect(advice).toContainText(says);
    await expect(advice).not.toContainText(wrong);
    await advice.scrollIntoViewIfNeeded();
    await look(page, `failed-${role}-history`);

    await page.getByRole('link', { name: '모두비전 오늘로' }).click();
    const block = page.locator('#main section[aria-labelledby="home-training"]');
    await expect(block).toContainText(says);
    await expect(block).not.toContainText(wrong);
    await look(page, `failed-${role}-home`);
  });
}

test('자동 학습의 단계 표시는 두 번째 후보로 넘어가도 되돌아가지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/train?fake=');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  const seen: { pos: number; text: string }[] = [];
  let second = false;
  for (let i = 0; i < 400 && !page.url().includes('/result'); i++) {
    const s = await page
      .evaluate(() => {
        const ol = document.querySelector('ol.steps');
        if (!ol) return null;
        const items = [...ol.querySelectorAll(':scope > li')];
        const now = items.findIndex((li) => li.classList.contains('now'));
        const done = items.filter((li) => li.classList.contains('done')).length;
        return { pos: now >= 0 ? now : done, text: (ol as HTMLElement).innerText };
      })
      .catch(() => null);
    if (s) {
      seen.push(s);
      if (/후보 2 \/ \d/.test(s.text)) second = true;
    }
    await page.waitForTimeout(100);
  }
  expect(second, '두 번째 후보의 학습을 보았다').toBe(true);
  for (let i = 1; i < seen.length; i++)
    expect(seen[i]!.pos, `${seen[i - 1]!.text}\n→\n${seen[i]!.text}`).toBeGreaterThanOrEqual(
      seen[i - 1]!.pos,
    );
});
