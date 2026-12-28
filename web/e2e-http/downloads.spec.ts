import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import { partImage } from './images';
import { api, call, expectLedgerName, fixture, trainFast, until, upload } from './site-helpers';

// 파일로 나가는 것을 서버가 거절하면 그 문장이 단추에 보이고, 큰 파일을 받는 동안 화면이 멈추지 않는다.

const REFUSED = {
  code: 'changed_while_written',
  message:
    '파일을 작성하는 동안 판정이나 모델 파일이 계속 바뀌어 내려받지 못했습니다. 진행 중인 판정이 끝난 뒤 다시 내려받으십시오.',
};
const ROWS = 90_000;

async function shot(page: Page, name: string) {
  const folder = process.env.MV_E2E_SHOTS;
  if (!folder) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: `${folder}/${name}-${width}.png` });
  }
}

/** 받는 동안 화면이 가장 오래 멈춘 시간(ms) */
async function longestPause(page: Page, act: () => Promise<void>): Promise<number> {
  await page.evaluate(() => {
    const w = window as unknown as { pause: number; watching: boolean };
    let last = performance.now();
    w.pause = 0;
    w.watching = true;
    const step = () => {
      const now = performance.now();
      w.pause = Math.max(w.pause, now - last);
      last = now;
      if (w.watching) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  await act();
  return page.evaluate(() => {
    const w = window as unknown as { pause: number; watching: boolean };
    w.watching = false;
    return w.pause;
  });
}

async function refusedThenLarge(
  page: Page,
  url: RegExp,
  button: ReturnType<Page['getByRole']>,
  filename: string,
  name: string,
  projectName?: string,
) {
  let refuse = true;
  const line = 'x'.repeat(82);
  const large = Array.from({ length: ROWS }, () => line).join('\n');
  await page.route(url, (route) =>
    refuse
      ? route.fulfill({ status: 409, json: REFUSED })
      : route.fulfill({
          status: 200,
          contentType: 'text/csv; charset=utf-8',
          headers: { 'Content-Disposition': `attachment; filename="${filename}"` },
          body: large,
        }),
  );
  await button.scrollIntoViewIfNeeded();
  await button.click();
  const said = page.getByRole('alert').filter({ hasText: REFUSED.message });
  await expect(said).toBeVisible();
  // 안내는 누른 단추 아래, 창 안에 있어야 한다. 아니면 어디에 있었는지 시험 결과에 남긴다.
  await expect
    .poll(() =>
      said.evaluate((line) => {
        const { top, bottom } = line.getBoundingClientRect();
        const page = document.documentElement;
        return top >= 0 && bottom <= innerHeight
          ? 'in the window'
          : `${Math.round(top)} to ${Math.round(bottom)} of ${innerHeight}, page at ${Math.round(scrollY)} of ${page.scrollHeight}`;
      }),
    )
    .toBe('in the window');
  await shot(page, `s469-${name}-refused`);
  refuse = false;
  const pause = await longestPause(page, async () => {
    const received = page.waitForEvent('download');
    await button.click();
    const file = await received;
    const ext = filename.slice(filename.lastIndexOf('.') + 1);
    if (projectName) expectLedgerName(file.suggestedFilename(), projectName, ext);
    else expect(file.suggestedFilename()).toBe(filename);
    expect((await readFile(await file.path())).length).toBe(large.length);
  });
  console.log(
    `${name}: ${(large.length / 1e6).toFixed(1)} MB, longest pause ${pause.toFixed(0)} ms`,
  );
  expect(pause).toBeLessThan(1000);
  await expect(said).toHaveCount(0);
  await expect(button).toBeEnabled();
  await shot(page, `s469-${name}-received`);
}

test('결정 기록 파일 둘: 거절한 이유와 큰 파일', async ({ page }) => {
  const { project } = JSON.parse(await fixture('calibration_fixture')) as { project: string };
  await page.goto(`/p/${project}/operate/records`);
  await expect(page.locator('.decision-table tbody tr').first()).toBeVisible();
  const projectName = (await api<{ name: string }>(`/projects/${project}`)).name;
  for (const [name, file] of [
    ['CSV로 내려받기', 'decisions.csv'],
    ['JSON 줄로 내려받기', 'decisions.jsonl'],
  ] as const) {
    await refusedThenLarge(
      page,
      /\/decisions\?.*format=/,
      page.getByRole('button', { name }),
      file,
      file.replace('.', '-'),
      projectName,
    );
    await page.unrouteAll();
  }
});

test('검사 결과 파일: 거절한 이유와 큰 파일, 그리고 서버가 만든 파일', async ({ page }) => {
  test.setTimeout(600_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '결과 파일 받기',
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 10 ? '양품' : '불량'}/${i}.png`,
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const base = `/projects/${id}`;
  await api(`${base}/models/${model}/active`, { reason: '파일 받기 확인' }, 'PUT');
  const form = new FormData();
  for (const n of [1, 2])
    form.append('files', new Blob([new Uint8Array(partImage(90 + n, n === 2))]), `part-${n}.png`);
  const run = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(run.status).toBe(202);
  await until(
    '검사',
    () => api<{ processed: number }>(`${base}/inspections/${run.body.id}`),
    (r) => r.processed === 2,
  );
  await page.goto(`/p/${id}/operate/inspect/${run.body.id}`);
  await page.locator('details.run-fold > summary').last().click();
  const link = page.getByRole('link', { name: '결과 파일(CSV) 내려받기' });
  await refusedThenLarge(page, /\/results\.csv/, link, 'results.csv', 'results-csv');
  await page.unrouteAll();
  const received = page.waitForEvent('download');
  await link.click();
  const file = await received;
  const text = (await readFile(await file.path())).toString('utf8');
  expect(text).toContain('part-1.png');
  expect(text).toContain('part-2.png');
});
